"""① 안쪽 구조가 다른 멀티 에이전트(분배·동시 실행·토론·서로 넘기기)를 워커가 같은 방식으로 실행·저장·채점하는지.

역할마다 모델과 업체가 다릅니다. 가짜 CLI·가짜 업체, 실제 관문·중계·임시 DB. Docker·과금 없음.
"""

import asyncio
import json
from decimal import Decimal
from functools import partial

import httpx2
import pytest
import test_eng_external
from psycopg.types.json import Jsonb
from test_eng_external import ANSWER, CLI, LIST, PASS, saved, solve
from test_eng_external import outside as outside
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.common.llm import Price
from slotagent.engine import eng_external as external
from slotagent.engine.eng_model_relay import ModelRelay

SOL, CLAUDE = "gpt-6.2-sol", "claude-sonnet-5-5"
MULTI = {"models": [{"provider": "openai", "name": SOL}, {"provider": "anthropic", "name": CLAUDE}],
         "roles": [{"name": "alpha", "tools": ["list_issues"], "final": False}, {"name": "beta", "tools": ["list_issues"], "final": False},
                   {"name": "boss", "tools": [], "final": True}],
         "handoff_tools": [PASS]}
# 단계: ["model", 역할, 모델] / ["tool", 역할, 이름, 인자] / ["both", [단계들], [단계들]...] = 동시에
AGENT = """
import json, os, sys, threading, urllib.error, urllib.request
E = os.environ
def post(url, body, token):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Authorization": "Bearer " + token,
        "Content-Type": "application/json", "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-11-25"})
    with urllib.request.urlopen(req, timeout=15) as response:
        return json.load(response)
failed = []
def play(steps):
    try:
        for kind, *rest in steps:
            if kind == "both":
                threads = [threading.Thread(target=play, args=(part,)) for part in rest]
                [t.start() for t in threads]; [t.join() for t in threads]
            elif kind == "model":
                role, model = rest
                path = "/messages" if model.startswith("claude") else "/chat/completions"
                post(E["SLOTAGENT_MODEL_URL"] + path, {"model": model, "max_tokens": 100, "messages": [{"role": "user", "content": role}],
                     "tools": TOOLS if path == "/chat/completions" else []}, E["SLOTAGENT_MODEL_KEY_" + role.upper()])
            else:
                role, name, args = rest
                post(E["SLOTAGENT_MCP_URL"], {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}},
                     E["SLOTAGENT_MCP_TOKEN_" + role.upper()])
    except urllib.error.HTTPError as exc:
        failed.append(exc.code)
TOOLS = [{"type": "function", "function": %s}]
play(json.loads(sys.argv[1]))
sys.exit(3 if failed else 0)
""".replace("%s", json.dumps(PASS))
DONE = ["tool", "boss", "submit_answer", {"answer": ANSWER}]


def model(role):
    return ["model", role, CLAUDE if role == "beta" else SOL]


def read(role):
    return ["tool", role, *LIST]


STRUCTURES = {
    "순차": [model("alpha"), read("alpha"), model("beta"), model("boss"), DONE],
    "분배": [model("boss"), model("alpha"), read("alpha"), model("boss"), model("beta"), read("beta"), model("boss"), DONE],
    "동시 실행": [["both", [model("alpha"), read("alpha")], [model("beta"), read("beta")]], model("boss"), DONE],
    "토론": [model("alpha"), model("beta"), model("alpha"), read("beta"), model("beta"), model("boss"), DONE],
    "서로 넘기기": [model("alpha"), model("beta"), read("beta"), model("alpha"), read("alpha"), model("boss"), DONE],
}
structure = pytest.mark.parametrize("experiment", ["whole_agent_multi"], indirect=True)


@pytest.fixture
def multi(experiment, outside, monkeypatch):
    """업체 두 곳. together 개의 요청이 모두 도착할 때까지 답을 미뤄 실제로 겹치게 할 수 있습니다."""
    conn, ids = experiment
    state = {"seen": [], "together": 1, "status": {}, "gate": None}

    async def upstream(request):
        body = json.loads(await request.aread())
        claude = request.url.host == "api.anthropic.com"
        assert (body["model"] == CLAUDE) is claude
        assert (request.headers["x-api-key"] == "key-claude") if claude else (request.headers["authorization"] == "Bearer key-openai")
        state["seen"].append(body["model"])
        state["gate"] = state["gate"] or asyncio.Event()
        if len(state["seen"]) >= state["together"]:
            state["gate"].set()
        await asyncio.wait_for(state["gate"].wait(), 10)
        usage = {"input_tokens": 1000, "output_tokens": 100} if claude else {"prompt_tokens": 1000, "completion_tokens": 100}
        reply = {"type": "message", "model": CLAUDE, "content": [{"type": "text", "text": "의견"}], "usage": usage} if claude else {
            "model": SOL, "usage": usage, "choices": [{"message": {"content": "", "tool_calls": [
                {"function": {"name": "transfer_task", "arguments": "{}"}}]}}]}
        return httpx2.Response(state["status"].get(body["model"], 200), headers={"content-type": "application/json"},
                               stream=httpx2.ByteStream(json.dumps(reply).encode()))

    monkeypatch.setattr(test_eng_external, "AGENT", AGENT)
    monkeypatch.setattr(external, "ModelRelay", partial(ModelRelay, transport=httpx2.MockTransport(upstream)))
    monkeypatch.setenv("OPENAI_API_KEY", "key-openai")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "key-claude")

    def play(steps, priced=True, **change):
        state.update(change)
        if priced:
            conn.execute("INSERT INTO sa_settings(scope,scope_ref,key,value) VALUES ('global','',%s,%s)",
                         ("price." + CLAUDE, Jsonb({"in_per_1k_krw": 10, "out_per_1k_krw": 20})))
        outside["steps"] = steps
        trial = ids["trials"][1]
        return solve(conn, trial).trace, saved(conn, trial), trial

    return conn, state, play


@structure
def test_every_model_needs_a_price_and_a_key(multi, monkeypatch):
    _, state, play = multi
    # 가격표는 지울 수 없고 이 파일의 시험들이 같은 DB 를 쓰므로, 가격 없는 상태를 보는 이 시험이 맨 앞이어야 합니다.
    with pytest.raises(ValueError, match="가격표"):
        play(STRUCTURES["순차"], priced=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    with pytest.raises(ValueError, match="ANTHROPIC_API_KEY"):
        play(STRUCTURES["순차"])
    assert state["seen"] == []


@structure
@pytest.mark.parametrize("name", STRUCTURES)
def test_every_structure_is_run_saved_and_priced_the_same_way(multi, name):
    conn, state, play = multi
    trace, row, trial = play(STRUCTURES[name], together=2 if name == "동시 실행" else 1)
    assert json.loads(trace["final_answer"]) == ANSWER and row[:3] == ("finished", "completed", None)
    calls = [s for s in trace["spans"] if s["kind"] == "llm"]
    count = {m: sum(s["name"] == m for s in calls) for m in (SOL, CLAUDE)}
    assert count == {m: state["seen"].count(m) for m in (SOL, CLAUDE)} and min(count.values()) > 0
    cost = {SOL: Decimal("1.2"), CLAUDE: Decimal(12)}   # 같은 사용량이어도 모델마다 가격이 다름
    assert row[4:6] == (sum(n * cost[m] for m, n in count.items()), "measured")
    ledger = conn.execute("""SELECT l.model,count(*),sum(l.cost_krw),bool_and(s.key='price.'||l.model) FROM sa_cost_ledger l
        JOIN sa_settings s ON s.setting_id=l.price_setting_id WHERE l.source='trial' AND l.ref_id=%s GROUP BY 1""", (trial,)).fetchall()
    assert {m: rest for m, *rest in ledger} == {m: [n, n * cost[m], True] for m, n in count.items()}
    assert {(s["attributes"]["agent.role"], s["name"]) for s in calls} == {("alpha", SOL), ("beta", CLAUDE), ("boss", SOL)}
    assert any("relay.overlaps" in s["attributes"] for s in calls) is (name == "동시 실행")
    gate = trace["spans"][-1]["attributes"]
    assert gate["gateway.role_violations"] == gate["gateway.outside_tools"] == gate["gateway.model_rejections"] == []
    stored = json.dumps(trace)
    assert "key-openai" not in stored and "key-claude" not in stored


@structure
def test_parallel_roles_cannot_pass_the_shared_call_limit(multi):
    conn, state, play = multi
    limit = conn.execute("SELECT (config_snapshot->'runtime'->>'max_steps')::int FROM sa_experiment_candidates LIMIT 1").fetchone()[0]
    _, row, _ = play([["both", *[[["model", r, SOL]] for r in ("alpha", "beta") * limit]]])
    # 모델 호출마다 넘기기 도구를 하나씩 부르므로 두 단계. 동시에 나간 호출 하나는 답이 오기 전이라 도구를 아직 못 셈
    assert limit / 2 <= len(state["seen"]) <= limit / 2 + 1 and row[2] == "agent_max_steps"


@structure
@pytest.mark.parametrize("status, reason", [(503, "env_llm_api_5xx"), (429, "llm_api_429"), (400, "agent_crash")])
@pytest.mark.parametrize("broken", [SOL, CLAUDE])
def test_failure_of_one_parallel_model_is_not_hidden_by_the_other(multi, status, reason, broken):
    _, _, play = multi
    _, row, _ = play([["both", [model("alpha")], [model("beta")]]], together=2, status={broken: status})
    assert row[2] == reason


def test_upstream_is_chosen_per_provider(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "a")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "b")
    prices = {SOL: Price(Decimal(1), Decimal(1)), CLAUDE: Price(Decimal(2), Decimal(2))}
    routes = external._routes(MULTI["models"], {"openai": "https://proxy.example"}, prices)
    assert {m: (r.base_url, r.api_key, r.price) for m, r in routes.items()} == {
        SOL: ("https://proxy.example", "a", prices[SOL]), CLAUDE: ("https://api.anthropic.com/v1", "b", prices[CLAUDE])}
    with pytest.raises(ValueError, match="업체마다"):
        external._routes(MULTI["models"], "https://proxy.example", prices)
    assert external._routes(CLI["models"], "https://proxy.example", prices)[SOL].base_url == "https://proxy.example"


EDGES = [{"from": "alpha", "to": "beta", "when": "의견이 갈릴 때"}, {"from": "beta", "to": "alpha"}, {"from": "beta", "to": "boss"}]


@structure
@pytest.mark.parametrize("name,expected", [
    ("토론", {"path": ["alpha", "beta", "alpha", "beta", "boss"], "order_verified": True, "undeclared": []}),
    ("서로 넘기기", {"path": ["alpha", "beta", "alpha", "boss"], "order_verified": True, "undeclared": [["alpha", "boss"]]}),
    ("분배", {"path": ["boss", "alpha", "boss", "beta", "boss"], "order_verified": True,
             "undeclared": [["", "boss"], ["boss", "alpha"], ["alpha", "boss"], ["boss", "beta"]]}),
    ("동시 실행", {"order_verified": False, "undeclared": []}),
])
def test_declared_edges_are_compared_with_the_real_call_order(multi, monkeypatch, name, expected):
    conn, _, play = multi
    graph = external._graph
    monkeypatch.setattr(external, "_graph", lambda agent, calls: graph({**agent, "edges": EDGES}, calls))
    start = external.run_external
    monkeypatch.setattr(external, "run_external", lambda snap, *a, **k: start(
        {**snap, "whole_agent": {**snap["whole_agent"], "edges": EDGES}}, *a, **k))
    trace, row, trial = play(STRUCTURES[name], together=2 if name == "동시 실행" else 1)
    assert row[:3] == ("finished", "completed", None)   # 연결이 달라도 성패는 안 바뀜
    saved_graph = conn.execute("SELECT attributes->'gateway.graph' FROM sa_spans WHERE trial_id=%s AND kind='plan'", (trial,)).fetchone()[0]
    assert {k: saved_graph[k] for k in expected} == expected and saved_graph["unlabelled_calls"] == 0
