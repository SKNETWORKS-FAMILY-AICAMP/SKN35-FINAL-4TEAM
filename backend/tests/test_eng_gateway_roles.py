"""① R5 S2: 외부 에이전트의 역할마다 다른 토큰. 누가 불렀는지 관문이 확인하고 역할 밖 도구를 막습니다. 실제 모델 호출 없음."""

import asyncio
import copy
import json
import sys

import httpx2
import pytest
from test_eng_gateway import CODE, KEY, OLD_PACK, ReadOnlyPack, client, connect, plan
from test_eng_gateway_writes import CONFIRM, PACK, PACK_ACCESS, PLANS, WRITES, through_gateway
from test_eng_model_relay import PRICE, REAL_KEY, chat

from slotagent.common import contracts
from slotagent.engine.eng_gateway import Gateway, TrialKey, check_roles
from slotagent.engine.eng_model_relay import ModelRelay

READ = {"name": "reader", "tools": sorted({name for name, _ in plan(CODE)["calls"]}), "final": False}
LAST = {"name": "reporter", "tools": [], "final": True}


@pytest.fixture(scope="module")
def pack():
    return ReadOnlyPack(OLD_PACK)


def answer_of(source):
    return {"answer": json.loads(source["answer"]) if isinstance(source["answer"], str) else source["answer"]}


def play(pack, key, roles, steps):
    """steps: (역할 또는 None=공용 토큰, 도구, 인자). 돌려주는 값: (결과, 응답 목록, 역할별로 보인 도구)."""
    async def case():
        gateway = Gateway(pack, 8080)
        transport, replies, seen = httpx2.ASGITransport(app=gateway), [], {}
        async with gateway.open(key, timeout_sec=30, roles=roles) as trial:
            trial.start()
            for role, name, args in steps:
                token = trial.role_credentials[role] if role else trial.credential
                # 스스로 붙인 다른 역할 이름은 토큰으로 확인한 역할을 바꾸지 못합니다.
                extra = {"Authorization": f"Bearer {token}", "X-Agent-Role": "someone_else"}
                async with client(gateway, trial, transport, extra) as mcp:
                    seen[role] = {tool.name for tool in (await mcp.list_tools()).tools}
                    replies.append(await mcp.call_tool(name, args))
            secrets = trial.credentials
        result = trial.result()
        contracts.validate("trace", result["trace"])
        assert len(set(secrets)) == 1 + len(roles) and not any(s in json.dumps(result) for s in secrets)
        async with httpx2.AsyncClient(transport=transport) as http:   # 끝난 시행의 역할 토큰은 못 씀
            for token in secrets:
                assert (await http.post(gateway.url, headers={"Authorization": f"Bearer {token}"})).status_code == 401
        return result, replies, seen

    return asyncio.run(case())


def test_role_token_limits_tools_and_proves_the_caller(pack):
    calls = [("reader", name, args) for name, args in plan(CODE)["calls"]]
    result, replies, seen = play(pack, KEY, [READ, LAST], [*calls, ("reporter", "submit_answer", answer_of(plan(CODE)))])
    assert not any(r.is_error for r in replies) and result["rule_success"]
    assert seen == {"reader": set(READ["tools"]), "reporter": {"submit_answer"}}
    assert {(s["attributes"]["agent.role"], s["attributes"]["agent.role_source"]) for s in result["trace"]["spans"]} == {
        ("reader", "credential")}
    assert result["submission"]["role"] == "reporter"
    assert result["roles"] == {
        "declared": ["reader", "reporter"], "tool_calls": {"reader": len(calls), "reporter": 0},
        "unverified_tool_calls": 0, "submitted_by": "reporter", "tool_calls_verified": True, "submission_verified": True, "violations": [], "edges": "unobserved"}


def test_calls_outside_the_role_are_blocked_but_the_trial_goes_on(pack):
    name, args = plan(CODE)["calls"][0]
    result, replies, _ = play(pack, KEY, [READ, LAST], [
        ("reader", "submit_answer", {"answer": {"early": True}}),
        ("reporter", name, args),
        ("reporter", "no_such_tool", {}),
        ("reporter", "submit_answer", answer_of(plan(CODE))),
        ("reader", "submit_answer", {"answer": {"late": True}}),
    ])
    assert [r.is_error for r in replies] == [True, True, True, False, True]
    assert result["output"] == answer_of(plan(CODE))["answer"]
    assert result["last_submission"] is None   # 제출 역할이 아닌 쪽의 늦은 답은 따로 채점하지 않음
    assert result["trace"]["spans"] == []   # 실행하지 않은 역할 밖 호출은 본 판정에 안 들어감
    violations = result["roles"]["violations"]
    assert [{k: v[k] for k in ("role", "name", "kind")} for v in violations] == [
        {"role": "reader", "name": "submit_answer", "kind": "submit_by_non_final"},
        {"role": "reporter", "name": name, "kind": "tool_outside_role"}]
    assert violations[1]["tool_args"] == args and result["submission_count"] == 1
    assert (result["roles"]["tool_calls_verified"], result["roles"]["submission_verified"]) == (None, True)
    assert {"name": "no_such_tool", "reason": "tool_not_allowed"} in result["rejected_calls"]


def test_shared_token_still_works_but_is_unverified(pack):
    calls = [(None, name, args) for name, args in plan(CODE)["calls"]]
    result, _, seen = play(pack, KEY, [READ, LAST], [*calls, (None, "submit_answer", answer_of(plan(CODE)))])
    assert result["rule_success"] and seen[None] == {t["name"] for t in pack.tools} | {"submit_answer"}
    roles = result["roles"]
    assert (roles["tool_calls_verified"], roles["unverified_tool_calls"], roles["submitted_by"]) == (False, len(calls), None)
    assert roles["submission_verified"] is False
    assert result["trace"]["spans"][0]["attributes"]["agent.role_source"] == "self_reported"


def test_writer_role_keeps_one_approval_and_grades_like_a_single_agent():
    code = next(c for c in WRITES if any(PACK_ACCESS.get(n) == "write" for n, _ in PLANS[c]["calls"]))
    calls = PLANS[code]["calls"]
    writes = {n for n, _ in calls if PACK_ACCESS.get(n) == "write"}
    reads = {n for n, _ in calls if PACK_ACCESS.get(n) == "read"}
    roles = [{"name": "reader", "tools": sorted(reads), "final": False},
             {"name": "writer", "tools": sorted(writes), "final": False}, LAST]
    submit = ("submit_answer", answer_of(PLANS[code]))
    steps = [("reader" if n in reads else "writer", n, a) for n, a in calls]
    result, _, seen = play(PACK, TrialKey("c", code, 1), roles, [*steps, ("reporter", *submit)])
    alone, _ = through_gateway(PACK, code, [*calls, submit])
    assert [result[k] for k in ("rule_success", "failure_reason", "conditions")] == [
        alone[k] for k in ("rule_success", "failure_reason", "conditions")]
    assert CONFIRM in seen["writer"] and CONFIRM not in seen["reader"] and result["roles"]["tool_calls_verified"]
    assert len(result["trace"]["write_intents"]) == len(alone["trace"]["write_intents"]) > 0
    # 조회 역할이 쓰면 가로채기 전에 막혀 쓰기 기록이 없음
    name, args = next(c for c in calls if c[0] in writes)
    blocked, _, _ = play(PACK, TrialKey("c", code, 1), roles, [("reader", name, args)])
    assert blocked["trace"]["write_intents"] == blocked["trace"]["spans"] == [] and blocked["roles"]["violations"][0]["kind"] == "tool_outside_role"


def test_model_calls_are_counted_per_role(pack):
    async def upstream(scope, receive, send):
        from starlette.responses import JSONResponse
        await JSONResponse(chat("보고"))(scope, receive, send)

    async def case():
        relay = ModelRelay("http://upstream/v1", REAL_KEY, "m", price=PRICE, transport=httpx2.ASGITransport(app=upstream))
        gateway = Gateway(pack, 8080, relay)
        async with gateway.open(KEY, timeout_sec=20, roles=[READ, LAST]) as trial:
            trial.start()
            async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=gateway)) as http:
                for headers in ({"Authorization": f"Bearer {trial.role_credentials['reader']}"},
                                {"x-api-key": trial.role_credentials["reporter"]},
                                {"Authorization": f"Bearer {trial.credential}"}):
                    body = {"model": "m", "messages": [{"role": "user", "content": trial.role_credentials["reader"]}]}
                    assert (await http.post(gateway.model_url + "/chat/completions", json=body, headers=headers)).status_code == 200
            secrets = trial.credentials
        return trial.result(relay=relay), secrets

    result, secrets = asyncio.run(case())
    assert [c.get("role") for c in result["model_calls"]] == ["reader", "reporter", None]
    usage = result["roles"]["model_usage"]
    assert {k: v["in_tokens"] for k, v in usage.items()} == {"reader": 100, "reporter": 100, "_unverified": 100}
    assert sum(v["cost_krw"] for v in usage.values()) == pytest.approx(result["cost_krw"])
    assert not any(s in json.dumps(result) for s in secrets)


def with_models(pack, replies, use):
    """use(http, gateway, trial, transport) 로 에이전트 노릇을 하고 (결과, 토큰들)을 돌려줌."""
    queue = list(replies)

    async def upstream(scope, receive, send):
        from starlette.responses import JSONResponse
        reply = queue.pop(0)
        await JSONResponse(reply(secrets) if callable(reply) else reply)(scope, receive, send)

    async def case():
        nonlocal secrets
        relay = ModelRelay("http://upstream/v1", REAL_KEY, "m", price=PRICE, transport=httpx2.ASGITransport(app=upstream))
        gateway = Gateway(pack, 8080, relay)
        async with gateway.open(KEY, timeout_sec=20, roles=[READ, LAST]) as trial:
            secrets = trial.credentials
            trial.start()
            transport = httpx2.ASGITransport(app=gateway)
            async with httpx2.AsyncClient(transport=transport) as http:
                await use(http, gateway, trial, transport)
        return trial.result(relay=relay)

    secrets = ()
    return asyncio.run(case()), secrets


def test_tokens_are_hidden_in_every_part_of_the_result(pack):
    """Codex 12/19: 모델 응답에서 따로 만드는 칸(unsubmitted·outside_tools)에도 토큰이 남지 않아야 함."""
    async def use(http, gateway, trial, _):
        body = {"model": "m", "messages": [], "tools": [{"function": {"name": f"offer_{trial.credential}"}}]}
        headers = {"Authorization": f"Bearer {trial.role_credentials['reporter']}"}
        assert (await http.post(gateway.model_url + "/chat/completions", json=body, headers=headers)).status_code == 200

    result, secrets = with_models(pack, [lambda s: chat(calls=[
        ("submit_answer", json.dumps({"answer": {s[2]: s[1]}})), (f"tool_{s[1]}", "{}")])], use)
    assert not any(s in json.dumps(result) for s in secrets)
    assert result["unsubmitted"]["answer"] == {"[REDACTED]": "[REDACTED]"}
    assert result["outside_tools"] == {"offered": ["offer_[REDACTED]"], "called": ["tool_[REDACTED]"]}


@pytest.mark.parametrize("asks,submits,reason", [
    ("reporter", None, "submission_not_delivered"),       # 제출할 역할의 요청이 관문에 안 옴
    ("reporter", "reader", "submission_not_delivered"),   # 다른 역할의 거절된 제출이 그 사실을 덮지 않음
    ("reader", "reader", "submission_missing"),           # 제출할 수 없는 역할만 시도
    (None, "reader", "submission_missing"),               # 공용 키라 누가 요청했는지 모름. 온 것은 거절된 제출뿐
    (None, None, "submission_not_delivered"),
])
def test_refused_submission_does_not_hide_a_lost_one(pack, asks, submits, reason):
    async def use(http, gateway, trial, transport):
        token = {None: trial.credential, **trial.role_credentials}
        await http.post(gateway.model_url + "/chat/completions", json={"model": "m", "messages": []},
                        headers={"Authorization": f"Bearer {token[asks]}"})
        if submits:
            async with client(gateway, trial, transport, {"Authorization": f"Bearer {token[submits]}"}) as mcp:
                assert (await mcp.call_tool("submit_answer", {"answer": {}})).is_error

    result, _ = with_models(pack, [chat(calls=[("submit_answer", '{"answer":{}}')])], use)
    assert result["failure_reason"] == reason and result["submission_count"] == 0


def test_role_violation_does_not_change_the_grade():
    """Codex 12/19: 거절된 역할 밖 호출이 forbidden·order 를 판정 보류로 바꾸던 문제."""
    code = next(c for c in WRITES if "forbidden" in {x["kind"] for x in PACK.task(c)["conditions"]}
                and {"read", "write"} <= {PACK_ACCESS.get(n) for n, _ in PLANS[c]["calls"]})
    calls = PLANS[code]["calls"]
    read, write = (next(n for n, _ in calls if PACK_ACCESS.get(n) == access) for access in ("read", "write"))
    # order 조건은 dev 문항에 없어 사본에 넣음 (조회 → 쓰기)
    task = {**PACK.task(code), "conditions": [*PACK.task(code)["conditions"], {
        "seq": 99, "kind": "order", "spec": {"schema_version": 1, "before": {"tool": read}, "after": {"tool": write}}}]}
    pack = copy.copy(PACK)
    pack.tasks = {**PACK.tasks, code: task}
    roles = [{"name": "worker", "tools": sorted({n for n, _ in calls if n in PACK_ACCESS}), "final": False}, LAST]
    good = [*(("worker", n, a) for n, a in calls), ("reporter", "submit_answer", answer_of(PLANS[code]))]
    outside = [("reporter", n, a) for n, a in calls if n in PACK_ACCESS]
    clean, _, _ = play(pack, TrialKey("c", code, 1), roles, good)
    noisy, _, _ = play(pack, TrialKey("c", code, 1), roles, [*outside, *good])
    assert clean["conditions"][99] is True and len(noisy["roles"]["violations"]) == len(outside)
    assert [noisy[k] for k in ("rule_success", "failure_reason", "conditions", "undecided")] == [
        clean[k] for k in ("rule_success", "failure_reason", "conditions", "undecided")]


AGENT = """
import json, os, sys, urllib.request
sys.stdin.read()
def call(role, name, args):
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}}
    req = urllib.request.Request(os.environ["SLOTAGENT_MCP_URL"], data=json.dumps(body).encode(), headers={
        "Authorization": "Bearer " + os.environ["MY_" + role], "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-11-25"})
    with urllib.request.urlopen(req, timeout=5) as response:
        assert not json.load(response)["result"].get("isError", False)
for name, args in json.loads(sys.argv[1]):
    call("READER", name, args)
call("REPORTER", "submit_answer", json.loads(sys.argv[2]))
print(os.environ["MY_READER"], file=sys.stderr)
"""


def test_cli_gives_each_role_its_own_token(tmp_path):
    roles, out = tmp_path / "roles.json", tmp_path / "out.jsonl"
    # agent_spec.roles 를 그대로 쓸 수 있음 (다른 칸은 무시)
    roles.write_text(json.dumps([{**READ, "instructions": "조회", "model": None, "entry": True}, LAST]), encoding="utf-8")
    connect.main(["--local-dev", "--candidate", "c", "--task", CODE, "--pack-version", OLD_PACK.name, "--out", str(out),
                  "--roles", str(roles), "--agent-env", "MY_READER={mcp_token_reader}",
                  "--agent-env", "MY_REPORTER={mcp_token_reporter}", "--", sys.executable, "-c", AGENT,
                  json.dumps(plan(CODE)["calls"]), json.dumps(answer_of(plan(CODE)))])
    (row,) = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert row["rule_success"] and row["roles"]["submission_verified"] and row["cli_diagnostics"]["exit_code"] == 0


@pytest.mark.parametrize("roles,message", [
    ([LAST], "2~5개"),
    ({"reader": {}}, "2~5개"),
    ([READ, {**LAST, "name": "reader"}], "겹치거나"),
    ([READ, {**LAST, "name": "Bad Name"}], "모양"),
    ([READ, {**LAST, "final": False}], "final 역할은 하나"),
    ([{**READ, "final": True}, LAST], "final 역할은 하나"),
    ([{**READ, "tools": ["no_such_tool"]}, LAST], "평가 도구에 없습니다: no_such_tool"),
    ([{"name": "reader"}, LAST], "tools 목록"),
])
def test_bad_role_lists_are_refused(pack, roles, message):
    with pytest.raises(ValueError, match=message):
        check_roles(roles, {t["name"] for t in pack.tools})


def test_without_roles_nothing_changes(pack):
    async def case():
        async with Gateway(pack, 8080).open(KEY, timeout_sec=5) as trial:
            trial.start()
        return trial

    trial = asyncio.run(case())
    assert trial.credentials == (trial.credential,) and "roles" not in trial.result()
