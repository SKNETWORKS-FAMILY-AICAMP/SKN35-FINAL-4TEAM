import io
import json
import os
import sys
from pathlib import Path

import httpx
import pytest

from slotagent import runner
from slotagent import runner_cli as cli

ORIGIN = "https://slotagent.example"
MCP_URL = ORIGIN + "/runner/v1/cli/mcp"
WORK = {"trial_id": 9, "attempt": 1, "prompt": "test prompt", "mcp_url": MCP_URL,
        "mcp_token": "one-time-secret", "timeout_sec": 300, "heartbeat_sec": 15}


def test_cli_dispatch(monkeypatch):
    monkeypatch.setattr(cli, "main", lambda args: args)
    assert runner.main(["cli", "--once"]) == ["--once"]


@pytest.mark.skipif(os.name != "nt", reason="Windows native npm layout")
def test_windows_npm_shim_resolves_native_exe_without_execution(tmp_path, monkeypatch):
    shim = tmp_path / "codex.cmd"
    shim.touch()
    native = tmp_path / "node_modules" / "@openai" / "codex" / "vendor" / "x86_64-pc-windows-msvc" / "codex" / "codex.exe"
    native.parent.mkdir(parents=True)
    native.touch()
    monkeypatch.setattr(cli.shutil, "which", lambda _: str(shim))
    assert cli.resolve_codex() == native.resolve()
    native.unlink()
    with pytest.raises(cli.PilotError, match="EXECUTABLE_NOT_FOUND"):
        cli.resolve_codex()


def test_setup_hash_reproducible_and_secret_independent(tmp_path, monkeypatch):
    config = tmp_path / "config.toml"
    monkeypatch.setenv("OPENAI_API_KEY", "first-secret")
    config.write_text('model="gpt-test"\napi_key="first-secret"\n[mcp_servers.customer]\n'
                      'command="x"\nargs=["secret-a"]\n', encoding="utf-8")
    digest = cli.setup_hash("1.2.3", tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "second-secret")
    config.write_text('model="gpt-test"\napi_key="second-secret"\n[mcp_servers.customer]\n'
                      'command="y"\nargs=["secret-b"]\n', encoding="utf-8")
    assert cli.setup_hash("1.2.3", tmp_path) == digest
    config.write_text(config.read_text().replace("gpt-test", "new-model"), encoding="utf-8")
    assert cli.setup_hash("1.2.3", tmp_path) != digest
    assert cli.setup_hash("2.0", tmp_path) != digest


def test_setup_hash_rejects_hooks(tmp_path):
    (tmp_path / "config.toml").write_text('[hooks]\nfoo="bar"\n', encoding="utf-8")
    with pytest.raises(cli.PilotError, match="HOOKS_OR_PLUGINS"):
        cli.setup_hash("1", tmp_path)


def test_env_only_model_and_os(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "model-secret")
    monkeypatch.setenv("SLOTAGENT_RUNNER_TOKEN", "runner-secret")
    monkeypatch.setenv("GITHUB_TOKEN", "github-secret")
    monkeypatch.setenv("DATABASE_URL", "database-secret")
    env = cli.child_environment()
    assert env["OPENAI_API_KEY"] == "model-secret"
    assert not {"SLOTAGENT_RUNNER_TOKEN", "GITHUB_TOKEN", "DATABASE_URL"} & env.keys()


def test_mcp_disabled_and_eval_verified(monkeypatch, tmp_path):
    responses = iter([[{"name": "customer", "enabled": True}], [
        {"name": "customer", "enabled": False}, {"name": cli.EVAL_NAME, "enabled": True,
        "transport": {"url": MCP_URL, "bearer_token_env_var": cli.TOKEN_ENV}}]])
    monkeypatch.setattr(cli, "_mcp_list", lambda *args: next(responses))
    overrides = cli.mcp_overrides(Path("codex"), tmp_path, {}, None, MCP_URL)
    assert "mcp_servers.customer.enabled=false" in overrides
    assert "one-time-secret" not in str(overrides)


@pytest.mark.parametrize("rows", [
    [{"name": cli.EVAL_NAME, "enabled": False}],
    [{"name": "customer", "enabled": True}],
])
def test_mcp_refuses_collision_or_active_customer(monkeypatch, tmp_path, rows):
    monkeypatch.setattr(cli, "_mcp_list", lambda *args: rows)
    with pytest.raises(cli.PilotError, match="COLLISION|ISOLATION"):
        cli.mcp_overrides(Path("codex"), tmp_path, {}, None, MCP_URL)


@pytest.mark.parametrize("url", ["https://evil.example/runner/v1/cli/mcp", MCP_URL + "?token=x",
                                ORIGIN + "/other", "http://slotagent.example/runner/v1/cli/mcp"])
def test_mcp_url_rejects_redirect_or_cross_origin(url):
    with pytest.raises((cli.PilotError, ValueError)):
        cli.validate_mcp_url(ORIGIN, url)


def test_work_validates_attempt_and_heartbeat():
    assert cli.validate_work(WORK, ORIGIN) == WORK
    for override in ({"attempt": 0}, {"heartbeat_sec": 1}, {"unexpected": 1}, {"timeout_sec": 9999}):
        with pytest.raises(cli.PilotError):
            cli.validate_work({**WORK, **override}, ORIGIN)


@pytest.mark.parametrize("input_tokens,output_tokens,expected", [
    (12, 3, {"in_tokens": 12, "out_tokens": 3}), (0, 0, {"in_tokens": 0, "out_tokens": 0}),
    (None, 2, None), (-1, 2, None), (True, 2, None),
])
def test_usage_no_fabricated_values(input_tokens, output_tokens, expected):
    event = {"type": "turn.completed", "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens}}
    assert cli.usage_event(json.dumps(event)) == expected
    assert cli.usage_event("not-json") is None


def test_http_contract_with_mock_transport(tmp_path, monkeypatch):
    seen = []
    expected = {"trial_id": 9, "attempt": 1, "exit_code": 0, "reason": None, "usage": None}

    def handler(req):
        assert req.headers["Authorization"] == "Bearer runner-token"
        body = json.loads(req.content)
        route = req.url.path.rsplit("/", 1)[-1]
        seen.append((route, body))
        if route == "agent":
            assert body["agent"] == {"name": "codex", "version": "1.2.3"}
            assert body["models"] == [] and body["protocol"] == 1
            return httpx.Response(200, json={"agent_version_id": 2, "slot_id": 3, "version_no": 1})
        if route == "start":
            assert body["setup_hash"] == seen[0][1]["setup_hash"]
            return httpx.Response(200, json=WORK)
        assert route == "finish" and body == expected
        return httpx.Response(200, json={"submitted": True, "run_outcome": "completed", "outcome_reason": None})

    monkeypatch.setattr(cli, "execute_work", lambda *args: expected)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        gateway = cli.Gateway(ORIGIN, "runner-token", client)
        assert cli.run_gateway(gateway, Path("codex"), tmp_path, {}, None, "1.2.3", tmp_path,
                               max_jobs=1, once=True) == 1
    assert [r for r, _ in seen] == ["agent", "start", "finish"]
    assert "one-time-secret" not in str(seen)


@pytest.mark.parametrize("code", ["setup_changed", "protocol_mismatch"])
def test_gateway_conflict_never_runs(tmp_path, monkeypatch, code):
    class Gateway:
        def post(self, route, body):
            if route == "agent":
                return 200, {"agent_version_id": 2, "slot_id": 3, "version_no": 1}
            return 409, {"code": code}

    monkeypatch.setattr(cli, "execute_work", lambda *a: pytest.fail("must not execute"))
    with pytest.raises(cli.PilotError, match="SETUP_CHANGED|PROTOCOL_MISMATCH"):
        cli.run_gateway(Gateway(), Path("codex"), tmp_path, {}, None, "1", tmp_path, max_jobs=1, once=True)


def test_finish_retries_same_body(monkeypatch):
    seen = []

    class Gateway:
        def post(self, route, body):
            seen.append(body.copy())
            return (503, {}) if len(seen) == 1 else (200, {"submitted": True})

    monkeypatch.setattr(cli.time, "sleep", lambda _: None)
    body = {"trial_id": 9, "attempt": 1, "exit_code": 1, "reason": "agent_crash", "usage": None}
    cli.finish(Gateway(), body)
    assert seen == [body, body]


@pytest.mark.parametrize("outcome", ["completed", "timeout", "stale"])
def test_process_heartbeat_and_teardown(tmp_path, monkeypatch, outcome):
    clock = [0.0]
    calls = []
    captured = {}

    class Gateway:
        def post(self, route, body):
            assert route == "heartbeat" and body == {"trial_id": 9, "attempt": 1}
            calls.append(route)
            if outcome == "stale" and len(calls) > 1:
                return 404, {}
            return 200, {"remaining_sec": 40 if outcome == "timeout" else 300}

    class Process:
        returncode = None
        stdin = io.StringIO()
        stdout = io.StringIO('{"type":"turn.completed","usage":{"input_tokens":12,"output_tokens":3}}\n')

        def poll(self):
            if outcome == "completed" and clock[0] >= 20:
                self.returncode = 0
            return self.returncode

    process = Process()

    def spawn(command, **kwargs):
        captured.update(command=command, env=kwargs["env"])
        return process

    def stop(proc):
        if proc.returncode is None:
            proc.returncode = 1
        captured["stopped"] = True

    monkeypatch.setattr(cli, "mcp_overrides", lambda *args: ["-c", "test=true"])
    monkeypatch.setattr(cli.subprocess, "Popen", spawn)
    monkeypatch.setattr(cli, "_stop", stop)
    monkeypatch.setattr(cli.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(cli.time, "sleep", lambda _: clock.__setitem__(0, clock[0] + 1))
    result = cli.execute_work(Gateway(), WORK, Path("codex"), tmp_path, {}, None)
    assert len(calls) >= 2 and captured["stopped"]
    assert WORK["mcp_token"] not in str(captured["command"])
    assert captured["env"][cli.TOKEN_ENV] == WORK["mcp_token"]
    if outcome == "stale":
        assert result is None
    elif outcome == "timeout":
        assert result["reason"] == "timeout_wall_clock"
    else:
        assert result["reason"] is None and result["usage"] == {"in_tokens": 12, "out_tokens": 3}


def test_real_local_child_prompt_and_usage_without_model(tmp_path, monkeypatch):
    script = ('import sys, json, os; assert sys.stdin.read()=="test prompt"; '
              'assert os.environ["SLOTAGENT_MCP_TOKEN"]=="one-time-secret"; '
              'print(json.dumps({"type":"turn.completed","usage":{"input_tokens":7,"output_tokens":2}}))')

    class Gateway:
        def post(self, route, body):
            assert route == "heartbeat"
            return 200, {"remaining_sec": 40}

    monkeypatch.setattr(cli, "mcp_overrides", lambda *args: [])
    monkeypatch.setattr(cli, "COMMAND_TEMPLATE", ("codex", "-c", script, "-"))
    result = cli.execute_work(Gateway(), WORK, Path(sys.executable), tmp_path, cli.child_environment(), None)
    assert result == {"trial_id": 9, "attempt": 1, "exit_code": 0, "reason": None,
                      "usage": {"in_tokens": 7, "out_tokens": 2}}
