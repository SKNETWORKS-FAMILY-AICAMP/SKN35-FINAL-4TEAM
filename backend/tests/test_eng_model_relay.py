"""① 외부 에이전트 모델 중계와 제출 누락 구분. 가짜 업체 서버·동결 dev 자료만 사용, 실제 모델 호출 없음."""

import asyncio
import json
import sys
from decimal import Decimal
from functools import partial
from types import SimpleNamespace

import httpx2
import pytest
from starlette.applications import Starlette
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
from test_eng_gateway import CODE, KEY, OLD_PACK, ReadOnlyPack, client, connect, plan

from slotagent.common.llm import Price
from slotagent.engine import eng_agent_push as connect_push
from slotagent.engine import eng_model_relay as relay_module
from slotagent.engine.eng_gateway import Gateway, GatewayAttempt
from slotagent.engine.eng_model_relay import ModelRelay, _definitions

REAL_KEY = "real-upstream-key-123456"
PRICE = Price(Decimal(1), Decimal(10))


@pytest.fixture(scope="module")
def pack():
    return ReadOnlyPack(OLD_PACK)


def chat(content="", calls=(), usage=(100, 20)):
    return {"model": "m-2026", "choices": [{"message": {"role": "assistant", "content": content, "tool_calls": [
        {"function": {"name": n, "arguments": a}} for n, a in calls]}}],
        **({"usage": {"prompt_tokens": usage[0], "completion_tokens": usage[1]}} if usage else {})}


def submit_call(name="submit_answer"):
    answer = plan(CODE)["answer"]
    return name, json.dumps({"answer": json.loads(answer) if isinstance(answer, str) else answer})


def run(pack, replies, use, *, reason=None, handoff=None, memo=None, sealed=False, clean=False, key=KEY, **options):
    """use(http, gateway, trial) 로 에이전트 노릇을 하고 (시행 결과, 업체가 받은 요청)을 돌려줌."""
    seen, queue = [], list(replies)

    async def upstream(request):
        seen.append((request.url.path, request.headers.get("authorization"), await request.json()))
        reply = queue.pop(0)
        return reply if isinstance(reply, Response) else JSONResponse(reply)

    async def case():
        app = Starlette(routes=[Route("/v1/{path:path}", upstream, methods=["POST"])])
        relay = ModelRelay("http://upstream/v1", REAL_KEY, "m", transport=httpx2.ASGITransport(app=app),
                           **{"price": PRICE, **options})
        gateway = Gateway(pack, 8080, relay)
        async with gateway.open(key, timeout_sec=20, handoff=handoff, memo=memo) as trial:
            trial.start()
            async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=gateway),
                                          headers={"Authorization": f"Bearer {trial.credential}"}) as http:
                await use(http, gateway, trial)
            trial.close()
            return trial.result(termination_reason=reason, relay=relay, sealed=sealed, clean=clean), trial.credential

    result, credential = asyncio.run(case())
    assert REAL_KEY not in json.dumps(result) and credential not in json.dumps(result)
    return result, seen


def ask(http, gateway, body=None, path="/chat/completions"):
    return http.post(gateway.model_url + path, json=body or {"model": "m", "messages": [{"role": "user", "content": "문항"}]})


def test_stream_is_forwarded_unchanged_and_records_calls_tokens_and_cost(pack):
    events = [
        {"model": "m-2026", "choices": [{"delta": {"content": "보"}}]},
        {"model": "m-2026", "choices": [{"delta": {"content": "고", "tool_calls": [
            {"index": 0, "function": {"name": "transfer_task", "arguments": '{"a":'}}]}}]},
        {"model": "m-2026", "choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": "1}"}}]}}]},
        {"model": "m-2026", "choices": [], "usage": {"prompt_tokens": 100, "completion_tokens": 20}}]
    raw = "".join(f"data: {json.dumps(e, ensure_ascii=False)}\n\n" for e in events) + "data: [DONE]\n\n"
    body = {"model": "m", "stream": True, "messages": [
        {"role": "system", "content": "조정자"}, {"role": "user", "content": "문항"},
        {"role": "assistant", "content": "", "tool_calls": []}, {"role": "tool", "content": "조사관 보고"}]}

    async def use(http, gateway, trial):
        reply = await ask(http, gateway, {**body, "note": trial.credential})
        assert reply.content.decode() == raw and reply.headers["content-type"].startswith("text/event-stream")

    result, seen = run(pack, [Response(raw, media_type="text/event-stream")], use)
    assert seen[0][0] == "/v1/chat/completions" and seen[0][1] == f"Bearer {REAL_KEY}"
    call = result["model_calls"][0]
    assert (call["text"], call["tool_calls"]) == ("보고", [{"name": "transfer_task", "arguments": '{"a":1}'}])
    assert "조정자" in call["instructions"]["text"]
    assert "조사관 보고" in call["new_input"]["text"] and "문항" not in call["new_input"]["text"]
    assert result["usage"] == {"model_calls": 1, "in_tokens": 100, "out_tokens": 20}
    assert result["cost_krw"] == pytest.approx(0.3) and result["cost_source"] == "relay_price_table"


def test_responses_api_is_recorded(pack):
    reply = {"model": "m-2026", "usage": {"input_tokens": 7, "output_tokens": 3}, "output": [
        {"type": "message", "content": [{"type": "output_text", "text": "본문"}]},
        {"type": "function_call", "name": "read", "arguments": "{}"}]}

    async def use(http, gateway, trial):
        await ask(http, gateway, {"model": "m", "instructions": "조사관", "input": "문항"}, "/responses")

    result, _ = run(pack, [reply], use)
    call = result["model_calls"][0]
    assert (call["text"], call["tool_calls"], call["in_tokens"]) == ("본문", [{"name": "read", "arguments": "{}"}], 7)
    assert "조사관" in call["instructions"]["text"] and "문항" in call["new_input"]["text"]


@pytest.mark.parametrize("stream", [True, False])
def test_anthropic_messages_are_recorded(pack, stream):
    name, arguments = submit_call()
    usage = {"input_tokens": 5, "cache_read_input_tokens": 90, "cache_creation_input_tokens": 5, "output_tokens": 1}
    whole = {"type": "message", "model": "claude", "usage": {**usage, "output_tokens": 20}, "content": [
        {"type": "text", "text": "보고"}, {"type": "tool_use", "id": "t", "name": name, "input": json.loads(arguments)}]}
    events = [
        {"type": "message_start", "message": {"type": "message", "model": "claude", "content": [], "usage": usage}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "보고"}},
        {"type": "content_block_start", "index": 1, "content_block": {"type": "tool_use", "id": "t", "name": name, "input": {}}},
        *({"type": "content_block_delta", "index": 1, "delta": {"type": "input_json_delta", "partial_json": p}}
          for p in (arguments[:9], arguments[9:])),
        {"type": "message_delta", "delta": {}, "usage": {"output_tokens": 20}}, {"type": "message_stop"}]
    raw = "".join(f"event: {e['type']}\ndata: {json.dumps(e, ensure_ascii=False)}\n\n" for e in events)
    seen = {}

    async def upstream(request):
        seen.update(headers=dict(request.headers), path=request.url.path, query=request.url.query)
        return Response(raw, media_type="text/event-stream") if stream else JSONResponse(whole)

    async def case():
        app = Starlette(routes=[Route("/v1/messages", upstream, methods=["POST"])])
        relay = ModelRelay("http://upstream/v1", REAL_KEY, "m", price=PRICE, transport=httpx2.ASGITransport(app=app))
        gateway = Gateway(pack, 8080, relay)
        async with gateway.open(KEY, timeout_sec=20) as trial:
            trial.start()
            async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=gateway)) as http:
                reply = await http.post(gateway.model_url + "/messages?beta=true", headers={
                    "x-api-key": trial.credential, "anthropic-version": "2023-06-01"},
                    json={"model": "m", "system": "조사관", "messages": [{"role": "user", "content": "문항"}]})
            assert reply.status_code == 200
            trial.close()
            return trial.result(relay=relay)

    result = asyncio.run(case())
    assert seen["headers"]["x-api-key"] == REAL_KEY and seen["headers"]["anthropic-version"] == "2023-06-01"
    assert seen["query"] == "beta=true" and "authorization" not in seen["headers"]
    call = result["model_calls"][0]
    assert call["text"] == "보고" and "조사관" in call["instructions"]["text"]
    assert call["tool_calls"][0]["name"] == name and json.loads(call["tool_calls"][0]["arguments"]) == json.loads(arguments)
    assert result["usage"] == {"model_calls": 1, "in_tokens": 100, "out_tokens": 20}
    assert result["cost_krw"] == pytest.approx(0.3) and result["failure_reason"] == "submission_not_delivered"


@pytest.mark.parametrize("stream", [True, False])
def test_gemini_native_calls_are_recorded(pack, stream):
    name, arguments = submit_call()
    usage = {"promptTokenCount": 100, "candidatesTokenCount": 15, "thoughtsTokenCount": 5, "totalTokenCount": 120}
    parts = [{"text": "속생각", "thought": True}, {"text": "보고"}, {"functionCall": {"name": name, "args": json.loads(arguments)}}]
    events = [{"candidates": [{"content": {"role": "model", "parts": [p]}}], "modelVersion": "g",
               "usageMetadata": {**usage, "totalTokenCount": 100 + n}} for n, p in enumerate(parts)]
    events.append({"candidates": [{"finishReason": "STOP"}], "usageMetadata": usage, "modelVersion": "g"})
    raw = "".join(f"data: {json.dumps(e, ensure_ascii=False)}\r\n\r\n" for e in events)
    whole = {"candidates": [{"content": {"role": "model", "parts": parts}}], "usageMetadata": usage, "modelVersion": "g"}
    seen = {}

    async def upstream(request):
        seen.update(headers=dict(request.headers), url=str(request.url))
        return Response(raw, media_type="text/event-stream") if stream else JSONResponse(whole)

    async def case():
        app = Starlette(routes=[Route("/v1beta/{path:path}", upstream, methods=["POST"])])
        relay = ModelRelay("http://upstream/v1beta", REAL_KEY, "gem-1.5", price=PRICE, transport=httpx2.ASGITransport(app=app))
        gateway = Gateway(pack, 8080, relay)
        async with gateway.open(KEY, timeout_sec=20) as trial:
            trial.start()
            root = gateway.model_url.removesuffix("/v1") + "/v1beta/models/"
            body = {"systemInstruction": {"parts": [{"text": "조사관"}]}, "contents": [
                {"role": "user", "parts": [{"text": "문항"}]}, {"role": "model", "parts": []},
                {"role": "user", "parts": [{"functionResponse": {"name": "read", "response": {"r": "원문"}}}]}]}
            async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=gateway),
                                          headers={"x-goog-api-key": trial.credential}) as http:
                assert (await http.post(root + "gem-1.5:streamGenerateContent?alt=sse", json=body)).status_code == 200
                assert (await http.post(root + "other:generateContent", json=body)).status_code == 403
                assert (await http.post(root + "gem-1.5:generateContent", headers={"x-goog-api-key": "x"})).status_code == 401
            trial.close()
            return trial.result(relay=relay)

    result = asyncio.run(case())
    assert seen["headers"]["x-goog-api-key"] == REAL_KEY
    assert seen["url"].endswith("/v1beta/models/gem-1.5:streamGenerateContent?alt=sse")
    call = result["model_calls"][0]
    assert call["text"] == "보고" and "조사관" in call["instructions"]["text"]
    assert "원문" in call["new_input"]["text"] and "문항" not in call["new_input"]["text"]
    assert json.loads(call["tool_calls"][0]["arguments"]) == json.loads(arguments)
    assert result["usage"] == {"model_calls": 1, "in_tokens": 100, "out_tokens": 20}
    assert result["model_rejections"] == ["model_not_allowed"]


def test_relay_refuses_without_reaching_upstream(pack):
    async def use(http, gateway, trial):
        assert (await ask(http, gateway, {"model": "other", "messages": []})).status_code == 403
        assert (await ask(http, gateway, path="/files")).status_code == 403
        twice = '{"model": "m", "tools": [{"type": "web_search"}], "tools": []}'   # 업체가 앞의 것을 읽을 수 있음
        assert (await http.post(gateway.model_url + "/responses", content=twice)).status_code == 403
        assert (await ask(http, gateway)).status_code == 200
        assert (await ask(http, gateway)).status_code == 403   # max_calls=1
        assert (await http.post(gateway.model_url + "/responses", headers={"Authorization": "Bearer x"})).status_code == 401
        trial.close()
        assert (await ask(http, gateway)).status_code == 403

    result, seen = run(pack, [chat("끝")], use, max_calls=1)
    assert len(seen) == 1
    assert result["model_rejections"] == ["model_not_allowed", "path_not_supported", "model_not_allowed",
                                         "max_model_calls", "attempt_closed"]


def test_provider_side_tools_and_remote_files_never_reach_upstream():
    """컨테이너의 인터넷을 막아도 업체가 대신 공개 저장소를 열 수 있는 길."""
    class Trial:
        model_calls = ()
        remaining_sec = staticmethod(lambda: 1)

    def refusal(**body):
        return ModelRelay("http://upstream/v1", REAL_KEY, "m")._refusal(Trial, {"model": "m", **body}, "m")

    url = "https://raw.githubusercontent.com/o/r/main/pack.json"
    declared = {"functionDeclarations": [{"name": "read"}]}
    for tools in ([{"type": "web_search"}], [{"type": "web_search_preview"}], [{"type": "mcp", "server_url": url}],
                  [{"type": "code_interpreter"}], [{"type": "shell"}], [{"type": "web_search_20250305", "name": "web_search"}],
                  [{"type": "web_fetch_20250910", "name": "web_fetch"}], [{"googleSearch": {}}], [{"url_context": {}}],
                  [declared, {"codeExecution": {}}], [{**declared, "googleSearch": {}}], {"googleSearch": {}}, ["x"],
                  [{"type": "function", "name": "read"}, {"type": "unknown_new_tool"}]):
        assert refusal(tools=tools) == "provider_tool_not_allowed", tools
    hidden = {"type": "additional_tools", "role": "developer", "tools": [{"type": "web_search"}]}
    assert refusal(input=["x", hidden]) == "provider_tool_not_allowed"
    assert refusal(input=[{**hidden, "tools": [{"type": "function", "name": "read"}]}]) is None
    for field in ("web_search_options", "mcp_servers", "plugins"):
        assert refusal(**{field: [{"url": url}]}) == "provider_tool_not_allowed"
    for body in ({"web_search_options": {}}, {"prompt": {"id": "pmpt_1"}}, {"cachedContent": "cachedContents/1"}):
        assert refusal(**body) == "provider_tool_not_allowed", body
    for body in ({"input": [{"role": "user", "content": [{"type": "input_file", "file_url": url}]}]},
                 {"contents": [{"parts": [{"functionResponse": {"parts": [{"fileData": {"fileUri": url}}]}}]}]},
                 {"systemInstruction": {"parts": [{"fileData": {"fileUri": url}}]}},
                 {"input": [{"type": "function_call_output", "output": [{"type": "input_image", "image_url": url}]}]},
                 {"messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": url}}]}]},
                 {"messages": [{"role": "user", "content": [{"type": "tool_result", "content": [
                     {"type": "document", "source": {"type": "url", "url": url}}]}]}]},
                 {"contents": [{"role": "user", "parts": [{"fileData": {"fileUri": url}}]}]},
                 {"contents": [{"role": "user", "parts": [{"file_data": {"file_uri": url}}]}]}):
        assert refusal(**body) == "remote_content_not_allowed", body
    for body in ({"tools": [{"type": "function", "function": {"name": "web_search"}}]},   # 에이전트 쪽 함수는 이름과 무관
                 {"tools": [{"name": "read", "input_schema": {}}, {"type": "bash_20250124", "name": "bash"}]},
                 {"tools": [{"type": "custom", "name": "p"}, {"type": "local_shell"}]}, {"tools": [declared]}, {"tools": None},
                 {"messages": [{"role": "user", "content": f"주소 {url}"}]}, {"mcp_servers": [], "previous_response_id": "resp_1"},
                 {"contents": [{"parts": [{"functionResponse": {"response": {"fileData": {"fileUri": url}}}}]}]},   # 도구 결과 값
                 {"messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/png;base64,A"}},
                                                            {"type": "file", "file": {"file_data": "data:x"}}]}]},
                 {"messages": [{"role": "assistant", "content": [{"type": "tool_use", "name": "t", "input": {"file_url": url}}]}]}):
        assert refusal(**body) is None, body


@pytest.mark.parametrize("bad", [chat("끝", usage=None), Response("깨진 글", media_type="application/json")])
def test_unknown_usage_leaves_cost_empty_instead_of_zero(pack, bad):
    async def use(http, gateway, trial):
        await ask(http, gateway)
        await ask(http, gateway)

    result, _ = run(pack, [chat("앞"), bad], use)
    assert result["cost_krw"] is None and result["cost_source"] == "none" and result["usage"]["in_tokens"] is None


def test_upstream_error_status_is_passed_through_and_costs_nothing(pack):
    async def use(http, gateway, trial):
        assert (await ask(http, gateway)).status_code == 429
        await ask(http, gateway)

    result, _ = run(pack, [JSONResponse({"error": {"message": f"limit {REAL_KEY}"}}, 429), chat("끝")], use)
    assert "limit [REDACTED]" in result["model_calls"][0]["error_body"]["text"]
    assert [c["status"] for c in result["model_calls"]] == [429, 200] and result["cost_krw"] == pytest.approx(0.3)


@pytest.mark.parametrize("name", ["submit_answer", "mcp__ops__submit_answer"])
def test_submission_blocked_on_agent_side_is_told_apart(pack, name):
    async def use(http, gateway, trial):
        async with client(gateway, trial, httpx2.ASGITransport(app=gateway)) as mcp:
            await mcp.call_tool(*plan(CODE)["calls"][0])
        await ask(http, gateway)

    result, _ = run(pack, [chat(calls=[submit_call(name)])], use)
    assert not result["submitted"] and not result["rule_success"]   # 본 판정은 올리지 않음
    assert result["failure_reason"] == "submission_not_delivered"
    assert result["unsubmitted"]["source"] == "requested_submission" and result["unsubmitted"]["rule_success"]
    assert run(pack, [chat(calls=[submit_call(name)])], use, reason="timeout_wall_clock")[0]["failure_reason"] == "submission_missing"


def test_second_submission_is_listed_but_first_one_is_graded(pack):
    async def use(http, gateway, trial):
        async with client(gateway, trial, httpx2.ASGITransport(app=gateway)) as mcp:
            await mcp.call_tool(*plan(CODE)["calls"][0])
            await mcp.call_tool("submit_answer", {"answer": {"who": "조사관"}})
            assert (await mcp.call_tool("submit_answer", json.loads(submit_call()[1]))).is_error

    result, _ = run(pack, [], use)
    assert result["output"] == {"who": "조사관"} and not result["rule_success"]
    assert result["last_submission"]["rule_success"]
    assert result["rejected_calls"] == [{"name": "submit_answer", "reason": "already_submitted"}]
    assert result["submission_count"] == 2   # 성공률에는 안 넣고 표시만(② 12/18)


def test_rejected_submission_is_not_reported_as_undelivered(pack):
    async def use(http, gateway, trial):
        await ask(http, gateway)
        async with client(gateway, trial, httpx2.ASGITransport(app=gateway)) as mcp:
            assert (await mcp.call_tool("submit_answer", {"wrong": 1})).is_error

    result, _ = run(pack, [chat(calls=[("submit_answer", '{"wrong": 1}')])], use)
    assert result["failure_reason"] == "submission_missing" and result["unsubmitted"] is None


@pytest.mark.parametrize(("text", "graded"), [
    (submit_call()[1], True), ("```json\n" + json.dumps(json.loads(submit_call()[1])["answer"]) + "\n```", True),
    ("타임아웃은 5초입니다.", None)])
def test_answer_left_in_final_text_is_graded_separately(pack, text, graded):
    async def use(http, gateway, trial):
        async with client(gateway, trial, httpx2.ASGITransport(app=gateway)) as mcp:
            await mcp.call_tool(*plan(CODE)["calls"][0])
        await ask(http, gateway)

    result, _ = run(pack, [chat(text)], use)
    assert not result["rule_success"] and result["failure_reason"] == "submission_missing"
    found = result["unsubmitted"]
    assert found is None if graded is None else (found["source"], found["rule_success"]) == ("final_text", graded)


def test_push_gives_agent_relay_address_but_not_the_real_key(pack, monkeypatch):
    monkeypatch.setenv("REAL_MODEL_KEY", REAL_KEY)
    code = ("import os,sys;e=os.environ;"
            "sys.exit(0 if 'REAL_MODEL_KEY' not in e and e['SLOTAGENT_MODEL_KEY']==e['SLOTAGENT_MCP_TOKEN'] "
            "and e['SLOTAGENT_MODEL_URL']==e['SLOTAGENT_MODEL_ROOT']+'/v1' else 3)")

    async def case():
        async with connect.local_gateway(pack, ModelRelay("http://upstream/v1", REAL_KEY, "m")) as gateway:
            return await connect.run_push(gateway, KEY, [sys.executable, "-c", code], 20, hide_env="REAL_MODEL_KEY")

    result = asyncio.run(case())
    assert result["cli_diagnostics"]["exit_code"] == 0 and result["usage"]["model_calls"] == 0


@pytest.mark.parametrize(("path", "tools", "reply"), [
    ("/chat/completions", [{"type": "function", "function": {"name": n}} for n in ("bash", "ops_submit_answer")],
     chat(calls=[("bash", "{}"), submit_call()])),
    ("/responses", [{"type": "local_shell"}, {"type": "function", "name": "read_workflow_context"}], {"output": []})])
def test_agent_own_tools_outside_gateway_are_listed(pack, path, tools, reply):
    async def use(http, gateway, trial):
        await asyncio.sleep(0.05)
        await ask(http, gateway, {"model": "m", "messages": [], "tools": tools}, path)

    result, _ = run(pack, [reply], use)
    chatting = path == "/chat/completions"
    assert result["outside_tools"] == {"offered": ["bash"] if chatting else ["local_shell"], "called": ["bash"] if chatting else []}
    # 부른 것만 별도 실패, 목록에만 있으면 표시만(② 12/18)
    assert result["outside_gateway_tools"] == ("called" if chatting else "offered")
    assert (result["failure_reason"] == "outside_tool_used") is chatting and not result["rule_success"]
    assert 0.04 < result["startup_sec"] < 5


def test_agent_env_maps_connection_values_to_the_names_an_agent_expects(pack):
    code = ("import os,sys;e=os.environ;"
            "sys.exit(0 if e['OPENAI_API_BASE']==e['SLOTAGENT_MODEL_URL'] and e['OPENAI_API_KEY']==e['SLOTAGENT_MCP_TOKEN'] "
            "and e['MY_HEADER']=='Bearer '+e['SLOTAGENT_MCP_TOKEN'] else 3)")
    names = {"OPENAI_API_BASE": "{model_url}", "OPENAI_API_KEY": "{model_key}", "MY_HEADER": "Bearer {mcp_token}"}

    async def case(relay):
        async with connect.local_gateway(pack, relay) as gateway:
            return await connect.run_push(gateway, KEY, [sys.executable, "-c", code], 20, agent_env=names,
                                          hide_env="OPENAI_API_KEY")

    assert asyncio.run(case(ModelRelay("http://upstream/v1", REAL_KEY, "m")))["cli_diagnostics"]["exit_code"] == 0
    with pytest.raises(ValueError, match="중계"):
        asyncio.run(case(None))


CALLER = """
import json, os, sys, urllib.error, urllib.request
assert not {"KEY_ONE", "KEY_TWO"} & set(os.environ)
for model in sys.argv[1:]:
    req = urllib.request.Request(os.environ["SLOTAGENT_MODEL_URL"] + "/chat/completions", data=json.dumps(
        {"model": model, "messages": []}).encode(), headers={"Authorization": "Bearer " + os.environ["SLOTAGENT_MODEL_KEY"]})
    try:
        urllib.request.urlopen(req, timeout=5).read()
    except urllib.error.HTTPError:
        sys.exit(4)
"""


@pytest.fixture
def cli(monkeypatch, tmp_path):
    """로컬 명령을 실제 자식 프로세스로 돌림. 업체만 가짜."""
    seen, out = [], tmp_path / "out.jsonl"

    async def upstream(request):
        seen.append((request.url.hostname, request.headers["authorization"], (await request.json())["model"]))
        return JSONResponse(chat("답", usage=(1000, 1000)))

    app = Starlette(routes=[Route("/v1/{path:path}", upstream, methods=["POST"])])
    monkeypatch.setattr(connect, "ModelRelay", partial(ModelRelay, transport=httpx2.ASGITransport(app=app)))
    monkeypatch.setenv("KEY_ONE", "first-key")
    monkeypatch.setenv("KEY_TWO", "second-key")

    def go(*extra, models=("m",), more=({"name": "n", "upstream": "http://two/v1", "key_env": "KEY_TWO", "price_krw_per_1k": [2, 20]},)):
        (tmp_path / "more.json").write_text(json.dumps(more), encoding="utf-8")
        connect.main(["--local-dev", "--candidate", "c", "--task", CODE, "--pack-version", OLD_PACK.name, "--out", str(out),
                      "--model-upstream", "http://one/v1", "--model", "m", "--model-key-env", "KEY_ONE", "--price-krw-per-1k", "1", "10",
                      "--more-models", str(tmp_path / "more.json"), *extra, "--", sys.executable, "-c", CALLER, *models])
        return json.loads(out.read_text(encoding="utf-8").splitlines()[-1]), seen

    return go


def test_local_command_relays_several_models(cli):
    row, seen = cli(models=("m", "n"))
    assert seen == [("one", "Bearer first-key", "m"), ("two", "Bearer second-key", "n")]
    assert (row["usage"]["model_calls"], row["cost_krw"], row["max_steps"]) == (2, 33.0, None)
    assert "first-key" not in json.dumps(row) and "second-key" not in json.dumps(row)
    row, seen = cli(models=("m", "other"))   # 적지 않은 모델은 업체에 안 감
    assert len(seen) == 3 and row["model_rejections"] == ["model_not_allowed"]


def test_local_command_step_limit(cli, capsys):
    row, seen = cli("--max-steps", "3", models=("m", "n", "m", "n"))
    assert len(seen) == 3 and row["termination_reason"] == "agent_max_steps" and row["max_steps"] == 3
    with pytest.raises(SystemExit):   # 한도가 다른 시행을 한 파일에 섞지 않음
        cli()
    assert "--max-steps" in capsys.readouterr().err and len(seen) == 3


@pytest.mark.parametrize(("more", "message"), [
    ([{"name": "m", "upstream": "http://two/v1", "key_env": "KEY_TWO"}], "겹칩니다"),
    ([{"name": "n", "upstream": "http://two/v1", "key_env": "NO_SUCH_KEY"}], "NO_SUCH_KEY"),
    ([{"name": "n", "upstream": "http://two/v1", "api_key": "x"}], "key_env"),
    ({"name": "n"}, "key_env"),
    ([{"name": ["n"], "upstream": "http://two/v1", "key_env": "KEY_TWO"}], "글자여야"),
    ([{"name": "n", "upstream": "two/v1", "key_env": "KEY_TWO"}], "n 의 업체 주소"),
    *(([{"name": "n", "upstream": bad, "key_env": "KEY_TWO"}], "n 의 업체 주소") for bad in ("https://", "http://two:x/v1", "http://two:99999/v1")),
    *(([{"name": "n", "upstream": "http://two/v1", "key_env": "KEY_TWO", "price_krw_per_1k": bad}], "n 의 가격")
      for bad in ([1], [1, 2, 3], [], "12", {"1": 0, "2": 0}, [1, -1], [1, "NaN"], ["가", 1], [1, True], 0))])
def test_local_command_refuses_bad_model_lists(cli, capsys, more, message):
    with pytest.raises(SystemExit):
        cli(more=more)
    assert message in capsys.readouterr().err


def test_gemini_snake_case_tools_are_recorded():
    tools = [{"function_declarations": [{"name": "read", "description": "조회", "parameters_json_schema": {"type": "object"}}]}]
    assert _definitions(tools) == [{"name": "read", "description": "조회", "parameters": {"type": "object"}}]


def test_full_budget_stops_the_gateway_call_before_it_runs(pack):
    """모델 2 + 밖 도구 2 로 한도 4 를 채운 뒤 온 조회는 실행하지 않음. 첫 응답의 같은 이름 조회는 보내지 않은 상태 (Codex 3차)."""
    name, args = plan(CODE)["calls"][0]
    replies = [chat(calls=[(name, "{}"), ("transfer_task", "{}")]), chat(calls=[("todo_write", "{}"), (name, "{}")])]

    def case(limit):
        async def use(http, gateway, trial):
            trial.max_steps = limit
            for _ in replies:
                assert (await ask(http, gateway)).status_code == 200
            async with client(gateway, trial, httpx2.ASGITransport(app=gateway)) as mcp:
                await mcp.call_tool(name, args)
        result, _ = run(pack, replies, use)
        return len([s for s in result["trace"]["spans"] if s["kind"] == "tool"]), result["rejected_calls"]

    assert case(4) == (0, [{"name": name, "reason": "agent_max_steps"}])
    assert case(5) == (1, [])


def test_provider_echo_of_any_real_key_is_not_stored(pack):
    """업체 글에 실제 키가 섞여 와도, 다른 모델의 키여도 기록에 안 남음."""
    async def use(http, gateway, trial):
        await ask(http, gateway)
        await ask(http, gateway)

    other = "second-upstream-key"
    result, _ = run(pack, [chat(f"{REAL_KEY} {other}"), JSONResponse({"error": other}, 400)], use,
                    more={"n": relay_module.Route("http://two/v1", other)})
    assert other not in json.dumps(result) and result["model_calls"][0]["text"] == "[REDACTED] [REDACTED]"


READ, WRITE = "list_issues", "submit_answer"


@pytest.mark.parametrize(("asked", "arrived", "before_model", "before_tool"), [
    ([["transfer_task", READ]], [], 3, 2),                 # 먼저 적힌 밖 도구가 한 단계를 씀
    ([[READ, "transfer_task"]], [], 3, 2),                 # 순서와 상관없이 밖 도구는 쓴 것으로 봄
    ([[READ, "transfer_task"], ["todo_write", READ]], [], 6, 4),   # 안 보낸 옛 조회가 있어도 밖 도구 둘을 셈 (Codex 3차)
    ([["get_issue", READ]], [], 3, 1),                     # 동시에 부른 우리 도구는 온 것만 셈
    ([["transfer_task"]], [READ, READ], 4, 4),             # 밖 도구 1 + 모델이 안 부른 조회 2 (Codex 12/20)
    ([["transfer_task", "todo_write"]], [], 3, 3),         # 관문에 온 조회도 밖 도구가 쓴 단계를 봄
    ([[f"ops_{READ}"]], [READ], 2, 2),                     # 같은 호출은 한 번만 (앞말이 붙어도)
    ([[READ, READ]], [READ], 3, 2),                        # 하나는 아직 오는 중
    ([["no_such"]], ["no_such"], 2, 2),                    # 없는 이름도 관문에 왔으면 한 번만
    ([[READ], [WRITE]], [READ, WRITE], 4, 4),              # 잘못 낸 제출은 엔진처럼 한 단계
])
def test_steps_are_counted_once_per_call(pack, asked, arrived, before_model, before_tool):
    trial = GatewayAttempt(pack, KEY, 10)
    trial.allowed = {name: {"access": "read"} for name in (READ, "get_issue")}
    trial.model_calls = [{"tool_calls": [{"name": n} for n in names]} for names in asked]
    trial.tool_calls.update(arrived)

    def steps(**how):
        counts = range(1, 10)
        return next(n - 1 for n in counts if not setattr(trial, "max_steps", n) and not trial.out_of_steps(**how))

    assert (steps(), steps(pending=False)) == (before_model, before_tool)


def test_short_or_nested_keys_do_not_damage_the_record(pack):
    async def use(http, gateway, trial):
        await ask(http, gateway)

    result, _ = run(pack, [chat(f"trace {REAL_KEY}-longer")], use, more={
        "n": relay_module.Route("http://two/v1", "a"), "o": relay_module.Route("http://two/v1", REAL_KEY + "-longer")})
    assert result["trace"]["schema_version"] == 1 and result["model_calls"][0]["text"] == "trace [REDACTED]"


def test_provider_outage_is_not_blamed_on_the_step_limit():
    call = {"call": 1, "status": 200}
    trial = SimpleNamespace(answer=None, env_failure=None, rejected_calls=[], model_rejections=["agent_max_steps"], model_calls=[call])
    assert connect_push.end_reason(trial, "agent_nonzero_exit") == "agent_max_steps"
    for status, reason in ((500, "env_llm_api_5xx"), (429, "llm_api_429")):
        trial.model_calls = [call, {"call": 2, "status": status}]
        assert connect_push.end_reason(trial, "agent_nonzero_exit") == reason
        # 다른 역할의 장애와 겹쳤지만 성공한 호출이 있으면 단계 한도 (Codex 12/20)
        trial.model_calls = [{"call": 1, "status": status}, {"call": 2, "status": 200, "overlaps": [1]}]
        assert connect_push.end_reason(trial, "agent_nonzero_exit") == "agent_max_steps"
        trial.model_rejections = []   # 한도에 안 걸렸으면 전과 같음
        assert connect_push.end_reason(trial, "agent_nonzero_exit") == reason
        trial.model_rejections = ["agent_max_steps"]
    assert connect_push.end_reason(trial, "timeout_wall_clock") == "timeout_wall_clock"
    trial.answer = "{}"
    assert connect_push.end_reason(trial, "agent_nonzero_exit") is None


@pytest.mark.parametrize("status, taken", [(200, True), (429, False), (500, False)])
def test_printed_json_after_a_provider_error_is_not_an_answer(pack, status, taken):
    async def use(http, gateway, trial):
        await ask(http, gateway)
        trial.close()
        assert trial.accept_text('{"error": "model unavailable"}') is taken

    result, _ = run(pack, [JSONResponse(chat("끝"), status)], use)
    assert result["submitted"] is taken
