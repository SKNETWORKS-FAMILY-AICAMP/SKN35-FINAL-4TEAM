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
