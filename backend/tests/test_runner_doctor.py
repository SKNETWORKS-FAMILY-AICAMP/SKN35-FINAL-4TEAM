"""Doctor is static preflight; it must not lease, execute or disclose credentials."""

import json
import ssl
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, load_pem_private_key
from fastapi import FastAPI
from fastapi.testclient import TestClient

from slotagent import runner_doctor, runner_signing
from slotagent.api.eng_runner_link import router
from slotagent.common.snapshot import HARNESS_VERSION
from slotagent.intake.runner_credentials import token_hash
from slotagent.runner_profiles import Profile

SECRET = "private-secret-do-not-print"


@pytest.fixture
def local_setup(tmp_path, monkeypatch):
    key = tmp_path / "runner.pem"
    key.write_bytes(Ed25519PrivateKey.generate().private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
    config = tmp_path / "servers.json"
    config.write_text(json.dumps({
        "kind": "local",
        "servers": {
            "stdio": {"command": [sys.executable, "not-launched.py"], "env": ["MCP_STDIO_KEY"]},
            "http": {"url": "https://example.test/mcp", "headers": {"Authorization": "Bearer ${MCP_HTTP_KEY}"}},
        },
    }), encoding="utf-8")
    for name in ("SLOTAGENT_RUNNER_TOKEN", "OPENAI_API_KEY", "MCP_STDIO_KEY", "MCP_HTTP_KEY"):
        monkeypatch.setenv(name, SECRET)
    monkeypatch.setattr(runner_signing, "request_local", lambda *a, **kw: pytest.fail("No Runner API"))
    class ForbiddenPopen(subprocess.Popen):
        def __init__(self, *args, **kwargs):
            pytest.fail("No process startup")

    monkeypatch.setattr(subprocess, "Popen", ForbiddenPopen)
    return key, config


def checks(local_setup, *, url="http://127.0.0.1:8000", offline=True, provider="openai"):
    key, config = local_setup
    return {c.name: c for c in runner_doctor.diagnose(url, key, config, provider, offline=offline)}


def test_valid_config_offline(local_setup, monkeypatch):
    monkeypatch.setattr(httpx, "Client", lambda *a, **kw: pytest.fail("No network"))
    result = checks(local_setup)
    for name in ("SERVER_URL", "RUNNER_TOKEN", "PRIVATE_KEY", "MODEL_KEY", "MCP_CONFIG", "MCP_ENV", "MCP_EXECUTABLE"):
        assert result[name].status == "PASS"
    assert result["SERVER_REACH"].status == result["RUNNER_AUTH"].status == "SKIP"
    assert SECRET not in str(result)


def test_no_network_in_offline_mode(local_setup, monkeypatch):
    monkeypatch.setattr(httpx, "Client", lambda *a, **kw: pytest.fail("No network in offline mode"))
    result = checks(local_setup)
    assert all(result[name].status == "SKIP" for name in runner_doctor._STATUS_CHECKS)
    assert "no network request" in result["SERVER_REACH"].message
    assert SECRET not in str(result)


def test_invalid_origin_prevents_network(local_setup, monkeypatch):
    monkeypatch.setattr(httpx, "Client", lambda *a, **kw: pytest.fail("No network"))
    result = checks(local_setup, url=f"https://user:{SECRET}@example.test/", offline=False)
    assert result["SERVER_URL"].status == "FAIL"
    assert result["SERVER_REACH"].status == "SKIP"
    assert SECRET not in str(result)


def _status_payload(local_setup):
    key = load_pem_private_key(local_setup[0].read_bytes(), password=None)
    return {"agent_id": 12, "key_id": runner_signing.key_id(key.public_key()), "harness_version": HARNESS_VERSION}


def _mock_status(monkeypatch, response, *, token=SECRET, url="https://example.test"):
    real_client = httpx.Client
    calls = []

    def handler(request):
        calls.append(request)
        assert request.method == "GET"
        assert str(request.url) == url + "/runner/v1/status"
        assert request.headers["Authorization"] == f"Bearer {token}"
        assert request.content == b""
        if isinstance(response, Exception):
            raise response
        return response

    def client(**kwargs):
        assert kwargs == {"timeout": 5, "verify": True, "trust_env": False, "follow_redirects": False}
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(httpx, "Client", client)
    return calls


def test_status_pass_legacy(local_setup, monkeypatch):
    calls = _mock_status(monkeypatch, httpx.Response(200, json=_status_payload(local_setup)))
    result = checks(local_setup, url="https://example.test", offline=False)
    assert len(calls) == 1
    assert all(result[name].status == "PASS" for name in ("SERVER_REACH", "RUNNER_AUTH", "RUNNER_KEY", "HARNESS_VERSION"))
    assert result["RUNNER_AGENT"].status == "SKIP"
    assert SECRET not in str(result)


@pytest.mark.parametrize("field,value,name,code", [
    ("key_id", "sha256:" + "0" * 64, "RUNNER_KEY", "RUNNER_KEY_MISMATCH"),
    ("harness_version", "different-ver", "HARNESS_VERSION", "STATUS_HARNESS_MISMATCH"),
])
def test_status_mismatch(local_setup, monkeypatch, field, value, name, code):
    payload = _status_payload(local_setup)
    payload[field] = value
    _mock_status(monkeypatch, httpx.Response(200, json=payload))
    result = checks(local_setup, url="https://example.test", offline=False)
    assert result["RUNNER_AUTH"].status == "PASS"
    assert result[name].status == "FAIL" and code in result[name].message
    other = "HARNESS_VERSION" if name == "RUNNER_KEY" else "RUNNER_KEY"
    assert result[other].status == "PASS"
    assert value not in str(result)


@pytest.mark.parametrize("status,code", [
    (401, "RUNNER_UNAUTHORIZED"), (404, "STATUS_API_UNAVAILABLE"),
    (500, "SERVER_UNAVAILABLE"), (403, "SERVER_REQUEST_REJECTED"),
    (302, "SERVER_REQUEST_REJECTED"), (204, "SERVER_REQUEST_REJECTED"),
])
def test_status_http_failure_no_redirect(local_setup, monkeypatch, status, code):
    calls = _mock_status(monkeypatch, httpx.Response(status, headers={"Location": "https://other.test"}, text=SECRET))
    result = checks(local_setup, url="https://example.test", offline=False)
    assert len(calls) == 1 and result["SERVER_REACH"].status == "PASS"
    assert result["RUNNER_AUTH"].status == "FAIL" and code in result["RUNNER_AUTH"].message
    assert all(result[name].status == "SKIP" for name in runner_doctor._STATUS_CHECKS[2:])
    assert SECRET not in str(result)


@pytest.mark.parametrize("payload", [
    None, [], {"agent_id": True, "key_id": "sha256:" + "a" * 64, "harness_version": HARNESS_VERSION},
    {"agent_id": 0, "key_id": "sha256:" + "a" * 64, "harness_version": HARNESS_VERSION},
    {"agent_id": 12, "key_id": SECRET, "harness_version": HARNESS_VERSION},
    {"agent_id": 12, "key_id": "sha256:" + "a" * 64, "harness_version": ""},
    {"agent_id": 12, "key_id": "sha256:" + "a" * 64},
])
def test_status_invalid_response(local_setup, monkeypatch, payload):
    _mock_status(monkeypatch, httpx.Response(200, json=payload))
    result = checks(local_setup, url="https://example.test", offline=False)
    assert result["SERVER_REACH"].status == "PASS"
    assert result["RUNNER_AUTH"].status == "FAIL"
    assert "STATUS_RESPONSE_INVALID" in result["RUNNER_AUTH"].message
    assert result["RUNNER_KEY"].status == result["HARNESS_VERSION"].status == "SKIP"
    assert SECRET not in str(result)


def test_status_non_json(local_setup, monkeypatch):
    _mock_status(monkeypatch, httpx.Response(200, text=SECRET))
    result = checks(local_setup, url="https://example.test", offline=False)
    assert "STATUS_RESPONSE_INVALID" in result["RUNNER_AUTH"].message
    assert SECRET not in str(result)


@pytest.mark.parametrize("error,code", [
    (httpx.ConnectError(SECRET), "SERVER_UNREACHABLE"),
    (httpx.ReadTimeout(SECRET), "SERVER_TIMEOUT"),
])
def test_status_network_error(local_setup, monkeypatch, error, code):
    _mock_status(monkeypatch, error)
    result = checks(local_setup, url="https://example.test", offline=False)
    assert result["SERVER_REACH"].status == "FAIL" and code in result["SERVER_REACH"].message
    assert all(result[name].status == "SKIP" for name in runner_doctor._STATUS_CHECKS[1:])
    assert SECRET not in str(result)


def test_status_tls_failure(local_setup, monkeypatch):
    error = httpx.ConnectError(SECRET)
    error.__cause__ = ssl.SSLError(SECRET)
    _mock_status(monkeypatch, error)
    result = checks(local_setup, url="https://example.test", offline=False)
    assert "SERVER_TLS_ERROR" in result["SERVER_REACH"].message
    assert SECRET not in str(result)


def test_status_missing_token_blocks_request(local_setup, monkeypatch):
    monkeypatch.delenv("SLOTAGENT_RUNNER_TOKEN")
    monkeypatch.setattr(httpx, "Client", lambda **kw: pytest.fail("No network without token"))
    result = checks(local_setup, offline=False)
    assert result["RUNNER_TOKEN"].status == "FAIL"
    assert all(result[name].status == "SKIP" for name in runner_doctor._STATUS_CHECKS)


def test_status_missing_key_still_checks_token(local_setup, monkeypatch):
    payload = _status_payload(local_setup)
    local_setup[0].unlink()
    _mock_status(monkeypatch, httpx.Response(200, json=payload))
    result = checks(local_setup, url="https://example.test", offline=False)
    assert result["PRIVATE_KEY"].status == "FAIL"
    assert result["RUNNER_KEY"].status == "SKIP"
    assert result["RUNNER_AUTH"].status == result["HARNESS_VERSION"].status == "PASS"


@pytest.mark.parametrize("agent_id,expected", [(12, "PASS"), (13, "FAIL")])
def test_status_uses_profile_token_and_agent(monkeypatch, local_setup, agent_id, expected):
    url = "https://example.test"
    key = load_pem_private_key(local_setup[0].read_bytes(), password=None)
    saved = Profile(url + "/", 12, "saved-test-token", key)
    monkeypatch.setattr(runner_doctor, "load_profile", lambda name, origin: saved)
    payload = _status_payload(local_setup)
    payload["agent_id"] = agent_id
    _mock_status(monkeypatch, httpx.Response(200, json=payload), token=saved.token)
    result = {c.name: c for c in runner_doctor.diagnose(url, None, None, None, profile="default")}
    assert result["RUNNER_AUTH"].status == result["RUNNER_KEY"].status == result["HARNESS_VERSION"].status == "PASS"
    assert result["RUNNER_AGENT"].status == expected
    assert saved.token not in str(result) and SECRET not in str(result)


def test_doctor_against_actual_status_route_with_synthetic_store(local_setup, monkeypatch):
    key = load_pem_private_key(local_setup[0].read_bytes(), password=None)
    calls = []

    class Store:
        def execute(self, sql, params):
            assert sql.strip().startswith("SELECT agent_id, runner_public_key")
            assert params == (token_hash(SECRET),)
            calls.append("SELECT")
            return self

        def fetchone(self):
            return 12, key.public_key().public_bytes_raw()

    @contextmanager
    def connect():
        yield Store()

    app = FastAPI()
    app.state.connect = connect
    app.include_router(router)
    client = TestClient(app, base_url="https://example.test", follow_redirects=False)
    monkeypatch.setattr(httpx, "Client", lambda **kw: client)
    result = checks(local_setup, url="https://example.test", offline=False)
    assert calls == ["SELECT"]
    assert all(result[name].status == "PASS" for name in ("SERVER_REACH", "RUNNER_AUTH", "RUNNER_KEY", "HARNESS_VERSION"))


@pytest.mark.parametrize("value, code", [
    ("", "RUNNER_TOKEN_MISSING"), ("<token>", "RUNNER_TOKEN_INVALID_FORMAT"), ("bad token", "RUNNER_TOKEN_INVALID_FORMAT"),
])
def test_missing_or_invalid_token(local_setup, monkeypatch, value, code):
    monkeypatch.setenv("SLOTAGENT_RUNNER_TOKEN", value)
    result = checks(local_setup)
    assert result["RUNNER_TOKEN"].status == "FAIL"
    assert code in result["RUNNER_TOKEN"].message


@pytest.mark.parametrize("kind, code", [
    ("missing", "PRIVATE_KEY_NOT_FOUND"), ("invalid", "PRIVATE_KEY_INVALID"), ("denied", "LOCAL_FILE_ACCESS_DENIED"),
])
def test_invalid_key(local_setup, monkeypatch, kind, code):
    key, _ = local_setup
    if kind == "missing":
        key.unlink()
    elif kind == "invalid":
        key.write_text(SECRET, encoding="utf-8")
    else:
        def deny(self):
            raise PermissionError(SECRET)
        monkeypatch.setattr(Path, "read_bytes", deny)
    result = checks(local_setup)
    assert result["PRIVATE_KEY"].status == "FAIL"
    assert code in result["PRIVATE_KEY"].message
    assert SECRET not in str(result)


@pytest.mark.parametrize("kind, code", [
    ("missing", "MCP_CONFIG_NOT_FOUND"), ("invalid", "MCP_CONFIG_INVALID"),
    ("shape", "MCP_CONFIG_INVALID"), ("policy", "MCP_POLICY_REJECTED"),
])
def test_bad_mcp_config(local_setup, kind, code):
    _, config = local_setup
    if kind == "missing":
        config.unlink()
    elif kind == "invalid":
        config.write_text(SECRET, encoding="utf-8")
    elif kind == "shape":
        config.write_text("{}", encoding="utf-8")
    else:
        config.write_text(json.dumps({"kind": "local", "servers": {"bad": {
            "url": "http://example.test/mcp", "headers": {"Authorization": f"Bearer {SECRET}"},
        }}}), encoding="utf-8")
    result = checks(local_setup)
    assert result["MCP_CONFIG"].status == "FAIL"
    assert code in result["MCP_CONFIG"].message
    assert result["MCP_ENV"].status == result["MCP_EXECUTABLE"].status == "SKIP"
    assert SECRET not in str(result)


def test_missing_or_short_mcp_env(local_setup, monkeypatch):
    monkeypatch.delenv("MCP_STDIO_KEY")
    monkeypatch.setenv("MCP_HTTP_KEY", "abc")
    result = checks(local_setup)
    message = result["MCP_ENV"].message
    assert result["MCP_ENV"].status == "FAIL"
    assert "MCP_STDIO_KEY" in message and "MCP_HTTP_KEY" in message
    assert "abc" not in message and SECRET not in message


@pytest.mark.parametrize("command, status", [("nonexistent-executable-slotagent-doctor", "FAIL"), ("./relative", "FAIL")])
def test_executable_checks(local_setup, command, status):
    _, config = local_setup
    config.write_text(json.dumps({"kind": "local", "servers": {"stdio": [command, SECRET]}}), encoding="utf-8")
    result = checks(local_setup)
    assert result["MCP_EXECUTABLE"].status == status
    assert SECRET not in str(result)


def test_omitted_inputs(local_setup):
    key, _ = local_setup
    result = checks((key, None), provider=None)
    for name in ("MODEL_KEY", "MCP_CONFIG", "MCP_ENV", "MCP_EXECUTABLE"):
        assert result[name].status == "SKIP"


@pytest.mark.parametrize("provider, env", [
    ("openai", "OPENAI_API_KEY"), ("anthropic", "ANTHROPIC_API_KEY"),
    ("google", "GEMINI_API_KEY"), ("deepseek", "DEEPSEEK_API_KEY"),
])
def test_model_provider_env(local_setup, monkeypatch, provider, env):
    monkeypatch.delenv(env, raising=False)
    assert checks(local_setup, provider=provider)["MODEL_KEY"].status == "FAIL"
    monkeypatch.setenv(env, SECRET)
    assert checks(local_setup, provider=provider)["MODEL_KEY"].status == "PASS"


def test_docker_static_only(local_setup, monkeypatch):
    _, config = local_setup
    config.write_text(json.dumps({"kind": "docker", "scope": "doctor", "servers": {"demo": {"image": "fixture:test"}}}),
                      encoding="utf-8")
    monkeypatch.setattr(runner_doctor.shutil, "which", lambda command: sys.executable)
    result = checks(local_setup)
    assert result["MCP_CONFIG"].status == "PASS"
    assert result["MCP_EXECUTABLE"].status == "PASS"
    assert result["MCP_DOCKER"].status == "WARN"


def test_cli_summary_exit_codes_and_alias(local_setup, monkeypatch, capsys):
    key, config = local_setup
    monkeypatch.setattr(sys, "argv", ["runner-doctor", "--base-url", "http://127.0.0.1:8000",
                                      "--private-key", str(key), "--stdio", str(config), "--offline", "--provider", "openai"])
    assert runner_doctor.main() == 0
    output = capsys.readouterr().out
    assert "FAIL 0" in output and "[SKIP] RUNNER_AUTH" in output
    assert SECRET not in output
    monkeypatch.delenv("SLOTAGENT_RUNNER_TOKEN")
    assert runner_doctor.main() == 1
    output = capsys.readouterr().out
    assert "[FAIL] RUNNER_TOKEN" in output and "FAIL 1" in output
    monkeypatch.setattr(sys, "argv", ["runner-doctor", "--provider", SECRET])
    with pytest.raises(SystemExit) as exc:
        runner_doctor.main()
    assert exc.value.code == 2
    captured = capsys.readouterr()
    assert SECRET not in captured.out + captured.err
