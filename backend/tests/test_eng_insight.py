"""① 챗봇용 문제점 조회 (orchestrator.insight)."""

import json

import psycopg
import pytest
from test_eng_diagnose import call, trial
from test_eng_improve import failed_run as failed_run
from test_eng_pilot import pack_id as pack_id
from test_eng_worker import engine_db as engine_db

from slotagent.common.checks import CheckError
from slotagent.orchestrator import insight


@pytest.fixture
def finished(engine_db, failed_run, monkeypatch):
    """최종 분석까지 끝난 실험. A·B 가 같은 대본이라 결과도 같음."""
    run_id, _ = failed_run
    with psycopg.connect(engine_db, autocommit=True) as conn:
        exp, user = conn.execute("SELECT experiment_id, created_by FROM sa_experiments JOIN sa_grading_runs USING (experiment_id) "
                                 "WHERE grading_run_id=%s", (run_id,)).fetchone()
        with conn.transaction(force_rollback=True):   # 임시 분석·바꾼 분할은 시험마다 되돌림
            conn.execute("SET LOCAL session_replication_role = replica")
            analysis = conn.execute(
                """INSERT INTO sa_analyses(experiment_id,grading_run_id,method,code_version,input_hash)
                   VALUES (%s,%s,'{"ci":1,"correction":1,"seed":1}','x','x') RETURNING analysis_id""", (exp, run_id)).fetchone()[0]
            monkeypatch.setattr(insight, "final_analysis_id", lambda *_: analysis)
            yield conn, exp, user


def flip(monkeypatch, change):
    """실제로 읽은 풀이의 결과만 바꿔 엇갈리게 함."""
    real = insight.diagnose.load_trials
    monkeypatch.setattr(insight.diagnose, "load_trials", lambda *a, **k: [change(t) for t in real(*a, **k)])


def test_not_ready_and_other_users(finished, monkeypatch):
    conn, exp, user = finished
    with pytest.raises(CheckError) as refused:
        insight.problems(conn, exp, 2**40)
    assert refused.value.code == "not_found"
    monkeypatch.setattr(insight, "final_analysis_id", lambda *_: None)
    out = insight.problems(conn, exp, user)
    assert (out["status"], out["comparisons"]) == ("not_ready", [])


def test_same_results_are_no_difference(finished):
    conn, exp, user = finished
    out = insight.problems(conn, exp, user)
    [c] = out["comparisons"]
    assert (out["status"], c["compared_tasks"], c["diverging_tasks"], c["groups"]) == ("no_difference", 3, 0, [])


def test_divergence_is_counted_with_tool_differences(finished, monkeypatch):
    conn, exp, user = finished
    flip(monkeypatch, lambda t: {**t, "success": True} if t["label"] == "A" else {**t, "success": False, "calls": []})
    out = insight.problems(conn, exp, user)
    [c] = out["comparisons"]
    assert (out["status"], c["compared_pairs"], c["diverging_pairs"]) == ("ready", 3, 3)
    assert (c["baseline_only_success"], c["candidate_only_success"]) == (3, 0)
    [group] = c["groups"]
    assert (group["winner"], group["loser"]) == ("A", "B")
    assert {d["code"] for card in group["cards"] for d in card["differences"]} == {"not_called"}
    json.dumps(out)   # 그대로 JSON 응답에 쓸 수 있음


def test_ungraded_is_no_pairs(finished, monkeypatch):
    conn, exp, user = finished
    flip(monkeypatch, lambda t: {**t, "success": None})
    assert insight.problems(conn, exp, user)["status"] == "no_pairs"


def test_held_is_not_read_and_limited_types_are_excluded(finished, monkeypatch):
    conn, exp, user = finished
    codes = [r[0] for r in conn.execute("""SELECT DISTINCT tp.code FROM sa_trials t JOIN sa_tasks k USING (task_id)
                                           JOIN sa_templates tp USING (template_id) WHERE experiment_id=%s ORDER BY 1""", (exp,))]
    monkeypatch.setattr(insight, "PUBLIC_ONLY", frozenset(codes[:1]))
    out = insight.problems(conn, exp, user)
    assert (out["excluded_tasks"], out["comparisons"][0]["compared_tasks"]) == (1, 2)
    # 이 실험에서는 dev 지만 다른 팩에서 held 인 유형
    monkeypatch.setattr(insight, "PUBLIC_ONLY", frozenset())
    flip(monkeypatch, lambda t: {**t, "template": "HELD_ELSEWHERE"} if t["template"] == codes[1] else t)
    conn.execute("UPDATE sa_templates SET code='HELD_ELSEWHERE', split='held' WHERE template_id="
                 "(SELECT min(template_id) FROM sa_templates WHERE code<>ALL(%s))", (codes,))
    assert insight.problems(conn, exp, user)["excluded_tasks"] == 1
    conn.execute("UPDATE sa_templates SET split='held'")
    out = insight.problems(conn, exp, user)
    assert (out["status"], out["comparisons"]) == ("no_practice_tasks", [])
    assert conn.execute("SELECT count(*) FROM sa_task_exposures").fetchone()[0] == 0


def with_snapshot(t, **snapshot):
    return {**t, "snapshot": snapshot}


def test_directions_reps_and_external_agent():
    trials = [
        with_snapshot(trial("A", "T1", True, [call("q")])), with_snapshot(trial("B", "T1", False, [])),
        with_snapshot(trial("A", "T1", False, [], rep=1)), with_snapshot(trial("B", "T1", True, [call("r")], rep=1)),
        with_snapshot(trial("A", "T2", True, [call("q")])), with_snapshot(trial("B", "T2", False, [call("q")])),
    ]
    c = insight._comparison(trials, "A", "B")
    assert (c["compared_tasks"], c["compared_pairs"], c["diverging_tasks"], c["diverging_pairs"]) == (2, 3, 2, 3)
    assert (c["baseline_only_success"], c["candidate_only_success"], c["unexplained_pairs"]) == (2, 1, 1)
    assert [(g["winner"], [x["tool"] for x in g["cards"]]) for g in c["groups"]] == [("A", ["q"]), ("B", ["r"])]
    outside = [{**t, "snapshot": {"whole_agent": {"run_by": "cli"}}} if t["label"] == "B" else t for t in trials]
    c = insight._comparison(outside, "A", "B")
    assert (c["tool_log_complete"], c["groups"], c["unexplained_pairs"], c["diverging_pairs"]) == (False, [], None, 3)
