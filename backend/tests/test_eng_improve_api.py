"""① 고친 후보 초안 HTTP: 연습 비교 → 초안 확인 → 후보 등록. 초안 만드는 함수만 가짜, DB·채점 기록·등록은 실제."""

import threading
import time

import psycopg
import pytest
from fastapi.testclient import TestClient
from test_eng_api_intake import refused
from test_eng_improve import failed_run as failed_run
from test_eng_pilot import pack_id as pack_id
from test_eng_worker import engine_db as engine_db

from slotagent.api import eng_improve
from slotagent.api.eng_app import create_app
from slotagent.common.checks import CheckError
from slotagent.orchestrator import improve


@pytest.fixture
def ready(engine_db, failed_run, monkeypatch):
    run_id, _ = failed_run
    monkeypatch.setattr(eng_improve, "_jobs", {})
    monkeypatch.setenv("SLOTAGENT_CHAT_MODEL", "m")
    with psycopg.connect(engine_db, autocommit=True) as conn:
        exp, user = conn.execute("SELECT experiment_id, created_by FROM sa_experiments JOIN sa_grading_runs USING (experiment_id) "
                                 "WHERE grading_run_id=%s", (run_id,)).fetchone()
        monkeypatch.setenv("SLOTAGENT_USER_ID", str(user))
        conn.execute("SET session_replication_role = replica")   # 분석은 이 시험 밖이라 끝난 것으로만 둠 (임시 DB)
        conn.execute("UPDATE sa_experiments SET status='done' WHERE experiment_id=%s", (exp,))
        client = TestClient(create_app(lambda: psycopg.connect(engine_db, autocommit=True)), raise_server_exceptions=False)
        yield conn, client, exp, run_id


def finish(client, exp):
    for _ in range(100):
        body = client.post(f"/api/experiments/{exp}/drafts").json()
        if body["status"] != "running":
            return body
        time.sleep(0.05)
    raise AssertionError("끝나지 않음")


def test_draft_is_shown_then_registered(ready, monkeypatch):
    conn, client, exp, run_id = ready
    spec, gate, calls = improve._component(conn, run_id, "B"), threading.Event(), []
    source = conn.execute("SELECT candidate_id FROM sa_experiment_candidates WHERE experiment_id=%s AND label='B'", (exp,)).fetchone()[0]
    tool = spec["tools"][0]

    def fake(conn_, model, *, experiment_id, **_):
        calls.append(experiment_id)
        gate.wait(5)
        return [{"source_id": source, "label": "B", "method": "describe", "status": "draft", "grading_run_id": run_id,
                 "reason": "정답이 섞일 수 있는 글", "leaked_keys": {tool["name"]: ["key"]},
                 "component_spec": improve.apply_proposal(spec, {tool["name"]: "고친 설명입니다."})}]

    monkeypatch.setattr(improve, "drafts_for_experiment", fake)
    assert [client.post(f"/api/experiments/{exp}/drafts").json()["status"] for _ in range(2)] == ["running"] * 2
    gate.set()
    body = finish(client, exp)
    assert finish(client, exp) == body and calls == [exp]   # 다시 불러도 모델은 한 번만
    (draft,) = body["drafts"]
    assert draft["changes"] == [{"tool": tool["name"], "before": tool["description"], "after": "고친 설명입니다."}]
    assert draft["check"] == [tool["name"]] and "정답이 섞일" not in str(body)

    count = "SELECT count(*) FROM sa_candidates WHERE slot_id=%s"
    before = conn.execute(count, (body["slot_id"],)).fetchone()[0]
    url = f"/api/slots/{body['slot_id']}/candidates"
    first = client.post(url, json=draft["register"])
    assert first.status_code == 200, first.text
    assert client.post(url, json=draft["register"]).json() == first.json()   # 두 번 눌러도 하나
    assert conn.execute(count, (body["slot_id"],)).fetchone()[0] == before + 1


def test_no_cause_and_failure_are_reported(ready, monkeypatch):
    _, client, exp, _ = ready
    monkeypatch.setattr(eng_improve, "ProviderModel", lambda: None)
    body = finish(client, exp)   # 실제 진단: 두 후보가 같은 대본이라 갈림 없음 → 모델을 부르지 않음
    assert [(d["label"], d["status"], d["register"]) for d in body["drafts"]] == [("B", "no_cause", None)]

    monkeypatch.setattr(eng_improve, "_jobs", {})
    monkeypatch.setattr(improve, "drafts_for_experiment", lambda *a, **k: 1 / 0)
    assert finish(client, exp)["status"] == "failed"
    assert client.post(f"/api/experiments/{exp}/drafts").json()["status"] == "running"   # 실패 뒤에는 다시 시도
    finish(client, exp)   # 뒤에서 도는 일이 다음 시험으로 넘어가지 않게


def test_refuses_held_unfinished_and_other_users(ready, monkeypatch):
    conn, client, exp, _ = ready
    url = f"/api/experiments/{exp}/drafts"
    codes = [r[0] for r in conn.execute("UPDATE sa_templates SET split='held' WHERE split='dev' RETURNING template_id").fetchall()]
    try:
        refused(client.post(url), 422, "invalid_spec")
    finally:
        conn.execute("UPDATE sa_templates SET split='dev' WHERE template_id=ANY(%s)", (codes,))
    conn.execute("UPDATE sa_experiments SET status='running' WHERE experiment_id=%s", (exp,))
    refused(client.post(url), 422, "invalid_spec")
    conn.execute("UPDATE sa_experiments SET status='done' WHERE experiment_id=%s", (exp,))
    def expired(*_):
        raise CheckError("subscription_required", ["기간이 지났습니다."])
    with monkeypatch.context() as m:   # 결과를 볼 수 없으면 초안도 못 만듦
        m.setattr(eng_improve.eng_limits, "check_result_access", expired)
        assert client.post(url).json()["code"] == "subscription_required"
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(2**40))
    refused(client.post(url), 404, "not_found")
    assert eng_improve._jobs == {}
