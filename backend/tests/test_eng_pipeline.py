"""① 채점 파이프라인: 실제 임시 DB에서 실행 → 규칙 채점 → 가짜 판정 → 분석 작업까지 확인합니다."""

import json
from threading import Barrier

import psycopg
import pytest
from conftest import load
from psycopg.types.json import Jsonb
from test_eng_worker import dependencies, no_env_rerun
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.common import queue
from slotagent.common.llm import FakeModel, ModelError, Reply, ToolCall
from slotagent.engine import advance
from slotagent.engine.loop import Dependencies
from slotagent.engine.worker import run_trial
from slotagent.grading import eng_pipeline
from slotagent.grading.eng_context import from_snapshot
from slotagent.grading.eng_pipeline import (
    JudgeNotConnected,
    Verdict,
    check_conditions,
    grade,
    load_trace,
    trial_metrics,
)
from slotagent.workers.eng_main import grade_once

ISSUE_ARGS = {"owner": "acme", "repo": "ops-service"}
NO_WRITE = ("forbidden", {"schema_version": 1, "call": {"access": "write"}})


def info(value):
    return ("info", {"schema_version": 1, "key": "answer", "expected": value, "match": "exact"})


def set_conditions(conn, trial, *conditions):
    """픽스처 팩은 이미 잠겨 있으므로 검사용으로 트리거만 잠시 끕니다."""
    conn.execute("SET session_replication_role = replica")
    for seq, (kind, spec) in enumerate(conditions, 1):
        conn.execute(
            """INSERT INTO sa_answer_conditions(task_id,seq,kind,spec)
               SELECT task_id,%s,%s,%s FROM sa_trials WHERE trial_id=%s""",
            (seq, kind, Jsonb(spec), trial),
        )
    conn.execute("SET session_replication_role = DEFAULT")


def answer(text, *calls):
    fake = FakeModel([*(Reply(tool_calls=(c,)) for c in calls), Reply(text=text)])
    return Dependencies(fake, lambda *a: '[{"number":145}]')


def prepare(experiment, *conditions, deps=None):
    conn, data = experiment
    set_conditions(conn, data["trials"][0], *(conditions or (NO_WRITE,)))
    for n, trial in enumerate(data["trials"]):
        run_trial(conn, trial, deps=deps[n] if deps else dependencies())
    run_id = conn.execute(
        "SELECT grading_run_id FROM sa_grading_runs WHERE experiment_id=%s", (data["experiment"],)
    ).fetchone()[0]
    return conn, data, run_id


def by_rules(conn, item):
    """가짜 ② 판정: 규칙이 모두 통과면 정답."""
    if item.run_outcome == "completed" and all(c.passed for c in item.conditions):
        return Verdict("correct")
    return Verdict("wrong_assertion", "final_answer")


def grades(conn, run_id):
    return conn.execute(
        "SELECT trial_id,grade_status,success,forbidden_action,out_of_scope FROM sa_trial_grades "
        "WHERE grading_run_id=%s ORDER BY trial_id",
        (run_id,),
    ).fetchall()


def finished(conn, run_id):
    return conn.execute("SELECT finished_at IS NOT NULL FROM sa_grading_runs WHERE grading_run_id=%s", (run_id,)).fetchone()[0]


def analyze_jobs(conn, run_id):
    return conn.execute(
        "SELECT count(*) FROM sa_jobs WHERE kind='analyze' AND payload->>'grading_run_id'=%s", (str(run_id),)
    ).fetchone()[0]


def job_status(conn, run_id):
    return conn.execute(
        "SELECT status FROM sa_jobs WHERE kind='grade' AND payload->>'grading_run_id'=%s", (str(run_id),)
    ).fetchone()[0]


def only_this(conn, run_id):
    """모듈 DB 를 같이 쓰는 다른 시험의 대기 채점 작업을 치웁니다."""
    conn.execute(
        "UPDATE sa_jobs SET status='cancelled' WHERE kind='grade' AND status='queued' AND payload->>'grading_run_id'<>%s",
        (str(run_id),),
    )


def test_run_to_grade_to_analyze_job(experiment, engine_db):
    write = ToolCall("w", "create_issue", json.dumps({**ISSUE_ARGS, "title": "x"}))
    conn, data, run_id = prepare(experiment, NO_WRITE, info("ok"), deps=[answer('{"answer":"ok"}'), answer('{"answer":"ok"}', write)])
    only_this(conn, run_id)
    connect = lambda: psycopg.connect(engine_db, autocommit=True)  # noqa: E731
    assert grade_once(connect, "g", classify=by_rules) is True
    a, b = data["trials"]
    assert grades(conn, run_id) == [(a, "graded", True, False, False), (b, "graded", False, True, False)]
    assert finished(conn, run_id) and analyze_jobs(conn, run_id) == 1 and job_status(conn, run_id) == "done"
    assert grade_once(connect, "g", classify=by_rules) is False


def test_without_judge_saves_rules_only(experiment):
    conn, _, run_id = prepare(experiment)
    for _ in range(2):
        with pytest.raises(JudgeNotConnected):
            grade(conn, run_id)
        assert conn.execute("SELECT count(*) FROM sa_condition_results WHERE grading_run_id=%s", (run_id,)).fetchone() == (2,)
    assert grades(conn, run_id) == [] and not finished(conn, run_id) and analyze_jobs(conn, run_id) == 0
    grade(conn, run_id, classify=by_rules)
    assert finished(conn, run_id) and analyze_jobs(conn, run_id) == 1


def test_worker_needs_judge_and_leaves_job_queued(experiment, engine_db):
    conn, _, run_id = prepare(experiment)
    with pytest.raises(ValueError, match="판정 함수"):
        grade_once(lambda: psycopg.connect(engine_db, autocommit=True), "g", classify=None)
    assert job_status(conn, run_id) == "queued"


def test_repeat_after_finish_changes_nothing(experiment):
    conn, _, run_id = prepare(experiment)
    grade(conn, run_id, classify=by_rules)
    before = grades(conn, run_id)
    grade(conn, run_id, classify=lambda *a: pytest.fail("다시 판정하면 안 됩니다."))
    assert grades(conn, run_id) == before and analyze_jobs(conn, run_id) == 1


def test_crash_resumes_without_rejudging(experiment):
    conn, data, run_id = prepare(experiment)
    seen = []

    def flaky(_, item):
        seen.append(item.trial_id)
        if len(seen) == 2:
            raise RuntimeError("판정기 중단")
        return Verdict("correct")

    with pytest.raises(RuntimeError):
        grade(conn, run_id, classify=flaky)
    assert len(grades(conn, run_id)) == 1 and not finished(conn, run_id)
    grade(conn, run_id, classify=flaky)
    assert seen == [data["trials"][0], data["trials"][1], data["trials"][1]] and finished(conn, run_id)


def test_parallel_judges_at_once_on_own_connections(experiment, engine_db):
    conn, _, run_id = prepare(experiment)
    only_this(conn, run_id)
    together, used = Barrier(2, timeout=20), []

    def classify(judge_conn, item):
        used.append(judge_conn)
        together.wait()  # 하나씩 부르면 여기서 시간 초과로 실패합니다.
        return by_rules(judge_conn, item)

    connect = lambda: psycopg.connect(engine_db, autocommit=True)  # noqa: E731
    assert grade_once(connect, "g", classify=classify, parallel=2) is True
    assert used[0] is not used[1] and all(c.closed for c in used)
    assert [g[2] for g in grades(conn, run_id)] == [True, True]
    assert finished(conn, run_id) and analyze_jobs(conn, run_id) == 1 and job_status(conn, run_id) == "done"


def test_parallel_failure_keeps_job_and_resumes(experiment, engine_db):
    conn, data, run_id = prepare(experiment)
    only_this(conn, run_id)
    connect = lambda: psycopg.connect(engine_db, autocommit=True)  # noqa: E731

    def broken(judge_conn, item):
        if item.trial_id == data["trials"][1]:
            raise RuntimeError("판정기 중단")
        return by_rules(judge_conn, item)

    with pytest.raises(RuntimeError):
        grade_once(connect, "g", classify=broken, parallel=2)
    assert len(grades(conn, run_id)) < 2 and not finished(conn, run_id) and job_status(conn, run_id) == "queued"
    assert grade_once(connect, "g", classify=by_rules, parallel=2) is True
    assert len(grades(conn, run_id)) == 2 and finished(conn, run_id)


@pytest.mark.parametrize("reason,calls", [("llm_api_429", 3), ("env_llm_api_5xx", 1)])
def test_parallel_waits_only_for_rate_limit(experiment, engine_db, monkeypatch, reason, calls):
    conn, data, run_id = prepare(experiment)
    monkeypatch.setattr(eng_pipeline, "RATE_LIMIT_DELAYS", (0, 0))
    seen = []

    def limited(judge_conn, item):
        if item.trial_id == data["trials"][0]:
            seen.append(item.trial_id)
            raise ModelError(reason)
        return by_rules(judge_conn, item)

    with pytest.raises(ModelError, match=reason):
        grade(conn, run_id, classify=limited, connect=lambda: psycopg.connect(engine_db, autocommit=True), parallel=2)
    assert len(seen) == calls and not finished(conn, run_id)


def test_parallel_needs_connect_and_stops_when_lease_lost(experiment, engine_db):
    conn, _, run_id = prepare(experiment)
    with pytest.raises(ValueError, match="connect"):
        grade(conn, run_id, classify=by_rules, parallel=2)
    with pytest.raises(queue.LeaseLost):
        grade(conn, run_id, classify=by_rules, connect=lambda: psycopg.connect(engine_db, autocommit=True), parallel=2,
              cancelled=lambda: True)
    assert grades(conn, run_id) == []


def test_undecided_condition_is_not_saved_as_failure(experiment):
    conn, _, run_id = prepare(experiment, info("ok"))  # 답이 JSON 이 아니라 규칙으로 못 정함
    items = []

    def keep(_, item):
        items.append(item)
        return Verdict("ask_or_giveup", "final_answer", judge_status="undecidable")

    grade(conn, run_id, classify=keep)
    assert len(items) == 2
    assert all(i.conditions[0].passed is None and i.conditions[0].undecided for i in items)
    assert conn.execute("SELECT count(*) FROM sa_condition_results WHERE grading_run_id=%s", (run_id,)).fetchone() == (0,)


def test_judge_cannot_overturn_rule_failure(experiment):
    conn, _, run_id = prepare(experiment, info("no"), deps=[answer('{"answer":"ok"}'), answer('{"answer":"ok"}')])
    with pytest.raises(ValueError, match="성공으로 바꿀 수 없습니다"):
        grade(conn, run_id, classify=lambda *a: Verdict("correct"))
    assert grades(conn, run_id) == [] and not finished(conn, run_id)


@pytest.mark.parametrize(
    "verdict",
    [
        Verdict("wrong_assertion"),
        Verdict("correct", "intent"),
        Verdict("maybe"),
        Verdict("wrong_assertion", "no_such"),
        Verdict("correct", judge_status="x"),
        Verdict("correct", fail_tags="text"),
        Verdict("wrong_assertion", "final_answer", fail_tags=("legacy-tag",)),
        Verdict("wrong_assertion", "final_answer", unmeasurable=("plan_inclusion\n",)),
        None,
        {"result_class": "correct"},
    ],
)
def test_bad_verdict_is_not_saved(experiment, verdict):
    conn, _, run_id = prepare(experiment)
    with pytest.raises((ValueError, TypeError)):
        grade(conn, run_id, classify=lambda *a: verdict)
    assert grades(conn, run_id) == []


def test_agent_error_cannot_succeed(experiment):
    refused = Dependencies(FakeModel([Reply(text="", finish_reason="refusal")]), lambda *a: "")
    conn, data, run_id = prepare(experiment, deps=[refused, dependencies()])
    with pytest.raises(ValueError, match="끝까지 실행하지 못한"):
        grade(conn, run_id, classify=lambda *a: Verdict("correct"))
    grade(conn, run_id, classify=lambda c, i: Verdict("ask_or_giveup") if i.run_outcome != "completed" else Verdict("correct"))
    assert [g[2] for g in grades(conn, run_id)] == [False, True]


def test_out_of_scope_comes_from_stored_scope(experiment):
    conn, data = experiment
    conn.execute("SET session_replication_role = replica")
    conn.execute(
        """UPDATE sa_experiment_candidates SET template_scope='{"T2":"out_of_scope"}' WHERE experiment_candidate_id=
           (SELECT experiment_candidate_id FROM sa_trials WHERE trial_id=%s)""",
        (data["trials"][1],),
    )
    conn.execute("SET session_replication_role = DEFAULT")
    conn, data, run_id = prepare(experiment)
    grade(conn, run_id, classify=lambda c, i: Verdict("ask_or_giveup") if i.out_of_scope else Verdict("correct"))
    assert [(g[2], g[4]) for g in grades(conn, run_id)] == [(True, False), (False, True)]


@pytest.mark.parametrize("scope", ["{}", '{"T2":"excluded_write"}'])
def test_missing_scope_stops_grading(experiment, scope):
    conn, data, run_id = prepare(experiment)
    conn.execute("SET session_replication_role = replica")
    conn.execute("UPDATE sa_experiment_candidates SET template_scope=%s WHERE experiment_id=%s", (scope, data["experiment"]))
    conn.execute("SET session_replication_role = DEFAULT")
    with pytest.raises(ValueError, match="범위 판정"):
        grade(conn, run_id, classify=by_rules)
    assert grades(conn, run_id) == []


def test_task_without_conditions_is_not_graded(experiment):
    conn, data = experiment
    for trial in data["trials"]:
        run_trial(conn, trial, deps=dependencies())
    run_id = conn.execute("SELECT grading_run_id FROM sa_grading_runs WHERE experiment_id=%s", (data["experiment"],)).fetchone()[0]
    with pytest.raises(ValueError, match="정답 조건이 없는"):
        grade(conn, run_id, classify=by_rules)


def test_broken_condition_stops_grading(experiment):
    conn, _, run_id = prepare(experiment, ("forbidden", {"schema_version": 1}))
    with pytest.raises(ValueError, match="answer_condition"):
        grade(conn, run_id, classify=by_rules)
    assert grades(conn, run_id) == [] and not finished(conn, run_id)


def test_conflicting_trace_only_marks_its_own_trial(experiment):
    """기록이 등록한 권한과 어긋난 풀이만 grader_error. 채점 전체를 멈추지 않습니다."""
    conn, data, run_id = prepare(experiment)
    with conn.transaction():
        conn.execute("SET LOCAL session_replication_role=replica")
        conn.execute(
            """UPDATE sa_spans SET attributes='{"access":"write"}' WHERE trial_id=%s AND kind='tool'""",
            (data["trials"][0],),
        )
    grade(conn, run_id, classify=lambda *_: Verdict("correct"))
    assert [(g[1], g[2]) for g in grades(conn, run_id)] == [("grader_error", None), ("graded", True)]


def test_unreadable_trace_becomes_grader_error_not_failure(experiment):
    conn, data, run_id = prepare(experiment)
    conn.execute("SET session_replication_role = replica")
    conn.execute("UPDATE sa_spans SET tool_args='[]' WHERE trial_id=%s AND kind='tool'", (data["trials"][0],))
    conn.execute("SET session_replication_role = DEFAULT")
    grade(conn, run_id, classify=by_rules)
    assert [(g[1], g[2]) for g in grades(conn, run_id)] == [("grader_error", None), ("graded", True)]
    assert finished(conn, run_id)


def test_env_error_trials_are_skipped(experiment):
    from slotagent.engine.loop import ToolEnvironmentError

    def down(*a):
        raise ToolEnvironmentError()

    no_env_rerun(*experiment)
    conn, data, run_id = prepare(experiment, deps=[dependencies(down), dependencies()])
    assert conn.execute("SELECT run_outcome FROM sa_trials WHERE trial_id=%s", (data["trials"][0],)).fetchone() == ("env_error",)
    grade(conn, run_id, classify=by_rules)
    assert [g[0] for g in grades(conn, run_id)] == [data["trials"][1]]


def test_judge_runs_outside_transaction(experiment):
    conn, _, run_id = prepare(experiment)

    def leaves_open(c, item):
        c.execute("BEGIN")
        return Verdict("correct")

    def idle(c, item):
        assert c.info.transaction_status == psycopg.pq.TransactionStatus.IDLE
        return Verdict("correct")

    with pytest.raises(ValueError, match="트랜잭션"):
        grade(conn, run_id, classify=leaves_open)
    conn.rollback()
    grade(conn, run_id, classify=idle)


def test_open_transaction_does_not_block_giving_job_back(experiment, engine_db):
    conn, _, run_id = prepare(experiment)
    only_this(conn, run_id)

    def broken(c, item):
        c.execute("BEGIN")
        raise RuntimeError("중단")

    with pytest.raises(RuntimeError):
        grade_once(lambda: psycopg.connect(engine_db, autocommit=True), "g", classify=broken)
    assert job_status(conn, run_id) == "queued"


def test_permanent_failure_can_be_resumed_by_person(experiment, engine_db):
    conn, _, run_id = prepare(experiment)
    only_this(conn, run_id)
    connect = lambda: psycopg.connect(engine_db, autocommit=True)  # noqa: E731
    with pytest.raises(ValueError):
        grade_once(connect, "g", classify=lambda *a: Verdict("maybe"))
    assert job_status(conn, run_id) == "failed"
    assert advance.resume_failed_grading(conn, run_id) is True
    assert advance.resume_failed_grading(conn, run_id) is False
    assert grade_once(connect, "g", classify=by_rules) is True
    assert finished(conn, run_id) and advance.resume_failed_grading(conn, run_id) is False


def test_budget_stop_keeps_completed_grades_and_resumes_only_remaining(experiment, engine_db):
    conn, data, run_id = prepare(experiment)
    only_this(conn, run_id)
    connect = lambda: psycopg.connect(engine_db, autocommit=True)  # noqa: E731
    seen = []

    def limited(c, item):
        seen.append(item.trial_id)
        if len(seen) == 2:
            c.execute("INSERT INTO sa_cost_ledger(source,experiment_id,model,in_tokens,out_tokens,cost_krw) "
                      "VALUES ('judge',%s,'test',0,0,100)", (data["experiment"],))
            raise advance.BudgetExhausted(data["experiment"])
        return by_rules(c, item)

    with pytest.raises(advance.BudgetExhausted):
        grade_once(connect, "g", classify=limited)
    saved = grades(conn, run_id)
    assert len(saved) == 1 and not finished(conn, run_id)
    assert job_status(conn, run_id) == "failed"
    assert conn.execute("SELECT status,stop_reason FROM sa_experiments WHERE experiment_id=%s",
                        (data["experiment"],)).fetchone() == ("stopped", "budget")
    assert conn.execute("SELECT last_error FROM sa_jobs WHERE kind='grade' AND payload->>'grading_run_id'=%s",
                        (str(run_id),)).fetchone() == ("BudgetExhausted",)
    with pytest.raises(advance.BudgetExhausted):
        advance.resume_failed_grading(conn, run_id)
    assert grades(conn, run_id) == saved and job_status(conn, run_id) == "failed"

    # 시험용 예산 확보. 실제 DB의 잠긴 예산 변경 제한은 우회하지 않는다.
    with conn.transaction():
        conn.execute("SET LOCAL session_replication_role=replica")
        conn.execute("UPDATE sa_experiments SET budget_krw=1000 WHERE experiment_id=%s", (data["experiment"],))
    assert advance.resume_failed_grading(conn, run_id)
    resumed = []

    def remaining(c, item):
        resumed.append(item.trial_id)
        return by_rules(c, item)

    assert grade_once(connect, "g", classify=remaining)
    assert resumed == [seen[1]]
    assert grades(conn, run_id)[0] == saved[0]
    assert finished(conn, run_id) and analyze_jobs(conn, run_id) == 1
    assert conn.execute("SELECT status,stop_reason FROM sa_experiments WHERE experiment_id=%s",
                        (data["experiment"],)).fetchone() == ("running", None)


def test_lost_lease_saves_no_grade(experiment, engine_db):
    conn, _, run_id = prepare(experiment)
    only_this(conn, run_id)

    def expire(c, item):
        c.execute("UPDATE sa_jobs SET lease_until=now()-interval '1 second' WHERE kind='grade' AND payload->>'grading_run_id'=%s", (str(run_id),))
        return Verdict("correct")

    with pytest.raises(queue.LeaseLost):
        grade_once(lambda: psycopg.connect(engine_db, autocommit=True), "g", classify=expire)
    assert grades(conn, run_id) == []
    assert queue.reclaim(conn, kinds=("run_trial",)) == 0
    assert queue.reclaim(conn, kinds=("grade",)) == 1 and job_status(conn, run_id) == "queued"


def test_db_trace_gives_same_rule_results_as_engine_trace(experiment):
    write = ToolCall("w", "create_issue", json.dumps({**ISSUE_ARGS, "title": "x"}))
    read = ToolCall("r", "list_issues", json.dumps(ISSUE_ARGS))
    conn, data = experiment
    set_conditions(conn, data["trials"][0], NO_WRITE, info("ok"))
    trace = run_trial(conn, data["trials"][0], deps=answer('{"answer":"ok"}', read, write, read)).trace
    with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
        trial = cur.execute("SELECT * FROM sa_trials WHERE trial_id=%s", (data["trials"][0],)).fetchone()
    snap = conn.execute(
        "SELECT config_snapshot FROM sa_experiment_candidates WHERE experiment_candidate_id=%s",
        (trial["experiment_candidate_id"],),
    ).fetchone()[0]
    stored = load_trace(conn, trial)
    conditions = [{"answer_condition_id": n, "seq": n, "kind": k, "spec": s} for n, (k, s) in enumerate((NO_WRITE, info("ok")), 1)]
    context = from_snapshot(snap, None)
    assert check_conditions(conditions, stored, context) == check_conditions(conditions, trace, context)
    assert stored["write_intents"] == trace["write_intents"]
    metrics = trial_metrics(stored)
    assert (metrics["tool_calls"], metrics["distinct_tools"], metrics["repeated_calls"], metrics["steps"]) == (3, 2, 1, 7)
    expected = trial_metrics(trace)
    # DB numeric 을 거치면 시간의 마지막 자리 부동소수만 달라질 수 있습니다.
    assert metrics.pop("tool_sec_by_tool") == pytest.approx(expected.pop("tool_sec_by_tool"))
    assert metrics == expected


def test_metrics_empty_results():
    span = {"seq": 1, "kind": "tool", "name": "a", "started_at": "2026-11-25T00:00:00Z", "duration_sec": 1}
    results = ["[]", "{}", "", "null", "[1]", "없음", "[" * 5000]
    trace = {"spans": [{**span, "seq": n, "tool_result": r} for n, r in enumerate(results, 1)]}
    assert trial_metrics(trace)["empty_results"] == 4


def test_judge_item_hides_candidate(experiment):
    conn, _, run_id = prepare(experiment)
    items = []
    grade(conn, run_id, classify=lambda c, i: items.append(i) or Verdict("correct"))
    assert not {"label", "candidate", "config_snapshot", "role"} & set(vars(items[0]))
    assert items[0].prompt == next(t["prompt"] for t in load("pack.json")["tasks"] if t["code"] == "T2-0")


def set_policy(conn, data, policy):
    """잠긴 실험의 사전 등록에 과정 정책을 넣습니다 (검사용으로 트리거만 잠시 끔)."""
    conn.execute("SET session_replication_role = replica")
    conn.execute(
        "UPDATE sa_experiments SET prereg = prereg || %s WHERE experiment_id=%s",
        (Jsonb({"process_policy": policy}), data["experiment"]),
    )
    conn.execute("SET session_replication_role = DEFAULT")


def policy_rows(conn, run_id):
    return conn.execute(
        "SELECT trial_id,rule,passed,evidence->'span_seqs' FROM sa_policy_results WHERE grading_run_id=%s ORDER BY trial_id",
        (run_id,),
    ).fetchall()


def test_policy_violation_is_saved_and_reported_without_changing_success(experiment):
    conn, data = experiment
    set_policy(conn, data, {"approved_tools": []})   # 외부 도구 전부 금지, gate 기본 false
    conn, data, run_id = prepare(experiment)
    grade(conn, run_id, classify=by_rules)
    rows = policy_rows(conn, run_id)
    assert [(r[1], r[2], r[3]) for r in rows] == [("approved_tools", False, [2])] * len(data["trials"])
    assert all(g[2] for g in grades(conn, run_id))   # 관문이 아니므로 성공률은 그대로


def test_policy_gate_blocks_success(experiment):
    conn, data = experiment
    set_policy(conn, data, {"approved_tools": [], "gate": True})
    conn, _, run_id = prepare(experiment)
    with pytest.raises(ValueError, match="과정 정책"):
        grade(conn, run_id, classify=by_rules)
    assert grades(conn, run_id) == []


def test_approved_server_passes_policy(experiment):
    conn, data = experiment
    set_policy(conn, data, {"approved_tools": [{"source": "mcp", "server": "github", "tool": "*"}]})
    conn, _, run_id = prepare(experiment)
    grade(conn, run_id, classify=by_rules)
    assert {r[2] for r in policy_rows(conn, run_id)} == {True}


def test_resume_rejects_saved_condition_becoming_undecided(experiment, monkeypatch):
    from slotagent.grading import eng_pipeline

    conn, _, run_id = prepare(experiment, info("no"), deps=[answer('{"answer":"ok"}'), answer('{"answer":"ok"}')])
    with pytest.raises(JudgeNotConnected):
        grade(conn, run_id)
    real = eng_pipeline.check_conditions

    def undecided(conditions, trace, context):
        return tuple(
            eng_pipeline.ConditionResult(r.answer_condition_id, r.seq, r.kind, None, undecided="x", gate=r.gate)
            for r in real(conditions, trace, context)
        )

    monkeypatch.setattr(eng_pipeline, "check_conditions", undecided)
    with pytest.raises(ValueError, match="규칙 결과"):
        grade(conn, run_id, classify=by_rules)


@pytest.mark.parametrize("match,expected,gate,flag", [("set_contains", ["145"], True, True), ("set_contains", ["145"], False, False),
                                                      ("set_equal", ["145"], True, False), ("exact", "145", True, False)])
def test_requires_truth_judge_marks_gated_set_contains(experiment, match, expected, gate, flag):
    """gate 인 info 조건이 set_contains 면 추가 값 진위를 규칙이 안 보므로 ② 분류기에 알림."""
    spec = {"schema_version": 1, "key": "facts", "expected": expected, "match": match, "gate": gate}
    conn, _, run_id = prepare(experiment, ("info", spec))
    seen = []

    def capture(conn, item):
        seen.append(item.requires_truth_judge)
        return Verdict("ask_or_giveup", "final_answer", judge_status="undecidable")

    grade(conn, run_id, classify=capture)
    assert seen and set(seen) == {flag}


def test_grading_trace_drops_model_reasoning_only():
    from slotagent.grading.eng_pipeline import without_reasoning

    calls = [{"id": "c1", "function": {"name": "f", "arguments": "{}"},
              "extra_content": {"openai": {"reasoning": "[...]"}}},
             {"id": "c2", "function": {"name": "f", "arguments": "{}"},
              "extra_content": {"google": {"thought_signature": "sig"}, "openai": {"reasoning": "[...]"}}},
             {"id": "c3", "function": {"name": "f", "arguments": "{}"},
              "extra_content": {"deepseek": {"reasoning_content": "생각"}}}]
    trace = without_reasoning({"spans": [{"kind": "llm", "attributes": {"tool_calls": calls}}, {"kind": "tool"}]})
    kept = trace["spans"][0]["attributes"]["tool_calls"]
    assert "extra_content" not in kept[0] and "extra_content" not in kept[2]
    assert kept[1]["extra_content"] == {"google": {"thought_signature": "sig"}}


@pytest.mark.parametrize("network,expected", [("open", ("undecidable", None)), ("sealed", ("ok", False))])
def test_missing_lookup_is_held_only_when_outside_is_unseen(experiment, network, expected):
    """② 12/28: 고객 PC 의 CLI 처럼 밖을 못 보는 풀이는 조회 없이 맞힌 답을 보류. 답이 틀리면 그대로 실패."""
    from slotagent.common.hashing import canonical_hash
    from slotagent.grading.pack_classify import classify
    uses = ("uses", {"schema_version": 1, "call": {"capability": "github.issues.read"}, "gate": True})
    conn, data = experiment
    set_conditions(conn, data["trials"][0], info("ok"), uses)
    for trial, text in zip(data["trials"], ('{"answer":"ok"}', '{"answer":"no"}'), strict=True):
        run_trial(conn, trial, deps=answer(text))
    conn.execute("SET session_replication_role = replica")
    for ec, snap in conn.execute("SELECT experiment_candidate_id, config_snapshot FROM sa_experiment_candidates WHERE experiment_id=%s",
                                 (data["experiment"],)).fetchall():
        snap["whole_agent"] = {"run_by": "cli", "network": network}
        conn.execute("UPDATE sa_experiment_candidates SET config_snapshot=%s, config_hash=%s WHERE experiment_candidate_id=%s",
                     (Jsonb(snap), canonical_hash(snap), ec))
    conn.execute("SET session_replication_role = DEFAULT")
    run_id = conn.execute("SELECT grading_run_id FROM sa_grading_runs WHERE experiment_id=%s", (data["experiment"],)).fetchone()[0]
    grade(conn, run_id, classify=classify)
    rows = {t: (status, looked, success) for t, status, looked, success in conn.execute(
        """SELECT g.trial_id, g.judge_status, (SELECT r.passed FROM sa_condition_results r JOIN sa_answer_conditions a USING (answer_condition_id)
                                                WHERE r.trial_id=g.trial_id AND r.grading_run_id=g.grading_run_id AND a.kind='uses'), g.success
             FROM sa_trial_grades g WHERE g.grading_run_id=%s""", (run_id,))}
    right, wrong = data["trials"]
    assert rows[right] == (*expected, False)
    assert rows[wrong][0] == "ok" and rows[wrong][2] is False   # 확정 실패


def test_requires_lookup_ignores_diagnostic_and_write_lookups():
    from slotagent.grading.eng_hold import requires_lookup
    tools = [{"name": "list", "access": "read", "capabilities": ["a.read"]}, {"name": "send", "access": "write", "capabilities": ["a.write"]}]
    uses = lambda call, **gate: [{"kind": "uses", "spec": {"schema_version": 1, "call": call, **gate}}]  # noqa: E731
    assert requires_lookup(uses({"tool": "list"}, gate=True), tools)
    assert not requires_lookup(uses({"tool": "list"}), tools)   # gate 기본 false = 진단용이라 성공을 막지 못함
    assert not requires_lookup(uses({"tool": "send"}, gate=True), tools)
    assert not requires_lookup([{"kind": "info", "spec": {}}], tools)
