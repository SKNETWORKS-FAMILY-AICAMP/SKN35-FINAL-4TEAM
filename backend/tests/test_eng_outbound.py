"""① 내 PC 에이전트의 인터넷 길목 (scripts/eng_outbound.py). 바깥 인터넷은 안 쓰고 이 PC 의 서버 두 개로 봅니다."""

import asyncio
import os
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from eng_outbound import Outbound, address, agent_env  # noqa: E402

PYTHON = """import os, pathlib, sys, urllib.request, urllib.error
for url in sys.argv[1:]:
    try: print(urllib.request.urlopen(url, timeout=10).read().decode())
    except urllib.error.HTTPError as e: print(e.code)
print(pathlib.Path.home() == pathlib.Path(os.environ["HOME"]))"""
NODE = "(async () => { for (const u of process.argv.slice(1)) { const r = await fetch(u); console.log(r.ok ? await r.text() : r.status) } console.log(require('os').homedir() === process.env.HOME) })()"


async def _run(tmp_path, *command):
    """허용한 서버와 안 한 서버를 차례로 부름. (출력, 막은 주소, 안 한 서버가 받은 연결 수, 안 한 서버 포트)."""
    hits = {"ok": 0, "no": 0}

    async def answer(name, reader, writer):
        hits[name] += 1
        head = await reader.readuntil(b"\r\n\r\n")
        assert head.startswith(b"GET /x?y=1 HTTP/1.1\r\n") and b"proxy-" not in head.lower()
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 4\r\n\r\npass")
        await writer.drain()
        writer.close()

    servers = {name: await asyncio.start_server(lambda r, w, name=name: answer(name, r, w), "127.0.0.1", 0) for name in hits}
    ports = {name: server.sockets[0].getsockname()[1] for name, server in servers.items()}
    async with Outbound({("127.0.0.1", ports["ok"])}).open() as out:
        env = {k: v for k, v in os.environ.items() if k.upper() in ("PATH", "SYSTEMROOT")} | agent_env(out.url, tmp_path)
        process = await asyncio.create_subprocess_exec(*command, *(f"http://127.0.0.1:{ports[n]}/x?y=1" for n in ("ok", "no")),
                                                       env=env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        text = (await asyncio.wait_for(process.communicate(), 30))[0].decode()
    for server in servers.values():
        server.close()
    return text.split(), out.blocked, hits, ports["no"]


@pytest.mark.parametrize("command", [(sys.executable, "-c", PYTHON), ("node", "-e", NODE)], ids=["python", "node"])
def test_only_allowed_addresses_are_reached(tmp_path, command):
    if not shutil.which(command[0]):
        pytest.skip("node 없음")
    said, blocked, hits, closed = asyncio.run(_run(tmp_path, *command))
    assert said == ["pass", "403", "True" if command[0] != "node" else "true"]
    assert blocked == {("127.0.0.1", closed)} and hits == {"ok": 1, "no": 0}


def test_connect_is_checked_by_name_and_port():
    async def ask(out, target):
        reader, writer = await asyncio.open_connection("127.0.0.1", int(out.url.rsplit(":", 1)[1]))
        writer.write(f"CONNECT {target} HTTP/1.1\r\n\r\n".encode())
        line = await asyncio.wait_for(reader.readline(), 5)
        writer.close()
        return line.split()[1]

    async def case():
        echo = await asyncio.start_server(lambda r, w: None, "127.0.0.1", 0)
        port = echo.sockets[0].getsockname()[1]
        async with Outbound({("localhost", port)}).open() as out:
            got = [await ask(out, t) for t in (f"LOCALHOST.:{port}", "localhost:1", "slack.com:443", "api.openai.com.evil.test:443", "a b")]
        echo.close()
        return got, out.blocked

    got, blocked = asyncio.run(case())
    assert got == [b"200", b"403", b"403", b"403", b"400"]
    assert blocked == {("localhost", 1), ("slack.com", 443), ("api.openai.com.evil.test", 443)}


def test_address_refuses_wide_or_odd_values():
    assert address("API.example.com") == ("api.example.com", 443) and address("localhost:11434") == ("localhost", 11434)
    for text in ("", "*.example.com", "https://example.com", "user@example.com", "example.com/path", "example.com:x"):
        with pytest.raises(ValueError):
            address(text)
