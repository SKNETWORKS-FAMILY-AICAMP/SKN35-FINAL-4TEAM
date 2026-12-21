"""Doctor is static preflight; it must not lease, execute or disclose credentials."""

import json
import ssl
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat

from slotagent import runner_doctor, runner_signing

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


class UnreadableBody(httpx.SyncByteStream):
    def __iter__(self):
        pytest.fail("No response body reads")
        yield b""


@pytest.mark.parametrize("status, outcome", [(200, "PASS"), (401, "PASS"), (404, "PASS"), (302, "WARN"), (503, "WARN")])
def test_reachability_get_only_no_auth_or_redirect(local_setup, monkeypatch, status, outcome):
    calls = []

    def handle(request):
        calls.append(request)
        assert request.method == "GET"
        assert (request.url.scheme, request.url.host, request.url.port, request.url.path) == ("http", "127.0.0.1", 8000, "/")
        assert "Authorization" not in request.headers
        return httpx.Response(status, headers={"Location": "https://example.test"}, stream=UnreadableBody())

    original = httpx.Client

    def client(**kwargs):
        assert kwargs == {"timeout": 5, "verify": True, "trust_env": False, "follow_redirects": False}
        return original(transport=httpx.MockTransport(handle), **kwargs)

    monkeypatch.setattr(httpx, "Client", client)
    result = checks(local_setup, offline=False)
    assert result["SERVER_REACH"].status == outcome
    assert result["RUNNER_AUTH"].status == "SKIP"
    assert len(calls) == 1
    assert SECRET not in str(result)


@pytest.mark.parametrize("error, code", [
    (httpx.ConnectError(SECRET), "SERVER_UNREACHABLE"),
    (httpx.ReadTimeout(SECRET), "SERVER_TIMEOUT"),
])
def test_network_failure(local_setup, monkeypatch, error, code):
    def client(**kwargs):
        raise error

    monkeypatch.setattr(httpx, "Client", client)
    result = checks(local_setup, offline=False)
    assert result["SERVER_REACH"].status == "FAIL"
    assert code in result["SERVER_REACH"].message
    assert SECRET not in str(result)


def test_tls_error(local_setup, monkeypatch):
    def client(**kwargs):
        raise httpx.ConnectError(SECRET) from ssl.SSLCertVerificationError(SECRET)

    monkeypatch.setattr(httpx, "Client", client)
    result = checks(local_setup, offline=False)
    assert "SERVER_TLS_ERROR" in result["SERVER_REACH"].message
    assert SECRET not in str(result)


def test_invalid_origin_prevents_network(local_setup, monkeypatch):
    monkeypatch.setattr(httpx, "Client", lambda *a, **kw: pytest.fail("No network"))
    result = checks(local_setup, url=f"https://user:{SECRET}@example.test/", offline=False)
    assert result["SERVER_URL"].status == "FAIL"
    assert result["SERVER_REACH"].status == "SKIP"
    assert SECRET not in str(result)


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


@pytest.mark.parametrize("command, status", [("nonexistent-executable-slotagent-doctor", "FAIL"), ("./relative", "WARN")])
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


def test_real_loopback_get_only(local_setup):
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from threading import Thread

    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.command, self.path, self.headers.get("Authorization")))
            self.send_response(404)
            self.end_headers()

        def log_message(self, *args):
            pass

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            result = checks(local_setup, url=f"http://127.0.0.1:{server.server_port}", offline=False)
        finally:
            server.shutdown()
            thread.join()
    assert result["SERVER_REACH"].status == "PASS"
    assert result["RUNNER_AUTH"].status == "SKIP"
    assert seen == [("GET", "/", None)]
