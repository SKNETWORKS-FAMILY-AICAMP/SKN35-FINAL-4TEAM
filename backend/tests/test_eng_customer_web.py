"""① 화면에서 받은 도구 서버 주소로 문제를 만들고 비교하는 길. 내 PC 의 쇼핑몰 MCP 서버와 가짜 모델만 쓰고 유료 호출은 없습니다."""
import asyncio
import json
import os
import socket
import threading
import time
from contextlib import nullcontext
from decimal import Decimal

import customer_orders_server as shop
import httpx2
import pytest
import uvicorn
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from test_eng_api_intake import refused
from test_eng_customer_tasks import GOOD, TOP, ByTools, submit
from test_register_agent import agent_db_context as agent_db_context
from test_register_agent import agent_request as agent_request

from slotagent.api import eng_customer_tasks as api
from slotagent.api import external_https
from slotagent.api.eng_app import create_app
from slotagent.common import session
from slotagent.common.llm import FakeModel, Reply
from slotagent.orchestrator import customer_web

SECRET = "shop-secret-key-123"


@pytest.fixture(scope="module")
def shop_url():
    """쇼핑몰 서버를 주소로 엽니다. 접속 키가 틀리면 401."""
    app = shop.server.streamable_http_app()

    async def guarded(scope, receive, send):
        if scope["type"] == "http" and dict(scope["headers"]).get(b"authorization") != f"Bearer {SECRET}".encode():
            await send({"type": "http.response.start", "status": 401, "headers": []})
            return await send({"type": "http.response.body", "body": b""})
        await app(scope, receive, send)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(guarded, port=port, log_level="critical", timeout_graceful_shutdown=1))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}/mcp"
    server.should_exit = True
    thread.join(5)


@pytest.fixture
def web(agent_db_context, agent_request, monkeypatch, shop_url):
    """쇼핑몰 도구로 등록한 에이전트 하나와, 상품 도구를 뺀 후보 하나."""
    conn, user = agent_db_context
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(user))
    monkeypatch.setenv("SLOTAGENT_OWN_TASKS", "1")
    monkeypatch.setattr(api, "_jobs", {})
    monkeypatch.setattr(api, "_spent", {})
    client = TestClient(create_app(lambda: nullcontext(conn)), raise_server_exceptions=False)
    listed = asyncio.run(shop.server.list_tools())
    tools = [{"name": t.name, "description": t.description, "parameters": t.input_schema, "service": "shop", "origin": "mcp:shop",
              **({"access": "read"} if t.annotations.read_only_hint else {"access": "write", "capabilities": ["shop.orders.write"]})} for t in listed]
    version = agent_request["version"]
    version["spec"] = {"schema_version": 1, "services": [{"code": "shop", "name": "쇼핑몰"}], "mcp_servers": [{"name": "shop", "version": "1"}], "tools": tools,
                       "skills": [], "runtime": {"max_steps": 10, "timeout_sec": 60, "max_api_retries": 0}}
    version["connection_type"] = "spec_upload"
    made = client.post("/api/agents", json=agent_request)
    assert made.status_code in (200, 201), made.text
    slot = next(s for s in made.json()["slots"] if s["comparable"] and s["access"] == "read")
    fewer = [t for t in tools if t["access"] == "read" and t["name"] != "list_products"]
    added = client.post(f"/api/slots/{slot['slot_id']}/candidates", json={"label": "B", "name": "상품 도구 뺌", "component_spec": {
        "schema_version": 1, "kind": "tool_bundle", "service": "shop", "access": "read", "tools": fewer}})
    assert added.status_code in (200, 201), added.text
    for model in (version["model"], api.DRAFT_MODEL["model"]):
        conn.execute("INSERT INTO sa_settings(scope,scope_ref,key,value,valid_from) VALUES ('global','',%s,%s,'2020-01-01') "
                     "ON CONFLICT DO NOTHING", ("price." + model, Jsonb({"in_per_1k_krw": 1, "out_per_1k_krw": 2})))
    return client, f"/api/slots/{slot['slot_id']}/own-tasks", {"shop": {"url": shop_url, "token": SECRET}}, added.json()["candidate_id"]


def finish(client, response):
    assert response.status_code == 200, response.text
    for _ in range(600):
        job = client.get(f"/api/own-tasks/{response.json()['job_id']}").json()
        if job["status"] != "running":
            return job
        time.sleep(0.05)
    raise AssertionError("끝나지 않음")


def use(monkeypatch, model):
    monkeypatch.setattr(api, "ProviderModel", lambda: model)


def test_draft_confirm_and_compare_with_my_own_server(web, monkeypatch, caplog):
    client, url, servers, candidate = web
    about = client.get(url).json()
    assert about["servers"] == ["shop"] and about["read_tools"] == 5 and about["public_only"] is False

    use(monkeypatch, FakeModel([submit({"tasks": [GOOD, {"prompt": "주문은 모두 몇 건인가요?", "fields": {
        "n": {"tool": "search_orders", "path": "orders", "op": "count"}}}]})]))
    job = finish(client, client.post(f"{url}/draft", json={"servers": servers, "purpose": "주문 문의", "count": 2}))
    assert job["status"] == "done", job
    (task,) = job["result"]["tasks"]
    assert task["expected"] == {"price": TOP} and "뒤에 더 있는 목록" in job["result"]["rejected"][0]

    use(monkeypatch, ByTools())
    body = {"servers": servers, "tasks": [task], "candidate_ids": [candidate], "reps": 2}
    job = finish(client, client.post(f"{url}/compare", json=body))
    assert job["status"] == "done", job
    base, other = job["result"]["setups"]
    assert (base["passed"], base["tried"], other["passed"], other["tried"]) == (2, 2, 0, 2)
    assert {r["status"] for r in job["result"]["rows"] if r["matches"]} == {"pending"}   # 주소 서버의 정답은 여전히 성공으로 확정하지 않음
    assert SECRET not in json.dumps(api._jobs, default=str) + caplog.text

    wrong = finish(client, client.post(f"{url}/compare", json={**body, "tasks": [{**task, "expected": {"price": 1}}]}))
    assert wrong["status"] == "failed" and "지금 자료가 다릅니다" in wrong["message"]


def test_wrong_key_is_explained_without_showing_it(web, monkeypatch):
    client, url, servers, _ = web
    use(monkeypatch, FakeModel([]))
    bad = {"shop": {**servers["shop"], "token": "wrong-key-987654"}}
    job = finish(client, client.post(f"{url}/draft", json={"servers": bad, "purpose": "주문"}))
    assert job["status"] == "failed" and "401" in job["message"] and "wrong-key" not in job["message"]


def test_only_the_owner_and_one_job_at_a_time_within_the_daily_limit(web, monkeypatch):
    client, url, servers, candidate = web
    draft = {"servers": servers, "purpose": "주문"}
    refused(client.post(f"{url}/draft", json={**draft, "servers": {"other": servers["shop"]}}), 422, "invalid_spec")
    refused(client.post(f"{url}/compare", json={"servers": servers, "candidate_ids": [candidate + 999], "tasks": [
        {"code": "Q01", "prompt": "q", "expected": {"a": 1}, "evidence": {"a": {}}}]}), 404, "not_found")
    release = threading.Event()

    class Waiting:
        def chat(self, **_):
            release.wait(20)
            return Reply(text="", in_tokens=1, out_tokens=1, cost_krw=Decimal(1100))
    use(monkeypatch, Waiting())
    first = client.post(f"{url}/draft", json=draft)
    refused(client.post(f"{url}/draft", json=draft), 422, "limit_exceeded")
    release.set()
    job = finish(client, first)
    assert job["status"] == "failed" and job["spent_krw"] >= api.USER_DAILY_KRW
    refused(client.post(f"{url}/draft", json=draft), 422, "limit_exceeded")
    monkeypatch.setenv("SLOTAGENT_USER_ID", "999999999")
    refused(client.get(f"/api/own-tasks/{first.json()['job_id']}"), 404, "not_found")
    refused(client.get(url), 404, "not_found")


@pytest.mark.parametrize("address", ["http://example.com/mcp", "https://127.0.0.1/mcp", "https://localhost/mcp", "https://example.com:8443/mcp",
                                     "https://example.com/mcp?key=1", "https://inside.example.com/mcp"])
def test_hosted_server_opens_public_https_only(web, monkeypatch, address):
    client, url, _, _ = web
    monkeypatch.setattr(external_https.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("10.0.0.5", 443))])
    monkeypatch.setattr(session, "public_url", lambda: "https://slot.example.com")
    monkeypatch.setattr(session, "user_id", lambda: int(os.environ["SLOTAGENT_USER_ID"]))
    response = client.post(f"{url}/draft", json={"servers": {"shop": {"url": address}}, "purpose": "주문"})
    refused(response, 422, "invalid_spec")
    assert "https" in response.json()["message"] and api._jobs == {}


def test_address_is_checked_again_at_every_request(monkeypatch):
    """검사 뒤에 이름이 내부 주소로 바뀌어도 연결하지 않고, 공개 주소면 그 숫자 주소로 원래 이름의 인증서를 확인합니다."""
    seen = []

    async def fake(self, request):
        seen.append((request.url.host, request.headers["host"], request.extensions["sni_hostname"]))
        return httpx2.Response(200, stream=httpx2.ByteStream(b"x" * 10))
    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", fake)
    answers = ["93.184.216.34", "10.0.0.5"]
    monkeypatch.setattr(external_https.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", (answers.pop(0), 443))])

    async def go():
        async with httpx2.AsyncClient(transport=customer_web.PublicTransport()) as http:
            assert (await http.get("https://shop.example.com/mcp")).content == b"x" * 10
            await http.get("https://shop.example.com/mcp")
    with pytest.raises(external_https.HttpsDiagnosticError):
        asyncio.run(go())
    assert seen == [("93.184.216.34", "shop.example.com", "shop.example.com")]


def test_oversized_response_is_cut(monkeypatch):
    async def fake(self, request):
        return httpx2.Response(200, stream=httpx2.ByteStream(b"x" * (customer_web.MAX_BODY + 1)))
    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", fake)
    monkeypatch.setattr(external_https.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("93.184.216.34", 443))])

    async def go():
        async with httpx2.AsyncClient(transport=customer_web.PublicTransport()) as http:
            await http.get("https://shop.example.com/mcp")
    with pytest.raises(httpx2.ReadError):
        asyncio.run(go())


def test_public_mode_uses_the_public_transport_and_never_reads_our_environment(monkeypatch):
    monkeypatch.setattr(external_https.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("93.184.216.34", 443))])
    monkeypatch.setenv("ACCESS_KEY", "our-own-environment-value")
    tool = {"name": "list_products", "description": "d", "parameters": {"type": "object"}, "service": "shop", "access": "read", "origin": "mcp:shop"}
    made = customer_web.WebServers({"shop": {"url": "https://shop.example.com/mcp", "token": SECRET}}, public=True)._http("shop", [tool], {})
    assert made.transport is customer_web.PublicTransport and made.secrets == {"ACCESS_KEY": SECRET}
