"""① 화면에서 받은 도구 서버 주소로 customer_tasks 를 쓰기 위한 연결 (12/27).

사용자가 적은 주소이므로 로그인 서버에서는 공개 https 주소만 엽니다. 이름을 푼 주소로 바로 연결해 중간에 내부 주소로 바뀌지 않게 합니다.
접속 키는 이 객체에만 있고 저장·로그·실행 기록에 남기지 않습니다. 이 서버의 환경 변수는 읽지 않습니다.
"""
from __future__ import annotations

import anyio.to_thread
import httpx2

from slotagent.api.external_https import HttpsDiagnosticError, resolve_public, validate_https_endpoint
from slotagent.engine.eng_http_mcp import HttpTools
from slotagent.engine.eng_stdio import MIN_SECRET, LocalStdioConfig

KEY = "ACCESS_KEY"
MAX_BODY = 4 * 1024 * 1024
ADDRESS = "도구 서버 주소는 인터넷에서 열리는 https 주소여야 합니다. 포트, 물음표 뒤 글, 내부 주소는 쓸 수 없습니다."


class _Capped(httpx2.AsyncByteStream):
    def __init__(self, stream):
        self.stream = stream

    async def __aiter__(self):
        size = 0
        async for chunk in self.stream:
            size += len(chunk)
            if size > MAX_BODY:
                raise httpx2.ReadError("too large")
            yield chunk

    async def aclose(self):
        await self.stream.aclose()


class PublicTransport(httpx2.AsyncHTTPTransport):
    """요청마다 이름을 풀어 모두 공개 주소인지 보고, 그 주소로 연결합니다. 인증서는 원래 이름으로 확인합니다."""

    def __init__(self):
        super().__init__(trust_env=False)

    async def handle_async_request(self, request):
        target = validate_https_endpoint(str(request.url))
        address = (await anyio.to_thread.run_sync(resolve_public, target))[0]
        request.headers["Accept-Encoding"] = "identity"   # 작게 와서 크게 풀리는 응답을 받지 않음
        pinned = httpx2.Request(request.method, request.url.copy_with(host=str(address)), headers=request.headers,
                                stream=request.stream, extensions={**request.extensions, "sni_hostname": target.hostname})
        response = await super().handle_async_request(pinned)
        if response.headers.get("content-encoding", "identity").lower() != "identity":
            await response.aclose()
            raise httpx2.ReadError("encoded response")
        response.stream = _Capped(response.stream)
        return response


class WebServers(LocalStdioConfig):
    """servers: {이름: {"url", "token"(없어도 됨)}}. public=False 는 로그인 없는 내 PC 에서만 씁니다."""

    def __init__(self, servers: dict[str, dict], *, public: bool):
        self.public, self.tokens = public, {name: s["token"] for name, s in servers.items() if s.get("token")}
        if public:
            try:
                for server in servers.values():
                    resolve_public(validate_https_endpoint(server["url"]))
            except HttpsDiagnosticError:
                raise ValueError(ADDRESS) from None
        if any(len(t) < MIN_SECRET or not t.isascii() or not t.isprintable() or " " in t for t in self.tokens.values()):
            raise ValueError(f"접속 키는 공백 없는 {MIN_SECRET}자 이상의 영문·숫자·기호여야 합니다.")
        self.specs = {name: {"url": s["url"], "headers": {"Authorization": "Bearer ${" + KEY + "}"} if name in self.tokens else {}}
                      for name, s in servers.items()}
        super().__init__(self.specs, timeout_sec=30, startup_timeout_sec=30)

    def _http(self, name, tools, options):
        client = HttpTools(self.commands[name][0], self.headers[name], tools, **options)
        client.secrets = {KEY: self.tokens.get(name, "")}
        if self.public:
            client.transport = PublicTransport
        return client
