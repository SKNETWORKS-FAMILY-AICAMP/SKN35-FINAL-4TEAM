"""① 워커로 돌린 에이전트 전체 비교를 DB 에서 요약. 가짜 CLI·가짜 모델, 실제 임시 DB. 과금 없음."""

import pytest
from test_eng_external import memo_trial, solve
from test_eng_external import outside as outside
from test_eng_gateway import connect  # noqa: F401  (scripts 경로를 넣음)
from test_eng_pipeline import NO_WRITE, info, set_conditions
from test_eng_worker import dependencies
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.engine.worker import run_trial
from slotagent.grading.eng_pipeline import Verdict, grade

import eng_agent_summary as summary  # isort: skip

ENGINE, CLI = "A A", "B B"
whole = pytest.mark.parametrize("experiment", ["whole_agent"], indirect=True)


def correct(conn, item):
    return Verdict("correct")


def run_and_grade(experiment, verdict=correct, cli=solve, conditions=(NO_WRITE,)):
    """우리 엔진(A)과 외부 CLI(B)를 한 번씩 돌리고 채점까지."""
    conn, ids = experiment
    set_conditions(conn, ids["trials"][0], *conditions)
    run_trial(conn, ids["trials"][0], deps=dependencies())
    cli(conn, ids["trials"][1])
    run_id = conn.execute("SELECT grading_run_id FROM sa_grading_runs WHERE experiment_id=%s", (ids["experiment"],)).fetchone()[0]
    grade(conn, run_id, classify=verdict)
    return conn, ids["experiment"], run_id


@whole
def test_both_agents_are_read_from_the_database(experiment, outside):
    conn, exp, run_id = run_and_grade(experiment)
    result = summary.summarize_experiment(conn, exp)
    assert result["premise"]["grading_run_id"] == run_id
    cli, engine = result["candidates"][CLI], result["candidates"][ENGINE]
    assert cli["counts"] == {"통과": 1} and cli["rate"] == {"trials": 1, "low": 1.0, "high": 1.0}
    assert cli["models"] == ["gpt-6.2-sol-real"] and cli["cost_krw_mean"] == pytest.approx(2.4) and cli["seconds_median"] >= 0
    assert engine["scored"] == 1 and engine["excluded"] == {}   # 우리 엔진은 격리·중계 칸이 비어 있어도 넣음
    text = summary.render(result)
    assert f"실험 {exp}" in text and "T2-0" not in text   # held 문항 코드를 내지 않음
    assert cli["by_group"] == {"규칙": {"counts": {"통과": 1}, "rate": cli["rate"]}} and "| 100% | 100% (1건) | - |" in text
    assert result["premise"]["rules_first"] is True and "예전 채점 방법" not in text


@whole
def test_older_grader_runs_are_marked(experiment, outside, monkeypatch):
    monkeypatch.setattr("slotagent.engine.advance.GRADER_VERSION", "0.5.0")
    conn, exp, _ = run_and_grade(experiment)
    assert "예전 채점 방법" in summary.render(summary.summarize_experiment(conn, exp))


@whole
def test_failed_undecidable_and_unclean_trials_are_told_apart(experiment, outside):
    outside["clean"] = False
    verdicts = iter([Verdict("wrong_assertion", "final_answer"), Verdict("correct")])
    conn, exp, _ = run_and_grade(experiment, lambda conn, item: next(verdicts))
    result = summary.summarize_experiment(conn, exp)["candidates"]
    assert result[CLI]["rate"] is None and result[CLI]["excluded"] == {"이미지에 팩 흔적이 있거나 다 못 봄": 1}
    assert result[CLI]["excluded_counts"] == {"통과": 1}


def judged_wrong(conn, item):
    """② 판정기처럼 표를 남기고 떨어뜨림."""
    conn.execute("INSERT INTO sa_llm_votes(grading_run_id,trial_id,question_kind,vote_no,model,answer,quote) "
                 "VALUES (%s,%s,'grounded',1,'m','no','q')", (item.grading_run_id, item.trial_id))
    return Verdict("wrong_assertion", "final_answer")


@whole
@pytest.mark.parametrize(("condition", "found"), [
    (NO_WRITE, True), (info("답에 없는 값"), False),   # 우리 엔진의 답은 문장이라 같은 조건이 판정 불가
])
def test_only_failures_decided_by_the_judge_are_listed(experiment, outside, condition, found):
    conn, ids = experiment
    set_conditions(conn, ids["trials"][0], condition)
    conn, exp, _ = run_and_grade(experiment, judged_wrong, conditions=())
    result = summary.summarize_experiment(conn, exp)
    expected = [f"풀이 {ids['trials'][1]}"] if found else []
    assert result["candidates"][CLI]["counts"] == {"실패": 1} and result["candidates"][CLI]["overturned"] == expected
    assert result["candidates"][ENGINE]["overturned"] == ([f"풀이 {ids['trials'][0]}"] if found else [])
    text = summary.render(result)
    assert ("사람이 확인할 것" in text) == found and "T2-0" not in text


GATE, NOTE = {"kind": "info", "spec": {}, "passed": True}, {"kind": "info", "spec": {"gate": False}, "passed": False}


@pytest.mark.parametrize(("change", "found"), [
    ({}, True), ({"conditions": [GATE, NOTE]}, True), ({"run_outcome": "agent_error"}, False), ({"out_of_scope": True}, False),
    ({"conditions": None}, False), ({"conditions": [NOTE]}, False), ({"conditions": [GATE, {**GATE, "passed": False}]}, False),
    ({"policy_failed": True}, False), ({"judge_voted": False}, False), ({"success": True}, False), ({"judge_status": "undecidable"}, False),
])
def test_overturned_needs_a_finished_trial_that_passed_every_gate(change, found):
    row = {"trial_id": 7, "run_outcome": "completed", "grade_status": "graded", "judge_status": "ok", "success": False,
           "out_of_scope": False, "judge_voted": True, "policy_failed": False, "conditions": [GATE], **change}
    assert summary._db_overturned(row) == ("풀이 7" if found else None)


@pytest.mark.parametrize(("row", "expected"), [
    ({"run_outcome": None}, "끝까지 실행 안 됨"), ({"run_outcome": "env_error"}, "환경 오류"),
    ({"grade_status": None}, "채점 안 됨"), ({"grade_status": "grader_error"}, "채점 안 됨"),
    ({"judge_status": "undecidable", "success": False}, "판정 불가"), ({"success": False}, "실패"), ({}, "통과"),
])
def test_database_outcomes(row, expected):
    base = {"run_outcome": "completed", "grade_status": "graded", "judge_status": "ok", "success": True}
    assert summary._db_outcome(base | row) == expected


@pytest.mark.parametrize(("row", "expected"), [
    ({}, None), ({"container_used": None}, "격리 안 함"), ({"relay_used": False}, "모델 중계 안 씀"),
    ({"leak_check_clean": None}, "이미지 검사 기록 없음"), ({"run_by": "engine", "container_used": None}, None),
    ({"run_outcome": "env_error", "container_used": None}, None),
])
def test_only_confirmed_external_trials_are_scored(row, expected):
    base = {"run_outcome": "completed", "run_by": "cli", "container_used": True, "relay_used": True, "leak_check_clean": True}
    assert summary._db_excluded(base | row) == expected


@pytest.mark.parametrize("experiment", ["whole_agent_memo"], indirect=True)
def test_memo_calls_are_counted_from_the_gateway_record(experiment, outside):
    conn, exp, _ = run_and_grade(experiment, cli=lambda conn, trial: memo_trial(experiment, outside, "todo_write"))
    assert summary.summarize_experiment(conn, exp)["candidates"][CLI]["memo_calls"] == 1


@whole
def test_step_limit_refusals_are_read_from_the_gateway_record(experiment, outside):
    conn, exp, _ = run_and_grade(experiment)
    assert summary.summarize_experiment(conn, exp)["candidates"][CLI]["cut_short"] == {}
    conn.execute("SET session_replication_role = replica")   # 기록은 못 고치게 막혀 있어 시험에서만 풂
    changed = conn.execute("""UPDATE sa_spans SET attributes = jsonb_set(attributes, '{gateway.rejected_calls}',
                              '[{"name":"t","reason":"agent_max_steps"}]') WHERE kind='plan' AND name='gateway'
                              AND trial_id IN (SELECT trial_id FROM sa_trials WHERE experiment_id=%s)""", (exp,)).rowcount
    conn.execute("SET session_replication_role = DEFAULT")
    result = summary.summarize_experiment(conn, exp)["candidates"]
    assert changed == 1 and sum(result[CLI]["cut_short"].values()) == 1 and result[ENGINE]["cut_short"] == {}


@whole
def test_unfinished_or_ungraded_experiments_are_refused(experiment, outside):
    conn, ids = experiment
    with pytest.raises(ValueError, match="다 채점한 실행"):
        summary.summarize_experiment(conn, ids["experiment"])
    run_and_grade(experiment)
    conn.execute("SET session_replication_role = replica")
    conn.execute("UPDATE sa_trials SET status='pending',run_outcome=NULL WHERE trial_id=%s", (ids["trials"][1],))
    conn.execute("SET session_replication_role = DEFAULT")
    with pytest.raises(ValueError, match="안 끝난 풀이"):
        summary.summarize_experiment(conn, ids["experiment"])


def test_tool_experiments_are_refused(experiment):
    conn, ids = experiment
    set_conditions(conn, ids["trials"][0], NO_WRITE)
    for trial in ids["trials"]:
        run_trial(conn, trial, deps=dependencies())
    run_id = conn.execute("SELECT grading_run_id FROM sa_grading_runs WHERE experiment_id=%s", (ids["experiment"],)).fetchone()[0]
    grade(conn, run_id, classify=correct)
    with pytest.raises(ValueError, match="에이전트 전체"):
        summary.summarize_experiment(conn, ids["experiment"])


@pytest.mark.parametrize("args", [[], ["a.jsonl", "--experiment", "1"], ["--experiment", "1", "--judged", "b.jsonl"],
                                  ["a.jsonl", "--grading-run", "1"]])
def test_file_and_database_options_do_not_mix(args):
    with pytest.raises(SystemExit):
        summary.main(args)
