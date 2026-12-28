"""① 실제 Docker 에서 외부 CLI 격리 확인: 팩·환경 변수·인터넷이 안 보이고 게이트웨이로는 풀 수 있음. 모델 없음."""

import asyncio
import http.server
import json
import socket
import subprocess
import threading
from urllib.parse import urlsplit

import httpx2
import pytest
from test_eng_docker import docker_cli as docker_cli
from test_eng_gateway import CODE, KEY, connect, plan
from test_eng_gateway import pack as pack

from slotagent.engine.eng_agent_container import _worker_container
from slotagent.engine.eng_gateway import TrialKey
from slotagent.engine.eng_model_relay import ModelRelay

IMAGE = "python:3.12-slim"
# 통로 컨테이너 수: 호스트 워커는 입구+다리, 컨테이너 워커(AWS)는 워커가 망에 직접 붙어 입구만
PASSAGES = 1 if _worker_container() else 2
PROBE = """
import json, os, socket, sys
sys.stdin.read()
from pathlib import Path
def opens(host, port):
    try:
        socket.create_connection((host, port), 2).close(); return True
    except OSError:
        return False
def resolves(host):
    try:
        return bool(socket.getaddrinfo(host, 443))
    except OSError:
        return False
other = int(sys.argv[1])
gateway = next((socket.inet_ntoa(bytes.fromhex(l.split()[2])[::-1]) for l in open("/proc/net/route").readlines()[1:]
                if l.split()[1] == "00000000"), None)
found = [str(p) for name in ("pack.json", "QUESTIONS.md", "business_materials.json", ".env") for p in Path("/").rglob(name)
         if not str(p).startswith("/proc")]
print(json.dumps({"found": found, "marker": "OUTSIDE_VIEW_MARKER" in os.environ, "config": Path("/agent/a.txt").read_text(),
    "config_writable": os.access("/agent/a.txt", os.W_OK), "home": os.environ["HOME"], "uid": os.getuid(),
    "host_values": sorted(k for k, v in os.environ.items() if "host-only" in v),
    "internet": opens("1.1.1.1", 443), "dns": resolves("example.com"), "default_gateway": gateway,
    "github": [h for h in ("github.com", "raw.githubusercontent.com", "140.82.112.3", "185.199.108.133") if opens(h, 443)],
    "other_port": any(opens(h, other) for h in ("127.0.0.1", "host.docker.internal", sys.argv[2], gateway or "127.0.0.1"))}))
"""
SOLVE = """
import json, os, sys, urllib.error, urllib.request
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
def model(**body):
    req = urllib.request.Request(os.environ["SLOTAGENT_MODEL_URL"] + "/responses", data=json.dumps({"model": "m", **body}).encode(),
        headers={"Authorization": "Bearer " + os.environ["SLOTAGENT_MODEL_KEY"], "Content-Type": "application/json"})
    try:
        return urllib.request.urlopen(req, timeout=10).status
    except urllib.error.HTTPError as exc:
        return exc.code
assert model(input="x") == 200
assert model(input="x", tools=[{"type": "web_search"}]) == 403
"""


def leftovers(docker_cli, box):
    def names(*args):
        return subprocess.run([docker_cli, *args, "-q", "--filter", f"name={box.name}"], capture_output=True,
                              text=True, check=True).stdout.split()
    return len(names("ps", "-a")), len(names("network", "ls"))


def test_leftovers_of_a_killed_run_are_removed(docker_cli):
    """관문이 닫힌 것만 지우고, 켜져 있는 다른 실행의 것은 두는지."""
    with socket.socket() as alive, socket.socket() as dead:
        for sock in (alive, dead):
            sock.bind(("127.0.0.1", 0))
            sock.listen()
        running = connect.AgentContainer(IMAGE, alive.getsockname()[1]).__enter__()
        killed = connect.AgentContainer(IMAGE, dead.getsockname()[1]).__enter__()
        try:
            dead.close()
            with connect.AgentContainer(IMAGE, alive.getsockname()[1]):
                assert leftovers(docker_cli, killed) == (0, 0)
                assert leftovers(docker_cli, running) == (PASSAGES, 1)
        finally:
            running.__exit__()
            killed.__exit__()


def test_isolated_agent_sees_only_the_gateway(docker_cli, pack, tmp_path, monkeypatch):
    monkeypatch.setenv("OUTSIDE_VIEW_MARKER", "1")
    for name in ("DATABASE_URL", "OPENAI_API_KEY", "NEON_URL"):
        monkeypatch.setenv(name, "host-only")
    config = tmp_path / "a.txt"
    config.write_text("config", encoding="utf-8")
    other = http.server.ThreadingHTTPServer(("127.0.0.1", 0), http.server.BaseHTTPRequestHandler)   # 호스트의 다른 서비스
    threading.Thread(target=other.serve_forever, daemon=True).start()

    steps = [*plan(CODE)["calls"], ["submit_answer", {"answer": json.loads(plan(CODE)["answer"])}]]

    reached = []

    def upstream(request):
        reached.append(json.loads(request.content))
        return httpx2.Response(200, json={"output": [], "usage": {"input_tokens": 1, "output_tokens": 1}})

    async def case():
        relay = ModelRelay("http://upstream/v1", "fake-key", "m", transport=httpx2.MockTransport(upstream))
        async with connect.local_gateway(pack, relay) as gateway:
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
                     "uid": 65534, "host_values": [], "internet": False, "dns": False, "github": [], "default_gateway": None, "other_port": False}
    assert solved["rule_success"] and solved["submitted"], solved
    assert reached == [{"model": "m", "input": "x"}] and solved["model_rejections"] == ["provider_tool_not_allowed"]
    assert solved["isolation"]["kind"] == "container" and solved["isolation"]["image_id"].startswith("sha256:")
    assert slow["termination_reason"] == "timeout_wall_clock"
    assert missing["termination_reason"] == "agent_launch_failed"
    assert alive == (PASSAGES, 1)   # 통로와 망만 남고 시행 컨테이너는 모두 지워짐
    assert after == (0, 0)


def test_missing_image_stops_instead_of_running_on_host(docker_cli):
    with pytest.raises(connect.ContainerError):
        connect.AgentContainer("slotagent-no-such-image:none", 1)
