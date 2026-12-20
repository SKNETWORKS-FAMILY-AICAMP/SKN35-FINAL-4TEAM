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
from slotagent.chatbot import router as slotbot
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


class ResultHandoffRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    thread_id: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]
    handoff_id: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]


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


@router.post("/threads/from-result")
def start_from_result(body: ResultHandoffRequest):
    """Start a new approval-only prep thread from the last authorized SlotBot handoff."""
    user_id = _user()
    with _session(user_id) as (conn, compiled):
        source = slotbot.build().compile(checkpointer=compiled.checkpointer)
        stored = source.get_state(runtime.config(body.thread_id)).values
        if stored.get("user_id") != user_id:
            raise CheckError("not_found", ["대화를 찾을 수 없습니다."])
        handoff = next((section.get("handoff") for section in (stored.get("reply") or {}).get("sections", [])
                        if section.get("kind") == "prep"), None)
        if not handoff or handoff.get("id") != body.handoff_id:
            raise CheckError("invalid_spec", ["새 실험 준비 질문을 다시 보내 주세요."])
        experiment_id = handoff["experiment_id"]
        target = conn.execute(
            """SELECT e.agent_version_id, e.slot_id, e.pack_version_id FROM sa_experiments e
               JOIN sa_slots s ON s.slot_id=e.slot_id AND s.agent_version_id=e.agent_version_id
               JOIN sa_agent_versions v ON v.agent_version_id=e.agent_version_id
               JOIN sa_agents a ON a.agent_id=v.agent_id
               WHERE e.experiment_id=%s AND e.created_by=%s AND a.owner_id=%s AND s.comparable""",
            (experiment_id, user_id, user_id),
        ).fetchone()
        if target is None:
            raise CheckError("not_found", ["다시 비교할 수 있는 실험을 찾을 수 없습니다. 실험 준비 화면에서 대상을 선택해 주세요."])
        labels = [label for (label,) in conn.execute(
            "SELECT label FROM sa_experiment_candidates WHERE experiment_id=%s ORDER BY label", (experiment_id,),
        ).fetchall()]
        reference = [label for label in handoff.get("candidates", []) if label in labels]
        comparison_context = {
            "source_experiment_id": experiment_id, "priority": handoff.get("priority"),
            "aspects": handoff.get("aspects", []), "reference_candidates": reference,
        }
        text = handoff["request"]
        if handoff.get("goal") and handoff["goal"] != text:
            text = f"이전 사용자 목표: {handoff['goal']}\n현재 요청: {text}"
        priority_label = {"cost_per_success": "비용", "success_rate": "성공률", "latency_p50": "응답 시간"}.get(
            handoff.get("priority"),
        )
        if priority_label:
            text += f"\n최신 우선 기준: {priority_label} (이전 우선 기준보다 우선)"
        agent_version_id, slot_id, pack_version_id = target
        return web.start(compiled, user_id=user_id, text=text, agent_version_id=agent_version_id,
                         slot_id=slot_id, pack_version_id=pack_version_id, comparison_context=comparison_context,
                         thread_id=handoff["id"])
