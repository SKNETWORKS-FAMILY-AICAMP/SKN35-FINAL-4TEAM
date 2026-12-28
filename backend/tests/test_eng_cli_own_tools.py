"""① 내 실제 도구로 시험하기 (scripts/eng_cli_runner.py --own-tasks). 쇼핑몰 MCP 서버와 가짜 에이전트만 쓰고 유료 호출은 없습니다."""
import asyncio
import importlib
import json
import sys
from types import SimpleNamespace

import httpx
import pytest
from test_eng_customer_tasks import GOOD, TOP, drafted, servers
from test_eng_remote_gateway import FAKE_CLI

from slotagent.orchestrator import customer_tasks as ct

cli_runner = importlib.import_module("eng_cli_runner")
URL = ["--url", "http://127.0.0.1:9", "--profile", "shop"]
RIGHT = ["submit_answer", {"answer": {"price": TOP}}]


@pytest.fixture
def linked(monkeypatch, tmp_path):
    """연결은 저장돼 있고 서버 점검도 통과한 것으로. 점검을 부른 수를 셉니다."""
    seen = []

    async def check(*_):
        seen.append(1)

    async def plus_only(*_):
        pass
    monkeypatch.setattr(cli_runner, "plus_only", plus_only)
    monkeypatch.setattr(cli_runner, "connect", lambda *_: SimpleNamespace(token="t", agent_id=1))
    monkeypatch.setattr(cli_runner, "check", check)
    monkeypatch.chdir(tmp_path)
    return seen


def questions(tmp_path, approve=True, given=None):
    data = {"servers": given or servers()}
    data["tools"] = asyncio.run(ct.list_tools(data["servers"]))
    data = drafted(data, GOOD)
    data["tasks"][0]["approved"] = approve
    (tmp_path / "eval.json").write_text(json.dumps(data), encoding="utf-8")


def agent(tmp_path, name, *steps):
    (tmp_path / name).write_text(f"import sys\nsys.argv = ['fake', sys.argv[1], {json.dumps(json.dumps(steps))}]\n" + FAKE_CLI, encoding="utf-8")
    return [sys.executable, name, "{mcp_url}"]


def run(*args):
    return asyncio.run(cli_runner.main([*URL, "--own-tasks", "eval.json", "--out", "result.json", *args]))


def test_two_programs_are_compared_on_the_customers_own_tools(linked, tmp_path, capsys):
    """쓰기는 고객 서버로 가지 않음(서버의 refund_order 는 불리면 오류). 틀린 버전은 틀린 것으로."""
    questions(tmp_path)
    old = agent(tmp_path, "old.py", ["list_products", {}], ["refund_order", {"order_id": "O-2000", "reason": "x"}], RIGHT)
    new = agent(tmp_path, "new.py", ["list_products", {}], ["submit_answer", {"answer": {"price": 1}}])
    rows = run("--agent-version", "1", "--agent-version", "2", "--reps", "2", "--", *old, "--vs", *new)
    assert {(r["label"], r["status"]) for r in rows} == {("1", "pass"), ("2", "fail")} and len(rows) == 4
    saved = json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))
    assert saved["summary"]["setups"]["2"]["worse_than_first"] == ["Q01"] and saved["summary"]["setups"]["1"]["avg_cost_krw"] is None
    spans = [s for r in rows if r["label"] == "1" for s in r["trace"]["spans"]]
    assert {s["name"] for s in spans} >= {"list_products", "refund_order"} and "시험에서 실제 환불" not in json.dumps(spans, ensure_ascii=False)
    assert str(TOP) in next(s["tool_result"] for s in spans if s["name"] == "list_products")   # 진짜 서버의 응답
    assert linked == [1] and "정답과 같음 2/2" in capsys.readouterr().out


def test_tool_setups_are_compared_with_the_same_program(linked, tmp_path):
    """줄인 구성에서는 도구를 못 부르고, 검색 구성에서는 찾은 뒤에만 부릅니다."""
    questions(tmp_path)
    (tmp_path / "setups.json").write_text(json.dumps([
        {"label": "전부"}, {"label": "줄임", "tools": ["get_my_orders"]}, {"label": "검색", "search": True}]), encoding="utf-8")
    rows = run("--own-setups", "setups.json", "--agent-version", "1", "--", *agent(tmp_path, "a.py", ["list_products", {}], RIGHT))
    assert {r["label"]: r["tool_calls"] for r in rows} == {"1 · 전부": 1, "1 · 줄임": 0, "1 · 검색": 0}


def test_ended_subscription_is_refused():
    async def ask(status, body):
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(status, json=body))) as http:
            await cli_runner.plus_only(http, httpx.URL("http://x"))
    asyncio.run(ask(200, {"plus": True}))
    for status, body in ((200, {"plus": False}), (401, {"code": "runner_unauthorized"}), (404, {})):
        with pytest.raises(SystemExit, match="Plus"):
            asyncio.run(ask(status, body))


def test_nothing_runs_without_a_confirmed_question(linked, tmp_path):
    questions(tmp_path, approve=False)
    command = ["--agent-version", "1", "--", *agent(tmp_path, "a.py", RIGHT)]
    with pytest.raises(SystemExit, match="확인한 문제가 없습니다"):
        run(*command)
    (tmp_path / "result.json").write_text("{}", encoding="utf-8")   # 전 결과를 덮지 않음
    with pytest.raises(SystemExit, match="아직 없는 결과 파일"):
        run(*command)


@pytest.mark.parametrize("setups,says", [
    ([{"label": "A", "tools": ["nope"]}], "없는 도구"), ([{"label": "A"}, {"label": "A"}], "서로 다른 label"), ([], "하나 이상"),
    ([{"label": "A", "model": "x"}], "만 적습니다")])
def test_wrong_setups_are_refused(setups, says):
    with pytest.raises(ct.TaskError, match=says):
        cli_runner.own_packs({"servers": {}, "tools": [{"name": "a"}], "tasks": []}, setups)
