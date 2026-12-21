import json
import shutil
import sys
from pathlib import Path

import pytest
from test_eng_worker import dependencies
from test_intake_runner_execute import work_item

from slotagent.runner_diagnostics import RunnerDiagnosticError
from slotagent.runner_doctor import _check_mcp
from slotagent.runner_execute import RunnerMCPPolicyError, execute, load_runner_mcp_config


def write_config(path, spec):
    path.write_text(json.dumps(spec), encoding="utf-8-sig")
    return path


def test_native_relative_command_and_preserve_arguments(tmp_path):
    path = write_config(tmp_path / "servers.json", {
        "kind": "local", "servers": {"test": ["./bin/server", "--dir", "./data", "package-name", "{task_code}"]},
    })
    config = load_runner_mcp_config(path)
    assert config.commands["test"] == (str(tmp_path / "bin" / "server"), "--dir", "./data", "package-name", "{task_code}")
    assert config.working_dirs["test"] == tmp_path


def test_desktop_stdio_and_cursor_http(tmp_path, monkeypatch):
    path = write_config(tmp_path / "mcp.json", {"mcpServers": {
        "local": {"command": "npx", "args": ["-y", "mcp-server"],
                  "env": {"MCP_KEY": "${env:MCP_KEY}"}},
        "remote": {"type": "http", "url": "https://example.test/mcp",
                   "headers": {"Authorization": "Bearer ${env:HTTP_KEY}"}},
    }})
    config = load_runner_mcp_config(path)
    assert config.commands["local"] == ("npx", "-y", "mcp-server")
    assert config.env["local"] == ("MCP_KEY",)
    assert config.headers["remote"] == {"Authorization": "Bearer ${HTTP_KEY}"}
    assert set(config.working_dirs) == {"local"}
    monkeypatch.setenv("MCP_KEY", "test-local-secret")
    monkeypatch.setenv("HTTP_KEY", "test-http-secret")
    checks = {item.name: item for item in _check_mcp(path)}
    assert checks["MCP_CONFIG"].status == "PASS"
    assert checks["MCP_ENV"].status == "PASS"
    assert "test-local-secret" not in str(checks)


@pytest.mark.parametrize("source", ["desktop", "native"])
def test_child_reads_relative_script_from_config_dir(tmp_path, source):
    config_dir = tmp_path / "config with space"
    config_dir.mkdir()
    child_dir = config_dir / "child" if source == "desktop" else config_dir
    child_dir.mkdir(exist_ok=True)
    shutil.copyfile(Path(__file__).with_name("eng_stdio_server.py"), child_dir / "server.py")
    work = work_item()
    tools = [
        {"name": tool["name"], "inputSchema": tool["parameters"], "annotations": {"readOnlyHint": True}}
        for tool in work["trial"]["config_snapshot"]["tools"]
        if tool["access"] == "read" and tool["origin"] == "mcp:github"
    ]
    args = ["-u", "server.py", json.dumps({"tools": tools, "mode": "echo_argv"}), "./data"]
    if source == "desktop":
        spec = {"mcpServers": {"github": {"command": sys.executable, "args": args, "cwd": "child"}}}
    else:
        spec = {"kind": "local", "servers": {"github": [sys.executable, *args]}}
    config = load_runner_mcp_config(write_config(config_dir / "mcp.json", spec))
    assert config.working_dirs["github"] == child_dir
    deps = dependencies()
    result = execute(work, deps, stdio=config)
    assert result["run_outcome"] == "completed"
    assert json.loads(deps.model.requests[1]["messages"][-1]["content"]) == ["./data"]


@pytest.mark.parametrize(("item", "code"), [
    ({"command": "python", "env": {"API_KEY": "sensitive-literal"}}, "MCP_IMPORT_ENV_REFERENCE"),
    ({"command": "python", "env": {"API_KEY": "${env:OTHER}"}}, "MCP_IMPORT_ENV_REFERENCE"),
    ({"command": "python", "args": ["${workspaceFolder}/server.py"]}, "MCP_IMPORT_UNSUPPORTED"),
    ({"command": "python", "cwd": "./missing-directory"}, "MCP_CWD_INVALID"),
    ({"command": "python", "disabled": True}, "MCP_IMPORT_UNSUPPORTED"),
    ({"url": "https://example.test/sse", "type": "sse"}, "MCP_IMPORT_UNSUPPORTED"),
    ({"url": "https://example.test/mcp", "headers": {"Authorization": "Bearer ${input:secret}"}}, "MCP_IMPORT_UNSUPPORTED"),
])
def test_reject_unsupported_without_echoing_config(tmp_path, item, code):
    path = write_config(tmp_path / "mcp.json", {"mcpServers": {"server": item}})
    with pytest.raises(RunnerDiagnosticError) as error:
        load_runner_mcp_config(path)
    assert error.value.code == code
    checks = _check_mcp(path)
    assert checks[0].status == "FAIL" and code in checks[0].message
    assert "sensitive-literal" not in str(checks)


@pytest.mark.parametrize("url, headers", [
    ("http://example.test/mcp", {"Authorization": "Bearer ${env:HTTP_KEY}"}),
    ("https://example.test/mcp", {"Authorization": "Bearer raw-secret"}),
    ("https://example.test/mcp", {}),
    ("https://example.test/mcp?token=raw-secret", {"Authorization": "Bearer ${env:HTTP_KEY}"}),
])
def test_import_does_not_bypass_remote_policy(tmp_path, url, headers):
    path = write_config(tmp_path / "mcp.json", {"mcpServers": {"remote": {"url": url, "headers": headers}}})
    with pytest.raises(RunnerMCPPolicyError):
        load_runner_mcp_config(path)
    assert "raw-secret" not in str(_check_mcp(path))
