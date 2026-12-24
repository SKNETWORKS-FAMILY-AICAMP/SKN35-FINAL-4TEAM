"""① 점검 스크립트: 멈춘 실험을 가려내고 비용을 더하며, DB 를 바꾸지 않습니다."""

import sys
from pathlib import Path

import psycopg
import pytest
from test_eng_queue import clean_queue as clean_queue
from test_eng_resume import enqueue, failed_job
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.common import queue

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import eng_ops_check as ops  # noqa: E402


@pytest.fixture
def started(experiment):
    conn, data = experiment
    return conn, data["experiment"], data["trials"]


def check(conn, exp, minutes=0):
    """잠근 시각은 DB 가 못 바꾸게 막으므로, 기준 0분으로 '방금부터 기록이 없음'을 멈춤으로 봅니다."""
    row = next(r for r in ops.collect(conn, minutes)["experiments"] if r["experiment_id"] == exp)
    return row["state"], row["reason"]


def test_queued_without_worker_then_live_then_expired_lease(started):
    conn, exp, trials = started
    assert check(conn, exp) == (ops.STALLED, "안 끝났는데 남은 작업이 없음")
    enqueue(conn, trials[0])
    assert check(conn, exp) == (ops.STALLED, "대기 작업을 가져가는 워커가 없음")
    job = queue.lease(conn, "w")
    conn.execute("UPDATE sa_jobs SET updated_at=now()+interval '1 hour' WHERE job_id=%s", (job["job_id"],))   # 임대 연장은 진행이 아님
    assert check(conn, exp)[0] == ops.STALLED and "새 기록이 없음" in check(conn, exp)[1]
    conn.execute("UPDATE sa_jobs SET lease_until=now()-interval '1 minute' WHERE job_id=%s", (job["job_id"],))
    assert "회수하지 않음" in check(conn, exp)[1]


def test_recent_model_call_is_progress_and_cost_is_summed(started):
    conn, exp, trials = started
    before = ops.collect(conn)["cost"]
    assert check(conn, exp)[0] == ops.STALLED and check(conn, exp, 30) == (ops.ACTIVE, "")
    for hours, cost in ((48, 100), (-1, 20)):   # -1 = 한 시간 뒤. 잠근 시각보다 새 기록
        conn.execute(
            """INSERT INTO sa_cost_ledger(occurred_at,source,ref_id,experiment_id,model,in_tokens,out_tokens,cost_krw)
               VALUES (now()-%s*interval '1 hour','judge',NULL,%s,'ops-model',1,1,%s)""", (hours, exp, cost))
    result = ops.collect(conn)
    assert check(conn, exp) == (ops.ACTIVE, "")
    assert (result["cost"]["total"] - before["total"], result["cost"]["day"] - before["day"]) == (120, 20)
    assert {"model": "ops-model", "cost": 120} in result["cost"]["models"]
    assert "ops-model: 120원" in ops.show(result, 30)


def test_failed_job_needs_a_person_even_when_recent(started):
    conn, exp, trials = started
    job = failed_job(conn, trials[0], attempts=3, error="RuntimeError")
    state, reason = check(conn, exp, 30)
    assert state == ops.NEEDS_PERSON and f"작업 {job} run_trial: RuntimeError" in reason


def test_busy_worker_means_waiting():
    row = {"idle_min": 60, "leased": 0, "expired": 0, "queued": 2, "runner_queued": 0}
    assert ops.judge(row, [], 30, True)[0] == ops.WAITING
    assert "러너" in ops.judge(row | {"queued": 0, "runner_queued": 2}, [], 30, True)[1]


def test_main_uses_read_only_transaction(started, engine_db, monkeypatch, capsys):
    opened = []

    def connect():
        opened.append(psycopg.connect(engine_db))
        return opened[0]

    seen = []
    real = ops.collect
    monkeypatch.setattr(ops, "connect", connect)
    monkeypatch.setattr(ops, "collect", lambda conn, m: (
        seen.append(conn.execute("SHOW transaction_read_only").fetchone()[0]), real(conn, m))[1])
    monkeypatch.setattr(ops.sys.stdout, "reconfigure", lambda **_: None, raising=False)
    assert ops.main(["--minutes", "0"]) == 0
    out = capsys.readouterr().out
    assert seen == ["on"] and f"[멈춤] 실험 {started[1]} " in out and "누적 비용" in out
