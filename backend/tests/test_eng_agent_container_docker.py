"""① 실제 Docker 에서 외부 CLI 격리 확인: 팩·환경 변수·인터넷이 안 보이고 게이트웨이로는 풀 수 있음. 모델 없음."""

import asyncio
import http.server
import json
import subprocess
import threading
from urllib.parse import urlsplit

import pytest
from test_eng_docker import docker_cli as docker_cli
from test_eng_gateway import CODE, KEY, connect, plan
from test_eng_gateway import pack as pack

from slotagent.engine.eng_gateway import TrialKey

IMAGE = "python:3.12-slim"
PROBE = """
import json, os, socket, sys
sys.stdin.read()
from pathlib import Path
def opens(host, port):
    try:
        socket.create_connection((host, port), 2).close(); return True
    except OSError:
        return False
other = int(sys.argv[1])
gateway = next((socket.inet_ntoa(bytes.fromhex(l.split()[2])[::-1]) for l in open("/proc/net/route").readlines()[1:]
                if l.split()[1] == "00000000"), None)
found = [str(p) for name in ("pack.json", "business_materials.json", ".env") for p in Path("/").rglob(name)
         if not str(p).startswith("/proc")]
print(json.dumps({"found": found, "marker": "OUTSIDE_VIEW_MARKER" in os.environ, "config": Path("/agent/a.txt").read_text(),
    "config_writable": os.access("/agent/a.txt", os.W_OK), "home": os.environ["HOME"], "uid": os.getuid(),
    "internet": opens("1.1.1.1", 443), "dns": opens("example.com", 443), "default_gateway": gateway,
    "other_port": any(opens(h, other) for h in ("127.0.0.1", "host.docker.internal", sys.argv[2], gateway or "127.0.0.1"))}))
"""
SOLVE = """
import json, os, sys, urllib.request
assert sys.stdin.read()
def send(method, params):
    body = {"jsonrpc": "2.0", "id": method, "method": method, "params": params}
    req = urllib.request.Request(os.environ["SLOTAGENT_MCP_URL"], data=json.dumps(body).encode(), headers={
        "Authorization": "Bearer " + os.environ["SLOTAGENT_MCP_TOKEN"], "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-11-25"})
    with urllib.request.urlopen(req, timeout=10) as response:
        return json.load(response)["result"]
send("initialize", {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "fake", "version": "1"}})
for name, args in json.loads(sys.argv[1]):
    assert not send("tools/call", {"name": name, "arguments": args}).get("isError", False), name
"""


def leftovers(docker_cli, box):
    def names(*args):
        return subprocess.run([docker_cli, *args, "-q", "--filter", f"name={box.name}"], capture_output=True,
                              text=True, check=True).stdout.split()
    return len(names("ps", "-a")), len(names("network", "ls"))


def test_isolated_agent_sees_only_the_gateway(docker_cli, pack, tmp_path, monkeypatch):
    monkeypatch.setenv("OUTSIDE_VIEW_MARKER", "1")
    config = tmp_path / "a.txt"
    config.write_text("config", encoding="utf-8")
    other = http.server.ThreadingHTTPServer(("127.0.0.1", 0), http.server.BaseHTTPRequestHandler)   # 호스트의 다른 서비스
    threading.Thread(target=other.serve_forever, daemon=True).start()

    steps = [*plan(CODE)["calls"], ["submit_answer", {"answer": json.loads(plan(CODE)["answer"])}]]

    async def case():
        async with connect.local_gateway(pack) as gateway:
            with connect.AgentContainer(IMAGE, urlsplit(gateway.url).port, [config]) as box:
                seen = await connect.run_push(
                    gateway, KEY, ["python", "-c", PROBE, str(other.server_port), box._bridge], 60,
                    capture_cli_output=True, container=box)
                solved = await connect.run_push(
                    gateway, TrialKey("candidate", CODE, 2), ["python", "-c", SOLVE, json.dumps(steps)], 60,
                    capture_cli_output=True, container=box)
                slow = await connect.run_push(
                    gateway, TrialKey("candidate", CODE, 3), ["python", "-c", "import time; time.sleep(60)"], 4, container=box)
                missing = await connect.run_push(
                    gateway, TrialKey("candidate", CODE, 4), ["no-such-agent"], 30, container=box)
                alive = leftovers(docker_cli, box)
            return seen, solved, slow, missing, alive, leftovers(docker_cli, box)

    try:
        seen, solved, slow, missing, alive, after = asyncio.run(case())
    finally:
        other.shutdown()
    probe = json.loads(seen["cli_diagnostics"]["stdout_tail"])
    assert probe == {"found": [], "marker": False, "config": "config", "config_writable": False, "home": "/work",
                     "uid": 65534, "internet": False, "dns": False, "default_gateway": None, "other_port": False}
    assert solved["rule_success"] and solved["submitted"], solved
    assert solved["isolation"]["kind"] == "container" and solved["isolation"]["image_id"].startswith("sha256:")
    assert slow["termination_reason"] == "timeout_wall_clock"
    assert missing["termination_reason"] == "agent_launch_failed"
    assert alive == (2, 1)   # 통로 2개와 망만 남고 시행 컨테이너는 모두 지워짐
    assert after == (0, 0)


def test_missing_image_stops_instead_of_running_on_host(docker_cli):
    with pytest.raises(connect.ContainerError):
        connect.AgentContainer("slotagent-no-such-image:none", 1)
