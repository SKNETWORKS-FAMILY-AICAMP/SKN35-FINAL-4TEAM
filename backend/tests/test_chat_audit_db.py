"""Role 4 audit migration tests, using only the disposable pg fixture."""

from uuid import uuid4

import psycopg
import pytest

from slotagent.chatbot import audit, history
from slotagent.common import db_names
from slotagent.common.checks import CheckError


def test_audit_contract_and_transaction(pg, monkeypatch):
    with psycopg.connect(pg, autocommit=True) as conn:
        user = conn.execute(
            "INSERT INTO sa_users(email,name) VALUES (%s,'audit test') RETURNING user_id",
            (f"audit-{uuid4().hex}@example.test",),
        ).fetchone()[0]
        rid, thread = uuid4(), uuid4().hex
        assert db_names.col("chat_audit_requests", "id") == "chat_audit_request_id"
        request = {"kind": "plan", "action": "reject"}
        args = dict(user_id=user, request_id=rid, thread_id=thread,
                    operation="approval", payload=request)
        assert not audit.begin(conn, **args).existing
        assert audit.begin(conn, **args).existing
        assert audit.pending(conn, user, 10)[0]["request_id"] == rid.hex
        with pytest.raises(CheckError) as mismatch:
            audit.begin(conn, **{**args, "payload": {"kind": "plan", "action": "approve"}})
        assert mismatch.value.code == "invalid_spec"
        assert mismatch.value.errors == ["이미 같은 요청 ID로 다른 내용을 보냈습니다. 새 요청으로 다시 시도해 주세요."]
        with pytest.raises(CheckError) as stale:
            audit.begin(conn, **{**args, "request_id": uuid4(), "allow_new": False})
        assert stale.value.code == "invalid_spec"
        assert stale.value.errors == ["현재 대기 중인 목표 또는 계획을 확인해 주세요."]
        assert len(audit.pending(conn, user, 10)) == 1
        assert audit.begin(conn, **args, allow_new=False).existing
        with pytest.raises(psycopg.errors.UniqueViolation):
            conn.execute(
                "INSERT INTO sa_chat_audit_requests(user_id,request_id,conversation_id,operation,payload) "
                "VALUES (%s,%s,%s,'approval','{}')", (user, rid, thread),
            )
        original = history.record_turn

        def fail(*a, **kw):
            original(*a, **kw)
            raise RuntimeError("synthetic interruption before completion")

        completion = dict(user_id=user, request_id=rid, thread_id=thread,
                          text=history.encode(request), reply={"pending": None}, confirmed=False)
        with monkeypatch.context() as m:
            m.setattr(history, "record_turn", fail)
            with pytest.raises(RuntimeError):
                audit.complete(conn, **completion)
        assert len(audit.pending(conn, user, 10)) == 1
        assert conn.execute("SELECT count(*) FROM sa_chat_messages WHERE user_id=%s", (user,)).fetchone()[0] == 0
        assert audit.complete(conn, **completion) == audit.complete(conn, **completion)
        rows = history.messages(conn, user, thread, 20, None)
        assert len(rows) == 2 and rows[0]["user_confirmed"] is False
        assert all(row["function_name"] is None for row in rows)
        assert not audit.pending(conn, user, 10)
        with pytest.raises(psycopg.Error):
            conn.execute("DELETE FROM sa_chat_audit_requests WHERE request_id=%s", (rid,))
        with pytest.raises(psycopg.Error):
            conn.execute("UPDATE sa_chat_messages SET content='changed' WHERE user_id=%s", (user,))

        read_id = uuid4()
        audit.begin(conn, user_id=user, request_id=read_id, thread_id=thread,
                    operation="ask", payload={"text": "guide and status"})
        audit.complete(conn, user_id=user, request_id=read_id, thread_id=thread,
                       text="guide and status", reply={"sections": []},
                       functions=[("search_guide", {"text": "guide"}, None),
                                  ("get_status", {"experiment_id": 7}, None)])
        rows = history.messages(conn, user, thread, 20, None)
        assert [row["function_name"] for row in rows if row["role"] == "function"] == [
            "search_guide", "get_status",
        ]
        with pytest.raises(psycopg.errors.CheckViolation):
            history.record_turn(conn, thread_id=thread, user_id=user, text="unapproved",
                                reply={}, functions=[("create_experiment", {}, False)])
        assert len(history.messages(conn, user, thread, 20, None)) == len(rows)
        stranger = conn.execute(
            "INSERT INTO sa_users(email,name) VALUES (%s,'stranger') RETURNING user_id",
            (f"audit-{uuid4().hex}@example.test",),
        ).fetchone()[0]
        with pytest.raises(CheckError):
            audit.request_to_recover(conn, stranger, rid)
        with pytest.raises(CheckError):
            history.messages(conn, stranger, thread, 20, None)


def test_chat_retention_tracks_last_message_and_effective_plan(pg, monkeypatch):
    monkeypatch.setenv("SLOTAGENT_PUBLIC_URL", "https://slot.example.test")
    with psycopg.connect(pg, autocommit=True) as conn:
        user = conn.execute("INSERT INTO sa_users(email,name) VALUES (%s,'retention') RETURNING user_id",
                            (f"retention-{uuid4().hex}@example.test",)).fetchone()[0]

        def message(thread, age):
            conn.execute("""INSERT INTO sa_chat_messages(conversation_id,user_id,role,content,created_at)
                            VALUES (%s,%s,'user','retention example',now()-make_interval(days => %s))""",
                         (thread, user, age))

        def intent(thread, age):
            rid = uuid4()
            conn.execute("""INSERT INTO sa_chat_audit_requests(user_id,request_id,conversation_id,operation,payload,created_at)
                            VALUES (%s,%s,%s,'ask','{}',now()-make_interval(days => %s))""", (user, rid, thread, age))
            return rid

        fresh, eight, old, pending_only = [uuid4() for _ in range(4)]
        message(fresh, 35)
        message(fresh, 1)  # last message refreshes the whole conversation
        message(eight, 8)
        message(old, 31)
        active_request = intent(fresh, 1)
        expired_request = intent(eight, 0)  # accepting an intent must not refresh history
        pending_request = intent(pending_only, 8)

        def visible():
            return {row["conversation_id"] for row in history.conversations(conn, user, 100)}

        def pending():
            return {row["request_id"] for row in audit.pending(conn, user, 100)}

        assert visible() == {str(fresh)}
        assert len(history.messages(conn, user, fresh, 100, None)) == 2
        assert pending() == {active_request.hex}
        for thread in (eight, old):
            with pytest.raises(CheckError, match="7일"):
                history.messages(conn, user, thread, 100, None)
        for rid in (expired_request, pending_request):
            with pytest.raises(CheckError, match="7일"):
                audit.request_to_recover(conn, user, rid)
        with pytest.raises(CheckError, match="7일"):
            audit.begin(conn, user_id=user, request_id=uuid4(), thread_id=eight.hex, operation="ask", payload={})
        assert conn.execute("SELECT count(*) FROM sa_chat_audit_requests WHERE user_id=%s", (user,)).fetchone()[0] == 3

        conn.execute("UPDATE sa_users SET plan='subscription',plan_expires_at=now()+interval '1 day' WHERE user_id=%s", (user,))
        assert visible() == {str(fresh), str(eight)}
        assert pending() == {active_request.hex, expired_request.hex, pending_request.hex}
        with pytest.raises(CheckError, match="30일"):
            history.messages(conn, user, old, 100, None)
        conn.execute("UPDATE sa_users SET plan_expires_at=now()-interval '1 day' WHERE user_id=%s", (user,))
        assert visible() == {str(fresh)}
        assert pending() == {active_request.hex}
        # No physical deletion. Internal non-login mode preserves existing unrestricted behavior.
        assert conn.execute("SELECT count(*) FROM sa_chat_messages WHERE user_id=%s", (user,)).fetchone()[0] == 4
        # PostgreSQL transaction time is stable, so exact-age boundaries are deterministic.
        with conn.transaction():
            seven, thirty = uuid4(), uuid4()
            message(seven, 7)
            message(thirty, 30)
            assert str(seven) in visible() and str(thirty) not in visible()
            assert history.messages(conn, user, seven, 100, None)
            conn.execute("UPDATE sa_users SET plan_expires_at=now()+interval '1 day' WHERE user_id=%s", (user,))
            assert str(thirty) in visible()
            assert history.messages(conn, user, thirty, 100, None)
            conn.execute("UPDATE sa_users SET plan_expires_at=now()-interval '1 day' WHERE user_id=%s", (user,))
        monkeypatch.delenv("SLOTAGENT_PUBLIC_URL", raising=False)
        assert visible() == {str(fresh), str(eight), str(old), str(seven), str(thirty)}


@pytest.mark.parametrize("next_node,allowed", [("save_draft", True), ("run_ok", True), ("start_run", False)])
def test_recovery_only_resumes_approved_idempotent_draft(monkeypatch, next_node, allowed):
    from types import SimpleNamespace

    from slotagent.chatbot import web

    thread, request_id = uuid4().hex, uuid4().hex
    values = {"user_id": 1, "last_audit_request_id": request_id, "approval_hash": "h",
              "create_key": "stable-key", "create_request": {"slot_id": 1},
              "approvals": {"save_draft": {"by": 1, "hash": "h", "audit_request_id": request_id}}}
    initial = SimpleNamespace(values=values, next=(next_node,), interrupts=[])
    done = SimpleNamespace(values=values, next=(), interrupts=[
        SimpleNamespace(value={"kind": "run", "summary": {"experiment_id": 9}}),
    ])
    graph = SimpleNamespace(get_state=lambda _: initial)
    calls = []

    def step(compiled, value, thread_id):
        calls.append((value, thread_id))
        compiled.get_state = lambda _: done

    monkeypatch.setattr(web.runtime, "step", step)
    if allowed:
        result = web.recover_response(graph, user_id=1, thread_id=thread, audit_request_id=request_id)
        assert result["pending"] == {"kind": "draft", "experiment_id": 9}
        assert calls == [(None, thread)]
    else:
        with pytest.raises(CheckError):
            web.recover_response(graph, user_id=1, thread_id=thread, audit_request_id=request_id)
        assert not calls


def test_audit_only_contracts_preserve_mcp_function_args():
    from slotagent.common import contracts

    assert not contracts.errors("chat", {"text": "Runner"}, "search_guide")
    assert not contracts.errors("chat", {"experiment_id": 7}, "get_status")
    assert not contracts.errors("chat", {"experiment_id": 7, "aspects": ["cost"], "candidates": ["B"]}, "get_results_audit")
    assert contracts.errors("chat", {"experiment_id": 7, "aspects": ["cost"]}, "get_results")
    assert not contracts.errors("chat", {"experiment_id": 7}, "get_results")
    draft = {"experiment_id": 7, "approval_hash": "h", "agent_version_id": 1,
             "slot_id": 2, "pack_version_id": 3, "reps": 2, "candidates": [1, 2]}
    assert not contracts.errors("chat", draft, "create_experiment_audit")
    assert contracts.errors("chat", {**draft, "token": "not allowed"}, "create_experiment_audit")
