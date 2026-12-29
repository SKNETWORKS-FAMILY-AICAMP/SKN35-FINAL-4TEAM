"""① 실험 실행·중지·상태 API: HTTP 로 부르고 실제 임시 DB 를 확인합니다."""

import os
import subprocess
import sys
import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient
from test_eng_pipeline import by_rules, only_this, prepare
from test_eng_queue import clean_queue as clean_queue
from test_eng_resume import failed_job
from test_eng_worker import dependencies
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.api.eng_app import create_app
from slotagent.common import contracts
from slotagent.engine import advance
from slotagent.engine.worker import run_trial
from slotagent.grading.eng_pipeline import grade
from slotagent.workers.eng_main import grade_once


@pytest.fixture
def owner(experiment, monkeypatch):
    """요청하는 사람을 픽스처 실험의 주인으로 정합니다."""
    conn, data = experiment
    user = conn.execute(
        "SELECT created_by FROM sa_experiments WHERE experiment_id=%s", (data["experiment"],)).fetchone()[0]
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(user))
    return user


@pytest.fixture
def client(engine_db, owner):
    app = create_app(lambda: psycopg.connect(engine_db, autocommit=True))
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def draft(experiment):
    """이미 잠긴 픽스처를 복사해 초안 실험을 만듭니다."""
    conn, data = experiment
    source = data["experiment"]
    new = conn.execute(
        """INSERT INTO sa_experiments(kind,agent_version_id,slot_id,pack_version_id,reps,prereg,plan,budget_krw,created_by)
           SELECT kind,agent_version_id,slot_id,pack_version_id,reps,prereg,plan,budget_krw,created_by
           FROM sa_experiments WHERE experiment_id=%s RETURNING experiment_id""",
        (source,),
    ).fetchone()[0]
    conn.execute(
        """INSERT INTO sa_experiment_candidates(experiment_id,candidate_id,label,role,config_snapshot,config_hash,template_scope)
           SELECT %s,candidate_id,label,role,config_snapshot,config_hash,template_scope
           FROM sa_experiment_candidates WHERE experiment_id=%s""",
        (new, source),
    )
    return conn, new


def url(exp, action):
    return f"/api/experiments/{exp}/{action}"


def ok(response, part="status_response"):
    assert response.status_code == 200, response.text
    return contracts.validate("api", response.json(), part=part)


def refused(response, status, code):
    assert (response.status_code, response.json()["code"]) == (status, code), response.text
    contracts.validate("api", response.json(), part="error")


def run_jobs(conn, exp):
    return conn.execute(
        """SELECT count(*) FROM sa_jobs j JOIN sa_trials t ON t.trial_id=(j.payload->>'trial_id')::bigint
           WHERE j.kind='run_trial' AND t.experiment_id=%s""",
        (exp,),
    ).fetchone()[0]


def test_stranger_gets_same_404_and_changes_nothing(client, draft, owner, monkeypatch):
    conn, exp = draft
    stranger = conn.execute(
        "INSERT INTO sa_users(email,name) VALUES (gen_random_uuid()::text,'남') RETURNING user_id").fetchone()[0]
    calls = [("POST", "run"), ("GET", "status"), ("GET", "results"), ("GET", "results?final=true"), ("POST", "stop"),
             ("POST", "abandon"), ("POST", "jobs/1/resume")]

    def blocked():
        monkeypatch.setenv("SLOTAGENT_USER_ID", str(stranger))
        for method, action in calls:
            response = client.request(method, url(exp, action))
            refused(response, 404, "not_found")
            assert response.json() == client.request(method, url(2**62, action)).json()
        monkeypatch.setenv("SLOTAGENT_USER_ID", str(owner))

    blocked()
    assert run_jobs(conn, exp) == 0 and ok(client.get(url(exp, "status")))["status"] == "draft"
    ok(client.post(url(exp, "run")), "run_response")
    blocked()
    assert ok(client.get(url(exp, "status")))["status"] == "running"
    monkeypatch.delenv("SLOTAGENT_USER_ID")
    for method, action in calls:
        refused(client.request(method, url(exp, action)), 501, "internal")


def test_draft_run_stop(client, draft):
    conn, exp = draft
    before = ok(client.get(url(exp, "status")))
    assert (before["status"], before["trials_total"], before["trials"]["pending"]) == ("draft", 2, 2)
    first = ok(client.post(url(exp, "run")), "run_response")
    assert first == {"experiment_id": exp, "status": "running", "trials_total": 2}
    assert ok(client.post(url(exp, "run")), "run_response") == first and run_jobs(conn, exp) == 2
    stopped = ok(client.post(url(exp, "stop")))
    assert (stopped["status"], stopped["stop_reason"], stopped["trials"]["cancelled"]) == ("stopped", "user", 2)
    assert ok(client.post(url(exp, "stop"), json={})) == stopped
    refused(client.post(url(exp, "run")), 409, "experiment_locked")
    left = conn.execute(
        """SELECT DISTINCT j.status FROM sa_jobs j JOIN sa_trials t ON t.trial_id=(j.payload->>'trial_id')::bigint
           WHERE j.kind='run_trial' AND t.experiment_id=%s""",
        (exp,),
    ).fetchall()
    assert left == [("cancelled",)]


def test_status_follows_run_and_grading(client, experiment):
    conn, data, run_id = prepare(experiment)
    body = ok(client.get(url(data["experiment"], "status")))
    assert body["trials"]["finished"] == body["trials_total"] == 2 and body["cost_krw"] == pytest.approx(0.528)
    assert (body["budget_krw"], body["latest_grading_run_id"], body["latest_analysis_id"]) == (100, run_id, None)
    grade(conn, run_id, classify=by_rules)
    assert ok(client.get(url(data["experiment"], "status")))["latest_grading_run_id"] == run_id


def test_progress_shows_time_and_counts_but_no_result(client, draft, experiment):
    assert ok(client.get(url(draft[1], "status")))["progress"] is None
    conn, data, run_id = prepare(experiment)
    exp = data["experiment"]
    before = ok(client.get(url(exp, "status")))["progress"]
    assert before["grading"] == {"graded": 0, "total": 2} and before["elapsed_sec"] >= 0
    assert [t["status"] for t in before["recent_trials"]] == ["ended"] * 2
    assert {t["trial_id"] for t in before["recent_trials"]} == set(data["trials"])
    plan = conn.execute("SELECT plan->'tasks' FROM sa_experiments WHERE experiment_id=%s", (exp,)).fetchone()[0]
    for trial in before["recent_trials"]:
        # 성공·실패나 실패 이유가 새면 도중에 결과를 보고 멈출 수 있음
        assert set(trial) == {"trial_id", "label", "task_no", "rep", "run_no", "status", "sec"}
        task, rep = conn.execute("SELECT task_id, rep FROM sa_trials WHERE trial_id=%s", (trial["trial_id"],)).fetchone()
        assert (plan[trial["task_no"] - 1]["task_id"], trial["rep"]) == (task, rep + 1)
    grade(conn, run_id, classify=by_rules)
    assert ok(client.get(url(exp, "status")))["progress"]["grading"] == {"graded": 2, "total": 2}


def test_progress_lists_running_first_and_stops_the_clock(client, experiment):
    conn, data = experiment
    exp, (first, second) = data["experiment"], data["trials"][:2]
    run_trial(conn, first, deps=dependencies())
    conn.execute("SET session_replication_role = replica")
    conn.execute("UPDATE sa_trials SET status='running', started_at=now()-interval '40 seconds' WHERE trial_id=%s", (second,))
    conn.execute("UPDATE sa_experiments SET locked_at=now()-interval '1 hour' WHERE experiment_id=%s", (exp,))
    conn.execute("UPDATE sa_trials SET finished_at=now()-interval '50 minutes', status='error', run_outcome='timeout', "
                 "outcome_reason='timeout_wall_clock' WHERE trial_id=%s", (first,))   # 시간 초과도 ended 로만 보임
    conn.execute("SET session_replication_role = DEFAULT")
    now = ok(client.get(url(exp, "status")))["progress"]
    assert [(t["trial_id"], t["status"]) for t in now["recent_trials"]] == [(second, "running"), (first, "ended")]
    assert 40 <= now["recent_trials"][0]["sec"] < 60 and 3600 <= now["elapsed_sec"] < 3660 and now["grading"] is None
    conn.execute("SET session_replication_role = replica")
    conn.execute("UPDATE sa_trials SET status='cancelled' WHERE trial_id=%s", (second,))
    conn.execute("UPDATE sa_experiments SET status='stopped', stop_reason='user' WHERE experiment_id=%s", (exp,))
    conn.execute("SET session_replication_role = DEFAULT")
    after = ok(client.get(url(exp, "status")))["progress"]
    assert 600 <= after["elapsed_sec"] < 605 and [t["trial_id"] for t in after["recent_trials"]] == [first]


def test_env_rerun_counts_last_run_only(client, experiment):
    from slotagent.engine.loop import ToolEnvironmentError

    def down(*a):
        raise ToolEnvironmentError()

    conn, data = experiment
    trial = data["trials"][0]
    run_trial(conn, trial, deps=dependencies(down))   # 환경 오류 → 워커가 run_no=2 행을 자동으로 만듦
    body = ok(client.get(url(data["experiment"], "status")))
    assert (body["trials_total"], body["env_reruns"]) == (2, 1)
    assert body["trials"] == {"pending": 2, "running": 0, "finished": 0, "error": 0, "cancelled": 0}


def test_stop_keeps_finished_trials(client, experiment):
    conn, data = experiment
    run_trial(conn, data["trials"][0], deps=dependencies())
    body = ok(client.post(url(data["experiment"], "stop")))
    assert (body["trials"]["finished"], body["trials"]["cancelled"]) == (1, 1)


@pytest.mark.parametrize("state", ["done", "failed"])
def test_ended_experiment_is_not_changed(client, experiment, state):
    conn, data = experiment
    conn.execute("SET session_replication_role = replica")
    conn.execute("UPDATE sa_experiments SET status=%s WHERE experiment_id=%s", (state, data["experiment"]))
    conn.execute("SET session_replication_role = DEFAULT")
    for action in ("stop", "run"):
        refused(client.post(url(data["experiment"], action)), 409, "experiment_locked")
    assert conn.execute(
        "SELECT count(*) FROM sa_trials WHERE experiment_id=%s AND status='cancelled'", (data["experiment"],)
    ).fetchone() == (0,)


def test_draft_cannot_be_stopped(client, draft):
    refused(client.post(url(draft[1], "stop")), 409, "not_lockable")
    assert ok(client.get(url(draft[1], "status")))["status"] == "draft"


def test_draft_without_candidates(client, draft):
    conn, exp = draft
    conn.execute("DELETE FROM sa_experiment_candidates WHERE experiment_id=%s", (exp,))
    refused(client.get(url(exp, "status")), 422, "invalid_plan")
    refused(client.post(url(exp, "run")), 409, "not_lockable")
    assert run_jobs(conn, exp) == 0


@pytest.mark.parametrize("method,action", [("post", "run"), ("post", "stop"), ("get", "status")])
def test_missing_and_bad_ids(client, method, action):
    refused(getattr(client, method)(url(10**12, action)), 404, "not_found")
    for bad in ("0", "-1", "abc", str(2**63)):
        refused(getattr(client, method)(url(bad, action)), 422, "invalid_spec")


@pytest.mark.parametrize("raw", ["[]", '{"reason":"x"}', "not json", "null", "[" * 100000])
def test_stop_body_is_rejected_without_stopping(client, experiment, raw):
    exp = experiment[1]["experiment"]
    refused(client.post(url(exp, "stop"), content=raw), 422, "invalid_spec")
    assert ok(client.get(url(exp, "status")))["status"] in {"locked", "running"}


def test_unknown_path_and_method(client):
    refused(client.get("/api/nothing"), 404, "not_found")
    refused(client.get(url(1, "run")), 405, "invalid_spec")


def test_locked_row_returns_503(client, experiment, engine_db):
    exp = experiment[1]["experiment"]
    with psycopg.connect(engine_db) as other:
        other.execute("SELECT 1 FROM sa_experiments WHERE experiment_id=%s FOR UPDATE", (exp,))
        refused(client.post(url(exp, "stop")), 503, "internal")
    assert ok(client.get(url(exp, "status")))["status"] in {"locked", "running"}


@pytest.mark.parametrize(
    "error,status",
    [
        (psycopg.OperationalError("password=secret"), 503),
        (psycopg.errors.CheckViolation("secret"), 500),
        (RuntimeError("secret"), 500),
        (ValueError("secret"), 500),
        (NotImplementedError("secret"), 501),
    ],
)
def test_internal_errors_hide_details(error, status):
    def broken():
        raise error

    response = TestClient(create_app(broken), raise_server_exceptions=False).get(url(1, "status"))
    refused(response, status, "internal")
    assert "secret" not in response.text


def test_missing_database_setting(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "")
    refused(TestClient(create_app(), raise_server_exceptions=False).get(url(1, "status")), 503, "internal")


def test_failed_job_is_listed_resumed_or_abandoned(client, experiment):
    """끝내 실패한 작업이 상태에 보이고, 사람이 다시 넣거나 실험을 포기할 수 있음 (12/18)."""
    conn, data = experiment
    exp, (first, second) = data["experiment"], data["trials"]
    assert ok(client.get(url(exp, "status")))["failed_jobs"] == []
    refused(client.post(url(exp, "abandon")), 409, "not_resumable")   # 실패한 작업이 없으면 포기 못 함
    job = failed_job(conn, first, attempts=1, error="TypeError")
    exhausted = failed_job(conn, second, attempts=3, error="env_mcp_server_down")
    listed = ok(client.get(url(exp, "status")))["failed_jobs"]
    assert listed[0] == {"job_id": job, "kind": "run_trial", "ref_id": first, "attempts": 1, "last_error": "TypeError",
                         "resumable": True}
    assert [j["job_id"] for j in listed] == [job, exhausted]
    refused(client.post(url(exp, "jobs/999999999/resume")), 409, "not_resumable")
    assert ok(client.post(url(exp, f"jobs/{job}/resume")), "resume_job_response") == {
        "job_id": job, "resumed": True, "closed": False}
    refused(client.post(url(exp, f"jobs/{job}/resume")), 409, "not_resumable")   # 이미 다시 넣은 작업
    # 3번 다 쓴 풀이는 다시 넣지 않고 error 로 닫음
    assert ok(client.post(url(exp, f"jobs/{exhausted}/resume")), "resume_job_response")["closed"] is True
    assert conn.execute("SELECT status FROM sa_trials WHERE trial_id=%s", (second,)).fetchone() == ("error",)
    assert ok(client.get(url(exp, "status")))["failed_jobs"] == []


def test_unknown_failure_needs_a_person_then_abandon(client, experiment):
    conn, data = experiment
    exp = data["experiment"]
    job = failed_job(conn, data["trials"][0], attempts=3, error="RuntimeError")
    assert ok(client.get(url(exp, "status")))["failed_jobs"][0]["resumable"] is False   # 원인 모름은 사람이 먼저
    refused(client.post(url(exp, f"jobs/{job}/resume")), 409, "not_resumable")   # 원인 모름: 상태 안 바꿈
    after = ok(client.post(url(exp, "abandon")))
    assert (after["status"], after["stop_reason"], after["failed_jobs"]) == ("failed", "job_failed", [])


def test_failed_job_error_text_is_not_echoed(client, experiment):
    """DB 의 오류 원문이 문장이거나 길면 분류명 대신 unclassified (Codex 12/18: 201자면 상태 API 500)."""
    conn, data = experiment
    exp = data["experiment"]
    failed_job(conn, data["trials"][0], error="x" * 201)
    failed_job(conn, data["trials"][1], error="token=abc secret")
    assert [j["last_error"] for j in ok(client.get(url(exp, "status")))["failed_jobs"]] == ["unclassified"] * 2


def test_resume_is_refused_once_the_experiment_is_closed(client, experiment):
    conn, data = experiment
    exp = data["experiment"]
    job = failed_job(conn, data["trials"][0])
    assert ok(client.post(url(exp, "abandon")))["status"] == "failed"
    refused(client.post(url(exp, f"jobs/{job}/resume")), 409, "not_resumable")
    assert conn.execute("SELECT status FROM sa_jobs WHERE job_id=%s", (job,)).fetchone() == ("failed",)


def _stopped_while_grading(experiment, engine_db):
    """풀이 2개를 끝내고 첫 풀이만 채점한 뒤 예산이 모자라 멈춘 실험."""
    conn, data, run_id = prepare(experiment)
    only_this(conn, run_id)
    seen = []

    def limited(c, item):
        seen.append(item.trial_id)
        if len(seen) == 2:
            c.execute("INSERT INTO sa_cost_ledger(source,experiment_id,model,in_tokens,out_tokens,cost_krw) "
                      "VALUES ('judge',%s,'test',0,0,100)", (data["experiment"],))
            raise advance.BudgetExhausted(data["experiment"])
        return by_rules(c, item)

    with pytest.raises(advance.BudgetExhausted):
        grade_once(lambda: psycopg.connect(engine_db, autocommit=True), "g", classify=limited)
    return conn, data["experiment"], run_id, seen


def test_budget_added_continues_only_remaining_grades(client, experiment, engine_db):
    """실험 54(12/27): 채점 중 예산이 모자라 멈추면 예산을 더해 남은 채점만 이음."""
    conn, exp, run_id, seen = _stopped_while_grading(experiment, engine_db)
    path, key = url(exp, "grading/continue"), str(uuid.uuid4())
    before = ok(client.get(url(exp, "status")))
    ready = before["grading_continue"]
    assert (before["status"], ready["graded"], ready["total"]) == ("stopped", 1, 2)
    least = ready["min_add_krw"]
    assert before["budget_krw"] + least > before["cost_krw"]

    def body(**changes):
        return {"request_id": key, "add_krw": least, "confirmed": True, **changes}

    for bad in ({"confirmed": False}, {"add_krw": 0}, {"request_id": "x"}):
        refused(client.post(path, json=body(**bad)), 422, "invalid_spec")
    if least > 1:
        refused(client.post(path, json=body(add_krw=least - 1)), 422, "invalid_plan")
    assert conn.execute("SELECT count(*) FROM sa_budget_topups WHERE experiment_id=%s", (exp,)).fetchone() == (0,)

    after = ok(client.post(path, json=body()))
    assert (after["status"], after["stop_reason"], after["grading_continue"]) == ("running", None, None)
    assert after["budget_krw"] == before["budget_krw"] + least
    assert ok(client.post(path, json=body())) == after  # 같은 요청은 한 번만
    refused(client.post(path, json=body(add_krw=least + 1)), 409, "idempotency_conflict")
    refused(client.post(path, json=body(request_id=str(uuid.uuid4()))), 409, "not_resumable")  # 이미 이어서 채점 중
    assert conn.execute("SELECT sum(add_krw), (SELECT budget_krw FROM sa_experiments WHERE experiment_id=%s) "
                        "FROM sa_budget_topups WHERE experiment_id=%s", (exp, exp)).fetchone() == (least, before["budget_krw"])

    graded = []
    assert grade_once(lambda: psycopg.connect(engine_db, autocommit=True), "g",
                      classify=lambda c, item: graded.append(item.trial_id) or by_rules(c, item))
    assert graded == [seen[1]]  # 저장된 채점은 다시 안 함
    assert conn.execute("SELECT finished_at IS NOT NULL FROM sa_grading_runs WHERE grading_run_id=%s", (run_id,)).fetchone() == (True,)


def test_budget_added_only_by_owner_and_only_when_grading_is_left(client, experiment, engine_db, monkeypatch):
    conn, data = experiment
    body = {"request_id": str(uuid.uuid4()), "add_krw": 1000, "confirmed": True}
    advance.stop_experiment(conn, data["experiment"], "budget")  # 풀이 중에 멈춰 취소된 풀이가 있음
    assert ok(client.get(url(data["experiment"], "status")))["grading_continue"] is None
    refused(client.post(url(data["experiment"], "grading/continue"), json=body), 409, "not_resumable")
    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute("""INSERT INTO sa_budget_topups(experiment_id,request_id,add_krw,spent_krw,created_by)
                        SELECT experiment_id,%s,1,0,created_by FROM sa_experiments WHERE experiment_id=%s""",
                     (body["request_id"], data["experiment"]))
    monkeypatch.setenv("SLOTAGENT_USER_ID", "999999999")
    refused(client.post(url(data["experiment"], "grading/continue"), json=body), 404, "not_found")


def test_server_prints_our_info_logs_only():
    """pytest 가 로그 설정을 바꾸므로 서버처럼 새 프로세스에서 봅니다."""
    code = """import logging
from uvicorn.config import Config
from slotagent.api.eng_app import create_app
Config("x")
create_app()
create_app()
logging.getLogger("slotagent.chatbot.guide_embeddings").info("ours")
logging.getLogger("httpx").info("theirs")"""
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8", timeout=120,
                          env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path), "PYTHONUTF8": "1"})
    assert done.returncode == 0, done.stderr
    assert done.stderr.count("ours") == 1 and "theirs" not in done.stderr
