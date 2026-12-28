"""Role 4: the same live HTTP MCP endpoint is allowed by Runner and denied at worker startup."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from test_eng_http_mcp import KEY, TOOL, serve

from slotagent.runner_execute import load_runner_mcp_config
from slotagent.workers.eng_serve import load_stdio


def test_same_mcp_endpoint_runner_reads_worker_cli_refuses_without_contact(tmp_path, monkeypatch):
    monkeypatch.setenv("CUSTOMER_KEY", KEY)
    with serve(key=KEY) as (url, seen, calls):
        path = tmp_path / "servers.json"
        path.write_text(json.dumps({"kind": "local", "servers": {
            "customer": {"url": url, "headers": {"Authorization": "Bearer ${CUSTOMER_KEY}"}},
        }}), encoding="utf-8")
        snapshot = {"mcp_servers": [{"name": "customer", "transport": "http"}], "tools": [TOOL]}
        config = load_runner_mcp_config(path)
        with config.open(snapshot) as call:
            result = call("list_issues", {"repo": "demo"}, 5)
        assert "148" in result and KEY not in result
        assert calls == [{"repo": "demo"}] and seen
        traffic_before = list(seen)

        # Start the real platform worker CLI with the identical settings file.
        source = Path(__file__).resolve().parents[1] / "src"
        env = {**os.environ, "PYTHONPATH": str(source), "PYTHONUTF8": "1"}
        process = subprocess.run(
            [sys.executable, "-m", "slotagent.workers.eng_serve", "--stdio", str(path), "--drain"],
            env=env, capture_output=True, text=True, encoding="utf-8", timeout=30, check=False,
        )
        assert process.returncode != 0
        assert "워커 설정에는 주소(url) 서버를 쓸 수 없습니다" in process.stderr
        assert KEY not in process.stderr
        assert seen == traffic_before and calls == [{"repo": "demo"}]


def test_remote_https_policy_accepts_runner_config_but_rejects_worker(tmp_path):
    # Configuration validation only: example.test is never contacted.
    path = tmp_path / "remote.json"
    path.write_text(json.dumps({"kind": "local", "servers": {
        "customer": {"url": "https://example.test/mcp", "headers": {"X-API-Key": "${CUSTOMER_KEY}"}},
    }}), encoding="utf-8")
    assert set(load_runner_mcp_config(path).headers) == {"customer"}
    assert set(load_stdio(path).headers) == {"customer"}
    with pytest.raises(ValueError, match="워커 설정"):
        load_stdio(path, allow_url=False)
