"""① 먼 DB 에서 풀이가 느려지지 않게 왕복 수를 지키고, 줄인 확인이 취소·소유권 검사를 빠뜨리지 않는지 확인합니다."""

import psycopg
import pytest
from test_eng_costs import case as case
from test_eng_costs import ledger, states
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.common.llm import FakeModel, Reply, ToolCall
from slotagent.engine import advance, worker
from slotagent.engine.loop import Dependencies, RunCancelled
from slotagent.workers.eng_main import run_once

ARGS = '{"owner":"acme","repo":"ops-service","state":"open"}'


def calls(count, tag="c"):
    return Reply(tool_calls=tuple(ToolCall(f"{tag}{i}", "list_issues", ARGS) for i in range(count)), in_tokens=100, out_tokens=10)


def test_trial_round_trips(case, engine_db, monkeypatch):
    """모델 4번·도구 6번 풀이. 12/28 에 고치기 전 312번(임대 연장 제외)."""
    conn, ids, trial, job_id = case
    trips, wait = [], psycopg.Connection.wait

    def counted(self, *args, **kwargs):
        if self is not conn:
            trips.append(1)
        return wait(self, *args, **kwargs)

    monkeypatch.setattr(psycopg.Connection, "wait", counted)
    model = FakeModel([calls(2, "a"), calls(2, "b"), calls(2, "c"), Reply(text="끝", in_tokens=100, out_tokens=10)])
    assert run_once(lambda: psycopg.connect(engine_db), "w", deps=Dependencies(model, lambda *a: "[]"))
    assert states(conn, trial, job_id) == (("finished", 1), ("done", 1))
    assert ledger(conn, trial)[0] == 4
    # 묶어 저장해도 순서와 span 번호의 짝이 그대로인지
    kinds = [r[0] for r in conn.execute("SELECT kind FROM sa_spans WHERE trial_id=%s ORDER BY span_id", (trial,))]
    assert kinds == [r[0] for r in conn.execute("SELECT kind FROM sa_spans WHERE trial_id=%s ORDER BY seq", (trial,))]
    assert len(trips) <= 145, len(trips)


@pytest.mark.parametrize("interval,expected", [(0.0, 1), (60.0, 3)])
def test_stop_between_tools(case, engine_db, monkeypatch, interval, expected):
    """도구 사이에서는 간격 안이면 늦게 알아채지만, 다음 모델 호출은 보내지 않고 결과도 저장하지 않습니다."""
    conn, ids, trial, job_id = case
    monkeypatch.setattr(worker, "OWNER_CHECK_SEC", interval)
    ran = []

    def tool(*args):
        ran.append(args)
        if len(ran) == 1:
            advance.stop_experiment(conn, ids["experiment"], "user")
        return "[]"

    deps = Dependencies(FakeModel([calls(3), Reply(text="끝", in_tokens=100, out_tokens=10)]), tool)
    with pytest.raises(RunCancelled):
        run_once(lambda: psycopg.connect(engine_db), "w", deps=deps)
    assert len(ran) == expected
    assert len(deps.model.requests) == 1
    assert states(conn, trial, job_id)[0][0] == "cancelled"
    assert conn.execute("SELECT count(*) FROM sa_spans WHERE trial_id=%s", (trial,)).fetchone() == (0,)


def test_sending_writes_checks_every_time(case, engine_db, monkeypatch):
    """밖으로 쓰기를 보내는 실행은 간격과 상관없이 도구마다 확인합니다."""
    conn, ids, trial, _ = case
    monkeypatch.setattr(worker, "OWNER_CHECK_SEC", 60.0)
    ran = []

    def tool(*args):
        ran.append(args)
        advance.stop_experiment(conn, ids["experiment"], "user")
        return "[]"

    deps = Dependencies(FakeModel([calls(3)]), tool, send_write=lambda *args: "{}")
    with pytest.raises(RunCancelled):
        run_once(lambda: psycopg.connect(engine_db), "w", deps=deps)
    assert len(ran) == 1


def change_during_budget(monkeypatch, change):
    """풀이가 시작된 뒤 첫 모델 호출의 예산 확인 도중에 change() 를 한 번 부릅니다."""
    check, start, done = advance.check_budget, worker._execute_trial, []

    def execute(*args, **kwargs):
        def budget(*a, **k):
            allowed = check(*a, **k)
            if not done:
                done.append(1)
                change()
            return allowed

        monkeypatch.setattr(advance, "check_budget", budget)
        return start(*args, **kwargs)

    monkeypatch.setattr(worker, "_execute_trial", execute)
    return done


@pytest.mark.parametrize("how", ["stop", "expire"])
def test_no_model_call_after_loss_during_budget(case, engine_db, monkeypatch, how):
    conn, ids, trial, job_id = case

    def change():
        if how == "stop":
            advance.stop_experiment(conn, ids["experiment"], "user")
        else:
            conn.execute("UPDATE sa_jobs SET lease_until=clock_timestamp()-interval '1 second' WHERE job_id=%s", (job_id,))

    done = change_during_budget(monkeypatch, change)
    deps = Dependencies(FakeModel([Reply(text="끝", in_tokens=100, out_tokens=10)]), lambda *a: "[]")
    with pytest.raises(RunCancelled):
        run_once(lambda: psycopg.connect(engine_db), "w", deps=deps)
    assert done and not deps.model.requests


def test_lease_renews_during_budget(case, engine_db, monkeypatch):
    """예산 확인이 작업 행을 잠그면 하트비트가 임대를 연장하지 못합니다 (12/28 Codex)."""
    conn, ids, trial, job_id = case

    def renew():
        with psycopg.connect(engine_db, autocommit=True) as heartbeat:
            heartbeat.execute("SET lock_timeout='200ms'")
            heartbeat.execute("UPDATE sa_jobs SET lease_until=lease_until+interval '1 second' WHERE job_id=%s", (job_id,))

    done = change_during_budget(monkeypatch, renew)
    deps = Dependencies(FakeModel([Reply(text="끝", in_tokens=100, out_tokens=10)]), lambda *a: "[]")
    assert run_once(lambda: psycopg.connect(engine_db), "w", deps=deps)
    assert done and states(conn, trial, job_id) == (("finished", 1), ("done", 1))
