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


def test_chat_history_and_pending_are_unrestricted_for_all_plans(pg, monkeypatch):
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
        message(fresh, 1)
        message(eight, 8)
        message(old, 365)
        active_request = intent(fresh, 1)
        old_request = intent(eight, 31)
        pending_request = intent(pending_only, 365)

        def visible():
            return {row["conversation_id"] for row in history.conversations(conn, user, 100)}

        def pending():
            return {row["request_id"] for row in audit.pending(conn, user, 100)}

        for expiry in ("-1 day", "1 day", "-1 day"):
            conn.execute("UPDATE sa_users SET plan='subscription',plan_expires_at=now()+%s::interval WHERE user_id=%s",
                         (expiry, user))
            assert visible() == {str(fresh), str(eight), str(old)}
            assert len(history.messages(conn, user, fresh, 100, None)) == 2
            assert all(history.messages(conn, user, thread, 100, None) for thread in (eight, old))
            assert pending() == {active_request.hex, old_request.hex, pending_request.hex}
            for rid, thread in ((active_request, fresh), (old_request, eight), (pending_request, pending_only)):
                assert audit.request_to_recover(conn, user, rid)[0] == thread
        new = uuid4()
        audit.begin(conn, user_id=user, request_id=new, thread_id=old.hex, operation="ask", payload={})
        assert new.hex in pending()
        assert conn.execute("SELECT count(*) FROM sa_chat_messages WHERE user_id=%s", (user,)).fetchone()[0] == 4
        assert conn.execute("SELECT count(*) FROM sa_chat_audit_requests WHERE user_id=%s", (user,)).fetchone()[0] == 4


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

def test_slotbot_history_list_pagination_and_scope(pg, monkeypatch):
    from types import SimpleNamespace

    from slotagent.api import chat

    def connect():
        return psycopg.connect(pg, autocommit=True)

    with connect() as conn:
        def new_user():
            return conn.execute("INSERT INTO sa_users(email,name) VALUES (%s,'history list') RETURNING user_id",
                                (f"history-{uuid4().hex}@example.test",)).fetchone()[0]

        owner, other = new_user(), new_user()

        def add(user, operation, text, *, completed=True, cited=()):
            rid, thread = uuid4(), uuid4().hex
            audit.begin(conn, user_id=user, request_id=rid, thread_id=thread, operation=operation, payload={})
            if completed:
                audit.complete(conn, user_id=user, request_id=rid, thread_id=thread,
                               text=text, reply={"message": "reply"}, cited=cited)
            return thread

        older = add(owner, "ask", "Runner 연결 방법")
        newer = add(owner, "ask", "실험 비공개 제목", cited=[999])
        add(owner, "approval", "실험 초안 승인")
        add(owner, "ask", "처리 중", completed=False)
        foreign = add(other, "ask", "다른 사용자")

        request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(connect=connect)))
        monkeypatch.setattr(chat, "_user", lambda: owner)

        def deny(*args):
            raise CheckError("subscription_required", ["조회 기간 만료"])

        monkeypatch.setattr(chat.eng_limits, "check_result_access", deny)
        first = chat.list_history(request, limit=1, slotbot_only=True, before=None)
        assert [row["conversation_id"] for row in first["conversations"]] == [newer]
        assert first["conversations"][0]["title"] == "이전 실험 대화"
        assert "cited_experiment_ids" not in first["conversations"][0]
        second = chat.list_history(request, limit=1, slotbot_only=True, before=first["next_before"])
        assert [row["conversation_id"] for row in second["conversations"]] == [older]
        assert second["conversations"][0]["title"] == "Runner 연결 방법"
        assert second["next_before"] is None
        monkeypatch.setattr(chat, "_user", lambda: other)
        assert [row["conversation_id"] for row in chat.list_history(
            request, limit=10, slotbot_only=True, before=None)["conversations"]] == [foreign]


def test_conversation_metadata_preserves_original_rows_and_isolates_owners(pg):
    with psycopg.connect(pg, autocommit=True) as conn:
        def new_user():
            return conn.execute(
                "INSERT INTO sa_users(email,name) VALUES (%s,'metadata') RETURNING user_id",
                (f"{uuid4().hex}@example.test",),
            ).fetchone()[0]
        user, stranger = new_user(), new_user()
        thread, other = uuid4(), uuid4()
        for cid in (thread, other):
            rid = uuid4()
            audit.begin(conn, user_id=user, request_id=rid, thread_id=cid.hex,
                        operation="ask", payload={"text": "first question"})
            audit.complete(conn, user_id=user, request_id=rid, thread_id=cid.hex,
                           text="first question", reply={"sections": []})
        pending = uuid4()
        audit.begin(conn, user_id=user, request_id=pending, thread_id=thread.hex,
                    operation="ask", payload={"text": "pending"})
        before = history.messages(conn, user, thread, 100, None)
        assert len(history.slotbot_conversations(conn, user, 20, None)) == 2
        for title in ("renamed", None):
            with pytest.raises(CheckError):
                history.manage(conn, stranger, thread, title=title)
        history.manage(conn, user, thread, title="renamed")
        rows = history.slotbot_conversations(conn, user, 20, None)
        assert next(row for row in rows if row["conversation_id"] == thread.hex)["title"] == "renamed"
        assert history.messages(conn, user, thread, 100, None) == before
        history.manage(conn, user, thread)
        assert [row["conversation_id"] for row in history.slotbot_conversations(conn, user, 20, None)] == [other.hex]
        assert [row["conversation_id"] for row in history.conversations(conn, user, 20)] == [str(other)]
        assert not audit.pending(conn, user, 20)
        with pytest.raises(CheckError):
            history.messages(conn, user, thread, 100, None)
        with pytest.raises(CheckError):
            history.manage(conn, user, thread, title="reopen")
        assert conn.execute("SELECT count(*) FROM sa_chat_messages WHERE conversation_id=%s", (thread,)).fetchone()[0] == len(before)
        assert conn.execute("SELECT count(*) FROM sa_chat_audit_requests WHERE conversation_id=%s", (thread,)).fetchone()[0] == 2
        assert history.messages(conn, user, other, 100, None)
