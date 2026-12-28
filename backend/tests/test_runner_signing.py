import base64
import copy
import json
import socket
from pathlib import Path
from threading import Thread
from time import monotonic, sleep
from typing import Annotated

import httpx
import pytest
import uvicorn
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from fastapi import FastAPI, Header, HTTPException, Response
from fastapi.responses import JSONResponse

from slotagent.common.hashing import canonical_hash
from slotagent.runner_signing import (
    RunnerServerURLPolicyError,
    main,
    request_local,
    sign_submission,
    verify_submission,
)

EXAMPLES = Path(__file__).resolve().parents[2] / "contracts/examples"
TIMES = {"started_at": "2026-11-22T10:00:00Z", "finished_at": "2026-11-22T10:00:04Z"}


@pytest.mark.parametrize("origin", [
    "http://192.168.0.10:8000", "http://localhost:8000", "http://example.com",
    "http://127.0.0.2", "http://[::1]", "ftp://example.com", "https://",
    "https://user:secret@example.com", "https://example.com/path", "https://example.com/a/..",
    "https://example.com?secret=value", "https://example.com?", "https://example.com#",
    "https://example.com\\other", "https://example.com\n", "https://example.com:bad",
    "https://example.com:99999", "https://example.com:0", "https://example.com:",
])
def test_runner_rejects_unsafe_origin_before_network(origin, monkeypatch):
    def unexpected_client(**kwargs):
        pytest.fail("Rejected address must not open an HTTP client")

    monkeypatch.setattr(httpx, "Client", unexpected_client)
    monkeypatch.setenv("SLOTAGENT_RUNNER_TOKEN", "fake-token")
    with pytest.raises(RunnerServerURLPolicyError, match="HTTPS origin") as error:
        request_local(origin, "/runner/v1/lease")
    assert origin not in str(error.value)


@pytest.mark.parametrize("origin", ["https://example.com", "https://example.com:8443/", "http://127.0.0.1:8000"])
@pytest.mark.parametrize("route", ["lease", "renew", "submit"])
def test_runner_origin_transports_and_timeouts(origin, route, monkeypatch):
    original_client = httpx.Client
    expected_timeout = 30 if route == "submit" else 5

    def handler(request):
        assert request.url == httpx.URL(origin).copy_with(path=f"/runner/v1/{route}")
        assert request.headers["authorization"] == "Bearer fake-token"
        assert request.extensions["timeout"] == {
            "connect": 5, "pool": 5, "read": expected_timeout, "write": expected_timeout,
        }
        return httpx.Response(200, json={"ok": True})

    def client_factory(**kwargs):
        assert kwargs["verify"] is True
        assert kwargs["trust_env"] is False
        assert kwargs["follow_redirects"] is False
        return original_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(httpx, "Client", client_factory)
    monkeypatch.setenv("SLOTAGENT_RUNNER_TOKEN", "fake-token")
    assert request_local(origin, f"/runner/v1/{route}", {}) == {"ok": True}


def test_runner_never_follows_redirect(monkeypatch):
    original_client = httpx.Client
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(307, headers={"Location": "https://other.example/collect"})

    monkeypatch.setattr(httpx, "Client", lambda **kw: original_client(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setenv("SLOTAGENT_RUNNER_TOKEN", "fake-token")
    with pytest.raises(httpx.HTTPStatusError):
        request_local("https://example.com", "/runner/v1/submit", {})
    assert calls == ["https://example.com/runner/v1/submit"]


@pytest.mark.parametrize("cli", ["signing", "execute"])
def test_cli_reports_safe_server_address_error(cli, tmp_path, monkeypatch, capsys):
    from slotagent.runner_execute import main as execute_main

    origin = "https://user:private-password@example.com"
    args = ["runner", "--base-url", origin]
    if cli == "signing":
        args[1:1] = ["lease"]
        args += ["--output", str(tmp_path / "output.json")]
    else:
        args += ["--private-key", str(tmp_path / "missing.pem"), "--outbox", str(tmp_path / "outbox.json")]
    monkeypatch.setattr("sys.argv", args)
    with pytest.raises(SystemExit) as error:
        (main if cli == "signing" else execute_main)()
    assert error.value.code == 1
    message = capsys.readouterr().err
    assert "HTTPS origin" in message and "private-password" not in message


@pytest.fixture
def inputs():
    snapshot = json.loads((EXAMPLES / "config_snapshot.B.json").read_text(encoding="utf-8"))
    trace = json.loads((EXAMPLES / "trace.json").read_text(encoding="utf-8"))
    work = {
        "job": {"schema_version": 1, "kind": "runner_trial", "trial_id": 1201},
        "lease": {"job_id": 401, "lease_id": "runner:101#example"},
        "trial": {"attempt": 1, "config_hash": canonical_hash(snapshot), "config_snapshot": snapshot},
    }
    return work, trace


def test_cli_sign_and_verify(inputs, tmp_path, monkeypatch):
    work, trace = inputs
    private_key = Ed25519PrivateKey.generate()
    key_path = tmp_path / "key.pem"
    key_path.write_bytes(private_key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
    job_path, trace_path, output = [tmp_path / name for name in ("job.json", "trace.json", "submission.json")]
    job_path.write_text(json.dumps({"payload": work}), encoding="utf-8")
    trace_path.write_text(json.dumps(trace), encoding="utf-8")
    monkeypatch.setattr(
        "sys.argv",
        [
            "runner-signing",
            "sign",
            "--job",
            str(job_path),
            "--trace",
            str(trace_path),
            "--private-key",
            str(key_path),
            "--output",
            str(output),
            "--started-at",
            TIMES["started_at"],
            "--finished-at",
            TIMES["finished_at"],
        ],
    )
    assert main() == 0
    submission = json.loads(output.read_text(encoding="utf-8"))
    assert submission["payload"]["trace"]["trial_id"] == work["job"]["trial_id"]
    assert submission["payload"]["trace"]["attempt"] == work["trial"]["attempt"]
    assert submission["payload"]["lease"] == work["lease"]
    public = base64.b64encode(private_key.public_key().public_bytes_raw()).decode("ascii")
    monkeypatch.setattr(
        "sys.argv",
        [
            "runner-signing",
            "verify",
            "--submission",
            str(output),
            "--public-key-base64",
            public,
        ],
    )
    assert main() == 0


@pytest.mark.parametrize("field", ["lease_id", "attempt"])
def test_tampering_invalidates_signature(inputs, field):
    key = Ed25519PrivateKey.generate()
    submission = sign_submission(*inputs, key, **TIMES)
    submission = copy.deepcopy(submission)
    if field == "lease_id":
        submission["payload"]["lease"][field] = "wrong"
    else:
        submission["payload"]["trace"][field] += 1
    with pytest.raises(InvalidSignature):
        verify_submission(submission, key.public_key())


def test_sign_rejects_trace_for_another_attempt(inputs):
    work, trace = inputs
    trace["attempt"] += 1
    with pytest.raises(ValueError, match="Trace attempt"):
        sign_submission(work, trace, Ed25519PrivateKey.generate(), **TIMES)


def test_runner_cli_round_trip_over_http(inputs, tmp_path, monkeypatch, capsys):
    work, trace = inputs
    key = Ed25519PrivateKey.generate()
    private_key = tmp_path / "key.pem"
    private_key.write_bytes(key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
    job_path, trace_path, submission_path = [tmp_path / name for name in ("job.json", "trace.json", "submission.json")]
    trace_path.write_text(json.dumps(trace), encoding="utf-8")
    app = FastAPI()
    leased = False
    accepted = {}

    @app.post("/runner/v1/lease")
    def lease(authorization: Annotated[str | None, Header()] = None):
        nonlocal leased
        if authorization != "Bearer local-test-token":
            raise HTTPException(401)
        if leased:
            return Response(status_code=204)
        leased = True
        return work

    @app.post("/runner/v1/submit")
    def submit(submission: dict, authorization: Annotated[str | None, Header()] = None):
        if authorization != "Bearer local-test-token":
            raise HTTPException(401)
        try:
            verify_submission(submission, key.public_key())
        except (InvalidSignature, KeyError, TypeError, ValueError):
            return JSONResponse({"code": "signature_invalid"}, status_code=403)
        payload = submission["payload"]
        assert payload["lease"] == work["lease"]
        assert payload["trace"]["trial_id"] == work["job"]["trial_id"]
        assert payload["trace"]["attempt"] == work["trial"]["attempt"]
        assert payload["config_hash"] == work["trial"]["config_hash"]
        signature = submission["signature"]["value_base64"]
        return accepted.setdefault(signature, {"receipt_id": len(accepted) + 1, "trial_id": 1201})

    def cli(*args):
        monkeypatch.setattr("sys.argv", ["runner-signing", *map(str, args)])
        return main()

    server = uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=False))
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = monotonic() + 5
            while not server.started and thread.is_alive() and monotonic() < deadline:
                sleep(0.01)
            assert server.started
            monkeypatch.setenv("SLOTAGENT_RUNNER_TOKEN", "wrong-token")
            with pytest.raises(SystemExit) as rejected:
                cli("lease", "--base-url", url, "--output", job_path)
            assert rejected.value.code == 1 and "HTTP 401" in capsys.readouterr().err
            assert not job_path.exists()
            monkeypatch.setenv("SLOTAGENT_RUNNER_TOKEN", "local-test-token")
            assert cli("lease", "--base-url", url, "--output", job_path) == 0
            assert json.loads(job_path.read_text(encoding="utf-8")) == work
            assert cli("lease", "--base-url", url, "--output", tmp_path / "empty.json") == 0
            assert "No work available" in capsys.readouterr().out
            assert not (tmp_path / "empty.json").exists()
            assert (
                cli(
                    "sign",
                    "--job",
                    job_path,
                    "--trace",
                    trace_path,
                    "--private-key",
                    private_key,
                    "--started-at",
                    TIMES["started_at"],
                    "--finished-at",
                    TIMES["finished_at"],
                    "--output",
                    submission_path,
                )
                == 0
            )
            for _ in range(2):
                assert cli("submit", "--base-url", url, "--submission", submission_path) == 0
                assert json.loads(capsys.readouterr().out) == {"receipt_id": 1, "trial_id": 1201}
            assert len(accepted) == 1
            previous_key_submission = sign_submission(work, trace, Ed25519PrivateKey.generate(), **TIMES)
            with httpx.Client(base_url=url, trust_env=False) as client:
                for headers in ({}, {"Authorization": "Bearer wrong-token"}):
                    response = client.post("/runner/v1/submit", json=previous_key_submission, headers=headers)
                    assert response.status_code == 401
                response = client.post(
                    "/runner/v1/submit",
                    json=previous_key_submission,
                    headers={"Authorization": "Bearer local-test-token"},
                )
                assert (response.status_code, response.json()) == (403, {"code": "signature_invalid"})
            changed = json.loads(submission_path.read_text(encoding="utf-8"))
            changed["payload"]["trace"]["attempt"] += 1
            submission_path.write_text(json.dumps(changed), encoding="utf-8")
            with pytest.raises(SystemExit) as rejected:
                cli("submit", "--base-url", url, "--submission", submission_path)
            assert rejected.value.code == 1
            assert "HTTP 403): signature_invalid" in capsys.readouterr().err
            assert len(accepted) == 1
        finally:
            server.should_exit = True
            thread.join(timeout=5)
            assert not thread.is_alive()
