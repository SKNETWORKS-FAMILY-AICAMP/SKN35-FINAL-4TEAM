"""③ 후보별 오류 발생 진단: 짝 제외(analysis_units)는 그대로 두고, 어느 후보의 최종 풀이에서 오류가 났는지 따로 센다."""

import pytest
from conftest import load
from psycopg.types.json import Jsonb
from test_eng_completion import grading, run
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.stats import analyze as sa
from slotagent.stats.exclusion_diagnostics import (
    ERROR_REASONS,
    classify_final_error,
    env_retry_history,
    final_errors,
    pair_error_sides,
    unit_errors,
)

# --- DB 없는 분류 ---------------------------------------------------------


@pytest.mark.parametrize("outcome,grade,judge,expected", [
    ("env_error", None, None, ["env_error"]),
    ("completed", "grader_error", "ok", ["grader_error"]),
    ("completed", "graded", "undecidable", ["undecidable"]),
    ("agent_error", "graded", "ok", []),       # 에이전트 오류는 실패로 셈 → 제외 사유 아님
    ("timeout", "graded", "ok", []),           # 시간 초과도 실패로 셈
    ("completed", "graded", "ok", []),
    (None, None, None, ["not_finished"]),
    ("completed", None, None, ["ungraded"]),
    ("timeout", None, None, ["ungraded"]),     # analysis_units 와 같게: 끝났는데 채점 행이 없으면 미채점
    ("completed", "grader_error", "undecidable", ["grader_error", "undecidable"]),   # DB 제약상 불가, 방어 동작만
])
def test_classify_final_error(outcome, grade, judge, expected):
    assert classify_final_error(outcome, grade, judge) == expected


def test_missing_trial_is_not_finished():
    assert classify_final_error("completed", "graded", "ok", has_trial=False) == ["not_finished"]


def test_pair_error_sides_counts_each_excluded_pair_once():
    units = [(1, 0, True, None, 10), (1, 1, False, "env_error", 10), (2, 0, False, "env_error", 10),
             (2, 1, False, "env_error", 10), (3, 0, False, "missing_candidate", 11)]
    errors = {(1, 1): {7: ["env_error"], 8: []}, (2, 0): {7: [], 8: ["env_error"]},
              (2, 1): {7: ["env_error"], 8: ["grader_error"]}, (3, 0): {7: []}}
    assert pair_error_sides(units, errors, 7, 8) == {
        "excluded_pairs": 4, "baseline_only": 1, "candidate_only": 1, "both": 1, "neither": 1,
    }


# --- 임시 DB ---------------------------------------------------------------

TEMPLATES, TASKS, REPS = 2, 2, 2


@pytest.fixture
def diag(experiment):
    """템플릿 2·문항 4·반복 2·후보 A/B 실험. outcome(label, t, k, rep) → dict:
    env(마지막도 환경 오류) · retry(1회 환경 오류 뒤 재실행 완료) · grader_error · undecidable · timeout · success."""
    conn, ids = experiment

    def one(query, *values):
        return conn.execute(query, values).fetchone()[0]

    def build(outcome):
        pack = one("""INSERT INTO sa_pack_versions(domain_code,pack_code,version) SELECT domain_code,pack_code,'diag'
                      FROM sa_pack_versions JOIN sa_experiments USING (pack_version_id) WHERE experiment_id=%s
                      RETURNING pack_version_id""", ids["experiment"])
        conn.execute("""INSERT INTO sa_data_snapshots(pack_version_id,source_kind,location,content_hash,frozen_at)
                        VALUES (%s,'repo','fake://diag','x',now())""", (pack,))
        where, tasks = {}, []
        for t in range(TEMPLATES):
            template = one("INSERT INTO sa_templates(pack_version_id,code,question_pattern) VALUES (%s,%s,'q') RETURNING template_id",
                           pack, f"T{t}")
            for k in range(TASKS):
                task = one("INSERT INTO sa_tasks(template_id,code,prompt,seed) VALUES (%s,%s,'q',1) RETURNING task_id",
                           template, f"T{t}-{k}")
                where[task] = (t, k)
                tasks.append({"task_id": task, "batch_no": 1})
        conn.execute("UPDATE sa_pack_versions SET status='locked',locked_at=now() WHERE pack_version_id=%s", (pack,))
        slot = one("SELECT slot_id FROM sa_experiments WHERE experiment_id=%s", ids["experiment"])
        exp = one("""INSERT INTO sa_experiments(kind,agent_version_id,slot_id,pack_version_id,reps,prereg,plan,created_by)
                     SELECT kind,agent_version_id,slot_id,%s,%s,%s,%s,created_by FROM sa_experiments WHERE experiment_id=%s
                     RETURNING experiment_id""", pack, REPS, Jsonb(load("experiment.json")["prereg"]),
                  Jsonb({"schema_version": 1, "tasks": tasks}), ids["experiment"])
        conn.execute("""INSERT INTO sa_experiment_candidates(experiment_id,candidate_id,label,role,config_snapshot,config_hash)
                        SELECT %s,candidate_id,label,CASE WHEN is_baseline THEN 'baseline' ELSE 'candidate' END,'{}','h'
                        FROM sa_candidates WHERE slot_id=%s AND label IN ('A','B') ORDER BY label""", (exp, slot))
        conn.execute("SELECT lock_experiment(%s)", (exp,))
        rows = conn.execute("""SELECT t.trial_id,e.label,t.task_id,t.rep,t.experiment_candidate_id,t.batch_no
                               FROM sa_trials t JOIN sa_experiment_candidates e USING (experiment_candidate_id)
                               WHERE t.experiment_id=%s ORDER BY trial_id""", (exp,)).fetchall()
        final = {}   # 채점할 최종 풀이 → outcome
        for trial, label, task, rep, ec, batch in rows:
            o = outcome(label, *where[task], rep)
            env = o.get("env") or o.get("retry")
            run_outcome = "env_error" if env else "timeout" if o.get("timeout") else "completed"
            conn.execute("""UPDATE sa_trials SET status=%s,run_outcome=%s,outcome_reason=%s,cost_krw=10,llm_sec=2,tool_sec=1
                            WHERE trial_id=%s""",
                         ("error" if env else "finished", run_outcome,
                          "env_mcp_server_down" if env else "timeout_wall_clock" if o.get("timeout") else None, trial))
            if o.get("retry"):   # 같은 단위 run_no=2 를 만들어 정상 완료
                trial = one("""INSERT INTO sa_trials(experiment_id,experiment_candidate_id,task_id,rep,run_no,batch_no)
                               VALUES (%s,%s,%s,%s,2,%s) RETURNING trial_id""", exp, ec, task, rep, batch)
                conn.execute("""UPDATE sa_trials SET status='finished',run_outcome='completed',cost_krw=10,llm_sec=2,tool_sec=1
                                WHERE trial_id=%s""", (trial,))
                env = False
            if not env:
                final[trial] = o
        gr = one("""INSERT INTO sa_grading_runs(experiment_id,pack_version_id,grader_version,purpose)
                    VALUES (%s,%s,'t','initial') RETURNING grading_run_id""", exp, pack)
        for trial, o in final.items():
            if o.get("grader_error"):
                conn.execute("INSERT INTO sa_trial_grades(grading_run_id,trial_id,grade_status) VALUES (%s,%s,'grader_error')",
                             (gr, trial))
                continue
            ok = o.get("success", True) and not o.get("timeout")
            conn.execute("""INSERT INTO sa_trial_grades(grading_run_id,trial_id,success,result_class,first_fail_type,judge_status)
                            VALUES (%s,%s,%s,%s,%s,%s)""",
                         (gr, trial, ok, "correct" if ok else "wrong_assertion", None if ok else "final_answer",
                          "undecidable" if o.get("undecidable") else "ok"))
        conn.execute("UPDATE sa_grading_runs SET finished_at=now() WHERE grading_run_id=%s", (gr,))
        ec = dict(conn.execute("SELECT label, experiment_candidate_id FROM sa_experiment_candidates WHERE experiment_id=%s",
                               (exp,)).fetchall())
        return gr, exp, ec

    return conn, build


def scenario(cases):
    """cases = [(label, (t, k, rep), outcome dict)] — 나머지는 성공."""
    def outcome(label, t, k, rep):
        for case_label, unit, o in cases:
            if label == case_label and (t, k, rep) == unit:
                return o
        return {"success": True}
    return outcome


def sides(conn, gr, exp, ec):
    units, _, _ = sa._read_pair(conn, gr, exp, ec["A"], ec["B"], REPS)
    return pair_error_sides(units, unit_errors(conn, gr), ec["A"], ec["B"])


def zero(**counts):
    return {r: counts.get(r, 0) for r in ERROR_REASONS}


@pytest.mark.parametrize("cases,expected_sides,expected_errors", [
    ([("A", (0, 0, 0), {"env": True})],
     {"baseline_only": 1}, {"A": zero(env_error=1), "B": zero()}),
    ([("B", (0, 0, 0), {"env": True})],
     {"candidate_only": 1}, {"A": zero(), "B": zero(env_error=1)}),
    ([("A", (0, 0, 0), {"env": True}), ("B", (0, 0, 0), {"grader_error": True})],
     {"both": 1}, {"A": zero(env_error=1), "B": zero(grader_error=1)}),
    ([("A", (1, 1, 1), {"env": True}), ("B", (1, 1, 1), {"env": True})],
     {"both": 1}, {"A": zero(env_error=1), "B": zero(env_error=1)}),
    ([("B", (1, 0, 0), {"undecidable": True})],
     {"candidate_only": 1}, {"A": zero(), "B": zero(undecidable=1)}),
])
def test_excluded_pair_sides_and_candidate_errors(diag, cases, expected_sides, expected_errors):
    conn, build = diag
    gr, exp, ec = build(scenario(cases))
    got = sides(conn, gr, exp, ec)
    assert got == {"excluded_pairs": 1, "baseline_only": 0, "candidate_only": 0, "both": 0, "neither": 0,
                   **expected_sides}
    assert final_errors(conn, gr) == expected_errors


def test_timeout_is_failure_not_exclusion(diag):
    conn, build = diag
    gr, exp, ec = build(scenario([("B", (0, 0, 0), {"timeout": True})]))
    assert sides(conn, gr, exp, ec)["excluded_pairs"] == 0
    assert final_errors(conn, gr) == {"A": zero(), "B": zero()}


def test_recovered_retry_is_history_not_final_error(diag):
    conn, build = diag
    gr, exp, ec = build(scenario([("A", (0, 1, 0), {"retry": True}), ("B", (1, 0, 1), {"env": True})]))
    assert final_errors(conn, gr) == {"A": zero(), "B": zero(env_error=1)}
    assert env_retry_history(conn, gr) == {
        "A": {"env_error_units": 1, "recovered": 1, "still_env_error": 0, "env_error_runs": 1},
        "B": {"env_error_units": 1, "recovered": 0, "still_env_error": 1, "env_error_runs": 1},
    }
    assert sides(conn, gr, exp, ec) == {"excluded_pairs": 1, "baseline_only": 0, "candidate_only": 1, "both": 0,
                                        "neither": 0}


def test_analyze_by_candidate_meaning_unchanged(diag):
    """기존 by_candidate 는 '짝 제외로 빠진 풀이 수'로 기준·후보 같은 값 — 이번 작업에서 바꾸지 않음."""
    conn, build = diag
    gr, _, _ = build(scenario([("B", (0, 0, 0), {"env": True})]))
    row = conn.execute("SELECT exclusions FROM sa_comparisons WHERE analysis_id=%s AND metric='success_rate'",
                       (sa.analyze(conn, gr),)).fetchone()[0]
    assert row["by_candidate"] == {"A": 1, "B": 1} and row["by_reason"]["env_error"] == 1


def test_report_shows_where_errors_occurred(diag):
    from slotagent.reports import build as build_report

    conn, build = diag
    gr, _, _ = build(scenario([("A", (0, 1, 0), {"retry": True}), ("B", (1, 0, 1), {"env": True}),
                               ("B", (0, 0, 0), {"grader_error": True})]))
    evidence = build_report(conn, sa.analyze(conn, gr), "unified")["evidence"][0]["text"]
    assert "환경 오류 비교 쌍 1건 제외" in evidence and "채점 오류 비교 쌍 1건 제외" in evidence
    assert "제외 쌍의 오류 발생 위치: A만 0건, B만 2건, 양쪽 0건" in evidence
    assert "후보별 오류 발생(최종 풀이): B 환경 오류 1건, B 채점 오류 1건" in evidence
    assert "환경 오류 뒤 재실행으로 복구: A 1건" in evidence


def test_report_without_errors_has_no_error_text(experiment):
    from slotagent.reports import build as build_report

    conn, ids = experiment
    run(conn, *ids["trials"])
    text = build_report(conn, sa.analyze(conn, grading(conn, ids)), "unified")["evidence"][0]["text"]
    assert "오류 발생" not in text and "재실행으로 복구" not in text
