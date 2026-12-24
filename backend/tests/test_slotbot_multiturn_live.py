"""Opt-in real LLM + disposable PostgreSQL connection-guide regression."""

import os
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from slotagent.api import eng_app
from slotagent.chatbot import history

LIVE_MODEL = os.getenv("SLOTAGENT_LIVE_CHAT_MODEL", "").strip()


@pytest.mark.skipif(not LIVE_MODEL, reason="Set SLOTAGENT_LIVE_CHAT_MODEL to authorize two live calls")
def test_live_connection_guide_multiturn(pg, monkeypatch):
    with psycopg.connect(pg, autocommit=True) as conn:
        user = conn.execute(
            "INSERT INTO sa_users(email,name) VALUES (%s,'guide regression') RETURNING user_id",
            (f"guide-{uuid4().hex}@example.test",),
        ).fetchone()[0]
    monkeypatch.delenv("SLOTAGENT_PUBLIC_URL", raising=False)
    monkeypatch.setenv("DATABASE_URL", pg)
    monkeypatch.setenv("SLOTAGENT_USER_ID", str(user))
    monkeypatch.setenv("SLOTAGENT_CHAT_MODEL", LIVE_MODEL)
    monkeypatch.setenv("SLOTAGENT_CHAT_PROVIDER", "openai")
    question = "그럼 그 방식으로 연결하려면 어떤 준비가 필요해?"
    with TestClient(eng_app.create_app(connect=lambda: psycopg.connect(pg, autocommit=True))) as client:
        thread = None
        for text, heading in [("Runner란 무엇인가요?", "Runner란 무엇인가요?"),
                              (question, "Runner를 사용하려면")]:
            response = client.post("/api/chat/ask", json={"text": text, "thread_id": thread})
            assert response.status_code == 200
            reply = response.json()
            assert reply["route"] == "guide" and reply["next_action"] is None
            assert thread is None or reply["thread_id"] == thread
            thread = reply["thread_id"]
            data = reply["sections"][0]["data"]
            assert data["generation_status"] == "generated", data
            assert any(heading in cite["heading"] for cite in data["answer_citations"]), data
            print(f"PASS: {text} -> {data['answer']}")
    with psycopg.connect(pg, autocommit=True) as conn:
        rows = history.messages(conn, user, UUID(thread), 20, None)
        assert len(rows) == 6
        assert [r["content"] for r in rows if r["role"] == "user"] == ["Runner란 무엇인가요?", question]
        assert [r["function_args"] for r in rows if r["function_name"] == "search_guide"] == [
            {"text": "Runner란 무엇인가요?"}, {"text": f"Runner: {question}"},
        ]
        assert conn.execute("SELECT count(*) FROM sa_chat_audit_requests WHERE user_id=%s", (user,)).fetchone()[0] == 2
    print("PASS: same thread, original user messages, resolved search arguments, two audit records")
