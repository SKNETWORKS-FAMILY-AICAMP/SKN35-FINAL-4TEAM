"""① 내 PC 의 에이전트가 나갈 수 있는 인터넷 주소를 좁힙니다 (eng_cli_runner 가 씀).

에이전트의 HTTP(S) 요청을 이 PC 에 띄운 프록시로 보내 허용한 주소만 통과시키고, 홈 폴더를 빈 폴더로 바꿔 저장된 로그인과 도구 설정을 못 찾게 합니다.
암호화된 내용은 풀어 보지 않고 주소만 봅니다.

실수로 켜 둔 도구를 막는 장치이지 완전한 격리가 아닙니다. 다음은 못 막습니다.
  - 프록시 환경 변수를 안 따르는 프로그램 (직접 소켓을 여는 코드, localhost 로 가는 Go 프로그램 등)
  - 전체 경로로 적은 PC 의 파일 읽기·쓰기
  - 허용한 모델 회사가 자기 서버에서 대신 부르는 도구
shortcut: 회사 프록시를 거쳐야만 인터넷이 되는 PC 에서는 안 됨. 그런 고객이 생기면 바깥 프록시로 이어 줌.
"""

from __future__ import annotations

import asyncio
import os
import site
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from urllib.parse import urlsplit

MODEL_HOSTS = ("api.openai.com", "api.anthropic.com", "generativelanguage.googleapis.com", "api.deepseek.com")
_HEAD_BYTES = 64 * 1024
_CONNECT_SEC = 15


def address(text: str, port: int = 443) -> tuple[str, int]:
    """'이름' 이나 '이름:포트' → (소문자 이름, 포트)."""
    parts = urlsplit("//" + text)
    if not parts.hostname or parts.username is not None or parts.path or parts.query or parts.fragment or "*" in text:
        raise ValueError(f"주소는 api.example.com 이나 localhost:11434 처럼 적으세요: {text}")
    return parts.hostname.rstrip("."), parts.port or port


class Outbound:
    def __init__(self, allowed: set[tuple[str, int]]):
        self.allowed, self.blocked, self.url = allowed, set(), ""
        self._tasks: set[asyncio.Task] = set()

    async def _pipe(self, reader, writer):
        while chunk := await reader.read(64 * 1024):
            writer.write(chunk)
            await writer.drain()
        if writer.can_write_eof():
            writer.write_eof()

    async def _refuse(self, writer, status: str, text: str = ""):
        body = text.encode()
        writer.write(f"HTTP/1.1 {status}\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode() + body)
        await writer.drain()

    async def _serve(self, reader, writer):
        head = await reader.readuntil(b"\r\n\r\n")
        line, *headers = head[:-4].decode("latin-1").split("\r\n")
        try:
            method, target, version = line.split(" ")
            if method == "CONNECT":
                to = address(target)
            else:
                url = urlsplit(target)
                if url.scheme != "http":
                    raise ValueError
                to = address(url.netloc, 80)
        except ValueError:
            return await self._refuse(writer, "400 Bad Request")
        if to not in self.allowed:
            self.blocked.add(to)
            return await self._refuse(writer, "403 Forbidden", f"SlotAgent runner blocked {to[0]}:{to[1]}")
        try:
            async with asyncio.timeout(_CONNECT_SEC):
                up_reader, up_writer = await asyncio.open_connection(*to)
        except (OSError, TimeoutError):
            return await self._refuse(writer, "502 Bad Gateway")
        try:
            if method == "CONNECT":
                writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            else:   # 연결 하나에 요청 하나만. 다음 요청의 주소도 다시 검사함
                kept = [h for h in headers if h.split(":")[0].lower() not in ("connection", "proxy-connection", "proxy-authorization")]
                path = (url.path or "/") + (f"?{url.query}" if url.query else "")
                up_writer.write("\r\n".join([f"{method} {path} {version}", *kept, "Connection: close", "", ""]).encode("latin-1"))
            sending = asyncio.create_task(self._pipe(reader, up_writer))
            try:
                await self._pipe(up_reader, writer)
            finally:
                sending.cancel()
                await asyncio.gather(sending, return_exceptions=True)
        finally:
            up_writer.close()

    async def _handle(self, reader, writer):
        task = asyncio.current_task()
        self._tasks.add(task)
        try:
            with suppress(OSError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
                await self._serve(reader, writer)
        except asyncio.CancelledError:
            pass   # 문항이 끝나 닫는 중
        finally:
            self._tasks.discard(task)
            writer.close()

    @asynccontextmanager
    async def open(self):
        server = await asyncio.start_server(self._handle, "127.0.0.1", 0, limit=_HEAD_BYTES)
        self.url = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}"
        try:
            yield self
        finally:
            server.close()
            for task in list(self._tasks):
                task.cancel()
            await asyncio.gather(*self._tasks, return_exceptions=True)


def agent_env(proxy: str, home: Path, *, make: bool = True) -> dict[str, str]:
    """에이전트에 넣을 환경 변수. 이 이름들은 사용자가 --pass-env 로 덮을 수 없습니다."""
    # localhost 의 진짜 도구 서버도 막으려고 NO_PROXY 는 비움
    env = {"HTTP_PROXY": proxy, "HTTPS_PROXY": proxy, "ALL_PROXY": proxy, "NO_PROXY": "", "NODE_USE_ENV_PROXY": "1"}
    if os.name != "nt":   # 윈도우는 이름의 대소문자를 안 가림
        env |= {name.lower(): env[name] for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY")}
    config = {name: home / name.lower() for name in ("APPDATA", "LOCALAPPDATA", "CODEX_HOME", "CLAUDE_CONFIG_DIR")}
    for folder in config.values() if make else ():
        folder.mkdir(parents=True, exist_ok=True)
    env |= {name: str(folder) for name, folder in config.items()} | {"HOME": str(home), "USERPROFILE": str(home)}
    if os.name == "nt":
        env |= {"HOMEDRIVE": home.drive, "HOMEPATH": str(home)[len(home.drive):]}
    return env | {"PYTHONUSERBASE": site.getuserbase()}   # pip install --user 로 깐 패키지는 그대로 쓰게 함
