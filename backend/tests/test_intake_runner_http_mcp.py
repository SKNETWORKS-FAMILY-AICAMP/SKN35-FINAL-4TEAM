"""Role 4: one Runner configuration for stdio and limited HTTP MCP."""

import json
import sys

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from test_eng_http_mcp import KEY, TOOL, serve
from test_intake_runner_execute import work_item

from slotagent import runner_signing
from slotagent.common.hashing import canonical_hash
from slotagent.common.llm import FakeModel, Reply, ToolCall
from slotagent.engine.loop import Dependencies
from slotagent.runner_execute import execute, load_runner_mcp_config, main, run_once


def config(tmp_path, servers):
    path = tmp_path / "servers.json"
    path.write_text(json.dumps({"kind": "local", "servers": servers}), encoding="utf-8")
    return load_runner_mcp_config(path)


def test_unified_configuration_accepts_stdio_and_authenticated_https(tmp_path):
    connected = config(tmp_path, {
        "local": ["python", "server.py"],
        "github": {"url": "https://api.githubcopilot.com/mcp/",
                   "headers": {"Authorization": "Bearer ${GITHUB_TOKEN}", "X-MCP-Readonly": "true"}},
        "customer": {"url": "https://example.test/mcp", "headers": {"X-API-Key": "${CUSTOMER_KEY}"}},
    })
    assert set(connected.commands) == {"local", "github", "customer"}
    assert set(connected.headers) == {"github", "customer"}


@pytest.mark.parametrize("server", [
    {"url": "http://example.test/mcp", "headers": {"Authorization": "Bearer ${KEY}"}},
    {"url": "https://example.test/mcp"},
    {"url": "https://example.test/mcp", "headers": {"Authorization": "Bearer raw-token"}},
    {"url": "https://example.test/mcp", "headers": {"Authorization": "Basic ${KEY}"}},
    {"url": "https://example.test/mcp", "headers": {"X-API-Key": "raw-token"}},
    {"url": "https://example.test/mcp?key=raw-token", "headers": {"X-API-Key": "${KEY}"}},
    {"url": "https://example.test/mcp", "headers": {"X-API-Key": "${KEY}", "Cookie": "${COOKIE}"}},
])
def test_remote_configuration_rejects_unsupported_auth_or_url(tmp_path, server):
    with pytest.raises(ValueError):
        config(tmp_path, {"customer": server})


@pytest.mark.parametrize("flag", ["--mcp-config", "--stdio"])
def test_cli_rejects_insecure_config_before_leasing(tmp_path, monkeypatch, capsys, flag):
    key_path = tmp_path / "runner.pem"
    key_path.write_bytes(Ed25519PrivateKey.generate().private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
    config_path = tmp_path / "servers.json"
    config_path.write_text(json.dumps({"kind": "local", "servers": {
        "customer": {"url": "https://example.test/mcp", "headers": {"X-API-Key": "private-raw-key"}},
    }}), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["runner", "--base-url", "http://127.0.0.1:8000",
                                      "--outbox", str(tmp_path / "outbox.json"), "--private-key", str(key_path),
                                      flag, str(config_path)])
    monkeypatch.setattr(runner_signing, "request_local", lambda *args: pytest.fail("Must not lease work"))
    with pytest.raises(SystemExit) as error:
        main()
    message = capsys.readouterr().err
    assert error.value.code == 1 and "environment reference" in message and "private-raw-key" not in message


def http_work():
    work = work_item()
    snapshot = work["trial"]["config_snapshot"]
    snapshot["tools"] = [TOOL.copy()]
    snapshot["write_tools"] = []
    snapshot["mcp_servers"][0].update(name="customer", transport="http")
    work["trial"]["config_hash"] = canonical_hash(snapshot)
    return work


@pytest.mark.parametrize("mode, options", [
    ("ok", {"key": KEY}),
    ("bad_auth", {"key": KEY}),
    ("server_500", {"mode": "status_500"}),
    ("write_annotation", {"read_only": False}),
    ("unregistered_preflight", {}),
])
def test_runner_http_signed_outcome(tmp_path, monkeypatch, mode, options):
    work, key = http_work(), Ed25519PrivateKey.generate()
    model = FakeModel([
        Reply(tool_calls=(ToolCall("call-1", "list_issues", '{"repo":"a"}'),), in_tokens=10, out_tokens=5),
        Reply(text='{"answer":"ok"}', in_tokens=10, out_tokens=5),
    ])
    sent = []

    def request(_base, route, body):
        if route == "/runner/v1/lease":
            return work
        assert route == "/runner/v1/submit"
        runner_signing.verify_submission(body, key.public_key())
        sent.append(body)
        return {"receipt_id": 1, "trial_id": work["job"]["trial_id"]}

    monkeypatch.setattr(runner_signing, "request_local", request)
    monkeypatch.setenv("CUSTOMER_KEY", KEY)
    with serve(**options) as (url, _, calls):
        server = {"url": url}
        if mode == "ok":
            server["headers"] = {"Authorization": "Bearer ${CUSTOMER_KEY}"}
        if mode == "unregistered_preflight":
            server["check"] = {"tool": "other", "arguments": {"repo": "a"}, "expect": "148"}
        connected = config(tmp_path, {"customer": server})
        receipt = run_once("http://127.0.0.1:8000", tmp_path / "outbox.json", key,
                           lambda item: execute(item, Dependencies(model, lambda *args: ""), stdio=connected))
        assert receipt["receipt_id"] == 1 and len(sent) == 1
        trace = sent[0]["payload"]["trace"]
        if mode == "ok":
            assert trace["run_outcome"] == "completed" and len(model.requests) == 2
            assert calls == [{"repo": "a"}]
            assert KEY not in str(sent[0])
        else:
            assert trace["run_outcome"] == "env_error" and trace["outcome_reason"] == "env_mcp_server_down"
            assert not model.requests and not calls
            assert all(value == 0 for value in trace["usage"].values())


def test_http_real_write_mode_is_rejected_before_model_call(tmp_path):
    work = http_work()
    snap = work["trial"]["config_snapshot"]
    write = next(t for t in work_item()["trial"]["config_snapshot"]["tools"] if t["access"] == "write")
    write.update(origin="mcp:customer", write_mode="test_space")
    snap["tools"].append(write)
    snap["write_tools"] = [write["name"]]
    work["trial"]["config_hash"] = canonical_hash(snap)
    model = FakeModel([Reply(text="unused")])
    with serve() as (url, seen, calls):
        connected = config(tmp_path, {"customer": {"url": url}})
        trace = execute(work, Dependencies(model, lambda *args: ""), stdio=connected)
        assert trace["run_outcome"] == "env_error"
        assert not model.requests and not seen and not calls
