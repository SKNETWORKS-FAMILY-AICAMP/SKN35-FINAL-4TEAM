"""① 주소로 접속하는 MCP 서버. 실제 HTTP 로 확인하며 외부 접속·유료 호출은 없음."""

import asyncio
import json
import socket
import threading
import time
from contextlib import contextmanager

import pytest
import uvicorn
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from test_eng_stdio_pack import ANSWER, SCHEMA, run, write

from slotagent.engine.eng_stdio import LocalStdioConfig
from slotagent.engine.eng_stdio_pack import StdioPack
from slotagent.engine.loop import RunCancelled, ToolEnvironmentError, ToolExecutionError

KEY = "secret-key-123456"
TOOL = {"name": "list_issues", "description": "이슈 조회", "parameters": SCHEMA, "service": "github",
        "access": "read", "origin": "mcp:customer"}


@contextmanager
def serve(*, mode="ok", key=None, json_response=False, read_only=None, schema=SCHEMA, name="list_issues"):
    """공식 서버로 띄운 시험 서버. seen 에 (방식, 세션 번호)를, calls 에 받은 인자를 남김."""
    seen, calls = [], []

    async def list_tools(context, params):
        page = int(params.cursor or 0) if params else 0   # 두 페이지로 나눠 줌
        note = None if read_only is None else types.ToolAnnotations(readOnlyHint=read_only)
        tools = [types.Tool(name="other", inputSchema=SCHEMA),
                 types.Tool(name=name, inputSchema=schema, annotations=note)]
        return types.ListToolsResult(tools=[tools[page]], nextCursor=None if page else "1")

    async def call_tool(context, params):
        calls.append(params.arguments)
        if mode == "slow":
            await asyncio.sleep(30)
        if mode == "crash":
            raise RuntimeError("내부 주소 10.0.0.1")
        text = f"키 {KEY} 거절" if mode == "tool_error" else f'[{{"number":145}},{{"number":148,"k":"{KEY}"}}]'
        return types.CallToolResult(isError=mode == "tool_error", content=[types.TextContent(type="text", text=text)])

    manager = StreamableHTTPSessionManager(
        Server("customer", on_list_tools=list_tools, on_call_tool=call_tool), json_response=json_response)

    async def app(scope, receive, send):
        headers = dict(scope["headers"])
        seen.append((scope["method"], headers.get(b"mcp-session-id"), headers.get(b"authorization", b"").decode()))
        status = 401 if key and seen[-1][2] != f"Bearer {key}" else 0
        if mode == "status_500":
            status = 500
        if mode == "down_later" and calls:
            status = 503
        if status or mode == "html":
            await send({"type": "http.response.start", "status": status or 200, "headers": [(b"content-type", b"text/html")]})
            await send({"type": "http.response.body", "body": "내부 글".encode()})
            return
        await manager.handle_request(scope, receive, send)

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_level="critical", timeout_graceful_shutdown=1))

        async def main():
            async with manager.run():
                await server.serve(sockets=[listener])

        thread = threading.Thread(target=lambda: asyncio.run(main()))
        thread.start()
        try:
            while not server.started:
                assert thread.is_alive()
                time.sleep(0.01)
            yield f"http://127.0.0.1:{listener.getsockname()[1]}/mcp", seen, calls
        finally:
            server.should_exit = True
            thread.join(10)
            assert not thread.is_alive()


def opened(url, *, cancel=(), headers=None, transport="http", timeout_sec=5, **extra):
    config = LocalStdioConfig({"customer": {"url": url, **({"headers": headers} if headers else {}), **extra}},
                              timeout_sec=timeout_sec)
    return config.open({"mcp_servers": [{"name": "customer", "transport": transport}], "tools": [TOOL]},
                       cancel_signals=cancel)


@pytest.mark.parametrize("json_response", [False, True])
def test_reads_over_http_with_one_session_and_closes_it(monkeypatch, json_response):
    monkeypatch.setenv("CUSTOMER_KEY", KEY)
    with serve(key=KEY, json_response=json_response) as (url, seen, calls):
        with opened(url, headers={"Authorization": "Bearer ${CUSTOMER_KEY}"}) as call:
            first, second = call("list_issues", {"repo": "a"}, 5), call("list_issues", {"repo": "b"}, 5)
        assert "148" in first and KEY not in first and "CUSTOMER_KEY 가림" in second
        assert calls == [{"repo": "a"}, {"repo": "b"}]
        assert len({session for _, session, _ in seen if session}) == 1 and seen[-1][0] == "DELETE"


@pytest.mark.parametrize(("options", "detail"), [
    ({"key": KEY}, "HTTP 401"), ({"mode": "status_500"}, "HTTP 500"), ({"mode": "html"}, ""),
    ({"read_only": False}, "조회 전용이 아니라고"), ({"schema": {"type": "object"}}, "스키마가 다름"),
])
def test_unusable_server_is_refused_before_the_agent_starts(options, detail):
    with serve(**options) as (url, _, calls):
        with pytest.raises(ToolEnvironmentError) as caught, opened(url):
            pass
        assert detail in caught.value.detail and "내부" not in caught.value.detail and not calls


def test_nothing_listening_and_missing_key_are_environment_errors(monkeypatch):
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{free.getsockname()[1]}/mcp"
        with pytest.raises(ToolEnvironmentError) as caught, opened(url):
            pass
    assert caught.value.detail == "서버에 연결하지 못함"
    monkeypatch.delenv("CUSTOMER_KEY", raising=False)
    with pytest.raises(ToolEnvironmentError) as caught, opened(url, headers={"Authorization": "Bearer ${CUSTOMER_KEY}"}):
        pass
    assert "CUSTOMER_KEY" in caught.value.detail


def test_tool_error_goes_to_agent_but_server_failures_do_not(monkeypatch):
    monkeypatch.setenv("CUSTOMER_KEY", KEY)
    with serve(mode="tool_error") as (url, _, _), opened(url, headers={"X-Key": "${CUSTOMER_KEY}"}) as call:
        with pytest.raises(ToolExecutionError) as caught:
            call("list_issues", {"repo": "a"}, 5)
        assert "거절" in caught.value.text and KEY not in caught.value.text
    with serve(mode="crash") as (url, _, _), opened(url) as call:
        with pytest.raises(ToolEnvironmentError) as caught:
            call("list_issues", {"repo": "a"}, 5)
        assert "10.0.0.1" not in caught.value.detail
    with serve(mode="down_later") as (url, _, _), opened(url) as call:
        call("list_issues", {"repo": "a"}, 5)
        with pytest.raises(ToolEnvironmentError):
            call("list_issues", {"repo": "a"}, 5)
        with pytest.raises(ValueError):   # 실패한 세션은 다시 쓰지 않음
            call("list_issues", {"repo": "a"}, 5)


def test_slow_server_stops_at_the_limit_and_on_cancel():
    stopped = threading.Event()
    with serve(mode="slow") as (url, _, _):
        begun = time.monotonic()
        with opened(url) as call, pytest.raises(ToolEnvironmentError):
            call("list_issues", {"repo": "a"}, 0.5)
        with opened(url, cancel=(stopped.is_set,), timeout_sec=20) as call:
            threading.Timer(0.3, stopped.set).start()
            with pytest.raises(RunCancelled):
                call("list_issues", {"repo": "a"}, 20)
        assert time.monotonic() - begun < 8


@pytest.mark.parametrize("server", [
    {"url": "ftp://a.example/mcp"}, {"url": "https://user:pw@a.example/mcp"}, {"url": "https://a.example/${KEY}"},
    {"url": "http://a.example/mcp", "headers": {"X-Key": "${KEY}"}},
    {"url": "https://a.example/mcp", "headers": {"Authorization": "Bearer raw-secret"}},
    {"url": "https://a.example/mcp", "headers": {"Host": "b.example"}},
    {"url": "https://a.example/mcp", "headers": {"X-A": "a\r\nX-B: b"}},
    {"url": "https://a.example/mcp", "command": ["python"]},
    {"url": "https://a.example/mcp", "check": None},
    {"url": "https://a.example/mcp", "headers": None},
])
def test_unsafe_server_settings_are_refused(server):
    with pytest.raises(ValueError):
        LocalStdioConfig({"customer": server})


def test_transport_must_match_the_registered_one():
    with pytest.raises(ValueError, match="주소"), opened("https://a.example/mcp", transport="stdio"):
        pass
    LocalStdioConfig({"customer": {"url": "http://intranet.example/mcp"}})   # 키가 없으면 사내 http 도 됨


def test_tasks_that_url_servers_can_never_decide_are_listed(tmp_path):
    """관문에 정확한 값 조건이 하나라도 있으면 주소 서버에서 유효 제출의 결과가 늘 보류됨. 불러올 때 목록으로 알림.
    기준은 _grade 와 같음: 보류 관문이 하나라도 있으면 보류 (Codex 12/18)."""
    url = lambda d: d["servers"].update(customer={"url": "http://intranet.example/mcp"})   # noqa: E731
    only_uses = lambda d: d["tasks"][0].update(conditions=[   # noqa: E731
        {"kind": "uses", "spec": {"schema_version": 1, "gate": True, "call": {"tool": "list_issues"}}}])
    assert StdioPack(write(tmp_path, change=url)).always_pending == ["Q1"]   # info + link: 실제 판정도 보류(아래 시험)
    assert StdioPack(write(tmp_path, change=lambda d: (url(d), only_uses(d)))).always_pending == []
    assert StdioPack(write(tmp_path)).always_pending == []   # stdio 는 보류 안 함


def test_customer_file_with_url_is_graded_and_marked(tmp_path):
    async def solve(mcp):
        assert "148" in (await mcp.call_tool("list_issues", {"repo": "a"})).content[0].text
        await mcp.call_tool("submit_answer", ANSWER)

    with serve() as (url, seen, _):
        pack = StdioPack(write(tmp_path, change=lambda d: d["servers"].update(customer={"url": url})))
        first, second = run(pack, solve), run(pack, solve)

        async def guess(mcp):
            await mcp.call_tool("submit_answer", ANSWER)

        blind = run(pack, guess)
    # 자료가 고정되지 않은 주소 서버: 정확한 값(info)은 보류, 본 기록(link)은 판정. 중계가 없으면 안 본 것도 실패로 확정 못 함(② 12/19)
    assert first["practice_environment"] == second["practice_environment"] == "customer_http"
    for result, seen_148 in ((first, True), (second, True), (blind, False)):
        assert (result["rule_success"], result["failure_reason"]) == (False, "data_not_frozen")
        assert result["conditions"] == {1: None, 2: seen_148 or None}
        assert result["undecided"] == {1: "data_not_frozen", **({} if seen_148 else {2: "outside_unobserved"})}
    assert len({session for _, session, _ in seen if session}) == 3   # 시행마다 새로 접속
    assert json.dumps(first, ensure_ascii=False).count(url) == 0


def test_customer_url_server_down_mid_attempt_is_env_error(tmp_path):
    async def use(mcp):
        await mcp.call_tool("list_issues", {"repo": "a"})
        assert (await mcp.call_tool("list_issues", {"repo": "a"})).is_error

    with serve(mode="down_later") as (url, _, _):
        result = run(StdioPack(write(tmp_path, change=lambda d: d["servers"].update(customer={"url": url}))), use)
    assert (result["run_outcome"], result["outcome_reason"]) == ("env_error", "env_mcp_server_down")
