"""① 분석·리포트 작업 워커 stats_once: ③ 함수를 주입받아 채점 뒤 사슬을 실험 done 까지 잇는지 봅니다."""

import psycopg
import pytest
from psycopg.types.json import Jsonb
from test_eng_advance_idempotency import analysis
from test_eng_completion import grading, run, status
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.engine import advance
from slotagent.workers import registry
from slotagent.workers.eng_main import stats_once


def jobs(conn, kind, ids):
    """이 실험의 작업만 (임시 DB 를 다른 시험과 같이 씀)."""
    return conn.execute(
        """SELECT j.status FROM sa_jobs j LEFT JOIN sa_grading_runs g ON g.grading_run_id=(j.payload->>'grading_run_id')::int
           LEFT JOIN sa_analyses a ON a.analysis_id=(j.payload->>'analysis_id')::int
           WHERE j.kind=%s AND coalesce(g.experiment_id,a.experiment_id)=%s ORDER BY j.job_id""",
        (kind, ids["experiment"]),
    ).fetchall()


def fake_handlers(ids, calls):
    """③ 대신: analyze 는 분석 1행을 넣고 번호를, report 는 요청 종류마다 리포트 1행을 넣습니다."""

    def analyze(conn, p):
        calls.append(("analyze", p["grading_run_id"]))
        return analysis(conn, ids, p["grading_run_id"])

    def report(conn, p):
        calls.append(("report", p["analysis_id"]))
        for kind in p["report_kinds"]:
            conn.execute("INSERT INTO sa_reports(experiment_id,analysis_id,kind,content) VALUES (%s,%s,%s,%s)",
                         (ids["experiment"], p["analysis_id"], kind, Jsonb({})))

    return {"analyze": analyze, "report": report}


def test_chain_reaches_done(experiment, engine_db):
    conn, ids = experiment
    run(conn, *ids["trials"])
    gr = grading(conn, ids)  # 채점 끝 → analyze 작업
    calls = []
    handlers = fake_handlers(ids, calls)

    def connect():
        return psycopg.connect(engine_db, autocommit=True)

    assert stats_once(connect, "s", handlers=handlers)  # analyze → report 작업
    assert jobs(conn, "analyze", ids) == [("done",)] and jobs(conn, "report", ids) == [("queued",)]
    assert status(conn, ids) == ("running", None)
    assert stats_once(connect, "s", handlers=handlers)  # report → 종료 게이트
    assert jobs(conn, "report", ids) == [("done",)]
    assert status(conn, ids) == ("done", None)
    assert advance.final_analysis_id(conn, ids["experiment"]) is not None
    assert not stats_once(connect, "s", handlers=handlers)
    assert calls[0] == ("analyze", gr) and calls[1][0] == "report"


def test_unimplemented_fails_job_and_leaves_nothing(experiment, engine_db):
    conn, ids = experiment
    run(conn, *ids["trials"])
    gr = grading(conn, ids)

    def unimplemented(conn, p):
        analysis(conn, ids, gr)  # 반쯤 쓴 결과는 되돌려야 함
        raise NotImplementedError

    with pytest.raises(NotImplementedError):
        stats_once(lambda: psycopg.connect(engine_db, autocommit=True), "s",
                   handlers={"analyze": unimplemented, "report": unimplemented})
    assert jobs(conn, "analyze", ids)[-1] == ("failed",)  # 미구현은 다시 돌려도 같으니 재시도 안 함
    assert conn.execute("SELECT count(*) FROM sa_analyses WHERE grading_run_id=%s", (gr,)).fetchone()[0] == 0
    assert status(conn, ids) == ("running", None)


def test_handlers_must_be_both():
    with pytest.raises(ValueError):
        stats_once(None, "s", handlers={"analyze": lambda *_: 1})


def test_real_analyze_chain_reaches_done(experiment, engine_db):
    """실제 분석 핸들러와 가짜 리포트로 채점 뒤 연결을 검증합니다."""
    conn, ids = experiment
    run(conn, *ids["trials"])
    gr = grading(conn, ids)

    calls = []
    handlers = fake_handlers(ids, calls)
    handlers["analyze"] = registry.HANDLERS["analyze"]

    def connect():
        return psycopg.connect(engine_db, autocommit=True)

    # 실제 analyze 실행
    assert stats_once(connect, "s", handlers=handlers)
    assert jobs(conn, "analyze", ids) == [("done",)]
    assert jobs(conn, "report", ids) == [("queued",)]
    assert status(conn, ids) == ("running", None)

    # 실제 분석 결과가 DB에 저장되었는지 확인
    rows = conn.execute(
        """SELECT analysis_id FROM sa_analyses
           WHERE grading_run_id=%s AND NOT is_interim""",
        (gr,),
    ).fetchall()
    assert len(rows) == 1
    analysis_id = rows[0][0]

    # 비교 결과 확인: 템플릿 1개이므로 판단 보류
    comparisons = conn.execute(
        """SELECT metric, verdict, n_tasks, n_templates
           FROM sa_comparisons WHERE analysis_id=%s""",
        (analysis_id,),
    ).fetchall()
    assert comparisons == [("success_rate", "hold", 1, 1)]

    # 가짜 report 실행 및 종료 게이트 확인
    assert stats_once(connect, "s", handlers=handlers)
    assert jobs(conn, "report", ids) == [("done",)]
    assert status(conn, ids) == ("done", None)
    assert advance.final_analysis_id(conn, ids["experiment"]) == analysis_id

    # 같은 작업이 다시 실행되지 않는지 확인
    assert not stats_once(connect, "s", handlers=handlers)
    assert calls == [("report", analysis_id)]
