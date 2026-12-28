"""① 주소(Streamable HTTP)로 접속하는 조회 전용 MCP 연결. 시작 검사·호출 규칙은 stdio 연결과 같습니다.

통신은 공식 MCP 클라이언트가 합니다. 끊기거나 실패한 세션은 다시 쓰지 않습니다.
서버를 우리가 띄우지 않으므로 풀이마다 새 상태가 아닙니다. 자료가 바뀌면 같은 문항의 결과도 달라질 수 있습니다.
shortcut: 옛 SSE 전용 서버와 OAuth 로그인은 안 됨. 그런 서버를 쓰는 고객이 생기면 더함.
"""

from __future__ import annotations

import json
import logging
import re
import time
from concurrent.futures import Future
from concurrent.futures import TimeoutError as FutureTimeout
from contextlib import ExitStack, asynccontextmanager
from ipaddress import ip_address
from urllib.parse import urlsplit

import httpx2
from anyio.from_thread import start_blocking_portal
from mcp import ClientSession, MCPError, types
from mcp.client.streamable_http import streamable_http_client
from pydantic import TypeAdapter

from slotagent.engine.eng_stdio import MAX_MESSAGE, StdioTools
from slotagent.engine.loop import RunCancelled, ToolEnvironmentError

log = logging.getLogger(__name__)
logging.getLogger("mcp.client.streamable_http").setLevel(logging.CRITICAL)   # 서버가 낸 글과 주소를 로그에 적음. 사유는 아래에서 따로 남김
logging.getLogger("httpx2").setLevel(logging.WARNING)   # INFO 요청 로그에 서버 주소 전체가 들어감 (Codex 12/18)

CLOSE_SEC = 2.0
_ENV = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
_HEADER = re.compile(r"[A-Za-z0-9!#$%&'*+.^_`|~-]+")
_OURS = {"host", "content-length", "content-type", "accept", "connection", "mcp-session-id", "mcp-protocol-version"}
_RAW = TypeAdapter(dict)   # 응답 모양 검사는 stdio 와 같은 코드가 하므로 원래 칸 그대로 받음


def check_spec(url, headers) -> tuple[str, ...]:
    """주소와 헤더를 검사하고, 헤더가 쓰는 환경 변수 이름을 돌려줍니다. 키는 주소가 아니라 헤더에만 둡니다."""
    if not isinstance(url, str) or not url.isascii() or any(ord(c) <= 32 for c in url) or _ENV.search(url):
        raise ValueError("서버 주소는 공백 없는 http(s) 주소여야 합니다. 키는 주소가 아니라 headers 에 적습니다.")
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or "@" in parts.netloc or parts.fragment:
        raise ValueError("서버 주소는 http(s) 여야 하고 계정이나 # 뒤 글을 넣을 수 없습니다.")
    if not isinstance(headers, dict):
        raise ValueError("headers 는 이름과 값의 객체여야 합니다.")
    for name, value in headers.items():
        if not _HEADER.fullmatch(name) or name.lower() in _OURS:
            raise ValueError("쓸 수 없는 헤더 이름입니다.")
        if not isinstance(value, str) or not value.isascii() or not value.isprintable():
            raise ValueError("헤더 값은 한 줄의 영문·숫자·기호여야 합니다.")
        if name.lower() in ("authorization", "cookie") and not _ENV.search(value):
            raise ValueError("키는 파일에 적지 않고 ${환경변수이름} 으로 적습니다.")
    names = tuple(dict.fromkeys(name for value in headers.values() for name in _ENV.findall(value)))
    if names and parts.scheme != "https" and not _loopback(parts.hostname):
        raise ValueError("키를 보내는 서버는 https 주소이거나 이 PC 여야 합니다.")
    return names


def _loopback(host: str) -> bool:
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return host == "localhost"


class HttpTools(StdioTools):
    transport = None   # 화면에서 받은 주소는 공개 주소만 여는 연결을 씀 (orchestrator.customer_web)

    def __init__(self, url, headers, tools, **options):
        super().__init__([url], tools, env=check_spec(url, headers), **options)
        self.url, self.headers = url, dict(headers)
        self._stack = self._session = self._status = None

    def _launch(self):
        self._stack = ExitStack()
        self._portal = self._stack.enter_context(start_blocking_portal())
        self._stack.enter_context(self._portal.wrap_async_context_manager(self._connected()))

    @asynccontextmanager
    async def _connected(self):
        async def note_status(response):
            if response.request.method == "POST":
                self._status = response.status_code

        headers = {name: _ENV.sub(lambda m: self.environment[m[1]], value) for name, value in self.headers.items()}
        # 기다리는 시간은 _rpc 가 제한합니다. 이 PC 의 서버는 회사 프록시를 거치지 않습니다.
        async with httpx2.AsyncClient(headers=headers, timeout=None, event_hooks={"response": [note_status]},
                                      trust_env=self.transport is None and not _loopback(urlsplit(self.url).hostname),
                                      transport=self.transport() if self.transport else None) as http:
            async with streamable_http_client(self.url, http_client=http) as (reading, writing):
                async with ClientSession(reading, writing) as self._session:
                    try:
                        yield
                    finally:
                        http.timeout = httpx2.Timeout(CLOSE_SEC)   # 세션 종료 요청에 답이 없어도 오래 기다리지 않음

    async def _send(self, method, params):
        if method == "initialize":
            return (await self._session.initialize()).model_dump(by_alias=True, mode="json", exclude_unset=True)
        request = {"tools/list": types.ListToolsRequest, "tools/call": types.CallToolRequest,
                   "resources/read": types.ReadResourceRequest}[method]
        return await self._session.send_request(request.model_validate({"method": method, "params": params}), _RAW)

    def _rpc(self, method, params, deadline, *, initialized=False):
        # initialized 알림은 공식 클라이언트가 initialize 뒤에 보냅니다.
        self._status = None
        self.request_sent.set()
        running: Future = self._portal.start_task_soon(self._send, method, params)
        try:
            while True:
                if self._cancelled():
                    raise RunCancelled("MCP 응답 대기가 취소됐습니다.")
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise ToolEnvironmentError(reason="env_mcp_server_down", detail=f"제한 시간 안에 {method} 응답이 없음")
                try:
                    result = running.result(min(remaining, 0.02))
                    break
                except FutureTimeout:
                    if running.done():   # 기다리다 만 것이 아니라 통신이 낸 시간 초과
                        raise ToolEnvironmentError(detail="서버에 연결하지 못함") from None
        except (RunCancelled, ToolEnvironmentError):
            raise
        except MCPError as exc:
            # 서버가 쓴 글은 내부 주소를 담을 수 있어 상태와 코드만 남깁니다.
            if (self._status or 0) >= 400:
                hint = " (키·권한 확인 필요)" if self._status in (401, 403) else ""
                raise ToolEnvironmentError(detail=f"서버가 {method} 요청에 HTTP {self._status} 로 답함{hint}") from None
            if self._status is None:
                raise ToolEnvironmentError(detail="서버에 연결하지 못함") from None
            raise ToolEnvironmentError(detail=f"서버가 {method} 요청에 오류로 답함 (코드 {exc.error.code})") from None
        except Exception:
            raise ToolEnvironmentError(detail="서버 메시지가 MCP 형식과 맞지 않음") from None
        finally:
            running.cancel()
        if len(json.dumps(result, ensure_ascii=False).encode("utf-8", "replace")) > MAX_MESSAGE:
            raise ToolEnvironmentError(detail="서버 응답이 크기 상한을 넘음")
        if method == "tools/list":
            self._refuse_writers(result)
        return result

    def _refuse_writers(self, listed):
        """실제로 운영 중인 서버이므로, 조회로 등록한 도구를 서버가 쓰기라고 밝히면 시작하지 않습니다."""
        for entry in listed.get("tools") or ():
            if entry.get("name") in self.tools and (entry.get("annotations") or {}).get("readOnlyHint") is False:
                raise ToolEnvironmentError(detail="조회로 등록한 도구를 서버가 조회 전용이 아니라고 밝힘")

    def close(self):
        if self.state == "closed":
            return
        try:
            if self._stack is not None:
                self._stack.close()
        except Exception as exc:   # 남의 서버라 우리가 정리할 프로세스가 없음. 종료 인사 실패로 풀이를 버리지 않음
            log.warning("MCP 연결 종료 실패: %s", type(exc).__name__)
        finally:
            self._transition("closed")
