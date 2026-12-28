"""Append-only chat history; LangGraph remains the source of execution state."""

import json
from uuid import UUID

from fastapi.encoders import jsonable_encoder
from psycopg.types.json import Jsonb

from slotagent.common.checks import CheckError


def encode(value) -> str:
    return json.dumps(jsonable_encoder(value), ensure_ascii=False, sort_keys=True)


def record_turn(conn, *, thread_id: str, user_id: int, text: str, reply: dict,
                functions=(), cited=(), confirmed: bool | None = None, once: bool = False) -> None:
    """Save only an authorized, completed turn. Callers handle checkpoint execution.

    The once flag is for replayable approval/handoff events (under the user's
    existing session lock), not normal questions that may legitimately repeat.
    """
    conversation_id = UUID(thread_id)
    refs = sorted(set(cited))
    with conn.transaction():
        if once and conn.execute(
            """SELECT 1 FROM sa_chat_messages WHERE conversation_id=%s AND user_id=%s
               AND role='user' AND content=%s LIMIT 1""", (conversation_id, user_id, text),
        ).fetchone():
            return

        def insert(role, content=None, function_name=None, args=None, approved=None):
            conn.execute(
                """INSERT INTO sa_chat_messages
                   (conversation_id,user_id,role,content,function_name,function_args,cited_experiment_ids,user_confirmed)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                (conversation_id, user_id, role, content, function_name,
                 Jsonb(jsonable_encoder(args)) if args is not None else None, refs, approved),
            )

        insert("user", text, approved=confirmed)
        for name, args, approved in functions:
            insert("function", function_name=name, args=args, approved=approved)
        insert("assistant", encode(reply))


def conversations(conn, user_id: int, limit: int) -> list[dict]:
    return [{"conversation_id": str(cid), "last_message_at": last, "message_count": count}
            for cid, last, count in conn.execute(
                """SELECT conversation_id,max(created_at),count(*) FROM sa_chat_messages
                   WHERE user_id=%s GROUP BY conversation_id
                   ORDER BY max(chat_message_id) DESC LIMIT %s""", (user_id, limit),
            ).fetchall()]


def messages(conn, user_id: int, conversation_id: UUID, limit: int, before: int | None) -> list[dict]:
    if conn.execute(
        "SELECT 1 FROM sa_chat_messages WHERE user_id=%s AND conversation_id=%s LIMIT 1",
        (user_id, conversation_id),
    ).fetchone() is None:
        raise CheckError("not_found", ["대화를 찾을 수 없습니다."])
    rows = conn.execute(
        """SELECT chat_message_id,role,content,function_name,function_args,cited_experiment_ids,user_confirmed,created_at
           FROM sa_chat_messages WHERE user_id=%s AND conversation_id=%s
           AND (%s::bigint IS NULL OR chat_message_id < %s::bigint)
           ORDER BY chat_message_id DESC LIMIT %s""", (user_id, conversation_id, before, before, limit),
    ).fetchall()
    keys = ("chat_message_id", "role", "content", "function_name", "function_args",
            "cited_experiment_ids", "user_confirmed", "created_at")
    return [dict(zip(keys, row, strict=True)) for row in reversed(rows)]


def slotbot_conversations(conn, user_id: int, limit: int, before: int | None) -> list[dict]:
    """Only completed /ask threads can be reopened by the floating SlotBot."""
    rows = conn.execute(
        """SELECT c.conversation_id,c.last_at,c.message_count,c.last_id,
                  first_message.content,first_message.cited_experiment_ids
           FROM (
               SELECT m.conversation_id,max(m.created_at) AS last_at,
                      count(*) AS message_count,max(m.chat_message_id) AS last_id
               FROM sa_chat_messages m
               WHERE m.user_id=%s AND EXISTS (
                   SELECT 1 FROM sa_chat_audit_requests a
                   WHERE a.user_id=m.user_id AND a.conversation_id=m.conversation_id
                   AND a.operation='ask' AND a.completed_at IS NOT NULL)
               GROUP BY m.conversation_id
               HAVING (%s::bigint IS NULL OR max(m.chat_message_id)<%s::bigint)
               ORDER BY last_id DESC LIMIT %s
           ) c
           LEFT JOIN LATERAL (
               SELECT content,cited_experiment_ids FROM sa_chat_messages
               WHERE user_id=%s AND conversation_id=c.conversation_id AND role='user'
               ORDER BY chat_message_id LIMIT 1
           ) first_message ON true
           ORDER BY c.last_id DESC""", (user_id, before, before, limit, user_id),
    ).fetchall()
    return [{"conversation_id": cid.hex, "last_message_at": last,
             "message_count": count, "cursor": cursor,
             "title": " ".join((title or "").split())[:70] or "이전 대화",
             "cited_experiment_ids": refs or []}
            for cid, last, count, cursor, title, refs in rows]
