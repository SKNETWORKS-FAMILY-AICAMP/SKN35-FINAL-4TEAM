"""① 수동 재개가 기존 작업의 시도 한도·원자성·비용을 보존하는지 확인합니다."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import psycopg
import pytest
from conftest import load
from psycopg import sql
from test_eng_queue import clean_queue as clean_queue
from test_eng_stdio import connect_to, enqueue, rows
from test_eng_worker import dependencies
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.common import checks, queue
from slotagent.common.db_names import col, table
from slotagent.engine import advance
from slotagent.engine.costs import record_trial_cost
from slotagent.engine.loop import ToolEnvironmentError
from slotagent.engine.worker import run_trial
from slotagent.workers.eng_main import run_once


def change(conn, entity, key, value, **fields):
    conn.execute(
        sql.SQL("UPDATE {} SET {} WHERE {}=%s").format(
            sql.Identifier(table(entity)),
            sql.SQL(",").join(sql.SQL("{}=%s").format(sql.Identifier(col(entity, k))) for k in fields),
            sql.Identifier(col(entity, key)),
        ),
        (*fields.values(), value),
    )


def failed_job(conn, trial, attempts=1, error="TypeError"):
    job_id = enqueue(conn, trial)
    job = queue.lease(conn, "failed")
    assert job["job_id"] == job_id
    queue.fail(conn, job, retry=False, error=error)
    change(conn, "jobs", "id", job_id, attempts=attempts)
    change(conn, "trials", "id", trial, attempt=attempts + 1)
    return job_id


def trial_jobs(conn, trial):
    return conn.execute(
        sql.SQL("SELECT {id} FROM {jobs} WHERE {kind}='run_trial' AND {payload}->>'trial_id'=%s").format(
            id=sql.Identifier(col("jobs", "id")),
            jobs=sql.Identifier(table("jobs")),
            kind=sql.Identifier(col("jobs", "kind")),
            payload=sql.Identifier(col("jobs", "payload")),
        ),
        (str(trial),),
    ).fetchall()


def test_resume_preserves_attempt_budget(experiment, engine_db):
    conn, ids = experiment
    trial = ids["trials"][0]
    job = failed_job(conn, trial)
    result = advance.resume_failed_trial(conn, trial)
    assert result.resumed and result.job_id == job
    assert rows(conn, "jobs", ["status", "attempts", "last_error"], "id", job) == [("queued", 1, "TypeError")]

    def permanent(*args):
        raise TypeError("수정되지 않은 설정")

    with pytest.raises(TypeError):
        run_once(connect_to(engine_db), "retry", deps=dependencies(permanent))
    assert rows(conn, "jobs", ["status", "attempts"], "id", job) == [("failed", 2)]
    assert advance.resume_failed_trial(conn, trial).resumed
    assert run_once(connect_to(engine_db), "retry", deps=dependencies())
    assert rows(conn, "jobs", ["status", "attempts"], "id", job) == [("done", 3)]
    assert trial_jobs(conn, trial) == [(job,)]
    assert not run_once(connect_to(engine_db), "retry", deps=dependencies())


def test_resume_concurrently_once(experiment, engine_db):
    conn, ids = experiment
    trial = ids["trials"][0]
    job = failed_job(conn, trial)
    gate = Barrier(2)

    def resume():
        with psycopg.connect(engine_db, autocommit=True) as other:
            gate.wait(timeout=3)
            return advance.resume_failed_trial(other, trial)

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: resume(), range(2)))
    assert sum(r.resumed for r in results) == 1
    assert all(r.job_id == job for r in results)
    assert rows(conn, "jobs", ["status", "attempts"], "id", job) == [("queued", 1)]
    assert trial_jobs(conn, trial) == [(job,)]


@pytest.mark.parametrize(
    "last_error,reason",
    [
        ("ToolEnvironmentError", "env_mcp_server_down"),
        ("lease_expired", "env_worker_lost"),
        ("timeout_wall_clock", "timeout_wall_clock"),
    ],
)
def test_resume_exhausted_is_terminal(experiment, last_error, reason):
    conn, ids = experiment
    trial = ids["trials"][0]
    run_trial(conn, ids["trials"][1], deps=dependencies())
    job = failed_job(conn, trial, attempts=3, error=last_error)
    record_trial_cost(
        conn,
        trial_id=trial,
        attempt=1,
        experiment_id=ids["experiment"],
        price_setting_id=None,
        span={"seq": 1, "name": "fake", "in_tokens": 10, "out_tokens": 1, "attributes": {"cost_krw": "0.1"}},
    )
    before = rows(conn, "cost_ledger", ["id", "cost_krw"], "ref_id", trial)
    result = advance.resume_failed_trial(conn, trial)
    assert not result.resumed and result.exhausted
    assert rows(conn, "trials", ["status", "outcome_reason", "run_outcome"], "id", trial) == [
        ("error", reason, checks.run_outcome_for(reason, load("experiment.json")["prereg"]))
    ]
    assert rows(conn, "jobs", ["status", "attempts", "last_error"], "id", job) == [("failed", 3, last_error)]
    assert all(
        status != "pending" for (status,) in rows(conn, "trials", ["status"], "experiment_id", ids["experiment"])
    )
    assert rows(conn, "cost_ledger", ["id", "cost_krw"], "ref_id", trial) == before
    assert queue.lease(conn, "retry") is None


@pytest.mark.parametrize("last_error", ["RuntimeError", "ValueError", "CostPersistenceError", "TimeoutError", None])
def test_resume_unknown_failure_is_reported(experiment, last_error):
    conn, ids = experiment
    trial = ids["trials"][0]
    job = failed_job(conn, trial, attempts=3, error=last_error)
    with pytest.raises(advance.UnmappedFailureError):
        advance.resume_failed_trial(conn, trial)
    assert rows(conn, "trials", ["status"], "id", trial) == [("pending",)]
    assert rows(conn, "jobs", ["status", "last_error"], "id", job) == [("failed", last_error)]


def test_resume_transaction_rollback(experiment, monkeypatch):
    conn, ids = experiment
    trial = ids["trials"][0]
    job = failed_job(conn, trial, attempts=3, error="ToolEnvironmentError")

    def broken(*args):
        raise RuntimeError("최종 인계 장애")

    monkeypatch.setattr(advance, "on_trial_finished", broken)
    with pytest.raises(RuntimeError, match="최종 인계 장애"):
        advance.resume_failed_trial(conn, trial)
    assert rows(conn, "trials", ["status"], "id", trial) == [("pending",)]
    assert rows(conn, "jobs", ["status", "attempts"], "id", job) == [("failed", 3)]


@pytest.mark.parametrize("state", ["stopped", "finished", "missing"])
def test_resume_invalid_state(experiment, state):
    conn, ids = experiment
    trial = ids["trials"][0]
    if state == "missing":
        trial = 999999999
    elif state == "finished":
        run_trial(conn, trial, deps=dependencies())
    else:
        failed_job(conn, trial)
        advance.stop_experiment(conn, ids["experiment"], "user")
    with pytest.raises(ValueError):
        advance.resume_failed_trial(conn, trial)


def test_close_exhausted_only_closes_mapped_third_failures(experiment):
    """3번 다 쓴 매핑 가능한 실패만 error 로 닫음. 매핑 못 하는 오류·3번 전 멈춘 작업은 사람이 보게 failed 로 남김."""
    conn, ids = experiment
    mapped, other = ids["trials"]
    # 같은 DB 의 다른 시험이 남긴 작업도 닫힐 수 있어 개수 대신 이 풀이들의 상태를 봅니다.
    failed_job(conn, other, attempts=1, error="env_mcp_server_down")  # 3번 전에 멈춤
    advance.close_exhausted(conn)
    assert rows(conn, "trials", ["status"], "id", other) == [("pending",)]
    failed_job(conn, other, attempts=3, error="RuntimeError")  # 매핑 못 함
    advance.close_exhausted(conn)
    assert rows(conn, "trials", ["status"], "id", other) == [("pending",)]
    failed_job(conn, mapped, attempts=3, error="lease_expired")
    assert advance.close_exhausted(conn) >= 1
    assert rows(conn, "trials", ["status", "outcome_reason"], "id", mapped) == [("error", "env_worker_lost")]
    assert advance.close_exhausted(conn) == 0
    assert rows(conn, "experiments", ["status"], "id", ids["experiment"]) == [("locked",)]  # 실험은 그대로 진행


def test_all_environment_failures_fail_the_experiment(experiment):
    """모든 풀이가 환경 오류로 닫히면 빈 리포트 대신 실험을 failed 로 끝냄 (12/18)."""
    conn, ids = experiment
    for trial in ids["trials"]:
        failed_job(conn, trial, attempts=3, error="env_mcp_server_down")
    advance.close_exhausted(conn)
    assert rows(conn, "experiments", ["status", "stop_reason"], "id", ids["experiment"]) == [("failed", "job_failed")]
    assert rows(conn, "grading_runs", ["id"], "experiment_id", ids["experiment"]) == []


def test_one_valid_trial_keeps_the_experiment_graded(experiment):
    """유효한 풀이가 하나라도 있으면 나머지가 모두 환경 오류여도 채점으로 감 (Codex 12/18 경계 시험)."""
    conn, ids = experiment
    valid, env = ids["trials"]
    run_trial(conn, valid, deps=dependencies())
    failed_job(conn, env, attempts=3, error="env_mcp_server_down")
    advance.close_exhausted(conn)
    assert rows(conn, "trials", ["status", "run_outcome"], "id", env) == [("error", "env_error")]
    assert rows(conn, "experiments", ["status"], "id", ids["experiment"]) != [("failed",)]
    assert len(rows(conn, "grading_runs", ["id"], "experiment_id", ids["experiment"])) == 1


@pytest.mark.parametrize("experiment", ["sequential"], indirect=True)
def test_middle_batch_of_environment_failures_counts_earlier_batches(experiment):
    """순차 검정(looks 2): 묶음 1 이 유효하면 묶음 2 가 모두 환경 오류여도 실험을 실패로 끝내지 않고 묶음 2 까지 채점함.
    잠그기 전에 계획을 만든 실험이라 정상 생성 경로와 같은 모양 (Codex 12/18)."""
    conn, ids = experiment
    batches = dict(conn.execute("SELECT trial_id, batch_no FROM sa_trials WHERE experiment_id=%s", (ids["experiment"],)).fetchall())
    first = [t for t in ids["trials"] if batches[t] == 1]
    second = [t for t in ids["trials"] if batches[t] == 2]
    assert len(first) == len(second) == 2   # 후보 A·B 가 같은 묶음
    for trial in first:
        run_trial(conn, trial, deps=dependencies())
    for trial in second:
        failed_job(conn, trial, attempts=3, error="env_mcp_server_down")
    advance.close_exhausted(conn)
    assert rows(conn, "experiments", ["status"], "id", ids["experiment"]) != [("failed",)]
    assert sorted(rows(conn, "grading_runs", ["upto_batch_no"], "experiment_id", ids["experiment"])) == [(1,), (2,)]


def test_drain_keeps_closing_past_the_batch_limit(experiment, engine_db, monkeypatch):
    """한 번에 닫는 한도를 넘는 소진 풀이도 --drain 이 끝나기 전에 모두 닫힘 (Codex 12/18 P2, 한도 1로 재현)."""
    from slotagent.workers.eng_serve import serve

    conn, ids = experiment
    for trial in ids["trials"]:
        failed_job(conn, trial, attempts=3, error="env_mcp_server_down")
    close = advance.close_exhausted
    monkeypatch.setattr(advance, "close_exhausted", lambda db: close(db, limit=1))
    serve(connect_to(engine_db), "drain", deps=None, stdio=None, drain=True)
    assert [rows(conn, "trials", ["status"], "id", t) for t in ids["trials"]] == [[("error",)]] * 2


def test_close_exhausted_skips_a_locked_trial(experiment, engine_db):
    """한 풀이의 잠금 대기 초과가 나머지 풀이 닫기를 막지 않음. 막힌 풀이는 다음 회차에 닫힘 (Codex 12/18 P2)."""
    conn, ids = experiment
    locked, other = ids["trials"]
    job = failed_job(conn, locked, attempts=3, error="env_mcp_server_down")
    failed_job(conn, other, attempts=3, error="env_mcp_server_down")
    with connect_to(engine_db)() as blocker, blocker.transaction():
        blocker.execute("SELECT 1 FROM sa_jobs WHERE job_id=%s FOR UPDATE", (job,))
        assert advance.close_exhausted(conn) >= 1
        assert rows(conn, "trials", ["status"], "id", locked) == [("pending",)]
        assert rows(conn, "trials", ["status"], "id", other) == [("error",)]
    assert advance.close_exhausted(conn) >= 1
    assert rows(conn, "trials", ["status"], "id", locked) == [("error",)]


def test_worker_cannot_raise_global_attempt_limit(engine_db):
    with pytest.raises(ValueError):
        run_once(connect_to(engine_db), "retry", deps=dependencies(), max_attempts=4)


def test_mcp_initialize_timeout_exhaustion_is_environment_error(experiment, engine_db):
    from test_eng_worker_stdio import config

    conn, ids = experiment
    trial = ids["trials"][0]
    run_trial(conn, ids["trials"][1], deps=dependencies())
    job = enqueue(conn, trial)
    stdio = config("init_timeout", timeout_sec=0.4)
    for _ in range(3):
        deps = dependencies()
        with pytest.raises(ToolEnvironmentError) as caught:
            run_once(connect_to(engine_db), "stdio-timeout", deps=deps, stdio=stdio)
        assert caught.value.reason == "env_mcp_server_down"
        assert not deps.model.requests
    assert rows(conn, "jobs", ["status", "attempts", "last_error"], "id", job) == [("failed", 3, "env_mcp_server_down")]
    # 세 번째 실패에서 워커가 바로 닫음 (12/18). 사람이 재개할 것이 남지 않음
    with pytest.raises(ValueError):
        advance.resume_failed_trial(conn, trial)
    assert rows(conn, "trials", ["status", "outcome_reason", "run_outcome"], "id", trial) == [
        ("error", "env_mcp_server_down", "env_error")
    ]
    assert load("experiment.json")["prereg"]["outcome_rules"]["env_error"] == "retry_then_exclude"
    grading = rows(conn, "grading_runs", ["id"], "experiment_id", ids["experiment"])[0][0]
    candidate = rows(conn, "trials", ["exp_candidate_id"], "id", ids["trials"][1])[0][0]
    units = conn.execute("SELECT * FROM analysis_units(%s,%s)", (grading, candidate)).fetchall()
    assert len(units) == 1 and units[0][2:] == (False, "env_error")
    assert rows(conn, "cost_ledger", ["id"], "ref_id", trial) == []
