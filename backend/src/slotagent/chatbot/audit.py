"""Durable request intent and atomic, idempotent history completion."""

from dataclasses import dataclass
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi.encoders import jsonable_encoder
from psycopg.types.json import Jsonb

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
        inserted = conn.execute(
            """INSERT INTO sa_chat_audit_requests(user_id,request_id,conversation_id,operation,payload)
               VALUES (%s,%s,%s,%s,%s) ON CONFLICT (user_id,request_id) DO NOTHING RETURNING request_id""",
            (user_id, request_id, conversation_id, operation, Jsonb(payload)),
        ).fetchone() if allow_new else None
        row = conn.execute(
            """SELECT conversation_id,operation,payload,response,cited_experiment_ids
               FROM sa_chat_audit_requests WHERE user_id=%s AND request_id=%s""", (user_id, request_id),
        ).fetchone()
        if row is None or row[:3] != (conversation_id, operation, payload):
            raise CheckError("invalid_spec", ["Request ID already used with different parameters."])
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
            raise CheckError("invalid_spec", ["Audit request was not registered."])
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
    return [{"request_id": rid.hex, "conversation_id": cid.hex, "operation": op, "created_at": created}
            for rid, cid, op, created in conn.execute(
                """SELECT request_id,conversation_id,operation,created_at FROM sa_chat_audit_requests
                   WHERE user_id=%s AND completed_at IS NULL ORDER BY created_at DESC LIMIT %s""",
                (user_id, limit),
            ).fetchall()]


def request_to_recover(conn, user_id: int, request_id: UUID) -> tuple[UUID, str, dict]:
    row = conn.execute(
        """SELECT conversation_id,operation,payload FROM sa_chat_audit_requests
           WHERE user_id=%s AND request_id=%s""", (user_id, request_id),
    ).fetchone()
    if row is None:
        raise CheckError("not_found", ["Audit request not found."])
    return row
