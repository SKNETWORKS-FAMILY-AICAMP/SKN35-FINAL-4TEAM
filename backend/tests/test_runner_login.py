"""Login client contract, protected storage, profile use and reconnect safety."""

import base64
import getpass
import json
import os
import sys

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from test_runner_signing import TIMES, inputs  # noqa: F401

from slotagent import runner_doctor, runner_execute, runner_login, runner_profiles, runner_signing
from slotagent.runner_diagnostics import RunnerDiagnosticError

ORIGIN = "https://runner.example.test"
CODE = "test-connection-code-123456"
TOKEN = "synthetic-runner-token-should-not-print"


@pytest.fixture
def root(tmp_path, monkeypatch):
    path = tmp_path / "profiles"
    monkeypatch.setattr(runner_profiles, "profile_root", lambda: path)
    return path


def mock_login(monkeypatch, *, status=200, mismatch=False, token=TOKEN):
    calls = []
    original = httpx.Client

    def handle(request):
        calls.append(request)
        assert request.method == "POST"
        assert request.url.path == "/runner/v1/login"
        assert request.url.host == "runner.example.test"
        assert "Authorization" not in request.headers
        body = json.loads(request.content)
        assert set(body) == {"connection_code", "public_key_base64"}
        assert body["connection_code"] == CODE
        public = Ed25519PublicKey.from_public_bytes(base64.b64decode(body["public_key_base64"], validate=True))
        return httpx.Response(status, json={
            "agent_id": 123, "runner_token": token,
            "key_id": "bad" if mismatch else runner_signing.key_id(public),
            "detail": TOKEN,
        })

    def client(**kwargs):
        assert kwargs == {"timeout": 10, "verify": True, "trust_env": False, "follow_redirects": False}
        return original(transport=httpx.MockTransport(handle), **kwargs)

    monkeypatch.setattr(httpx, "Client", client)
    monkeypatch.setattr(getpass, "getpass", lambda *a, **kw: CODE)
    return calls


def test_login_and_load_profile(root, monkeypatch, capsys):
    calls = mock_login(monkeypatch)
    runner_login.login(ORIGIN, "default")
    assert len(calls) == 1
    profile = runner_profiles.load_profile("default", ORIGIN + "/")
    assert profile.agent_id == 123 and profile.token == TOKEN
    assert profile.key_id == runner_signing.key_id(profile.key.public_key())
    path = root / "default.profile"
    if os.name == "nt":
        assert path.read_bytes().startswith(b"SAW1")
        assert TOKEN.encode() not in path.read_bytes()
        assert b"PRIVATE KEY" not in path.read_bytes()
    else:
        assert path.stat().st_mode & 0o077 == 0
        assert root.stat().st_mode & 0o077 == 0
    assert TOKEN not in repr(profile)
    assert TOKEN not in capsys.readouterr().out
    assert not list(root.glob("*.lock"))


@pytest.mark.parametrize("status, code", [
    (401, "LINK_CODE_INVALID"), (422, "LOGIN_PUBLIC_KEY_REJECTED"),
    (404, "LOGIN_API_UNAVAILABLE"), (302, "SERVER_REQUEST_REJECTED"), (503, "SERVER_UNAVAILABLE"),
])
def test_login_rejection_does_not_save(root, monkeypatch, status, code):
    calls = mock_login(monkeypatch, status=status)
    with pytest.raises(RunnerDiagnosticError) as error:
        runner_login.login(ORIGIN, "default")
    assert error.value.code == code
    assert TOKEN not in str(error.value)
    assert len(calls) == 1
    assert not list(root.glob("*.profile")) and not list(root.glob("*.lock"))


def test_response_key_id_mismatch_cannot_save(root, monkeypatch):
    mock_login(monkeypatch, mismatch=True)
    with pytest.raises(RunnerDiagnosticError, match="invalid login credentials"):
        runner_login.login(ORIGIN, "default")
    assert not list(root.glob("*.profile"))


def test_wrong_origin_rejected(root, monkeypatch):
    mock_login(monkeypatch)
    runner_login.login(ORIGIN, "default")
    with pytest.raises(RunnerDiagnosticError) as error:
        runner_profiles.load_profile("default", "https://other.example.test")
    assert error.value.code == "PROFILE_ORIGIN_MISMATCH"


def test_replacement_is_explicit_and_archives_previous(root, monkeypatch, inputs, tmp_path):  # noqa: F811
    calls = mock_login(monkeypatch)
    runner_login.login(ORIGIN, "default")
    old = runner_profiles.load_profile("default", ORIGIN)
    previous_bytes = (root / "default.profile").read_bytes()
    with pytest.raises(RunnerDiagnosticError) as error:
        runner_login.login(ORIGIN, "default")
    assert error.value.code == "PROFILE_EXISTS" and len(calls) == 1
    runner_login.login(ORIGIN, "default", replace=True)
    new = runner_profiles.load_profile("default", ORIGIN)
    assert new.key_id != old.key_id
    assert len(calls) == 2
    archive = list(root.glob("*.previous.profile"))
    assert len(archive) == 1 and archive[0].read_bytes() == previous_bytes
    outbox = tmp_path / "old-outbox.json"
    submission = runner_signing.sign_submission(*inputs, old.key, **TIMES)
    runner_signing.write_json(outbox, submission)
    original = outbox.read_bytes()
    with pytest.raises(RunnerDiagnosticError) as error:
        runner_execute.run_once(ORIGIN, outbox, new.key, lambda *a: pytest.fail("No model"),
                                request=lambda *a: pytest.fail("No submit or lease"))
    assert error.value.code == "OUTBOX_INVALID"
    assert outbox.read_bytes() == original


def test_failed_reconnect_keeps_previous_profile(root, monkeypatch):
    mock_login(monkeypatch)
    runner_login.login(ORIGIN, "default")
    previous = (root / "default.profile").read_bytes()
    monkeypatch.setattr(runner_login, "save_profile", lambda *a: (_ for _ in ()).throw(OSError(TOKEN)))
    # Existing mock patches Client; keep the same handler for reconnect.
    with pytest.raises(RunnerDiagnosticError) as error:
        runner_login.login(ORIGIN, "default", replace=True)
    assert error.value.code == "LOGIN_SAVE_FAILED"
    assert (root / "default.profile").read_bytes() == previous


def test_hidden_input_unavailable(root, monkeypatch):
    def unavailable(*args, **kwargs):
        raise getpass.GetPassWarning(TOKEN)

    monkeypatch.setattr(getpass, "getpass", unavailable)
    monkeypatch.setattr(httpx, "Client", lambda *a, **kw: pytest.fail("No network"))
    with pytest.raises(RunnerDiagnosticError) as error:
        runner_login.login(ORIGIN, "default")
    assert error.value.code == "LOGIN_INPUT_UNAVAILABLE"


def test_invalid_profile_name_fails_before_exchange(root, monkeypatch):
    monkeypatch.setattr(httpx, "Client", lambda *a, **kw: pytest.fail("No network"))
    with pytest.raises(RunnerDiagnosticError) as error:
        runner_login.login(ORIGIN, "../outside")
    assert error.value.code == "PROFILE_NAME_INVALID"


def test_doctor_and_execute_use_profile_without_environment_token(root, monkeypatch, tmp_path):
    mock_login(monkeypatch)
    runner_login.login(ORIGIN, "default")
    monkeypatch.delenv("SLOTAGENT_RUNNER_TOKEN", raising=False)
    monkeypatch.setattr(httpx, "Client", lambda *a, **kw: pytest.fail("Offline Doctor must not contact server"))
    result = {c.name: c for c in runner_doctor.diagnose(ORIGIN, None, None, None, profile="default", offline=True)}
    assert result["RUNNER_PROFILE"].status == result["RUNNER_TOKEN"].status == result["PRIVATE_KEY"].status == "PASS"
    assert result["SERVER_REACH"].status == result["RUNNER_AUTH"].status == "SKIP"
    assert TOKEN not in str(result)

    requests = []

    def request(base_url, route, body, *, token):
        assert not os.environ.get("SLOTAGENT_RUNNER_TOKEN")
        assert token == TOKEN
        requests.append(route)
        return None

    monkeypatch.setattr(runner_signing, "request_local", request)
    monkeypatch.setattr(sys, "argv", ["run", "--base-url", ORIGIN, "--profile", "default", "--outbox", str(tmp_path / "new.json")])
    assert runner_execute.main() == 0
    assert requests == ["/runner/v1/lease"]


def test_secure_storage_failure_precedes_network(root, monkeypatch):
    def unavailable(data):
        raise RunnerDiagnosticError("PROFILE_STORAGE_FAILED")

    monkeypatch.setattr(runner_profiles, "_protect", unavailable)
    monkeypatch.setattr(httpx, "Client", lambda *a, **kw: pytest.fail("No network"))
    with pytest.raises(RunnerDiagnosticError) as error:
        runner_login.login(ORIGIN, "default")
    assert error.value.code == "PROFILE_STORAGE_FAILED"
    assert not list(root.glob("*.lock"))


def test_request_local_uses_explicit_profile_token(monkeypatch):
    monkeypatch.setenv("SLOTAGENT_RUNNER_TOKEN", "wrong-env-token")
    original = httpx.Client
    calls = []

    def handle(request):
        calls.append(request.url.path)
        assert request.headers["Authorization"] == f"Bearer {TOKEN}"
        assert request.method == "POST"
        return httpx.Response(204)

    monkeypatch.setattr(httpx, "Client", lambda **kwargs: original(transport=httpx.MockTransport(handle), **kwargs))
    assert runner_signing.request_local(ORIGIN, "/runner/v1/lease", {}, token=TOKEN) is None
    assert runner_signing.request_local(ORIGIN, "/runner/v1/renew", {}, token=TOKEN) is None
    assert calls == ["/runner/v1/lease", "/runner/v1/renew"]
    assert os.environ["SLOTAGENT_RUNNER_TOKEN"] == "wrong-env-token"


def test_login_accepts_created_response(root, monkeypatch):
    calls = mock_login(monkeypatch, status=201)
    runner_login.login(ORIGIN, "default")
    assert len(calls) == 1 and runner_profiles.load_profile("default", ORIGIN).agent_id == 123
