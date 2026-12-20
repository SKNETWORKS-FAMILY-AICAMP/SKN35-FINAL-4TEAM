"""SlotBot's shared question endpoint."""

import os
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, StringConstraints

from slotagent.api import eng_experiments
from slotagent.api.eng_intake import _user
from slotagent.api.intake_chat import ChatText, Id
from slotagent.chatbot import guide, results
from slotagent.chatbot import router as slotbot
from slotagent.chatbot.guide_answer import GuideAnswerer
from slotagent.common import db
from slotagent.common.checks import CheckError
from slotagent.common.llm import ProviderModel
from slotagent.orchestrator import runtime

router = APIRouter(prefix="/api/chat")
ThreadId = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    text: ChatText
    experiment_id: Id | None = None
    thread_id: ThreadId | None = None


def _labels(conn, experiment_id: int, user_id: int) -> list[str]:
    if not 1 <= experiment_id <= runtime.BIGINT or conn.execute(
        "SELECT 1 FROM sa_experiments WHERE experiment_id=%s AND created_by=%s", (experiment_id, user_id),
    ).fetchone() is None:
        raise CheckError("not_found", ["실험을 찾을 수 없습니다."])
    return [label for (label,) in conn.execute(
        "SELECT label FROM sa_experiment_candidates WHERE experiment_id=%s ORDER BY label", (experiment_id,),
    ).fetchall()]


@router.post("/ask")
def ask(request: Request, body: Question):
    user_id = _user()
    thread_id = body.thread_id or uuid4().hex
    model = os.environ.get("SLOTAGENT_CHAT_MODEL", "").strip()
    provider = os.environ.get("SLOTAGENT_CHAT_PROVIDER", "openai")
    client = ProviderModel() if model else None
    classifier = slotbot.LLMRouter(client, provider, model) if client is not None else None

    with request.app.state.connect() as conn, runtime.checkpointer(db.get_database_url()) as saver:
        def read_result(query):
            return results.answer(
                conn, query["experiment_id"], user_id, query["text"],
                aspects=query["aspects"], candidates=query["candidates"],
            )

        readers = slotbot.Readers(
            result=read_result,
            guide=guide.retrieve,
            status=lambda query: eng_experiments.status(conn, query["experiment_id"]),
        )
        graph = slotbot.build(classifier=classifier, readers=readers).compile(checkpointer=saver)

        # Serialize reads and writes to this thread across API workers.
        with conn.transaction():
            lock_key = UUID(hex=thread_id).int >> 65
            conn.execute("SELECT pg_advisory_xact_lock(%s)", (lock_key,))
            stored = graph.get_state(runtime.config(thread_id)).values if body.thread_id else {}
            if body.thread_id and (stored.get("user_id") != user_id or "scope" not in stored):
                raise CheckError("not_found", ["대화를 찾을 수 없습니다."])

            previous_id = (stored.get("scope") or {}).get("experiment_id")
            experiment_id = slotbot.mentioned_experiment(body.text) or body.experiment_id or previous_id
            labels = _labels(conn, experiment_id, user_id) if experiment_id is not None else []
            answer = slotbot.ask(
                graph, body.text, user_id=user_id, thread_id=thread_id,
                context={"experiment_id": experiment_id, "labels": labels},
            )
    # Generate only after the checkpoint and DB transaction have closed.
    # Never feed experimental data, user IDs or saved chat state to the answer model.
    if client is not None:
        generator = GuideAnswerer(client, provider, model)
        answer = {**answer, "sections": [
            {**section, "data": generator.generate(body.text, section["data"])}
            if section.get("kind") == "guide" and isinstance(section.get("data"), dict)
            else section
            for section in answer["sections"]
        ]}
    return {"thread_id": thread_id, **answer}
