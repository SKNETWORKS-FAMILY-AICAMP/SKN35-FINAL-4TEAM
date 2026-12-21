"""Runner diagnostics must be actionable without exposing credentials."""

import ssl
import sys

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat

from slotagent import runner_signing
from slotagent.runner_diagnostics import request_error_code
from slotagent.runner_execute import main

SECRET = "private-secret-do-not-display"


@pytest.fixture
def cli(tmp_path, monkeypatch):
    key = tmp_path / "runner.pem"
    key.write_bytes(Ed25519PrivateKey.generate().private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
    outbox = tmp_path / "outbox.json"
    argv = ["runner", "--base-url", "http://127.0.0.1:8000", "--private-key", str(key), "--outbox", str(outbox)]
    monkeypatch.setattr(sys, "argv", argv)
    monkeypatch.setenv("SLOTAGENT_RUNNER_TOKEN", SECRET)
    return key, outbox, argv


def assert_failure(capsys, code):
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 1
    captured = capsys.readouterr()
    assert f"[{code}]" in captured.err
    assert SECRET not in captured.err
    assert not captured.out


@pytest.mark.parametrize("value, code", [
    ("", "RUNNER_TOKEN_MISSING"),
    ("   ", "RUNNER_TOKEN_MISSING"),
    ("<token>", "RUNNER_TOKEN_INVALID_FORMAT"),
    ("bad token", "RUNNER_TOKEN_INVALID_FORMAT"),
])
def test_token_validation_without_network(cli, monkeypatch, capsys, value, code):
    monkeypatch.setenv("SLOTAGENT_RUNNER_TOKEN", value)
    monkeypatch.setattr(httpx, "Client", lambda *args, **kwargs: pytest.fail("Network forbidden"))
    assert_failure(capsys, code)


@pytest.mark.parametrize("kind, code", [
    ("key_missing", "PRIVATE_KEY_NOT_FOUND"),
    ("key_invalid", "PRIVATE_KEY_INVALID"),
    ("mcp_missing", "MCP_CONFIG_NOT_FOUND"),
    ("mcp_invalid", "MCP_CONFIG_INVALID"),
    ("mcp_wrong_shape", "MCP_CONFIG_INVALID"),
    ("outbox_invalid", "OUTBOX_INVALID"),
])
def test_local_failures_do_not_lease(cli, tmp_path, monkeypatch, capsys, kind, code):
    key, outbox, argv = cli
    config = tmp_path / "servers.json"
    if kind == "key_missing":
        key.unlink()
    elif kind == "key_invalid":
        key.write_text(SECRET, encoding="utf-8")
    elif kind.startswith("mcp"):
        argv.extend(["--mcp-config", str(config)])
        if kind == "mcp_invalid":
            config.write_text(SECRET, encoding="utf-8")
        elif kind == "mcp_wrong_shape":
            config.write_text("{}", encoding="utf-8")
    else:
        outbox.write_text(SECRET, encoding="utf-8")
    monkeypatch.setattr(runner_signing, "request_local", lambda *args: pytest.fail("Must not lease or submit"))
    assert_failure(capsys, code)
    if kind == "outbox_invalid":
        assert outbox.read_text(encoding="utf-8") == SECRET


@pytest.mark.parametrize("status, server_code, expected", [
    (401, "runner_unauthorized", "RUNNER_UNAUTHORIZED"),
    (403, "signature_invalid", "SIGNATURE_INVALID"),
    (404, "assignment_not_found", "ASSIGNMENT_NOT_FOUND"),
    (409, "runner_version_mismatch", "RUNNER_VERSION_MISMATCH"),
    (409, "submission_conflict", "SUBMISSION_CONFLICT"),
    (410, "lease_expired", "LEASE_EXPIRED"),
    (503, SECRET, "SERVER_UNAVAILABLE"),
    (422, SECRET, "SERVER_REQUEST_REJECTED"),
    (409, {"untrusted": SECRET}, "SERVER_REQUEST_REJECTED"),
])
def test_http_error_messages_use_allowlisted_codes(cli, monkeypatch, capsys, status, server_code, expected):
    request = httpx.Request("POST", "https://example.test", headers={"Authorization": f"Bearer {SECRET}"})
    response = httpx.Response(status, request=request, json={"code": server_code, "detail": SECRET})

    def fail(*args):
        raise httpx.HTTPStatusError(SECRET, request=request, response=response)

    monkeypatch.setattr(runner_signing, "request_local", fail)
    assert_failure(capsys, expected)


@pytest.mark.parametrize("error, expected", [
    (httpx.ConnectError(SECRET), "SERVER_UNREACHABLE"),
    (httpx.ReadTimeout(SECRET), "SERVER_TIMEOUT"),
])
def test_network_error_messages(cli, monkeypatch, capsys, error, expected):
    def fail(*args):
        raise error

    monkeypatch.setattr(runner_signing, "request_local", fail)
    assert_failure(capsys, expected)


def test_tls_error_uses_exception_type_not_secret():
    error = httpx.ConnectError(SECRET)
    error.__cause__ = ssl.SSLCertVerificationError(SECRET)
    assert request_error_code(error) == "SERVER_TLS_ERROR"
