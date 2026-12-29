"""① 러너 풀이가 정식 큐에서 만들어지고 배정·회수·중단·재개되는지 실제 임시 DB에서 확인합니다."""

import psycopg
import pytest
from fastapi.testclient import TestClient
from test_eng_queue import clean_queue as clean_queue
from test_eng_queue import expire
from test_eng_worker import dependencies
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.api.eng_app import create_app
from slotagent.common import queue
from slotagent.common.checks import CheckError
from slotagent.engine import advance, runner_queue
from slotagent.engine.lock import lock_and_enqueue
from slotagent.workers.eng_main import run_once


def one(conn, query, *values):
    return conn.execute(query, values).fetchone()[0]


def runner_experiment(conn, source):
    """기준 실험을 러너 연결 에이전트의 초안으로 복사합니다."""
    agent = one(conn, """INSERT INTO sa_agents(owner_id,name) SELECT created_by,'러너 검사' FROM sa_experiments
                         WHERE experiment_id=%s RETURNING agent_id""", source)
    version = one(conn, """INSERT INTO sa_agent_versions(agent_id,version_no,connection_type,model_provider,control_level,
                             model,temperature,instructions,spec,spec_hash)
                           SELECT %s,1,'runner',v.model_provider,v.control_level,v.model,v.temperature,v.instructions,v.spec,v.spec_hash
                           FROM sa_agent_versions v JOIN sa_experiments e USING (agent_version_id)
                           WHERE e.experiment_id=%s RETURNING agent_version_id""", agent, source)
    slot = one(conn, """INSERT INTO sa_slots(agent_version_id,name,service,access,comparable)
                        SELECT %s,s.name,s.service,s.access,s.comparable FROM sa_slots s JOIN sa_experiments e USING (slot_id)
                        WHERE e.experiment_id=%s RETURNING slot_id""", version, source)
    conn.execute("""INSERT INTO sa_candidates(slot_id,label,name,component_kind,component_spec,spec_hash,is_baseline)
                    SELECT %s,c.label,c.name,c.component_kind,c.component_spec,c.spec_hash,c.is_baseline
                    FROM sa_candidates c JOIN sa_experiments e USING (slot_id) WHERE e.experiment_id=%s""", (slot, source))
    exp = one(conn, """INSERT INTO sa_experiments(kind,agent_version_id,slot_id,pack_version_id,reps,prereg,plan,budget_krw,created_by)
                       SELECT kind,%s,%s,pack_version_id,reps,prereg,plan,budget_krw,created_by
                       FROM sa_experiments WHERE experiment_id=%s RETURNING experiment_id""", version, slot, source)
    conn.execute("""INSERT INTO sa_experiment_candidates(experiment_id,candidate_id,label,role,config_snapshot,config_hash,template_scope)
                    SELECT %s,c.candidate_id,o.label,o.role,o.config_snapshot,o.config_hash,o.template_scope
                    FROM sa_experiment_candidates o JOIN sa_candidates c ON c.label=o.label AND c.slot_id=%s
                    WHERE o.experiment_id=%s""", (exp, slot, source))
    return agent, exp


@pytest.fixture
def runner(experiment):
    conn, ids = experiment
    agent, exp = runner_experiment(conn, ids["experiment"])
    assert lock_and_enqueue(conn, exp)["trials_total"] == 2
    yield conn, agent, exp, ids
    advance.stop_experiment(conn, exp, "user")


def assign(conn, agent):
    with queue.transaction(conn):
        return runner_queue.assign_trial(conn, agent, "pc")


def state(conn, trial_id):
    return conn.execute("""SELECT j.status,j.attempts,t.status,t.attempt FROM sa_trials t
                           JOIN sa_jobs j ON j.payload->>'trial_id'=t.trial_id::text WHERE t.trial_id=%s""",
                        (trial_id,)).fetchone()


def test_runner_jobs_are_created_at_start_and_hidden_from_platform_worker(runner, engine_db):
    conn, agent, exp, _ = runner
    assert conn.execute("""SELECT DISTINCT t.record_source,j.kind FROM sa_trials t
                           JOIN sa_jobs j ON j.payload->>'trial_id'=t.trial_id::text WHERE t.experiment_id=%s""",
                        (exp,)).fetchall() == [("runner", "runner_trial")]
    deps = dependencies()
    assert not run_once(lambda: psycopg.connect(engine_db), "platform", deps=deps)
    assert not deps.model.requests
    given = assign(conn, agent)
    assert state(conn, given.trial["trial_id"]) == ("leased", 1, "running", 1)
    assert given.trial["attempt"] == 1 and given.trial["prereg"] and given.config_snapshot["model"]["name"]
    assert given.price.calculate(1000, 1000) == 3
    assert queue.renew(conn, given.job)


def test_only_the_agents_own_jobs_are_assigned(runner):
    conn, agent, _, ids = runner
    other, other_exp = runner_experiment(conn, ids["experiment"])
    assert assign(conn, other) is None
    for bad in (None, 0, True):
        with pytest.raises(ValueError):
            assign(conn, bad)
    lock_and_enqueue(conn, other_exp)
    mine = {assign(conn, agent).trial["trial_id"] for _ in range(2)}
    assert assign(conn, agent) is None
    assert assign(conn, other).trial["trial_id"] not in mine
    advance.stop_experiment(conn, other_exp, "user")


def test_assignment_rolls_back_with_the_callers_transaction(runner):
    conn, agent, _, _ = runner
    with pytest.raises(RuntimeError), queue.transaction(conn):
        trial = runner_queue.assign_trial(conn, agent, "pc").trial["trial_id"]
        raise RuntimeError("배정 기록 저장 장애")
    assert state(conn, trial) == ("queued", 0, "pending", 1)
    with pytest.raises(ValueError):
        runner_queue.assign_trial(conn, agent, "pc")  # 트랜잭션 없이 부르면 거절


def test_expired_lease_is_reassigned_up_to_the_limit_then_closed(runner):
    conn, agent, exp, _ = runner
    given = assign(conn, agent)
    trial, first = given.trial["trial_id"], given.job
    for attempt in (1, 2, 3):
        assert state(conn, trial) == ("leased", attempt, "running", attempt)
        expire(conn, given.job)
        assert runner_queue.reclaim_expired(conn) == 1
        if attempt < 3:
            given = assign(conn, agent)
            assert given.trial["trial_id"] == trial and given.trial["attempt"] == attempt + 1
    # 세 번째 회수에서 바로 error 로 닫음 (12/18). 예전에는 pending 으로 남아 사람이 resume_failed_trial 을 불러야 했음
    assert state(conn, trial) == ("failed", 3, "error", 4)
    with conn.transaction(), pytest.raises(queue.LeaseLost):
        queue.guard(conn, first)
    assert assign(conn, agent).trial["trial_id"] != trial
    assert conn.execute("SELECT status,outcome_reason FROM sa_trials WHERE trial_id=%s", (trial,)).fetchone() == (
        "error", "env_worker_lost")


def test_failed_runner_job_lets_a_person_abandon_the_experiment(runner):
    conn, agent, exp, _ = runner
    queue.fail(conn, assign(conn, agent).job, retry=False)
    assert advance.abandon_failed_experiment(conn, exp) == 2
    assert one(conn, "SELECT status FROM sa_experiments WHERE experiment_id=%s", exp) == "failed"


def test_stop_cancels_waiting_jobs_and_platform_worker_clears_the_dead_runner(runner, engine_db):
    conn, agent, exp, _ = runner
    given = assign(conn, agent)
    advance.stop_experiment(conn, exp, "user")
    assert assign(conn, agent) is None
    expire(conn, given.job)
    assert not run_once(lambda: psycopg.connect(engine_db), "platform", deps=dependencies())
    assert conn.execute("""SELECT DISTINCT j.status,t.status FROM sa_trials t
                           JOIN sa_jobs j ON j.payload->>'trial_id'=t.trial_id::text WHERE t.experiment_id=%s""",
                        (exp,)).fetchall() == [("cancelled", "cancelled")]


def test_environment_error_retry_goes_back_to_the_runner(runner):
    conn, agent, _, _ = runner
    given = assign(conn, agent)
    trial = given.trial["trial_id"]
    with queue.transaction(conn):
        queue.guard(conn, given.job)
        conn.execute("""UPDATE sa_trials SET status='error',run_outcome='env_error',outcome_reason='env_mcp_server_down',
                        finished_at=now() WHERE trial_id=%s""", (trial,))
        new = advance.retry_env_error(conn, trial)
        queue.finish(conn, given.job)
    assert conn.execute("""SELECT t.run_no,t.record_source,j.kind FROM sa_trials t
                           JOIN sa_jobs j ON j.payload->>'trial_id'=t.trial_id::text WHERE t.trial_id=%s""",
                        (new,)).fetchone() == (2, "runner", "runner_trial")


def test_runner_start_rejects_test_space_writes_until_runner_sends_them(experiment):
    conn, ids = experiment
    _, exp = runner_experiment(conn, ids["experiment"])
    conn.execute("""UPDATE sa_experiment_candidates SET config_snapshot = jsonb_set(config_snapshot, '{tools}',
                      COALESCE(config_snapshot->'tools','[]') || '[{"name":"create_issue","access":"write","write_mode":"test_space"}]')
                    WHERE experiment_id=%s AND label='B'""", (exp,))
    with pytest.raises(CheckError) as err:
        lock_and_enqueue(conn, exp)
    assert err.value.code == "not_lockable" and "B:create_issue" in err.value.errors[0]
    assert one(conn, "SELECT status FROM sa_experiments WHERE experiment_id=%s", exp) == "draft"
    assert one(conn, "SELECT count(*) FROM sa_trials WHERE experiment_id=%s", exp) == 0


def test_progress_screen_knows_the_runner_is_missing(runner, engine_db, monkeypatch):
    conn, agent, exp, ids = runner
    monkeypatch.delenv("SLOTAGENT_PUBLIC_URL", raising=False)
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(conn.execute("SELECT created_by FROM sa_experiments WHERE experiment_id=%s", (exp,)).fetchone()[0]))
    client = TestClient(create_app(lambda: psycopg.connect(engine_db, autocommit=True)))
    ask = lambda number=exp: client.get(f"/api/experiments/{number}/runner")  # noqa: E731
    assert ask().json() == {"connection": "runner", "agent_id": agent, "linked": False, "waiting": True, "providers": ["openai"], "servers": ["github"]}
    assert ask(ids["experiment"]).json() == {"connection": None}   # 서버가 푸는 실험
    assert ask(10**9).status_code == 404
    given = assign(conn, agent)
    assert given and ask().json()["waiting"] is False   # 한 개를 푸는 중. 나머지가 줄에 있어도 기다리는 것이 아님
    conn.execute("UPDATE sa_jobs SET lease_until=now()-interval '5 minutes', updated_at=now()-interval '5 minutes' WHERE lease_until IS NOT NULL")
    assert ask().json()["waiting"] is True   # 풀다가 꺼진 러너
    advance.stop_experiment(conn, exp, "user")
    assert ask().json()["waiting"] is False
