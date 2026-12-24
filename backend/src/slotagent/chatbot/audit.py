"""Durable request intent and atomic, idempotent history completion."""

from dataclasses import dataclass
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi.encoders import jsonable_encoder
from psycopg.types.json import Jsonb

from slotagent.api import eng_limits
from slotagent.chatbot import history
from slotagent.common.checks import CheckError


def key(*parts) -> UUID:
    return uuid5(NAMESPACE_URL, history.encode(["slotagent-chat-audit-v1", *parts]))


@dataclass(frozen=True)
class Event:
    existing: bool
    response: dict | None
    cited: list[int]


def begin(conn, *, user_id: int, request_id: UUID, thread_id: str, operation: str, payload: dict,
          allow_new: bool = True) -> Event:
    """Call before the graph (and commit on an independent connection)."""
    conversation_id = UUID(thread_id)
    with conn.transaction():
        history.check_access(conn, user_id, conversation_id)
        inserted = conn.execute(
            """INSERT INTO sa_chat_audit_requests(user_id,request_id,conversation_id,operation,payload)
               VALUES (%s,%s,%s,%s,%s) ON CONFLICT (user_id,request_id) DO NOTHING RETURNING request_id""",
            (user_id, request_id, conversation_id, operation, Jsonb(payload)),
        ).fetchone() if allow_new else None
        row = conn.execute(
            """SELECT conversation_id,operation,payload,response,cited_experiment_ids
               FROM sa_chat_audit_requests WHERE user_id=%s AND request_id=%s""", (user_id, request_id),
        ).fetchone()
        if row is None:
            # An outdated approval must not create a new audit intent.
            message = ("현재 대기 중인 목표 또는 계획을 확인해 주세요." if not allow_new
                       else "요청 이력을 찾을 수 없습니다. 다시 시도해 주세요.")
            raise CheckError("invalid_spec", [message])
        if row[:3] != (conversation_id, operation, payload):
            raise CheckError("invalid_spec", ["이미 같은 요청 ID로 다른 내용을 보냈습니다. 새 요청으로 다시 시도해 주세요."])
        return Event(inserted is None, row[3], row[4])


def complete(conn, *, request_id: UUID, user_id: int, thread_id: str, text: str,
             reply: dict, functions=(), cited=(), confirmed=None) -> dict:
    """History and completion commit together. Row lock prevents duplicate history."""
    refs = sorted(set(cited))
    with conn.transaction():
        row = conn.execute(
            """SELECT conversation_id,response FROM sa_chat_audit_requests
               WHERE user_id=%s AND request_id=%s FOR UPDATE""", (user_id, request_id),
        ).fetchone()
        if row is None or row[0] != UUID(thread_id):
            raise CheckError("invalid_spec", ["등록된 요청 이력을 찾을 수 없습니다."])
        if row[1] is not None:
            return row[1]
        history.record_turn(conn, thread_id=thread_id, user_id=user_id, text=text, reply=reply,
                            functions=functions, cited=refs, confirmed=confirmed)
        conn.execute(
            """UPDATE sa_chat_audit_requests SET response=%s,cited_experiment_ids=%s,completed_at=now()
               WHERE user_id=%s AND request_id=%s""",
            (Jsonb(jsonable_encoder(reply)), refs, user_id, request_id),
        )
        return reply


def pending(conn, user_id: int, limit: int) -> list[dict]:
    days = eng_limits.chat_keep_days(conn, user_id)
    return [{"request_id": rid.hex, "conversation_id": cid.hex, "operation": op, "created_at": created}
            for rid, cid, op, created in conn.execute(
                """SELECT r.request_id,r.conversation_id,r.operation,r.created_at FROM sa_chat_audit_requests r
                   WHERE r.user_id=%s AND r.completed_at IS NULL
                   AND (%s::integer IS NULL OR coalesce(
                       (SELECT max(m.created_at) FROM sa_chat_messages m
                        WHERE m.user_id=r.user_id AND m.conversation_id=r.conversation_id),
                       (SELECT min(a.created_at) FROM sa_chat_audit_requests a
                        WHERE a.user_id=r.user_id AND a.conversation_id=r.conversation_id)
                   ) >= now() - make_interval(days => %s))
                   ORDER BY r.created_at DESC LIMIT %s""",
                (user_id, days, days, limit),
            ).fetchall()]


def request_to_recover(conn, user_id: int, request_id: UUID) -> tuple[UUID, str, dict]:
    row = conn.execute(
        """SELECT conversation_id,operation,payload FROM sa_chat_audit_requests
           WHERE user_id=%s AND request_id=%s""", (user_id, request_id),
    ).fetchone()
    if row is None:
        raise CheckError("not_found", ["복구할 요청 이력을 찾을 수 없습니다."])
    history.check_access(conn, user_id, row[0])
    return row
