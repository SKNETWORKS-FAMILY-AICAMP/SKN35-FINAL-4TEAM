import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier

import psycopg
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.api.intake_runner import Runner, submit_router
from slotagent.common import queue
from slotagent.common.llm import FakeModel, Reply
from slotagent.common.snapshot import HARNESS_VERSION
from slotagent.engine import advance
from slotagent.engine.loop import Dependencies
from slotagent.intake.runner_lease import lease_work
from slotagent.intake.runner_submission import submission_transactions
from slotagent.runner_execute import execute
from slotagent.runner_signing import sign_submission

AUTH = {"Authorization": "Bearer runner-token"}


def _assign(conn, ids, key, agent_id):
    experiment_id = ids["experiment"]
    with queue.transaction(conn):
        advance.mark_running(conn, experiment_id)
    documents = []
    for trial_id in ids["trials"]:
        advance.enqueue(conn, {"schema_version": 1, "kind": "run_trial", "trial_id": trial_id})
        job = queue.lease(conn, "integration-runner")
        assert job["payload"]["trial_id"] == trial_id
        snap, digest, prompt, seed, rep, prereg = conn.execute(
            """SELECT ec.config_snapshot, ec.config_hash, k.prompt, k.seed, t.rep, e.prereg
               FROM sa_trials t JOIN sa_experiment_candidates ec USING (experiment_candidate_id)
               JOIN sa_tasks k USING (task_id) JOIN sa_experiments e ON e.experiment_id=t.experiment_id
               WHERE t.trial_id=%s""",
            (trial_id,),
        ).fetchone()
        setting_id, price = conn.execute(
            "SELECT setting_id,value FROM sa_settings WHERE scope='global' AND key=%s",
            ("price." + snap["model"]["name"],),
        ).fetchone()
        conn.execute(
            """UPDATE sa_trials SET status='running', record_source='runner', started_at=now(), harness_version=%s
               WHERE trial_id=%s""",
            (HARNESS_VERSION, trial_id),
        )
        conn.execute(
            """INSERT INTO sa_runner_assignments(trial_id, attempt, agent_id, job_id, lease_attempt,
                   lease_id, price_setting_id) VALUES (%s,1,%s,%s,%s,%s,%s)""",
            (trial_id, agent_id, job["job_id"], job["attempts"], job["leased_by"], setting_id),
        )
        work = {
            "job": {**job["payload"], "kind": "runner_trial"},
            "lease": {"job_id": job["job_id"], "lease_id": job["leased_by"], "lease_attempt": job["attempts"]},
            "trial": {"attempt": 1, "config_snapshot": snap, "config_hash": digest},
            "task": {"prompt": prompt, "seed": seed, "rep": rep, "price": price},
            "prereg": prereg,
        }
        model = FakeModel([Reply(text='{"answer":"ok"}', in_tokens=1000, out_tokens=1000)])
        started = datetime.now(UTC).isoformat()
        trace = execute(work, Dependencies(model, lambda *_: "[]"))
        assert trace["run_outcome"] == "completed"
        documents.append(sign_submission(work, trace, key, started_at=started, finished_at=datetime.now(UTC).isoformat()))
    return documents


def test_runner_commit_and_rollback_on_postgres(experiment, engine_db, monkeypatch):
    conn, ids = experiment
    key = Ed25519PrivateKey.generate()
    agent_id = conn.execute(
        "SELECT v.agent_id FROM sa_experiments e JOIN sa_agent_versions v USING (agent_version_id) WHERE experiment_id=%s",
        (ids["experiment"],),
    ).fetchone()[0]
    first, last = _assign(conn, ids, key, agent_id)
    last_trial = ids["trials"][-1]

    def connect():
        return psycopg.connect(engine_db, autocommit=True)

    app = FastAPI()
    runners = {"runner-token": Runner(agent_id, key.public_key())}
    app.include_router(submit_router(runners.get, submission_transactions(connect)))
    client = TestClient(app, raise_server_exceptions=False)

    def submit(document):
        return client.post("/runner/v1/submit", json=document, headers=AUTH)

    def count(query, *values):
        return conn.execute(query, values).fetchone()[0]

    def receipt_count(trial_id):
        return count("SELECT count(*) FROM sa_runner_receipts JOIN sa_runner_assignments USING (runner_assignment_id) "
                     "WHERE trial_id=%s", trial_id)

    def grade_count():
        return count(
            """SELECT count(*) FROM sa_jobs j JOIN sa_grading_runs g
               ON j.payload->>'grading_run_id'=g.grading_run_id::text
               WHERE j.kind='grade' AND g.experiment_id=%s""", ids["experiment"],
        )

    barrier = Barrier(2)

    def concurrent_submit():
        barrier.wait(timeout=5)
        response = submit(first)
        assert response.status_code == 200, response.text
        return response.json()

    with ThreadPoolExecutor(max_workers=2) as pool:
        left, right = [pool.submit(concurrent_submit) for _ in range(2)]
        assert left.result(timeout=10) == right.result(timeout=10)
    assert receipt_count(ids["trials"][0]) == 1
    assert count("SELECT count(*) FROM sa_spans WHERE trial_id=%s", ids["trials"][0]) == 1
    assert grade_count() == 0

    finish = queue.finish
    before_rollback = []

    def abort_after_finish(tx_conn, job):
        finish(tx_conn, job)
        before_rollback.append(tx_conn.execute("SELECT count(*) FROM sa_jobs WHERE kind='grade'").fetchone()[0])
        raise RuntimeError("Abort after enqueue and queue completion")

    with monkeypatch.context() as patch:
        patch.setattr(queue, "finish", abort_after_finish)
        assert submit(last).status_code == 500
    assert before_rollback == [1]
    assert count("SELECT status FROM sa_trials WHERE trial_id=%s", last_trial) == "running"
    assert conn.execute("SELECT signature,finished_at FROM sa_trials WHERE trial_id=%s", (last_trial,)).fetchone() == (
        None, None
    )
    last_job = last["payload"]["lease"]["job_id"]
    assert count("SELECT status FROM sa_jobs WHERE job_id=%s", last_job) == "leased"
    assert count("SELECT count(*) FROM sa_spans WHERE trial_id=%s", last_trial) == 0
    assert count("SELECT count(*) FROM sa_cost_ledger WHERE source='trial' AND ref_id=%s", last_trial) == 0
    assert receipt_count(last_trial) == 0
    assert count("SELECT count(*) FROM sa_grading_runs WHERE experiment_id=%s", ids["experiment"]) == 0
    assert grade_count() == 0

    def expire_during_finish(tx_conn, job):
        tx_conn.execute("UPDATE sa_jobs SET lease_until=now()-interval '1 second' WHERE job_id=%s", (job["job_id"],))
        finish(tx_conn, job)

    with monkeypatch.context() as patch:
        patch.setattr(queue, "finish", expire_during_finish)
        assert submit(last).status_code == 410
    assert grade_count() == 0
    assert receipt_count(last_trial) == 0
    assert count("SELECT status FROM sa_trials WHERE trial_id=%s", last_trial) == "running"

    conn.execute("UPDATE sa_jobs SET lease_until=now()-interval '1 second' WHERE job_id=%s", (last_job,))
    assert submit(last).status_code == 410
    conn.execute("UPDATE sa_jobs SET lease_until=now()+interval '10 minutes' WHERE job_id=%s", (last_job,))
    response = submit(last)
    assert response.status_code == 200, response.text
    assert count("SELECT status FROM sa_trials WHERE trial_id=%s", last_trial) == "finished"
    assert count("SELECT signature FROM sa_trials WHERE trial_id=%s", last_trial) == last["signature"]["value_base64"]
    assert count("SELECT status FROM sa_jobs WHERE job_id=%s", last_job) == "done"
    assert count("SELECT count(*) FROM sa_spans WHERE trial_id=%s", last_trial) == 1
    assert count("SELECT cost_krw FROM sa_cost_ledger WHERE source='trial' AND ref_id=%s", last_trial) == 3
    assert receipt_count(last_trial) == 1
    assert grade_count() == 1
    assert submit(last).json() == response.json()
    assert grade_count() == 1


@pytest.mark.parametrize("experiment", ["role_models"], indirect=True)
def test_runner_prices_each_role_with_the_model_it_was_assigned(experiment, engine_db):
    """배정 → 러너 실행 → 서명 → 제출. 배정 뒤 가격이 바뀌어도 배정 때 가격, 역할과 다른 모델은 거절."""
    conn, ids = experiment
    key = Ed25519PrivateKey.generate()
    agent_id, main, other = conn.execute(
        """SELECT v.agent_id, c.config_snapshot->'model'->>'name', c.config_snapshot->'roles'->1->>'model'
             FROM sa_experiments e JOIN sa_agent_versions v USING (agent_version_id)
             JOIN sa_experiment_candidates c USING (experiment_id) WHERE experiment_id=%s LIMIT 1""", (ids["experiment"],)).fetchone()

    def set_price(value):
        conn.execute("INSERT INTO sa_settings(scope,scope_ref,key,value) VALUES ('global','',%s,%s)",
                     ("price." + other, Jsonb({"in_per_1k_krw": value, "out_per_1k_krw": 0})))

    set_price(10)
    for trial_id in ids["trials"]:
        conn.execute("UPDATE sa_trials SET record_source='runner' WHERE trial_id=%s", (trial_id,))
        conn.execute("INSERT INTO sa_jobs(kind,payload) VALUES ('runner_trial',%s)",
                     (Jsonb({"schema_version": 1, "kind": "runner_trial", "trial_id": trial_id}),))
    app = FastAPI()
    app.include_router(submit_router({"runner-token": Runner(agent_id, key.public_key())}.get,
                                     submission_transactions(lambda: psycopg.connect(engine_db, autocommit=True))))
    client = TestClient(app, raise_server_exceptions=False)

    def play(change=lambda trace: None):
        work = json.loads(json.dumps(lease_work(conn, agent_id), default=str))
        set_price(99)
        started = datetime.now(UTC).isoformat()
        model = FakeModel([Reply(text="앞", in_tokens=1000, out_tokens=0), Reply(text="끝", in_tokens=1000, out_tokens=0)])
        trace = execute(work, Dependencies(model, lambda *_: "[]"))
        assert [r["model"] for r in model.requests] == [main, other]
        assert trace["usage"]["cost_krw"] == 11
        change(trace)
        return work, client.post("/runner/v1/submit", headers=AUTH, json=sign_submission(
            work, trace, key, started_at=started, finished_at=datetime.now(UTC).isoformat()))

    work, response = play()
    assert response.status_code == 200, response.text
    assert set(work["task"]["prices"]) == {main, other}
    saved = conn.execute("SELECT cost_krw FROM sa_cost_ledger WHERE source='trial' AND ref_id=%s ORDER BY cost_krw",
                         (work["job"]["trial_id"],)).fetchall()
    assert saved == [(1,), (10,)]
    conn.execute("INSERT INTO sa_settings(scope,scope_ref,key,value) VALUES ('global','',%s,%s)",
                 ("price." + other, Jsonb({"in_per_1k_krw": 10, "out_per_1k_krw": 0})))

    def cheaper(trace):   # 비싼 역할의 호출을 싼 기본 모델이라고 적어 냄
        trace["spans"][1]["name"] = main

    work, response = play(cheaper)
    assert response.status_code >= 400
    assert conn.execute("SELECT count(*) FROM sa_cost_ledger WHERE source='trial' AND ref_id=%s",
                        (work["job"]["trial_id"],)).fetchone() == (0,)
