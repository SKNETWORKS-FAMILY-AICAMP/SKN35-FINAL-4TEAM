"""웹 파일럿에서 오케스트레이터의 목표와 계획을 확인한다."""

import os
from contextlib import contextmanager
from typing import Annotated, Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, Path, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from slotagent.api.eng_intake import _user
from slotagent.chatbot import results, web
from slotagent.common import db
from slotagent.common.checks import CheckError
from slotagent.common.llm import ProviderModel
from slotagent.orchestrator import graph, runtime
from slotagent.orchestrator.brain import LLMBrain
from slotagent.orchestrator.http import HttpBackend

router = APIRouter(prefix="/api/chat")
Id = Annotated[int, Field(gt=0, le=runtime.BIGINT)]
ChatText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class StartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    text: ChatText
    agent_version_id: Id
    slot_id: Id
    pack_version_id: Id


class AnswerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    kind: Literal["goal", "plan"]
    action: Literal["approve", "reject"]
    approval_hash: Annotated[str, Field(max_length=100)] | None = None


class ResultQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    text: ChatText


@router.post("/experiments/{experiment_id}/questions")
def ask_result(request: Request, experiment_id: Annotated[int, Path(gt=0, le=runtime.BIGINT)], body: ResultQuestion):
    user_id = _user()
    with request.app.state.connect() as conn:
        return results.answer(conn, experiment_id, user_id, body.text)


def _brain():
    model = os.environ.get("SLOTAGENT_CHAT_MODEL", "").strip()
    if not model:
        raise NotImplementedError("SLOTAGENT_CHAT_MODEL이 설정되지 않았습니다.")
    return LLMBrain(ProviderModel(), os.environ.get("SLOTAGENT_CHAT_PROVIDER", "openai"), model)


@contextmanager
def _session(user_id: int):
    # 세션 잠금은 승인 요청을 직렬화하며 체크포인트 초기화 동안 트랜잭션을 열어 두지 않는다.
    with db.connect(autocommit=True) as conn:
        conn.execute("SELECT pg_advisory_lock(hashtextextended('slotagent:web-chat', %s))", (user_id,))
        with (
            runtime.checkpointer(db.get_database_url()) as saver,
            httpx.Client(base_url=os.environ.get("SLOTAGENT_CHAT_API_URL", "http://127.0.0.1:8000")) as client,
        ):
            yield conn, graph.build(HttpBackend(client), _brain()).compile(checkpointer=saver)


@router.post("/threads")
def start_thread(body: StartRequest):
    user_id = _user()
    with _session(user_id) as (conn, compiled):
        slot = conn.execute(
            """SELECT 1 FROM sa_slots AS s
               JOIN sa_agent_versions AS v USING (agent_version_id)
               JOIN sa_agents AS a USING (agent_id)
               WHERE s.slot_id = %s AND v.agent_version_id = %s AND a.owner_id = %s AND s.comparable""",
            (body.slot_id, body.agent_version_id, user_id),
        ).fetchone()
        if slot is None:
            raise CheckError("not_found", ["비교할 슬롯을 찾을 수 없습니다."])
        return web.start(compiled, user_id=user_id, **body.model_dump())


@router.post("/threads/{thread_id}/answers")
def answer_thread(thread_id: UUID, body: AnswerRequest):
    user_id = _user()
    with _session(user_id) as (_, compiled):
        return web.respond(compiled, user_id=user_id, thread_id=thread_id.hex, **body.model_dump())
