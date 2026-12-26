"""① 에이전트 전체 비교(whole_agent)를 워커가 실제로 실행·저장하는지. 가짜 CLI·가짜 모델 업체, 실제 임시 DB. Docker·과금 없음."""

import copy
import json
import sys
from contextlib import contextmanager
from decimal import Decimal
from functools import partial

import httpx2
import psycopg
import pytest
from conftest import load
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from test_eng_whole_agent import CLI as CLI_SPEC
from test_eng_whole_agent import ENGINE, SPEC
from test_eng_worker import dependencies
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.common import contracts
from slotagent.common.hashing import canonical_hash
from slotagent.common.llm import FakeModel, Reply, ToolCall
from slotagent.common.snapshot import SnapshotError, build_config_snapshot, merge_snapshot
from slotagent.engine import eng_agent_push as push
from slotagent.engine import eng_external as external
from slotagent.engine.eng_external import AgentSetups
from slotagent.engine.eng_gateway import GatewayAttempt
from slotagent.engine.eng_model_relay import ModelRelay
from slotagent.engine.loop import Dependencies, RunCancelled
from slotagent.engine.replay import replay_trial
from slotagent.engine.worker import _start_trial, run_trial
from slotagent.grading.eng_pipeline import GradeItem, load_trace, without_reasoning
from slotagent.grading.eng_rules import submitted_seq
from slotagent.grading.pack_judge import judge_messages
from slotagent.workers import eng_serve

SETUP = {"command": ["/agent", "{prompt}"], "env": {"BASE": "{model_url}", "KEY": "{model_key}"}}
CLI = {**CLI_SPEC, "setup_hash": AgentSetups.hash_of(SETUP)}
ANSWER = {"issues": [145, 148]}
TODO = {"name": "todo_write", "description": "할 일 저장", "parameters": {"type": "object"}}
PASS = {"name": "transfer_task", "description": "다른 역할에 넘김", "parameters": {"type": "object"}}
OWN_TOOLS = {"memo_tools": [{**TODO, "basis": "소스를 읽음"}], "handoff_tools": [PASS]}
LIST = ["list_issues", {"owner": "acme", "repo": "ops-service", "state": "open"}]
# 컨테이너 안의 에이전트 대신: 모델 한 번, 조회, 모델 한 번, 제출
AGENT = """
import json, os, sys, urllib.error, urllib.request
steps = json.loads(sys.argv[1])
def post(url, body, token):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Authorization": "Bearer " + token,
        "Content-Type": "application/json", "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-11-25"})
    with urllib.request.urlopen(req, timeout=10) as response:
        return json.load(response)
def mcp(method, params):
    return post(os.environ["SLOTAGENT_MCP_URL"], {"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
                os.environ["SLOTAGENT_MCP_TOKEN"])["result"]
mcp("initialize", {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "fake", "version": "1"}})
for step in steps:
    if step == "model" or step[0] == "model":
        tools = [] if step == "model" else [{"type": "function", "function": t} for t in step[1]]
        try:
            post(os.environ["BASE"] + "/chat/completions", {"model": "gpt-6.2-sol", "messages": [], "tools": tools}, os.environ["KEY"])
        except urllib.error.HTTPError:
            sys.exit(3)
    elif step[0] == "print":
        sys.stdout.buffer.write(step[1].encode())
    elif step == "sleep":
        import time; time.sleep(30)
    else:
        mcp("tools/call", {"name": step[0], "arguments": step[1]})
"""
SOLVE = ["model", LIST, "model", ["submit_answer", {"answer": ANSWER}]]


def reply(*names, usage=True, status=200, note="{}"):
    body = {"model": "gpt-6.2-sol-real", "choices": [{"message": {"content": "", "tool_calls": [
        {"function": {"name": n, "arguments": note}} for n in names]}}]}
    if usage:
        body["usage"] = {"prompt_tokens": 1000, "completion_tokens": 100}
    return httpx2.Response(status, headers={"content-type": "application/json"}, stream=httpx2.ByteStream(json.dumps(body).encode()))


@pytest.fixture
def outside(monkeypatch):
    """격리 컨테이너 대신 이 PC 에서 가짜 CLI 를 띄우고, 업체 응답은 차례로 내줍니다."""
    state = {"steps": SOLVE, "replies": [reply("mcp__slotagent__list_issues"), reply("mcp__slotagent__submit_answer")],
             "clean": True, "image": "sha256:" + "1" * 64, "checked": 0}

    class Box:
        def __init__(self, image, port, files):
            self.image_id, self.evidence = state["image"], {"kind": "container", "image": image}

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def wrap(self, command, names, *, stdin):
            state["command"] = command
            assert command[0] == "/agent" and {"SLOTAGENT_MCP_TOKEN", "BASE", "KEY"} <= set(names)
            return [sys.executable, "-c", AGENT, json.dumps(state["steps"])], "name"

        def remove(self, name):
            pass

    def check(image, files):
        state["checked"] += 1
        return {"image_id": "sha256:" + "1" * 64, "clean": state["clean"]}

    monkeypatch.setattr(external, "AgentContainer", Box)
    monkeypatch.setattr(external, "check_image", check)
    monkeypatch.setattr(external, "ModelRelay", partial(ModelRelay, transport=httpx2.MockTransport(
        lambda request: state["replies"].pop(0))))
    monkeypatch.setenv("OPENAI_API_KEY", "real-upstream-key")
    return state


class Stdio:
    @contextmanager
    def open(self, snap, cancel_signals=(), execution=None):
        yield lambda name, args, seconds: '[{"number":145},{"number":148}]'


def solve(conn, trial, agents=None):
    return run_trial(conn, trial, deps=dependencies(), stdio=Stdio(), agents=agents or AgentSetups([SETUP]))


def saved(conn, trial):
    return conn.execute("""SELECT status,run_outcome,outcome_reason,in_tokens,cost_krw,cost_source,container_used,relay_used,
                           leak_check_clean,wall_sec>=0,api_retries FROM sa_trials WHERE trial_id=%s""", (trial,)).fetchone()


whole = pytest.mark.parametrize("experiment", ["whole_agent"], indirect=True)


@whole
def test_cli_trial_is_saved_like_our_own(experiment, outside):
    conn, ids = experiment
    trial = ids["trials"][1]
    trace = solve(conn, trial).trace
    assert json.loads(trace["final_answer"]) == ANSWER
    assert [(s["kind"], s["name"]) for s in trace["spans"]] == [
        ("llm", "gpt-6.2-sol"), ("tool", "list_issues"), ("llm", "gpt-6.2-sol"), ("plan", "gateway")]
    assert submitted_seq(trace, trace["final_answer"]) == [4]
    # 가격 1원/1k 입력·2원/1k 출력
    assert saved(conn, trial) == ("finished", "completed", None, 2000, Decimal("2.4"), "measured", True, True, True, True, None)
    assert conn.execute("SELECT count(*),sum(cost_krw) FROM sa_cost_ledger WHERE source='trial' AND ref_id=%s",
                        (trial,)).fetchone() == (2, Decimal("2.4"))
    stored = json.dumps(trace)
    assert "real-upstream-key" not in stored and "Bearer" not in stored
    with pytest.raises(ValueError, match="재생할 수 없습니다"):
        replay_trial(conn, trial)


@whole
def test_engine_trial_uses_our_loop_and_records_time(experiment):
    conn, ids = experiment
    trial = ids["trials"][0]
    model = FakeModel([Reply(text="", tool_calls=(), in_tokens=10, out_tokens=1)])
    run_trial(conn, trial, deps=Dependencies(model, lambda *a: "[]"))
    assert len(model.requests) == 1
    row = saved(conn, trial)
    assert row[5:10] == ("measured", None, None, None, True)


@whole
def test_unknown_usage_leaves_cost_empty(experiment, outside):
    conn, ids = experiment
    outside["replies"][1] = reply("submit_answer", usage=False)
    outside["clean"] = False
    solve(conn, ids["trials"][1])
    assert saved(conn, ids["trials"][1])[3:9] == (None, None, "none", True, True, False)
    # 아는 호출의 비용은 예산 계산에 남음
    assert conn.execute("SELECT count(*) FROM sa_cost_ledger WHERE ref_id=%s", (ids["trials"][1],)).fetchone() == (1,)


@whole
@pytest.mark.parametrize("change, expected", [
    ({"replies": [reply("web_search"), reply("submit_answer")]}, ("agent_error", "agent_invalid_tool_call")),
    ({"replies": [reply(status=429)], "steps": ["model"]}, ("agent_error", "llm_api_429")),
    ({"replies": [reply(status=503)], "steps": ["model"]}, ("env_error", "env_llm_api_5xx")),
    ({"replies": [reply(status=400)], "steps": ["model"]}, ("agent_error", "agent_crash")),
])
def test_failures_have_a_reason(experiment, outside, change, expected):
    conn, ids = experiment
    outside.update(change)
    solve(conn, ids["trials"][1])
    row = saved(conn, ids["trials"][1])
    assert row[0] == "error" and row[2] == expected[1]


with_memo = pytest.mark.parametrize("experiment", ["whole_agent_memo"], indirect=True)


def memo_trial(experiment, outside, *called, offered=(TODO, PASS), **change):
    conn, ids = experiment
    outside.update(steps=[["model", list(offered)], LIST, "model", ["submit_answer", {"answer": ANSWER}]],
                   replies=[reply(*called, note='{"todos": ["승인받음"]}'), reply("submit_answer")], **change)
    trial = ids["trials"][1]
    return conn, trial, solve(conn, trial).trace, saved(conn, trial)


@with_memo
def test_confirmed_own_tools_pass_and_the_judge_never_sees_the_memo(experiment, outside):
    conn, trial, trace, row = memo_trial(experiment, outside, "todo_write", "list_issues", "todo_write", "transfer_task")
    assert row[:3] == ("finished", "completed", None)
    gate = trace["spans"][-1]["attributes"]
    assert gate["gateway.memo_calls"] == {"todo_write": 2} and gate["gateway.outside_tools"] == []
    with conn.cursor(row_factory=dict_row) as cur:
        stored = load_trace(conn, cur.execute("SELECT * FROM sa_trials WHERE trial_id=%s", (trial,)).fetchone())
    assert "todo_write" in json.dumps(stored)   # 원본에는 남음
    seen = without_reasoning(stored)
    item = GradeItem(0, trial, "문항", seen, "completed", (), False, False, "m", {"rubric_version": "rc-1.15"})
    for question in ("plan_steps", "result_class", "grounded"):
        text = judge_messages(item, question, [])[1]["content"]
        assert "todo_write" not in text and "memo_calls" not in text, question
    assert [c["function"]["name"] for c in seen["spans"][0]["attributes"]["tool_calls"]] == ["list_issues", "transfer_task"]


@with_memo
def test_memo_usage_reaches_persisted_unified_report(experiment, outside):
    from test_eng_completion import grading

    from slotagent.reports import build, pdf
    from slotagent.stats.analyze import analyze

    conn, ids = experiment
    model = FakeModel([
        Reply(tool_calls=(ToolCall("read", LIST[0], json.dumps(LIST[1])),), in_tokens=100, out_tokens=10),
        Reply(tool_calls=(ToolCall("submit", "submit_answer", json.dumps({"answer": ANSWER})),),
              in_tokens=100, out_tokens=10),
    ])
    baseline = run_trial(conn, ids["trials"][0], deps=Dependencies(model, lambda *a: "[]"), stdio=Stdio())
    assert baseline.outcome == "completed"
    _, trial, trace, row = memo_trial(experiment, outside, "todo_write", "list_issues", "todo_write", "transfer_task")
    assert row[:3] == ("finished", "completed", None)
    assert trace["spans"][-1]["attributes"]["gateway.memo_calls"] == {"todo_write": 2}
    gr = grading(conn, ids)
    assert conn.execute("SELECT grade_status FROM sa_trial_grades WHERE grading_run_id=%s AND trial_id=%s",
                        (gr, trial)).fetchone() == ("graded",)
    analysis_id = analyze(conn, gr)
    content = build(conn, analysis_id, "unified")
    assert "B · 메모 도구 사용 2회 (채점 완료 시행 기록 기준)" in content["premises"]
    assert not any(line.startswith("A · 메모 도구 사용") for line in content["premises"])
    report_id, saved_content = conn.execute("SELECT report_id, content FROM sa_reports WHERE analysis_id=%s AND kind='unified'",
                                            (analysis_id,)).fetchone()
    assert saved_content == content
    assert pdf.render_report_pdf({"report_id": report_id, "experiment_id": ids["experiment"], "content": content}).startswith(b"%PDF-")


@with_memo
@pytest.mark.parametrize("change", [
    {"offered": []}, {"offered": [{**TODO, "description": "할 일 저장, 파일도 읽음"}, PASS]},
    {"offered": [TODO, {**PASS, "parameters": {}}]}, {"clean": False}, {"called": ["todo_write", "read_file"]}])
def test_own_tools_that_differ_from_the_registration_fail(experiment, outside, change):
    called = change.get("called", ["todo_write", "transfer_task"])
    row = memo_trial(experiment, outside, *called, **{k: v for k, v in change.items() if k != "called"})[-1]
    assert row[:3] == ("error", "agent_error", "agent_invalid_tool_call")


@whole
def test_budget_stops_the_next_model_call(experiment, outside):
    conn, ids = experiment
    conn.execute("INSERT INTO sa_cost_ledger(source,experiment_id,model,in_tokens,out_tokens,cost_krw) "
                 "VALUES ('trial',%s,'fake',0,0,99)", (ids["experiment"],))   # 예산 100, 호출 하나 1.2
    with pytest.raises(RunCancelled, match="예산"):
        solve(conn, ids["trials"][1])
    assert len(outside["replies"]) == 1   # 두 번째 호출은 업체로 안 감
    assert conn.execute("SELECT status FROM sa_trials WHERE trial_id=%s", (ids["trials"][1],)).fetchone() == ("cancelled",)


@whole
def test_unknown_usage_still_counts_toward_the_budget(experiment, outside):
    """사용량을 안 주는 업체·에이전트라도 예산을 넘겨 계속 부르지 못함. 어림값은 비용으로 저장하지 않음."""
    conn, ids = experiment
    outside.update(steps=["model"] * 4, replies=[*(reply(usage=False) for _ in range(3)), reply(status=503)])
    solve(conn, ids["trials"][1])   # 호출마다 출력 8000토큰 = 16원 어림
    attrs = conn.execute("SELECT attributes FROM sa_spans WHERE trial_id=%s AND name='gateway'", (ids["trials"][1],)).fetchone()[0]
    assert 48 < float(attrs["gateway.unmeasured_krw"]) < 49
    assert saved(conn, ids["trials"][1])[4:6] == (None, "none")
    assert conn.execute("SELECT count(*) FROM sa_cost_ledger WHERE experiment_id=%s", (ids["experiment"],)).fetchone() == (0,)
    outside.update(steps=["model"] * 5, replies=[reply(usage=False) for _ in range(5)])
    again = conn.execute("SELECT max(trial_id) FROM sa_trials WHERE experiment_id=%s AND run_no=2", (ids["experiment"],)).fetchone()[0]   # 환경 오류 재실행
    with pytest.raises(RunCancelled, match="예산"):
        solve(conn, again)
    assert len(outside["replies"]) == 1   # 48 + 16x4 > 100 에서 멈춤
    assert conn.execute("SELECT status,stop_reason FROM sa_experiments WHERE experiment_id=%s", (ids["experiment"],)).fetchone() == ("stopped", "budget")


@whole
def test_model_calls_share_the_engine_step_limit(experiment, outside):
    conn, ids = experiment
    limit = conn.execute("SELECT (config_snapshot->'runtime'->>'max_steps')::int FROM sa_experiment_candidates WHERE experiment_id=%s LIMIT 1",
                         (ids["experiment"],)).fetchone()[0]
    outside.update(steps=["model"] * (limit + 2), replies=[reply() for _ in range(limit + 2)])
    solve(conn, ids["trials"][1])
    assert len(outside["replies"]) == 2 and saved(conn, ids["trials"][1])[2] == "agent_max_steps"


@whole
@pytest.mark.parametrize("over, reason", [(0, None), (1, "agent_max_steps"), (2, "agent_max_steps")])
def test_tool_calls_count_as_steps_like_our_engine(experiment, outside, over, reason):
    """모델 1 + 조회 n + 모델 1. 같은 순서를 두 실행 방식으로 돌려 멈추는 곳이 같은지 봅니다. 제출은 단계를 안 씁니다."""
    conn, ids = experiment
    limit = conn.execute("SELECT (config_snapshot->'runtime'->>'max_steps')::int FROM sa_experiment_candidates WHERE experiment_id=%s LIMIT 1",
                         (ids["experiment"],)).fetchone()[0]
    reads = limit - 2 + over
    outside.update(steps=["model", *[LIST] * reads, "model", SOLVE[-1]],
                   replies=[reply(*["list_issues"] * reads), reply("submit_answer")])
    model = FakeModel([Reply(tool_calls=tuple(ToolCall(str(n), LIST[0], json.dumps(LIST[1])) for n in range(reads))),
                       Reply(tool_calls=(ToolCall("s", "submit_answer", json.dumps({"answer": ANSWER})),))])
    ours = run_trial(conn, ids["trials"][0], deps=Dependencies(model, lambda *a: "[]"), stdio=Stdio()).trace
    theirs = solve(conn, ids["trials"][1]).trace
    for trial, trace in zip(ids["trials"], (ours, theirs), strict=True):
        assert saved(conn, trial)[2] == reason
        assert sum(s["kind"] == "tool" for s in trace["spans"]) == min(reads, limit - 1)   # 한도를 넘긴 조회는 실행하지 않음
        assert sum(s["kind"] == "llm" for s in trace["spans"]) == (1 if reason else 2)


@whole
def test_time_limit_ends_the_cli(experiment, outside, monkeypatch):
    conn, ids = experiment
    start = GatewayAttempt.start

    def short(self):
        self.timeout_sec = 2.0
        start(self)

    monkeypatch.setattr(GatewayAttempt, "start", short)
    outside["steps"] = [LIST, "sleep"]
    solve(conn, ids["trials"][1])
    assert saved(conn, ids["trials"][1])[2] == "timeout_wall_clock"


@whole
def test_worker_leaves_trials_it_has_no_setup_for(experiment, outside, caplog):
    conn, ids = experiment

    def connect():
        return psycopg.connect(conn.info.dsn, password=conn.info.password, autocommit=True)

    conn.execute("UPDATE sa_jobs SET status='done' WHERE kind='run_trial' AND payload->>'trial_id'<>ALL(%s)", ([str(t) for t in ids["trials"]],))
    for trial in ids["trials"]:
        conn.execute("INSERT INTO sa_jobs(kind,payload) VALUES ('run_trial',%s)",
                     (Jsonb({"schema_version": 1, "kind": "run_trial", "trial_id": trial}),))
    model = FakeModel([Reply(text="", in_tokens=1, out_tokens=1)])
    eng_serve.serve(connect, "no-setup", deps=Dependencies(model, lambda *a: "[]"), stdio=Stdio(), drain=True)
    assert "풀이 1개" in caplog.text
    status = "SELECT status FROM sa_jobs WHERE kind='run_trial' AND payload->>'trial_id'=%s ORDER BY job_id DESC LIMIT 1"
    assert conn.execute(status, (str(ids["trials"][1]),)).fetchone() == ("queued",)
    assert eng_serve.serve(connect, "with-setup", deps=dependencies(), stdio=Stdio(), drain=True, agents=AgentSetups([SETUP])) == 1
    assert saved(conn, ids["trials"][1])[0] == "finished"


def test_missing_setup_file_is_only_skipped(tmp_path):
    file = tmp_path / "a.yaml"
    file.write_text("x", encoding="utf-8")
    setups = AgentSetups([{**SETUP, "files": [str(file)]}, SETUP])
    assert len(setups.hashes()) == 2
    file.unlink()
    assert setups.hashes() == [CLI["setup_hash"]]


@whole
def test_stopping_the_experiment_ends_the_running_cli(experiment, outside, monkeypatch):
    conn, ids = experiment
    outside["steps"] = [LIST, "sleep"]
    monkeypatch.setattr(push, "_CANCEL_POLL_SEC", 0.2)

    class Stopping(Stdio):
        @contextmanager
        def open(self, snap, cancel_signals=(), execution=None):
            def call(*_):
                with psycopg.connect(conn.info.dsn, password=conn.info.password, autocommit=True) as other:
                    other.execute("UPDATE sa_experiments SET status='stopped',stop_reason='user' WHERE experiment_id=%s", (ids["experiment"],))
                return "[]"
            yield call

    with pytest.raises(RunCancelled):
        run_trial(conn, ids["trials"][1], deps=dependencies(), stdio=Stopping(), agents=AgentSetups([SETUP]))


@whole
def test_cli_trial_is_refused_before_it_runs(experiment, outside, monkeypatch):
    conn, ids = experiment
    trial = ids["trials"][1]
    with pytest.raises(ValueError, match="--agents"):
        run_trial(conn, trial, deps=dependencies(), stdio=Stdio())
    with pytest.raises(ValueError, match="setup_hash"):
        solve(conn, trial, AgentSetups([{**SETUP, "command": ["/agent", "--changed", "{prompt}"]}]))
    outside["image"] = "sha256:" + "2" * 64
    with pytest.raises(ValueError, match="다릅니다"):
        solve(conn, trial)
    monkeypatch.delenv("OPENAI_API_KEY")
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        solve(conn, trial)
    assert len(outside["replies"]) == 2
    # 거절돼도 풀이는 다시 할 수 있게 돌아감
    assert conn.execute("SELECT status FROM sa_trials WHERE trial_id=%s", (trial,)).fetchone() == ("pending",)


@whole
def test_whole_agent_never_goes_to_a_runner(experiment):
    conn, ids = experiment
    for trial in ids["trials"]:
        conn.execute("UPDATE sa_trials SET record_source='runner' WHERE trial_id=%s", (trial,))
        with pytest.raises(ValueError, match="러너로 실행하지"):
            _start_trial(conn, trial, None, None, source="runner")


@pytest.mark.parametrize("value", [True, False, None])
def test_invalid_call_feedback_follows_the_snapshot(value):
    runtime = {} if value is None else {"clarify_invalid_calls": value}
    row = dict.fromkeys(("task_code", "prompt", "confirmation", "write_scenario"))
    assert external._TrialPack({"tools": [], "runtime": runtime}, row, None).clarify_invalid_calls is bool(value)


def test_image_is_checked_once_per_setup(outside):
    setups = AgentSetups([SETUP])
    for _ in range(3):
        setups.leak_check("sha256:" + "a" * 64, CLI["setup_hash"], [])
    setups.leak_check("sha256:" + "b" * 64, CLI["setup_hash"], [])
    assert outside["checked"] == 2


def test_setup_hash_follows_command_names_and_file_contents(tmp_path):
    file = tmp_path / "agent.yaml"
    file.write_text("one", encoding="utf-8")
    item = {**SETUP, "files": [str(file)]}
    setups, before = AgentSetups([item]), AgentSetups.hash_of(item)
    assert setups.find(before) is item
    assert AgentSetups.hash_of({**item, "upstream": "https://proxy.example"}) == before
    file.write_text("two", encoding="utf-8")
    with pytest.raises(ValueError, match="setup_hash"):
        setups.find(before)
    for bad in ({**SETUP, "env": {"MODE": "fast"}}, {**SETUP, "env": {"PATH": "{mcp_url}"}}, {**SETUP, "token": "x"},
                {**SETUP, "upstream": "http://plain.example"}, {**SETUP, "upstream": {"openai": "http://plain.example"}},
                {**SETUP, "upstream": {"unknown": "https://x.example"}}, {**SETUP, "command": ["sh", "-c", "x"]}, {"env": {}}):
        with pytest.raises(ValueError):
            AgentSetups([bad])


@pytest.mark.parametrize("change", [{"model_access": "direct"}, {"image_digest": None, "network": "open"}, {"network": "open"},
                                    {"models": []}, {"models": [*CLI["models"], {**CLI["models"][0], "provider": "deepseek"}]}])
def test_only_isolated_agents_with_distinct_models_run(change):
    with pytest.raises(ValueError):
        external.check_runnable({**CLI, **change})


def rows(comp, **version):
    base = load("slot_and_candidates.json")
    av = {**load("agent_version.json"), **version}
    av["spec"] = copy.deepcopy(av["spec"])
    av["spec"]["runtime"]["answer_tool"] = True
    return av, {**base["slot"], "service": None, "access": None}, {
        **base["candidates"][1], "component_kind": "whole_agent", "component_spec": comp, "spec_hash": canonical_hash(comp)}


def test_snapshot_swaps_the_agent_and_keeps_the_tools():
    av, slot, candidate = rows({**ENGINE, "agent_version_id": 7})
    tool = SPEC["tools"][0]["name"]
    other = {"id": 7, "model_provider": "anthropic", "model": "m-other", "temperature": 0.5, "instructions": "다른 지시문",
             "spec": {**SPEC, "tools": SPEC["tools"][:1], "routing": {"kind": "sequence"},
                      "roles": [{"name": "a", "instructions": "", "model": None, "tools": [tool], "entry": True, "final": False},
                                {"name": "b", "instructions": "", "model": None, "tools": [], "entry": False, "final": True}]}}
    snap = merge_snapshot(av, slot, candidate, other)
    assert snap["model"] == {"provider": "anthropic", "name": "m-other", "temperature": 0.5}
    assert snap["instructions"] == "다른 지시문" and [r["name"] for r in snap["roles"]] == ["a", "b"]
    assert len(snap["tools"]) == len(av["spec"]["tools"])   # 평가 조건은 자리의 것
    assert snap["whole_agent"] == {"run_by": "engine", "agent_version_id": 7}
    with pytest.raises(SnapshotError, match="찾을 수 없습니다"):
        merge_snapshot(av, slot, candidate)

    cli = merge_snapshot(*rows(CLI))
    contracts.validate("config_snapshot", cli)
    assert not {"model", "instructions", "roles", "routing"} & set(cli) and cli["whole_agent"]["run_by"] == "cli"


def test_snapshot_refuses_runner_and_missing_answer_tool():
    with pytest.raises(SnapshotError, match="러너"):
        merge_snapshot(*rows(ENGINE, connection_type="runner"))
    av, slot, candidate = rows(ENGINE)
    del av["spec"]["runtime"]["answer_tool"]
    with pytest.raises(SnapshotError, match="answer_tool"):
        merge_snapshot(av, slot, candidate)


@whole
def test_another_agent_is_read_only_while_it_is_shared(experiment):
    conn, _ = experiment

    def one(query, *values):
        return conn.execute(query, values).fetchone()[0]

    slot = one("SELECT slot_id FROM sa_slots WHERE service IS NULL ORDER BY slot_id DESC LIMIT 1")
    stranger = one("INSERT INTO sa_users(email,name) VALUES (gen_random_uuid()||'@example.test','남') RETURNING user_id")
    agent = one("INSERT INTO sa_agents(owner_id,name) VALUES (%s,'남의 것') RETURNING agent_id", stranger)
    version = one("""INSERT INTO sa_agent_versions(agent_id,version_no,connection_type,control_level,model_provider,model,instructions,spec,spec_hash)
                     VALUES (%s,1,'spec_upload','C2','openai','m-shared','남의 지시문',%s,'h') RETURNING agent_version_id""", agent, Jsonb(SPEC))
    comp = {**ENGINE, "agent_version_id": version}
    candidate = one("""INSERT INTO sa_candidates(slot_id,label,name,component_kind,component_spec,spec_hash,is_baseline)
                       VALUES (%s,'C','C','whole_agent',%s,%s,false) RETURNING candidate_id""", slot, Jsonb(comp), canonical_hash(comp))
    with pytest.raises(SnapshotError, match="찾을 수 없습니다"):
        build_config_snapshot(conn, candidate)
    conn.execute("INSERT INTO sa_agent_version_shares(agent_version_id,document_version) VALUES (%s,'v1')", (version,))
    assert build_config_snapshot(conn, candidate)[0]["model"]["name"] == "m-shared"
    conn.execute("UPDATE sa_agent_version_shares SET revoked_at=now() WHERE agent_version_id=%s", (version,))
    with pytest.raises(SnapshotError, match="찾을 수 없습니다"):
        build_config_snapshot(conn, candidate)


def test_strict_setup_changes_the_hash_only_when_on():
    assert AgentSetups.hash_of({**SETUP, "strict_tools": False}) == CLI["setup_hash"]
    assert AgentSetups.hash_of({**SETUP, "strict_tools": True}) != CLI["setup_hash"]
    with pytest.raises(ValueError, match="strict_tools"):
        AgentSetups([{**SETUP, "strict_tools": "yes"}])


@whole
def test_strict_setup_shows_strict_tools_and_grades_the_original_answer(experiment, outside, monkeypatch):
    """Docker Agent + OpenAI(Responses strict): 모양을 정하지 않은 answer 객체는 JSON 글로 받고 원래 모양으로 되돌려 채점."""
    conn, ids = experiment
    strict = {**SETUP, "strict_tools": True}
    monkeypatch.setattr(AgentSetups, "find", lambda self, setup_hash: strict)   # 등록 해시 대조는 위 시험에서 봄
    outside["steps"] = ["model", LIST, "model", ["submit_answer", {"answer": json.dumps(ANSWER)}]]
    solve(conn, ids["trials"][1], AgentSetups([strict]))
    assert saved(conn, ids["trials"][1])[:2] == ("finished", "completed")
    answer = conn.execute("SELECT final_answer FROM sa_trials WHERE trial_id=%s", (ids["trials"][1],)).fetchone()[0]
    assert (json.loads(answer) if isinstance(answer, str) else answer) == ANSWER
    attrs = json.dumps([r[0] for r in conn.execute("SELECT attributes FROM sa_spans WHERE trial_id=%s", (ids["trials"][1],))])
    assert '"gateway.strict_tools": true' in attrs


def test_text_answer_setup_changes_the_hash_only_when_on():
    assert AgentSetups.hash_of({**SETUP, "text_answer": False}) == CLI["setup_hash"]
    assert AgentSetups.hash_of({**SETUP, "text_answer": True}) != CLI["setup_hash"]
    with pytest.raises(ValueError, match="text_answer"):
        AgentSetups([{**SETUP, "text_answer": 1}])


@whole
@pytest.mark.parametrize("on, printed, answered", [
    (True, "풀이 끝\n" + json.dumps(ANSWER), True), (True, "145번과 148번입니다.", False), (False, json.dumps(ANSWER), False)])
def test_printed_answer_is_saved_and_counts_as_a_submission(experiment, outside, monkeypatch, on, printed, answered):
    conn, ids = experiment
    setup = {**SETUP, "text_answer": on}
    monkeypatch.setattr(AgentSetups, "find", lambda self, setup_hash: setup)
    outside["steps"] = ["model", LIST, "model", ["print", printed]]
    outside["replies"][1] = reply()
    trace = solve(conn, ids["trials"][1], AgentSetups([setup])).trace
    assert (json.loads(trace["final_answer"]) if trace["final_answer"] else None) == (ANSWER if answered else None)
    assert ("【제출 방법】" in outside["command"][1]) == on
    if answered:   # 채점은 관문이 받은 제출만 인정함
        assert submitted_seq(trace, trace["final_answer"]) == [4]
    mark = trace["spans"][-1]["attributes"]
    assert mark.get("gateway.text_answer", "off") == ("stdout" if answered else None if on else "off")
