import json
import os
from contextlib import contextmanager, nullcontext
from datetime import UTC, datetime, timedelta, timezone
from urllib.parse import quote, urlencode
from uuid import uuid4

import psycopg
import pytest
from conftest import ROOT
from eng_orch_fakes import FakeBrain, MemBackend
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from psycopg.conninfo import conninfo_to_dict
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment
from test_stats_analyze import bigger as bigger

from slotagent.api import chat, eng_app, intake_chat
from slotagent.chatbot import history
from slotagent.common.llm import FakeModel, Reply
from slotagent.orchestrator import graph
from slotagent.orchestrator.http import HttpBackend
from slotagent.reports import build as build_report
from slotagent.stats.analyze import analyze


class ExperimentStore:
    owner = 1

    def __init__(self):
        self.chat_records = []
        self.audit_records = {}
        self.experiments = {}
        self.chat_metadata = {}

    def transaction(self):
        return nullcontext()

    def execute(self, sql, params):
        def row(value):
            return type("Row", (), {"fetchone": lambda _: value})()

        if "pg_advisory_xact_lock" in sql:
            return None
        if "SELECT 1 FROM sa_chat_conversation_metadata" in sql:
            return row((1,) if self.chat_metadata.get(params, {}).get("deleted") else None)
        if "SELECT 1 FROM sa_chat_audit_requests" in sql:
            user, cid = params
            return row((1,) if any(u == user and event[0] == cid and event[1] == "ask"
                                  and event[3] is not None for (u, _), event in self.audit_records.items()) else None)
        if "INSERT INTO sa_chat_conversation_metadata" in sql:
            meta = self.chat_metadata.setdefault(params[:2], {})
            if "deleted_at" in sql:
                meta["deleted"] = True
            else:
                meta["title"] = params[2]
            return None
        if "INSERT INTO sa_chat_audit_requests" in sql:
            user, rid, cid, op, payload = params
            if (user, rid) in self.audit_records:
                return row(None)
            self.audit_records[user, rid] = (cid, op, payload.obj, None, [])
            return row((rid,))
        if "SELECT conversation_id,operation,payload,response,cited_experiment_ids" in sql:
            return row(self.audit_records.get(params))
        if "SELECT conversation_id,response FROM sa_chat_audit_requests" in sql:
            event = self.audit_records.get(params)
            return row((event[0], event[3]) if event else None)
        if "SELECT conversation_id,operation,payload FROM sa_chat_audit_requests" in sql:
            event = self.audit_records.get(params)
            return row(event[:3] if event else None)
        if "UPDATE sa_chat_audit_requests" in sql:
            reply, refs, user, rid = params
            self.audit_records[user, rid] = (*self.audit_records[user, rid][:3], reply.obj, refs)
            return None
        if "INSERT INTO sa_chat_messages" in sql:
            self.chat_records.append(params)
            return None
        if "SELECT 1 FROM sa_chat_messages" in sql:
            found = any(row[:4] == (params[0], params[1], "user", params[2])
                        for row in self.chat_records)
            return type("Row", (), {"fetchone": lambda _: (1,) if found else None})()
        if "SELECT 1" in sql:
            return self
        if "SELECT experiment_id, status, created_at FROM sa_experiments" in sql:
            assert "WHERE created_by=%s ORDER BY created_at DESC, experiment_id DESC LIMIT %s" in sql
            user, limit = params
            rows = sorted(self.experiments.get(user, []), key=lambda row: (row[2], row[0]), reverse=True)[:limit]
            return type("Rows", (), {"fetchall": lambda _: rows})()
        if "SELECT min(a.created_at) FROM sa_analyses" in sql:
            assert params == (7, 1)
            return row((datetime(2026, 12, 29, 15, 30, tzinfo=UTC),))
        if "SELECT report_id, content FROM sa_reports" in sql:
            return type("Rows", (), {"fetchall": lambda _: [(99, {"premises": []})]})()
        assert "sa_experiment_candidates" in sql
        assert params == (7,)
        if "SELECT label, role" in sql:
            roles = [("A", "baseline"), ("B", "candidate"), ("C", "candidate")]
            return type("Rows", (), {"fetchall": lambda _: roles})()
        return self

    def fetchone(self):
        return (1,) if self.owner == 1 else None

    def fetchall(self):
        return [("A",), ("B",), ("C",)]


@pytest.mark.parametrize("path,extra", [
    ("/api/chat/ask", {}),
    ("/api/chat/experiments/7/questions", {}),
    ("/api/chat/threads", {"agent_version_id": 11, "slot_id": 12, "pack_version_id": 13}),
])
@pytest.mark.parametrize("secret", ["sk-" + "a1B2" * 8, "-----BEGIN PRIVATE KEY-----"])
def test_chat_credentials_rejected_before_any_io(monkeypatch, path, extra, secret):
    def forbidden(*args, **kwargs):
        pytest.fail("Rejected chat must not open a DB, checkpoint, audit or model")

    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")
    monkeypatch.setenv("SLOTAGENT_CHAT_MODEL", "fake")
    monkeypatch.setattr(chat, "ProviderModel", forbidden)
    monkeypatch.setattr(chat.runtime, "checkpointer", forbidden)
    monkeypatch.setattr(chat.audit, "begin", forbidden)
    monkeypatch.setattr(intake_chat, "_session", forbidden)
    monkeypatch.setattr(intake_chat, "_brain", forbidden)
    client = TestClient(eng_app.create_app(connect=forbidden))
    response = client.post(path, json={"text": f"키는 {secret} 입니다", **extra})
    assert response.status_code == 422
    assert response.json()["code"] == "secret_detected"
    assert "API 키" in response.json()["message"]
    assert secret not in response.text


def test_chat_key_placeholder_allowed(monkeypatch):
    store, saver = ExperimentStore(), InMemorySaver()
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")
    monkeypatch.delenv("SLOTAGENT_CHAT_MODEL", raising=False)
    monkeypatch.setattr(chat.db, "get_database_url", lambda: "unused")
    monkeypatch.setattr(chat.runtime, "checkpointer", lambda _: nullcontext(saver))
    client = TestClient(eng_app.create_app(connect=lambda: nullcontext(store)))
    question = "Runner 연결 시 ${OPENAI_API_KEY} 환경 변수는 어떻게 설정하나요?"
    response = client.post("/api/chat/ask", json={"text": question})
    assert response.status_code == 200
    assert store.audit_records and any(row[2] == "user" and row[3] == question for row in store.chat_records)


def test_result_to_prep_preserves_context_and_reapproval(monkeypatch):
    class Store(ExperimentStore):
        def execute(self, sql, params):
            if "SELECT e.agent_version_id" in sql:
                assert params == (7, 1, 1)
                return type("Row", (), {"fetchone": lambda _: (11, 12, 13) if self.owner == 1 else None})()
            return super().execute(sql, params)

    class Brain(FakeBrain):
        def pick(self, goal, candidates):
            assert goal["priority"] == "accuracy"
            assert goal["reference_candidates"] == ["B"]
            return super().pick(goal, candidates)

    store, saver, backend = Store(), InMemorySaver(), MemBackend()
    compiled = graph.build(backend, Brain()).compile(checkpointer=saver)
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")
    monkeypatch.delenv("SLOTAGENT_CHAT_MODEL", raising=False)
    monkeypatch.setattr(chat.db, "get_database_url", lambda: "unused")
    monkeypatch.setattr(chat.runtime, "checkpointer", lambda _: nullcontext(saver))
    monkeypatch.setattr(intake_chat, "_session", lambda _: nullcontext((store, compiled)))
    monkeypatch.setattr(chat.results, "answer", lambda *a, **kw: {"experiment_id": 7})
    client = TestClient(eng_app.create_app(connect=lambda: nullcontext(store)))

    def ask(text, **scope):
        response = client.post("/api/chat/ask", json={"text": text, **scope})
        assert response.status_code == 200
        return response.json()

    first = ask("후보 B 비용 우선, 비용을 줄이고 싶고 성공률 유지", experiment_id=7)
    thread = {"thread_id": first["thread_id"]}
    ask("성공률 우선", **thread)
    handoff = ask("그 기준으로 다음 실험을 설계해 줘", **thread)["sections"][0]["handoff"]
    assert handoff["priority"] == "success_rate" and handoff["candidates"] == ["B"]
    body = {**thread, "handoff_id": handoff["id"]}
    assert not backend.exps and not backend.proposal_reqs
    monkeypatch.setenv("SLOTAGENT_USER_ID", "2")
    assert client.post("/api/chat/threads/from-result", json=body).status_code == 404
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")
    store.owner = 2
    assert client.post("/api/chat/threads/from-result", json=body).status_code == 404
    store.owner = 1
    start = client.post("/api/chat/threads/from-result", json=body)
    assert start.status_code == 200, start.text
    started = start.json()
    assert started["thread_id"] != thread["thread_id"]
    assert client.post("/api/chat/ask", json={"text": "비용 알려줘", "thread_id": started["thread_id"]}).status_code == 404
    assert started["pending"]["kind"] == "goal"
    goal = started["pending"]["goal"]
    assert goal["priority"] == "accuracy" and goal["focus"][0] == "accuracy"
    assert goal["source_experiment_id"] == 7 and "비용을 줄이고 싶고 성공률 유지" in goal["text"]
    assert "최신 우선 기준: 성공률" in goal["text"]
    assert not backend.exps and not backend.proposal_reqs
    assert client.post("/api/chat/threads/from-result", json=body).json() == started
    assert sum(row[2] == "user" and row[0].hex == started["thread_id"] for row in store.chat_records) == 1
    approval = f"/api/chat/threads/{started['thread_id']}/answers"
    plan = client.post(approval, json={"kind": "goal", "action": "approve"}).json()["pending"]
    assert plan["kind"] == "plan" and not backend.exps
    assert backend.proposal_reqs[0]["agent_version_id"] == 11
    assert backend.proposal_reqs[0]["slot_id"] == 12 and backend.proposal_reqs[0]["pack_version_id"] == 13
    draft = client.post(approval, json={"kind": "plan", "action": "approve", "approval_hash": plan["hash"]}).json()["pending"]
    assert draft["kind"] == "draft" and backend.exps[draft["experiment_id"]]["starts"] == 0
    assert client.post(approval, json={"kind": "plan", "action": "approve", "approval_hash": plan["hash"]}).status_code == 200
    created = [row for row in store.chat_records if row[4] == "create_experiment"]
    assert len(created) == 1 and created[0][7] is True
    ask("후보 C 비용 알려줘", **thread)
    assert client.post("/api/chat/threads/from-result", json=body).status_code >= 400


def test_slotbot_api_llm_follow_up_payload_and_thread_isolation(monkeypatch):
    store = ExperimentStore()
    saver = InMemorySaver()
    model = FakeModel([Reply(text='{"intents":["result"],"aspects":["verdict"]}')])
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")
    monkeypatch.setenv("SLOTAGENT_CHAT_MODEL", "fake")
    monkeypatch.setattr(chat, "ProviderModel", lambda: model)
    monkeypatch.setattr(chat.db, "get_database_url", lambda: "unused")
    monkeypatch.setattr(chat.runtime, "checkpointer", lambda _: nullcontext(saver))
    calls = []

    def result(conn, experiment_id, user_id, text, *, aspects, candidates):
        calls.append((experiment_id, aspects, candidates))
        return {"experiment_id": experiment_id, "metrics": ["private fact 12345"]}

    monkeypatch.setattr(chat.results, "answer", result)
    client = TestClient(eng_app.create_app(connect=lambda: nullcontext(store)))
    first = client.post("/api/chat/ask", json={"text": "후보 B 비용 우선", "experiment_id": 7})
    assert first.status_code == 200
    assert not model.requests
    thread_id = first.json()["thread_id"]
    second = client.post("/api/chat/ask", json={"text": "그럼 어떨까?", "thread_id": thread_id})
    assert second.status_code == 200
    assert calls[-1] == (7, ["verdict"], ["B"])
    payload = model.requests[0]["messages"][-1]["content"]
    assert json.loads(payload)["conversation_context"]["priority"] == "cost_per_success"
    assert "private fact" not in payload and "12345" not in payload
    monkeypatch.setenv("SLOTAGENT_USER_ID", "2")
    before = len(store.chat_records)
    assert client.post("/api/chat/ask", json={"text": "그럼 어떨까?", "thread_id": thread_id}).status_code == 404
    assert len(store.chat_records) == before
    assert len(model.requests) == 1


def test_audit_recovery_reuses_question_and_approval_checkpoints(monkeypatch):
    store, saver, backend = ExperimentStore(), InMemorySaver(), MemBackend()
    compiled = graph.build(backend, FakeBrain()).compile(checkpointer=saver)
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")
    monkeypatch.delenv("SLOTAGENT_CHAT_MODEL", raising=False)
    monkeypatch.setattr(chat.db, "get_database_url", lambda: "unused")
    monkeypatch.setattr(chat.runtime, "checkpointer", lambda _: nullcontext(saver))
    monkeypatch.setattr(intake_chat, "_session", lambda _: nullcontext((store, compiled)))
    calls = []

    def read_result(*args, **kwargs):
        calls.append(1)
        return {"experiment_id": 7}

    monkeypatch.setattr(chat.results, "answer", read_result)
    client = TestClient(eng_app.create_app(connect=lambda: nullcontext(store)))
    original = history.record_turn

    def fail_once(*args, **kwargs):
        monkeypatch.setattr(history, "record_turn", original)
        raise psycopg.OperationalError("synthetic audit failure")

    def fail():
        monkeypatch.setattr(history, "record_turn", fail_once)

    body = {"text": "후보 B 비용", "experiment_id": 7, "request_id": uuid4().hex}
    fail()
    assert client.post("/api/chat/ask", json=body).status_code == 503
    assert len(store.audit_records) == 1 and len(store.chat_records) == 0 and len(calls) == 1
    recovered = client.post(f"/api/chat/history/recover/{body['request_id']}")
    assert recovered.status_code == 200, recovered.text
    assert client.post("/api/chat/ask", json=body).json() == recovered.json()
    assert len(calls) == 1 and len(store.chat_records) == 3
    mismatch = client.post("/api/chat/ask", json={**body, "text": "후보 C 비용"})
    assert mismatch.status_code == 422
    assert mismatch.json() == {"code": "invalid_spec",
                               "message": "이미 같은 요청 ID로 다른 내용을 보냈습니다. 새 요청으로 다시 시도해 주세요."}
    monkeypatch.setenv("SLOTAGENT_USER_ID", "2")
    assert client.post(f"/api/chat/history/recover/{body['request_id']}").status_code == 404
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")

    started = client.post("/api/chat/threads", json={"text": "비용 절감", "slot_id": 12,
                           "agent_version_id": 11, "pack_version_id": 13})
    assert started.status_code == 200, started.text
    path = f"/api/chat/threads/{started.json()['thread_id']}/answers"
    goal = {"kind": "goal", "action": "approve"}
    fail()
    assert client.post(path, json=goal).status_code == 503
    recovered = client.post(path, json=goal)
    assert recovered.status_code == 200, recovered.text
    plan = {"kind": "plan", "action": "approve", "approval_hash": recovered.json()["pending"]["hash"]}
    # Stale non-replay approvals must not create an audit record or draft.
    before = (len(store.audit_records), len(store.chat_records))
    for invalid in ({**goal, "action": "reject"}, {**plan, "approval_hash": "stale"}):
        stale = client.post(path, json=invalid)
        assert stale.status_code == 422
        assert stale.json() == {"code": "invalid_spec", "message": "현재 대기 중인 목표 또는 계획을 확인해 주세요."}
        assert (len(store.audit_records), len(store.chat_records)) == before
        assert not backend.exps
    assert client.post(path, json=goal).json() == recovered.json()
    assert (len(store.audit_records), len(store.chat_records)) == before
    fail()
    assert client.post(path, json=plan).status_code == 503
    assert len(backend.exps) == 1
    recovered = client.post(path, json=plan)
    assert recovered.status_code == 200, recovered.text
    assert client.post(path, json=plan).json() == recovered.json()
    assert len(backend.exps) == 1
    assert len([row for row in store.chat_records if row[4] == "create_experiment"]) == 1
    assert all(event[3] is not None for event in store.audit_records.values())


def test_slotbot_api_compound_follow_up_and_scope(monkeypatch):
    store = ExperimentStore()
    saver = InMemorySaver()
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")
    monkeypatch.delenv("SLOTAGENT_CHAT_MODEL", raising=False)
    monkeypatch.setattr(chat.db, "get_database_url", lambda: "unused")
    monkeypatch.setattr(chat.runtime, "checkpointer", lambda _: nullcontext(saver))
    calls = []

    def read_result(conn, experiment_id, user_id, text, *, aspects, candidates):
        assert (conn, experiment_id, user_id) == (store, 7, 1)
        calls.append((aspects, candidates))
        return {"experiment_id": 7, "analysis_id": 11, "report_ids": [21]}

    monkeypatch.setattr(chat.results, "answer", read_result)
    client = TestClient(eng_app.create_app(connect=lambda: nullcontext(store)))

    reply = client.post("/api/chat/ask", json={
        "text": "B가 C보다 싼데 왜 보류야? 실패한 문항도 보여줘", "experiment_id": 7,
    })
    assert reply.status_code == 200
    body = reply.json()
    assert set(calls[-1][0]) == {"cost_per_success", "verdict", "hold_reason", "failed_trials"}
    assert calls[-1][1] == ["B", "C"]
    assert body["sections"][0]["data"]["report_ids"] == [21]
    assert body["sections"][0]["data"]["comparison_completed_at_kst"] == "2026-12-30 00:30"
    assert "user_id" not in body["sections"][0]["query"]
    thread = {"thread_id": body["thread_id"]}

    assert client.post("/api/chat/ask", json={**thread, "text": "후보 B 비용 알려줘"}).status_code == 200
    reply = client.post("/api/chat/ask", json={**thread, "text": "아까 그 후보는?"})
    assert reply.status_code == 200
    assert reply.json()["thread_id"] == thread["thread_id"]
    assert calls[-1] == (["cost_per_success"], ["B"])
    clarification = client.post("/api/chat/ask", json={"text": "아까 그 후보는?", "experiment_id": 7})
    assert clarification.json()["route"] == "clarify"

    store.owner = 2
    for scope in (thread, {"experiment_id": 7}, {}):
        text = "실험 #7 결과" if not scope else "그 후보는 왜 보류야?"
        assert client.post("/api/chat/ask", json={**scope, "text": text}).status_code == 404
    assert len(calls) == 3
    monkeypatch.setenv("SLOTAGENT_USER_ID", "2")
    assert client.post("/api/chat/ask", json={**thread, "text": "실험 결과"}).status_code == 404


@pytest.mark.parametrize("live_llm", [
    False,
    pytest.param(True, marks=pytest.mark.skipif(
        not os.environ.get("SLOTAGENT_LIVE_CHAT_MODEL"), reason="explicit live LLM model required",
    ), id="live-llm"),
])
def test_slotbot_api_answers_from_saved_report_and_recovers_candidate(bigger, engine_db, monkeypatch, live_llm):
    conn, build = bigger

    def outcome(label, template, task, rep):
        if label == "A":
            return {"success": rep == 0, "cost": 10}
        if label == "B":
            return {"success": True, "cost": 4}
        return {"success": False, "forbidden": (template, task, rep) == (5, 1, 1)}

    analysis_id = analyze(conn, build(outcome))
    experiment_id, owner = conn.execute(
        """SELECT experiment_id, created_by FROM sa_analyses
           JOIN sa_experiments USING (experiment_id) WHERE analysis_id=%s""", (analysis_id,),
    ).fetchone()
    build_report(conn, analysis_id, "unified")
    report_id, = conn.execute(
        "SELECT report_id FROM sa_reports WHERE analysis_id=%s AND kind='unified'", (analysis_id,),
    ).fetchone()
    hold_reason, = conn.execute(
        """SELECT c.reason FROM sa_comparisons c JOIN sa_experiment_candidates e
           ON e.experiment_candidate_id=c.exp_candidate_id
           WHERE c.analysis_id=%s AND c.metric='success_rate' AND e.label='B' AND c.verdict='hold'""",
        (analysis_id,),
    ).fetchone()
    assert hold_reason
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(owner))
    options = conninfo_to_dict(engine_db)
    database = quote(options.pop("dbname"), safe="")
    monkeypatch.setenv("DATABASE_URL", f"postgresql:///{database}?{urlencode(options)}")
    monkeypatch.delenv("SLOTAGENT_CHAT_MODEL", raising=False)
    client = TestClient(eng_app.create_app(connect=lambda: psycopg.connect(engine_db, autocommit=True)))

    def ask(text, **scope):
        response = client.post("/api/chat/ask", json={"text": text, **scope})
        assert response.status_code == 200, response.text
        return response.json()

    compound = ask("B가 C보다 싼데 왜 보류야? 실패한 문항도 보여줘", experiment_id=experiment_id)
    data = compound["sections"][0]["data"]
    assert (data["analysis_id"], data["report_ids"]) == (analysis_id, [report_id])
    completed = conn.execute(
        "SELECT min(created_at) FROM sa_analyses WHERE experiment_id=%s AND NOT is_interim", (experiment_id,),
    ).fetchone()[0]
    assert data["comparison_completed_at_kst"] == completed.astimezone(
        timezone(timedelta(hours=9))).strftime("%Y-%m-%d %H:%M")
    conn.execute("UPDATE sa_experiments SET status='done' WHERE experiment_id=%s", (experiment_id,))
    latest = ask("최근 비교 결과를 보여주세요.")
    assert latest["sections"][0]["data"]["experiment_id"] == experiment_id
    assert latest["sections"][0]["data"]["comparison_completed_at_kst"] == data["comparison_completed_at_kst"]
    assert any("후보 B 4.00원" in line for line in data["metrics"])
    # The readable label explicitly identifies the verdict; the stored reason remains exact.
    assert f"후보 B · 판단 보류: {hold_reason}" in data["metrics"]
    assert "후보 B 판단 보류" in data["verdict"]
    assert data["trials"] and {trial["label"] for trial in data["trials"] if not trial["success"]} == {"C"}
    assert all(not trial["success"] for trial in data["trials"])

    first = ask("후보 B 비용", experiment_id=experiment_id)
    second = ask("아까 그 후보는?", thread_id=first["thread_id"])
    assert second["candidates"] == ["B"]
    assert second["sections"][0]["data"] == first["sections"][0]["data"]
    assert ask("아까 그 후보는?", experiment_id=experiment_id)["route"] == "clarify"
    saved = client.get(f"/api/chat/history/{first['thread_id']}")
    assert saved.status_code == 200, saved.text
    messages = saved.json()["messages"]
    assert [item["role"] for item in messages] == ["user", "function", "assistant"] * 2
    assert messages[1]["function_name"] == "get_results"
    assert messages[1]["function_args"]["experiment_id"] == experiment_id
    assert json.loads(messages[2]["content"]) == first
    assert client.get("/api/chat/history").status_code == 200
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(owner + 1000000))
    assert client.get(f"/api/chat/history/{first['thread_id']}").status_code == 404
    assert client.get("/api/chat/history").json() == {"conversations": []}
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(owner))

    if not live_llm:
        # Fail AFTER inserting history, before marking the journal complete. The
        # real PostgreSQL transaction must roll back all history rows, but retain intent.
        request_id = uuid4().hex
        retry_body = {"text": "후보 C 비용", "experiment_id": experiment_id, "request_id": request_id}
        original = history.record_turn

        def fail_after_write(*args, **kwargs):
            original(*args, **kwargs)
            raise psycopg.OperationalError("synthetic failure before journal completion")

        with monkeypatch.context() as fault:
            fault.setattr(history, "record_turn", fail_after_write)
            assert client.post("/api/chat/ask", json=retry_body).status_code == 503
        pending = client.get("/api/chat/history/pending").json()["pending"]
        saved_request = next(item for item in pending if item["request_id"] == request_id)
        conversation_id = saved_request["conversation_id"]
        assert client.get(f"/api/chat/history/{conversation_id}").status_code == 404
        recovered = client.post(f"/api/chat/history/recover/{request_id}")
        assert recovered.status_code == 200, recovered.text
        assert recovered.json()["thread_id"] == conversation_id
        assert client.post("/api/chat/ask", json=retry_body).json() == recovered.json()
        messages = client.get(f"/api/chat/history/{conversation_id}").json()["messages"]
        assert [m["role"] for m in messages] == ["user", "function", "assistant"]
        assert all(item["request_id"] != request_id for item in client.get("/api/chat/history/pending").json()["pending"])

    # Reuse the persisted thread and real report, then exercise the LLM-only branch.
    # Live mode is opt-in; the default uses a fake model but still reads real PostgreSQL facts.
    if live_llm:
        monkeypatch.setenv("SLOTAGENT_CHAT_MODEL", os.environ["SLOTAGENT_LIVE_CHAT_MODEL"])
    else:
        model = FakeModel([Reply(text='{"intents":["result"],"aspects":["verdict"]}')])
        monkeypatch.setenv("SLOTAGENT_CHAT_MODEL", "fake")
        monkeypatch.setattr(chat, "ProviderModel", lambda: model)
    third = ask("그럼 합격한 거야?", thread_id=first["thread_id"])
    assert third["source"] == "llm", third["source"]
    assert third["route"] == "result" and third["candidates"] == ["B"]
    assert third["sections"][0]["data"]["analysis_id"] == analysis_id
    assert report_id in third["sections"][0]["data"]["report_ids"]
    if not live_llm:
        request = json.loads(model.requests[0]["messages"][-1]["content"])
        assert request["conversation_context"]["candidates"] == ["B"]
        assert request["conversation_context"]["aspects"] == ["cost_per_success"]
    fourth = ask("그럼 C 후보는?", thread_id=first["thread_id"])
    assert fourth["candidates"] == ["C"]
    assert fourth["sections"][0]["data"]["analysis_id"] == analysis_id
    # The result fixture contains synthetic observed outcomes, but plan proposal,
    # candidate selection and draft persistence must use the actual product APIs.
    if not conn.execute("SELECT 1 FROM sa_settings WHERE key='power'").fetchone():
        for seed in ("0001_settings_defaults.sql", "0003_settings_proposal.sql"):
            conn.execute((ROOT / "backend/db/seeds" / seed).read_text(encoding="utf-8"))
    backend = HttpBackend(client)

    def count_experiments():
        return conn.execute("SELECT count(*) FROM sa_experiments WHERE created_by=%s", (owner,)).fetchone()[0]

    before = count_experiments()

    @contextmanager
    def session(_):
        with psycopg.connect(engine_db, autocommit=True) as connection, chat.runtime.checkpointer(
            os.environ["DATABASE_URL"],
        ) as saver:
            brain = intake_chat._brain() if live_llm else FakeBrain()
            yield connection, graph.build(backend, brain).compile(checkpointer=saver)

    monkeypatch.setattr(intake_chat, "_session", session)
    ask("후보 C 비용 우선, 목표는 비용 절감과 성공률 유지", thread_id=first["thread_id"])
    ask("성공률 우선", thread_id=first["thread_id"])
    prep = ask("그 기준으로 다음 실험을 설계해 줘", thread_id=first["thread_id"])
    handoff = prep["sections"][0]["handoff"]
    response = client.post("/api/chat/threads/from-result", json={
        "thread_id": first["thread_id"], "handoff_id": handoff["id"],
    })
    assert response.status_code == 200, response.text
    started = response.json()
    assert started["pending"]["kind"] == "goal"
    goal = started["pending"]["goal"]
    assert goal["priority"] == "accuracy" and goal["reference_candidates"] == ["C"]
    assert goal["source_experiment_id"] == experiment_id and count_experiments() == before
    assert goal["focus"][0] == "accuracy"
    assert "목표는 비용 절감과 성공률 유지" in goal["text"]
    approval = f"/api/chat/threads/{started['thread_id']}/answers"
    if not live_llm:
        with monkeypatch.context() as fault:
            fault.setattr(history, "record_turn", fail_after_write)
            assert client.post(approval, json={"kind": "goal", "action": "approve"}).status_code == 503
    response = client.post(approval, json={"kind": "goal", "action": "approve"})
    assert response.status_code == 200, response.text
    plan = response.json()["pending"]
    assert plan["kind"] == "plan", plan
    assert count_experiments() == before
    if not live_llm:
        with monkeypatch.context() as fault:
            fault.setattr(history, "record_turn", fail_after_write)
            assert client.post(approval, json={"kind": "plan", "action": "approve", "approval_hash": plan["hash"]}).status_code == 503
        assert count_experiments() == before + 1
    response = client.post(approval, json={"kind": "plan", "action": "approve", "approval_hash": plan["hash"]})
    assert response.status_code == 200, response.text
    draft = response.json()["pending"]
    assert draft["kind"] == "draft", draft
    assert count_experiments() == before + 1
    if not live_llm:
        assert client.post(approval, json={"kind": "plan", "action": "approve", "approval_hash": plan["hash"]}).json() == response.json()
        assert count_experiments() == before + 1
        evidence = client.get(f"/api/chat/history/{started['thread_id']}").json()["messages"]
        assert sum(item["function_name"] == "create_experiment" for item in evidence) == 1
        assert client.get("/api/chat/history/pending").json() == {"pending": []}
    row = conn.execute("""SELECT status, created_by, agent_version_id, slot_id, pack_version_id
                          FROM sa_experiments WHERE experiment_id=%s""", (draft["experiment_id"],)).fetchone()
    target = conn.execute("""SELECT agent_version_id, slot_id, pack_version_id FROM sa_experiments
                             WHERE experiment_id=%s""", (experiment_id,)).fetchone()
    assert row == ("draft", owner, *target)
    assert conn.execute("SELECT count(*) FROM sa_trials WHERE experiment_id=%s AND status <> 'pending'",
                        (draft["experiment_id"],)).fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM sa_jobs WHERE kind='run_trial' AND (payload->>'trial_id')::bigint IN "
                        "(SELECT trial_id FROM sa_trials WHERE experiment_id=%s)",
                        (draft["experiment_id"],)).fetchone()[0] == 0


@pytest.mark.parametrize(("question", "heading"), [
    ("SlotAgent는 어떤 서비스이고 어떻게 사용하나요?", "SlotAgent란 무엇인가요?"),
    ("파일명세, Runner, API 연결 방식의 차이점은 무엇인가요?", "파일 명세, Runner, API 중 어떤 것을 선택해야 하나요?"),
    ("Runner란?", "Runner란 무엇인가요?"),
    ("소스코드 전체도 올려야 해?", "파일 명세"),
    ("외부 API 두 개를 어떻게 연결해서 비교해?", "API 연결: 외부 에이전트 두 개를 어떻게 비교하나요?"),
    ("API A/B 비교 결과로 응답시간과 오류를 볼 수 있나?", "API A/B 비교에서 어떤 결과를 볼 수 있나요?"),
    ("신뢰 구간이 뭐야?", "신뢰구간"),
    ("실험 문항 수랑 반복 횟수의 차이", "반복"),
    ("PDF 보고서 다운로드 하고 싶어", "정식 리포트에서 무엇을 확인할 수 있나요?"),
    ("무료 사용자는 실험 결과를 언제까지 조회할 수 있나요?", "실험 결과와 리포트는 언제까지 조회할 수 있나요?"),
    ("무료 플랜의 결과 조회 기간은 어떻게 되나요?", "실험 결과와 리포트는 언제까지 조회할 수 있나요?"),
    ("Plus 구독이 만료되면 이전 실험 결과를 볼 수 있나요?", "실험 결과와 리포트는 언제까지 조회할 수 있나요?"),
    ("구독 갱신하면 이전 PDF 리포트를 다시 다운로드할 수 있나요?", "실험 결과와 리포트는 언제까지 조회할 수 있나요?"),
    ("재분석하면 결과 조회 기간이 연장되나요?", "실험 결과와 리포트는 언제까지 조회할 수 있나요?"),
    ("챗봇 대화 이력은 얼마나 보관하나요?", "실험 결과와 리포트는 언제까지 조회할 수 있나요?"),
    ("양자컴퓨터 가이드 사용법", None),
])
def test_slotbot_api_guide_retrieval(monkeypatch, question, heading):
    store, saver = ExperimentStore(), InMemorySaver()
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")
    monkeypatch.delenv("SLOTAGENT_CHAT_MODEL", raising=False)
    monkeypatch.setattr(chat.db, "get_database_url", lambda: "unused")
    monkeypatch.setattr(chat.runtime, "checkpointer", lambda _: nullcontext(saver))

    def forbid_result(*args, **kwargs):
        pytest.fail("Guide query must not read private experiment results")

    monkeypatch.setattr(chat.results, "answer", forbid_result)
    client = TestClient(eng_app.create_app(connect=lambda: nullcontext(store)))
    response = client.post("/api/chat/ask", json={"text": question})
    assert response.status_code == 200, response.text
    answer = response.json()
    assert answer["route"] == "guide"
    calls = [row for row in store.chat_records if row[4] == "search_guide"]
    assert len(calls) == 1 and calls[0][5].obj == {"text": question}
    data = answer["sections"][0]["data"]
    assert data["found"] is (heading is not None)
    if heading is None:
        assert data["citations"] == [] and "찾지 못" in data["lines"][0]
    else:
        assert any(heading in citation["heading"] for citation in data["citations"])
        assert all(citation["path"] == chat.guide.PUBLIC_MANUAL for citation in data["citations"])
        if heading == "실험 결과와 리포트는 언제까지 조회할 수 있나요?":
            evidence = " ".join(data["lines"])
            assert "최초 최종 분석 완료 시점부터 7일" in evidence
            assert "재분석·리포트 재생성으로 연장되지 않음" in evidence
    monkeypatch.setenv("SLOTAGENT_USER_ID", "2")
    assert client.post("/api/chat/ask", json={"text": question, "thread_id": answer["thread_id"]}).status_code == 404


def test_slotbot_guide_keeps_selected_experiment_status(monkeypatch):
    store, saver = ExperimentStore(), InMemorySaver()
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")
    monkeypatch.delenv("SLOTAGENT_CHAT_MODEL", raising=False)
    monkeypatch.setattr(chat.db, "get_database_url", lambda: "unused")
    monkeypatch.setattr(chat.runtime, "checkpointer", lambda _: nullcontext(saver))
    monkeypatch.setattr(chat.eng_experiments, "status", lambda conn, experiment_id: {"status": "running"})
    client = TestClient(eng_app.create_app(connect=lambda: nullcontext(store)))
    first = client.post("/api/chat/ask", json={"text": "Runner란?", "experiment_id": 7}).json()
    assert first["route"] == "guide"
    policy = client.post("/api/chat/ask", json={
        "text": "무료 사용자는 실험 결과를 언제까지 조회할 수 있나요?", "thread_id": first["thread_id"],
    })
    assert policy.status_code == 200
    assert policy.json()["route"] == "guide"
    assert policy.json()["sections"][0]["data"]["found"]
    second = client.post("/api/chat/ask", json={"text": "Runner 실행 상태 알려줘", "thread_id": first["thread_id"]})
    assert second.status_code == 200
    assert second.json()["route"] == "status"
    assert second.json()["sections"][0]["data"]["status"] == "running"
    assert sum(row[4] == "get_status" for row in store.chat_records) == 1


def test_slotbot_connection_guide_follow_up(monkeypatch):
    store, saver = ExperimentStore(), InMemorySaver()
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")
    monkeypatch.delenv("SLOTAGENT_CHAT_MODEL", raising=False)
    monkeypatch.setattr(chat.db, "get_database_url", lambda: "unused")
    monkeypatch.setattr(chat.runtime, "checkpointer", lambda _: nullcontext(saver))
    client = TestClient(eng_app.create_app(connect=lambda: nullcontext(store)))

    def ask(text, thread=None):
        response = client.post("/api/chat/ask", json={"text": text, "thread_id": thread})
        assert response.status_code == 200
        return response.json()

    question = "그럼 그 방식으로 연결하려면 어떤 준비가 필요해?"
    first = ask("Runner란 무엇인가요?")
    thread = first["thread_id"]
    follow = ask(question, thread)
    assert follow["route"] == "guide" and follow["next_action"] is None
    assert any("Runner를 사용하려면" in c["heading"] for c in follow["sections"][0]["data"]["citations"])
    assert "query" not in follow["sections"][0]
    assert store.chat_records[-3][3] == question
    assert store.chat_records[-2][5].obj == {"text": f"Runner: {question}"}
    assert ask("그럼 무엇을 준비해야 해?", thread)["route"] == "guide"
    assert store.chat_records[-2][5].obj["text"].startswith("Runner:")
    ask("파일 명세는 어떻게 등록하나요?", thread)
    assert ask(question, thread)["route"] == "guide"
    assert store.chat_records[-2][5].obj["text"].startswith("파일 명세:")
    ask("외부 API 두 개를 어떻게 연결해서 비교해?", thread)
    assert ask(question, thread)["route"] == "guide"
    assert store.chat_records[-2][5].obj["text"].startswith("외부 API:")
    assert ask("새 실험 계획을 세워줘", thread)["route"] == "prep"
    ask(question, thread)
    assert not any(row[4] == "search_guide" and row[5].obj["text"] != question
                   for row in store.chat_records[-3:])
    ask(question)
    assert not any(row[4] == "search_guide" and row[5].obj["text"] != question
                   for row in store.chat_records[-3:])


def test_slotbot_connection_follow_up_uses_resolved_authoritative_guide(monkeypatch):
    store, saver = ExperimentStore(), InMemorySaver()
    first = "Runner란 무엇인가요?"
    second = "그럼 그 방식으로 연결하려면 어떤 준비가 필요해?"
    resolved = f"Runner: {second}"
    replies = []
    for query, heading in [(first, "Runner란 무엇인가요?")]:
        data = chat.guide.retrieve({"text": query})
        source = next(i for i, cite in enumerate(data["citations"], 1) if heading in cite["heading"])
        quote = data["lines"][source - 1].partition("\n")[2][:80]
        replies.append(Reply(text=json.dumps({"answer": quote, "sources": [{"id": source, "quote": quote}]})))
    model = FakeModel(replies)
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")
    monkeypatch.setenv("SLOTAGENT_CHAT_MODEL", "fake")
    monkeypatch.setattr(chat, "ProviderModel", lambda: model)
    monkeypatch.setattr(chat.db, "get_database_url", lambda: "unused")
    monkeypatch.setattr(chat.runtime, "checkpointer", lambda _: nullcontext(saver))
    with TestClient(eng_app.create_app(connect=lambda: nullcontext(store))) as client:
        initial = client.post("/api/chat/ask", json={"text": first}).json()
        follow = client.post("/api/chat/ask", json={"text": second, "thread_id": initial["thread_id"]}).json()
    assert initial["route"] == "guide" and follow["route"] == "guide"
    section = follow["sections"][0]
    assert store.chat_records[-2][5].obj["text"] == resolved
    data = section["data"]
    assert data["authoritative_guide"] is True
    assert any("Runner를 사용하려면" in cite["heading"] for cite in data["citations"])
    assert all(word in data["answer"] for word in ("Plus", "PowerShell", "모델"))
    assert len(model.requests) == 1
    prompt = json.loads(model.requests[0]["messages"][-1]["content"])
    assert set(prompt) == {"question", "documents"} and prompt["question"] == first


def test_aws_ordinal_and_subscription_followups(monkeypatch):
    store, saver = ExperimentStore(), InMemorySaver()
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")
    monkeypatch.delenv("SLOTAGENT_CHAT_MODEL", raising=False)
    monkeypatch.setattr(chat.db, "get_database_url", lambda: "unused")
    monkeypatch.setattr(chat.runtime, "checkpointer", lambda _: nullcontext(saver))
    client = TestClient(eng_app.create_app(connect=lambda: nullcontext(store)))

    def ask(text, thread=None):
        response = client.post("/api/chat/ask", json={"text": text, "thread_id": thread})
        assert response.status_code == 200, response.text
        return response.json()

    first = ask("Runner 연결 방법을 처음 사용하는 사람 기준으로 단계별로 설명해 줘.")
    thread = first["thread_id"]
    assert first["route"] == "guide"
    question = "그 과정에서 4번째 단계는 무엇을 확인하는 거야? 어떤 상태가 정상인지 알려 줘."
    follow = ask(question, thread)
    assert follow["route"] == "guide" and follow["next_action"] is None
    headings = [c["heading"] for c in follow["sections"][0]["data"]["citations"]]
    assert headings == ["Runner 연결은 어떤 순서로 하나요?", "doctor 는 무엇을 확인하나요?"]
    assert store.chat_records[-3][3] == question
    assert store.chat_records[-2][5].obj["text"].startswith("Runner 연결 순서:")

    failure = ask("그럼 그 단계에서 오류가 나면 다음 단계로 넘어가도 돼?", thread)
    assert failure["route"] == "guide"
    data = failure["sections"][0]["data"]
    assert data["found"] and "넘어가지 말고" in data["lines"][0]
    assert data["citations"][0]["heading"] == "doctor 는 무엇을 확인하나요?"

    free = ask("무료 사용자는 실험 결과를 며칠 동안 볼 수 있나요? 기간 시작 기준도 설명해 줘.", thread)
    assert free["route"] == "guide"
    short_free = ask("무료 요금제에서 결과를 며칠 동안 볼 수 있어?", thread)
    assert short_free["route"] == "guide" and short_free["sections"][0]["data"]["found"]
    casual = ask("무료면 결과 얼마나 볼 수 있어?", thread)
    assert casual["route"] == "guide" and casual["sections"][0]["data"]["found"]
    short_plus = ask("유료는?", thread)
    assert short_plus["route"] == "guide" and short_plus["sections"][0]["data"]["found"]
    assert "기간 제한 없이" in short_plus["sections"][0]["data"]["lines"][0]
    again = ask("그럼 유료 회원은?", thread)
    assert again["route"] == "guide" and again["sections"][0]["data"]["found"]
    plus = ask("그럼 Plus 회원은 그 기간이 어떻게 달라져?", thread)
    assert plus["route"] == "guide"
    renewed = ask("그럼 구독이 끝난 뒤 다시 구독하면 이전 결과를 다시 볼 수 있어?", thread)
    assert renewed["route"] == "guide"
    data = renewed["sections"][0]["data"]
    assert data["found"] and any("구독을 갱신하면 이전 결과를 다시 조회" in line for line in data["lines"])
    assert not any(row[4] in {"get_status", "get_results"} for row in store.chat_records)


def test_aws_connection_comparison_follow_up_and_recent_experiments(monkeypatch):
    store, saver = ExperimentStore(), InMemorySaver()
    now = datetime(2026, 12, 24, tzinfo=UTC)
    store.experiments = {1: [(i, "done", now) for i in range(1, 13)], 2: [(99, "draft", now)]}
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")
    monkeypatch.delenv("SLOTAGENT_CHAT_MODEL", raising=False)
    monkeypatch.setattr(chat.db, "get_database_url", lambda: "unused")
    monkeypatch.setattr(chat.runtime, "checkpointer", lambda _: nullcontext(saver))
    client = TestClient(eng_app.create_app(connect=lambda: nullcontext(store)))
    first = client.post("/api/chat/ask", json={"text": "파일명세, Runner, API 연결 방식의 차이점은 무엇인가요?"}).json()
    assert first["route"] == "guide"
    follow = client.post("/api/chat/ask", json={"text": "그중에서 설치 없이 가장 간편하게 연결하는 방법은 무엇인가요?", "thread_id": first["thread_id"]}).json()
    assert follow["route"] == "guide"
    assert "외부 API" in follow["sections"][0]["data"]["lines"][0]
    assert store.chat_records[-2][5].obj["text"].startswith("파일 명세, Runner, 외부 API:")
    initial = client.post("/api/chat/ask", json={"text": "에이전트 연결 방법을 알려줘."}).json()
    assert initial["route"] == "guide"
    data = initial["sections"][0]["data"]
    assert data["found"] and all(word in data["lines"][0] for word in ("파일 명세", "Runner", "API"))
    compare = client.post("/api/chat/ask", json={"text": "방금 설명한 두 방식 외에 외부 API 연결은 어떻게 사용해? 세 가지 방식의 차이를 간단히 비교해 줘.", "thread_id": initial["thread_id"]}).json()
    assert compare["route"] == "guide"
    data = compare["sections"][0]["data"]
    assert data["found"] and len(data["citations"]) == 2
    assert "어떤 것을 선택" in data["citations"][0]["heading"]
    assert "외부 에이전트 두 개" in data["citations"][1]["heading"]
    question = "내가 진행한 최근 실험 목록을 보여줘."
    response = client.post("/api/chat/ask", json={"text": question, "thread_id": first["thread_id"]})
    assert response.status_code == 200, response.text
    answer = response.json()
    assert answer["route"] == "experiments" and answer["next_action"] is None
    assert [item["experiment_id"] for item in answer["sections"][0]["data"]["experiments"]] == list(range(12, 2, -1))
    assert store.chat_records[-2][5].obj == {"scope": "recent_experiments", "limit": 10}
    monkeypatch.setenv("SLOTAGENT_USER_ID", "2")
    assert client.post("/api/chat/ask", json={"text": question, "thread_id": first["thread_id"]}).status_code == 404
    other = client.post("/api/chat/ask", json={"text": question}).json()
    assert [item["experiment_id"] for item in other["sections"][0]["data"]["experiments"]] == [99]
    store.experiments[2] = []
    empty = client.post("/api/chat/ask", json={"text": question}).json()
    assert empty["sections"][0]["data"]["experiments"] == []


def test_recent_experiments_postgres_permissions_and_replay(experiment, engine_db, monkeypatch):
    conn, ids = experiment
    experiment_id = ids["experiment"]
    owner, status = conn.execute(
        "SELECT created_by, status FROM sa_experiments WHERE experiment_id=%s", (experiment_id,),
    ).fetchone()
    other, = conn.execute("INSERT INTO sa_users(email,name) VALUES (%s,'list test') RETURNING user_id",
                          (f"{uuid4().hex}@example.test",)).fetchone()
    options = conninfo_to_dict(engine_db)
    database = quote(options.pop("dbname"), safe="")
    monkeypatch.setenv("DATABASE_URL", f"postgresql:///{database}?{urlencode(options)}")
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(owner))
    monkeypatch.delenv("SLOTAGENT_CHAT_MODEL", raising=False)
    client = TestClient(eng_app.create_app(connect=lambda: psycopg.connect(engine_db, autocommit=True)))
    request = {"text": "내가 진행한 최근 실험 목록을 보여줘.", "request_id": uuid4().hex}
    response = client.post("/api/chat/ask", json=request)
    assert response.status_code == 200, response.text
    answer = response.json()
    items = answer["sections"][0]["data"]["experiments"]
    assert [(item["experiment_id"], item["status"]) for item in items] == [(experiment_id, status)]
    assert client.post("/api/chat/ask", json=request).json() == answer
    messages = client.get(f"/api/chat/history/{answer['thread_id']}").json()["messages"]
    assert [m["role"] for m in messages] == ["user", "function", "assistant"]
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(other))
    assert client.post("/api/chat/ask", json={"text": request["text"], "thread_id": answer["thread_id"]}).status_code == 404
    empty = client.post("/api/chat/ask", json={"text": request["text"]}).json()
    assert empty["sections"][0]["data"]["experiments"] == []


def test_latest_completed_postgres_selection(bigger):
    conn, build = bigger
    analysis_id = analyze(conn, build(lambda label, template, task, rep: {"success": True, "cost": 1}))
    experiment_id, owner = conn.execute(
        "SELECT experiment_id, created_by FROM sa_analyses JOIN sa_experiments USING (experiment_id) WHERE analysis_id=%s",
        (analysis_id,),
    ).fetchone()
    build_report(conn, analysis_id, "unified")
    conn.execute("UPDATE sa_experiments SET status='done' WHERE experiment_id=%s", (experiment_id,))
    assert chat._latest_completed_experiment(conn, owner) == experiment_id
    assert chat._latest_completed_experiment(conn, owner + 1000000) is None
    from slotagent.chatbot import results

    identity = results.answer(conn, experiment_id, owner, "최근 완료한 실험을 알려줘", aspects=["experiment_identity"])
    assert f"실험 #{experiment_id}" in identity["message"] and "KST" in identity["message"]
    assert identity["analysis_id"] == analysis_id and "metrics" not in identity
    summary = results.answer(conn, experiment_id, owner, "그 실험의 핵심 결과를 요약해줘", aspects=["concise_summary"])
    assert summary["analysis_id"] == analysis_id and summary["focused"]
    assert not summary["trials"] and not summary["report_ids"]
    assert any("성공률 차이" in line for line in summary["metrics"])


def test_slotbot_api_guide_generates_only_after_retrieval(monkeypatch):
    store, saver = ExperimentStore(), InMemorySaver()
    question = "Runner란?"
    retrieved = chat.guide.retrieve({"text": question})
    quote = retrieved["lines"][0].split("\n", 1)[1].split("다.", 1)[0] + "다."
    answer = "Runner는 사용자 쪽 실행 환경에서 에이전트를 실행하는 방식이에요."
    model = FakeModel([Reply(text=json.dumps({
        "answer": answer, "sources": [{"id": 1, "quote": quote}],
    }, ensure_ascii=False))])
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")
    monkeypatch.setenv("SLOTAGENT_CHAT_MODEL", "fake")
    monkeypatch.setattr(chat, "ProviderModel", lambda: model)
    monkeypatch.setattr(chat.db, "get_database_url", lambda: "unused")
    monkeypatch.setattr(chat.runtime, "checkpointer", lambda _: nullcontext(saver))
    client = TestClient(eng_app.create_app(connect=lambda: nullcontext(store)))
    reply = client.post("/api/chat/ask", json={"text": question, "experiment_id": 7})
    assert reply.status_code == 200
    result = reply.json()
    assert result["route"] == "guide"
    data = result["sections"][0]["data"]
    assert data["answer"] == answer and data["generation_status"] == "generated"
    assert len(model.requests) == 1
    assert set(json.loads(model.requests[0]["messages"][1]["content"])) == {"question", "documents"}
    absent = client.post("/api/chat/ask", json={"text": "양자컴퓨터 가이드 사용법"})
    assert absent.status_code == 200 and absent.json()["sections"][0]["data"]["found"] is False
    assert len(model.requests) == 1


def test_rejected_goal_is_a_user_event_not_a_write_function(monkeypatch):
    store, saver, backend = ExperimentStore(), InMemorySaver(), MemBackend()
    compiled = graph.build(backend, FakeBrain()).compile(checkpointer=saver)
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")
    monkeypatch.delenv("SLOTAGENT_CHAT_MODEL", raising=False)
    monkeypatch.setattr(intake_chat, "_session", lambda _: nullcontext((store, compiled)))
    client = TestClient(eng_app.create_app(connect=lambda: nullcontext(store)))
    start = client.post("/api/chat/threads", json={"text": "비용 절감", "agent_version_id": 11,
                         "slot_id": 12, "pack_version_id": 13})
    assert start.status_code == 200, start.text
    pending = start.json()
    assert pending["pending"]["kind"] == "goal"
    assert json.loads(store.chat_records[-1][3])["pending"]["kind"] == "goal"
    path = f"/api/chat/threads/{pending['thread_id']}/answers"
    body = {"kind": "goal", "action": "reject"}
    rejected = client.post(path, json=body)
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["pending"] is None
    count = len(store.chat_records)
    assert client.post(path, json=body).json() == rejected.json()
    assert len(store.chat_records) == count
    assert not backend.exps
    assert not any(row[4] in {"create_experiment", "start_run"} for row in store.chat_records)
    assert any(row[2] == "user" and row[7] is False and json.loads(row[3])["action"] == "reject"
               for row in store.chat_records)


@pytest.mark.parametrize("split", ["dev", "held"])
def test_preparation_preserves_split_and_factual_baseline(monkeypatch, split):
    store, saver, backend = ExperimentStore(), InMemorySaver(), MemBackend()

    class MisleadingBrain(FakeBrain):
        def pick(self, goal, candidates):
            assert any(c["is_baseline"] for c in candidates)
            return {"candidate_ids": [1, 2, 99], "reason": "기준 후보가 없습니다."}

    compiled = graph.build(backend, MisleadingBrain()).compile(checkpointer=saver)
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")
    monkeypatch.setattr(intake_chat, "_session", lambda _: nullcontext((store, compiled)))
    client = TestClient(eng_app.create_app(connect=lambda: nullcontext(store)))
    body = {"text": "비용을 줄이고 성공률 유지", "slot_id": 12,
            "agent_version_id": 11, "pack_version_id": 13, "split": split}
    assert client.post("/api/chat/threads", json={**body, "split": "invalid"}).status_code == 422
    started = client.post("/api/chat/threads", json=body)
    assert started.status_code == 200, started.text
    path = f"/api/chat/threads/{started.json()['thread_id']}/answers"
    result = client.post(path, json={"kind": "goal", "action": "approve"})
    assert result.status_code == 200, result.text
    plan = result.json()["pending"]
    assert plan["kind"] == "plan"
    assert backend.proposal_reqs[0]["split"] == split
    assert backend.proposal_reqs[0]["candidate_ids"] == [1, 2]
    assert plan["summary"]["split"] == split
    assert plan["summary"]["candidates"] == [1, 2]
    assert "기준 후보" in plan["summary"]["reason"] and "#1" in plan["summary"]["reason"]
    assert "비교 후보" in plan["summary"]["reason"] and "#2" in plan["summary"]["reason"]
    assert "없습니다" not in plan["summary"]["reason"]
    assert not backend.exps
    saved = client.post(path, json={"kind": "plan", "action": "approve", "approval_hash": plan["hash"]})
    assert saved.status_code == 200, saved.text
    assert saved.json()["pending"]["kind"] == "draft"
    assert backend.exps[1]["starts"] == 0


@pytest.mark.parametrize("selected,valid", [([3], True), ([2, 3], True), ([99], False), ([1], False), ([2, 2], False)])
def test_imported_draft_uses_explicit_selection_and_unchanged_approvals(monkeypatch, selected, valid):
    store, saver, backend = ExperimentStore(), InMemorySaver(), MemBackend()

    class NoGuessBrain(FakeBrain):
        def goal(self, text):
            raise AssertionError("Explicit focus must be preserved")

        def pick(self, goal, candidates):
            raise AssertionError("Explicit candidates must not be replaced by the LLM")

    compiled = graph.build(backend, NoGuessBrain()).compile(checkpointer=saver)
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")
    monkeypatch.setattr(intake_chat, "_session", lambda _: nullcontext((store, compiled)))
    client = TestClient(eng_app.create_app(connect=lambda: nullcontext(store)))
    started = client.post("/api/chat/threads", json={"text": "IT 운영 도구 구성", "agent_version_id": 11,
                          "slot_id": 12, "pack_version_id": 13, "split": "held",
                          "selected_candidate_ids": selected, "focus": ["accuracy", "cost", "latency"]})
    assert started.status_code == 200, started.text
    data = started.json()
    assert data["pending"]["goal"]["focus"] == ["accuracy", "cost", "latency"]
    assert not backend.proposal_reqs and not backend.exps
    path = f"/api/chat/threads/{data['thread_id']}/answers"
    plan = client.post(path, json={"kind": "goal", "action": "approve"}).json()["pending"]
    if not valid:
        assert plan["kind"] == "blocked" and not backend.proposal_reqs and not backend.exps
        return
    assert plan["kind"] == "plan" and plan["summary"]["candidates"] == [1, *selected]
    assert backend.proposal_reqs[0]["candidate_ids"] == [1, *selected] and not backend.exps
    saved = client.post(path, json={"kind": "plan", "action": "approve", "approval_hash": plan["hash"]})
    assert saved.status_code == 200, saved.text
    assert saved.json()["pending"]["kind"] == "draft" and backend.exps[1]["starts"] == 0


def test_runner_pair_comparison_bypasses_generator(monkeypatch):
    store, saver = ExperimentStore(), InMemorySaver()
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")
    monkeypatch.setenv("SLOTAGENT_GUIDE_ROUTING_V2", "1")
    monkeypatch.setenv("SLOTAGENT_GUIDE_SEARCH_MODE", "A")
    monkeypatch.setenv("SLOTAGENT_CHAT_MODEL", "fake")
    question = "Runner 연결 방식이 뭐야?"
    model = FakeModel([])
    monkeypatch.setattr(chat, "ProviderModel", lambda: model)
    monkeypatch.setattr(chat.db, "get_database_url", lambda: "unused")
    monkeypatch.setattr(chat.runtime, "checkpointer", lambda _: nullcontext(saver))
    with TestClient(eng_app.create_app(connect=lambda: nullcontext(store))) as client:
        first = client.post("/api/chat/ask", json={"text": question}).json()
        assert first["sections"][0]["data"]["authoritative_guide"] is True
        response = client.post("/api/chat/ask", json={"text": "그럼 파일명세 방식과 어떤 차이가 있어?",
                                                     "thread_id": first["thread_id"]})
        assert response.status_code == 200
        data = response.json()["sections"][0]["data"]
        assert data["generation_status"] == "extractive_comparison"
        assert "Runner:" in data["answer"] and "파일 명세:" in data["answer"] and "외부 API" not in data["answer"]
        assert not model.requests


def test_runner_start_guide_bypasses_generator(monkeypatch):
    store, saver = ExperimentStore(), InMemorySaver()
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")
    monkeypatch.setenv("SLOTAGENT_GUIDE_ROUTING_V2", "1")
    monkeypatch.setenv("SLOTAGENT_GUIDE_SEARCH_MODE", "C2")
    monkeypatch.setenv("SLOTAGENT_CHAT_MODEL", "fake")
    model = FakeModel([])
    monkeypatch.setattr(chat, "ProviderModel", lambda: model)
    monkeypatch.setattr(chat.db, "get_database_url", lambda: "unused")
    monkeypatch.setattr(chat.runtime, "checkpointer", lambda _: nullcontext(saver))
    with TestClient(eng_app.create_app(connect=lambda: nullcontext(store))) as client:
        response = client.post("/api/chat/ask", json={"text": "Runner 방식으로 에이전트를 연결하고 싶어."})
        assert response.status_code == 200
        answer = response.json()
        assert answer["route"] == "guide"
        data = answer["sections"][0]["data"]
        assert data["authoritative_guide"]
        assert all(word in data["answer"] for word in ("연결 코드 받기", "slotagent-runner start", "login", "doctor", "PASS"))
        assert not model.requests


def test_postgres_unscoped_draft_preferences_are_audited_without_creating_experiment(experiment, engine_db, monkeypatch):
    conn, ids = experiment
    owner, = conn.execute("SELECT created_by FROM sa_experiments WHERE experiment_id=%s", (ids["experiment"],)).fetchone()
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(owner))
    monkeypatch.setenv("SLOTAGENT_GUIDE_ROUTING_V2", "1")
    monkeypatch.delenv("SLOTAGENT_CHAT_MODEL", raising=False)
    options = conninfo_to_dict(engine_db)
    database = quote(options.pop("dbname"), safe="")
    monkeypatch.setenv("DATABASE_URL", f"postgresql:///{database}?{urlencode(options)}")
    before, = conn.execute("SELECT count(*) FROM sa_experiments").fetchone()
    client = TestClient(eng_app.create_app(connect=lambda: psycopg.connect(engine_db, autocommit=True)))
    thread = None
    for question in ("IT 운영 에이전트의 도구 구성을 비교하고 싶어.", "기준 에이전트와 후보 에이전트 2개를 비교할래.",
                     "성공률과 비용을 중심으로 평가하고 싶어.", "지연시간도 평가 항목에 추가해줘.",
                     "후보는 하나로 줄이고 싶어.", "지금까지 설정한 조건으로 실험 초안을 만들어줘. 아직 실행하지는 마."):
        reply = client.post("/api/chat/ask", json={"text": question, "thread_id": thread})
        assert reply.status_code == 200, reply.text
        data = reply.json()
        thread = data["thread_id"]
        assert data["route"] == "prep"
    snapshot = data["sections"][0]["draft"]
    assert snapshot == {"goal": "IT 운영 에이전트의 도구 구성을 비교하고 싶어.", "candidate_count": 1,
                        "metrics": ["success_rate", "cost_per_success", "latency_p50"]}
    restored = client.get(f"/api/chat/history/{thread}").json()
    last = [m for m in restored["messages"] if m["role"] == "assistant"][-1]
    assert json.loads(last["content"])["sections"][0]["draft"] == snapshot
    assert conn.execute("SELECT count(*) FROM sa_experiments").fetchone()[0] == before


def test_postgres_one_template_statistical_followups(experiment, engine_db, monkeypatch):
    from test_eng_completion import grading, run

    conn, ids = experiment
    run(conn, *ids["trials"])
    analysis_id = analyze(conn, grading(conn, ids))
    experiment_id = ids["experiment"]
    build_report(conn, analysis_id, "unified")
    owner, = conn.execute("SELECT created_by FROM sa_experiments WHERE experiment_id=%s", (experiment_id,)).fetchone()
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(owner))
    monkeypatch.setenv("SLOTAGENT_GUIDE_ROUTING_V2", "1")
    monkeypatch.delenv("SLOTAGENT_CHAT_MODEL", raising=False)
    options = conninfo_to_dict(engine_db)
    database = quote(options.pop("dbname"), safe="")
    monkeypatch.setenv("DATABASE_URL", f"postgresql:///{database}?{urlencode(options)}")
    client = TestClient(eng_app.create_app(connect=lambda: psycopg.connect(engine_db, autocommit=True)))
    first = client.post("/api/chat/ask", json={"text": "비용과 응답시간을 비교해줘", "experiment_id": experiment_id})
    assert first.status_code == 200, first.text
    thread = first.json()["thread_id"]
    focused = first.json()["sections"][0]["data"]
    assert focused["focused"] and focused["verdict"] is None
    assert not focused["trials"] and not focused["report_ids"]
    assert any("비용" in line for line in focused["metrics"])
    assert any("응답 시간" in line or "풀이 시간" in line for line in focused["metrics"])
    assert not any("성공률 차이" in line for line in focused["metrics"])
    result = client.post("/api/chat/ask", json={"text": "그 차이가 통계적으로 유의미해?", "thread_id": thread})
    assert result.status_code == 200, result.text
    data = result.json()["sections"][0]["data"]
    assert data["analysis_id"] == analysis_id and data["diagnostic_only"]
    assert len(data["metrics"]) == 2 and all("통계적 유의성을 판단할 수 없어요" in line for line in data["metrics"])
    next_run = client.post("/api/chat/ask", json={"text": "이 결과를 바탕으로 추가 실험이 필요한지 알려줘.", "thread_id": thread})
    assert next_run.status_code == 200, next_run.text
    data = next_run.json()["sections"][0]["data"]
    assert data["analysis_id"] == analysis_id and data["diagnostic_only"] and not data["trials"]
    assert any("다음 실험:" in line for line in data["metrics"])
    assert conn.execute("SELECT count(*) FROM sa_comparisons WHERE analysis_id=%s", (analysis_id,)).fetchone()[0] == 1


def test_conversation_management_api_ownership_and_replay(monkeypatch):
    from uuid import UUID
    store, saver = ExperimentStore(), InMemorySaver()
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")
    monkeypatch.delenv("SLOTAGENT_CHAT_MODEL", raising=False)
    monkeypatch.setattr(chat.db, "get_database_url", lambda: "unused")
    monkeypatch.setattr(chat.runtime, "checkpointer", lambda _: nullcontext(saver))
    client = TestClient(eng_app.create_app(connect=lambda: nullcontext(store)))
    rid = uuid4().hex
    body = {"text": "Runner login doctor", "request_id": rid}
    first = client.post("/api/chat/ask", json=body)
    assert first.status_code == 200, first.text
    thread = first.json()["thread_id"]
    path = f"/api/chat/history/{thread}"
    for title in (" ", "x" * 71, 1):
        assert client.patch(path, json={"title": title}).status_code == 422
    assert client.patch(path, json={"title": "  Runner test  "}).json()["title"] == "Runner test"
    assert store.chat_metadata[(1, UUID(thread))]["title"] == "Runner test"
    follow = client.post("/api/chat/ask", json={"text": "doctor?", "thread_id": thread})
    assert follow.status_code == 200 and follow.json()["thread_id"] == thread
    monkeypatch.setenv("SLOTAGENT_USER_ID", "2")
    assert client.patch(path, json={"title": "other"}).status_code == 404
    assert client.delete(path).status_code == 404
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")
    original = list(store.chat_records)
    audit_before = dict(store.audit_records)
    assert client.delete(path).status_code == 200
    assert client.get(path).status_code == 404
    assert client.patch(path, json={"title": "restore"}).status_code == 404
    assert client.delete(path).status_code == 404
    assert client.post("/api/chat/ask", json={"text": "again", "thread_id": thread}).status_code == 404
    assert client.post("/api/chat/ask", json=body).status_code == 404
    assert client.post(f"/api/chat/history/recover/{rid}").status_code == 404
    monkeypatch.setattr(intake_chat, "_session", lambda _: nullcontext((store, None)))
    assert client.post("/api/chat/threads/from-result", json={"thread_id": thread, "handoff_id": uuid4().hex}).status_code == 404
    assert store.chat_records == original and store.audit_records == audit_before
    assert client.post("/api/chat/ask", json={"text": "new question"}).status_code == 200


@pytest.mark.parametrize("mode", ["A", "C2"])
@pytest.mark.parametrize("question", [
    "그중에서 설치 없이 가장 간편하게 연결하는 방법은 무엇인가요?",
    "그럼 프로그램을 설치하지 않고 연결하려면?",
    "그중에서 설치 안 해도 되는 건 뭐야?",
])
def test_no_install_connection_followup_prefers_api(monkeypatch, mode, question):
    store, saver = ExperimentStore(), InMemorySaver()
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")
    monkeypatch.setenv("SLOTAGENT_GUIDE_ROUTING_V2", "1")
    monkeypatch.setenv("SLOTAGENT_GUIDE_SEARCH_MODE", mode)
    monkeypatch.delenv("SLOTAGENT_CHAT_MODEL", raising=False)
    monkeypatch.setattr(chat.db, "get_database_url", lambda: "unused")
    monkeypatch.setattr(chat.runtime, "checkpointer", lambda _: nullcontext(saver))
    with TestClient(eng_app.create_app(connect=lambda: nullcontext(store))) as client:
        first = client.post("/api/chat/ask", json={"text": "파일명세, Runner, API 연결 방식의 차이점은 무엇인가요?"}).json()
        assert first["route"] == "guide"
        response = client.post("/api/chat/ask", json={"text": question, "thread_id": first["thread_id"]})
        assert response.status_code == 200
        answer = response.json()
        assert answer["route"] == "guide"
        data = answer["sections"][0]["data"]
        assert data["authoritative_guide"] and "외부 API" in data["lines"][0]
        assert "별도 Runner 설치 없이" in data["answer"] and "참고용" in data["answer"]
