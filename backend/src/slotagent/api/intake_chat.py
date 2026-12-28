"""웹 파일럿에서 오케스트레이터의 목표와 계획을 확인한다."""

import os
from contextlib import contextmanager
from typing import Annotated, Literal
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, Path, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from slotagent.api.eng_intake import _user
from slotagent.api.eng_limits import check_result_access
from slotagent.chatbot import audit, history, results, web
from slotagent.chatbot import router as slotbot
from slotagent.common import db
from slotagent.common.checks import CheckError, check_no_secrets
from slotagent.common.llm import ProviderModel
from slotagent.orchestrator import graph, runtime
from slotagent.orchestrator.brain import LLMBrain
from slotagent.orchestrator.http import HttpBackend

router = APIRouter(prefix="/api/chat")
Id = Annotated[int, Field(gt=0, le=runtime.BIGINT)]
ChatText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
RequestId = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]


def check_chat_text(text: str) -> None:
    """Reject suspected credentials before any chat persistence or model call."""
    try:
        check_no_secrets({"text": text})
        if os.getenv("SLOTAGENT_GUIDE_SEARCH_MODE", "A").upper() == "C2":
            from slotagent.chatbot.guide_security import sensitive_text

            if sensitive_text(text):
                raise CheckError("secret_detected", [])
    except CheckError:
        raise CheckError("secret_detected", ["API 키나 비밀키로 보이는 값이 있습니다. 지우고 다시 보내 주세요."]) from None


class StartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    text: ChatText
    agent_version_id: Id
    slot_id: Id
    pack_version_id: Id
    split: Literal["dev", "held"] | None = None
    selected_candidate_ids: Annotated[list[Id], Field(min_length=1, max_length=2)] | None = None
    focus: Annotated[list[Literal["accuracy", "cost", "latency"]], Field(max_length=3)] | None = None
    request_id: RequestId | None = None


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
    request_id: RequestId | None = None


def _verify_refs(conn, user_id: int, refs) -> None:
    for ref in refs:
        check_result_access(conn, user_id, ref)


@router.post("/experiments/{experiment_id}/questions")
def ask_result(request: Request, experiment_id: Annotated[int, Path(gt=0, le=runtime.BIGINT)], body: ResultQuestion):
    user_id = _user()
    check_chat_text(body.text)
    request_id = UUID(body.request_id) if body.request_id else uuid4()
    thread_id = audit.key(user_id, request_id.hex, "result-thread").hex
    with request.app.state.connect() as conn:
        _verify_refs(conn, user_id, [experiment_id])
        with request.app.state.connect() as journal_conn:
            event = audit.begin(journal_conn, user_id=user_id, request_id=request_id, thread_id=thread_id,
                                operation="result", payload={"text": body.text, "experiment_id": experiment_id})
        if event.response is not None:
            return event.response
        reply = results.answer(conn, experiment_id, user_id, body.text)
        return audit.complete(conn, request_id=request_id, thread_id=thread_id, user_id=user_id, text=body.text,
                              reply=reply, functions=[("get_results", {"experiment_id": experiment_id}, None)],
                              cited=[experiment_id] if reply.get("experiment_id") == experiment_id else [])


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
    check_chat_text(body.text)
    request_id = UUID(body.request_id) if body.request_id else uuid4()
    thread_id = audit.key(user_id, request_id.hex, "start-thread").hex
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
        payload = body.model_dump(exclude={"request_id"}, exclude_none=True)
        event = audit.begin(conn, user_id=user_id, request_id=request_id, thread_id=thread_id,
                            operation="start", payload=payload)
        if event.response is not None:
            return event.response
        reply = web.start(compiled, user_id=user_id, thread_id=thread_id, **payload)
        snapshot = compiled.get_state(runtime.config(thread_id))
        if snapshot.next and not snapshot.interrupts:
            raise CheckError("invalid_spec", ["대화 시작 복구 대기 중입니다. 새 요청을 보내지 말고 담당자에게 문의해 주세요."])
        return audit.complete(conn, request_id=request_id, thread_id=thread_id, user_id=user_id,
                              text=body.text, reply=reply)


@router.post("/threads/{thread_id}/answers")
def answer_thread(thread_id: UUID, body: AnswerRequest):
    user_id = _user()
    request_id = audit.key(user_id, thread_id.hex, "approval", body.model_dump())
    with _session(user_id) as (conn, compiled):
        snapshot = compiled.get_state(runtime.config(thread_id.hex))
        if snapshot.values.get("user_id") != user_id:
            raise CheckError("not_found", ["대화를 찾을 수 없습니다."])
        source_ref = (snapshot.values.get("comparison_context") or {}).get("source_experiment_id")
        if type(source_ref) is int:
            _verify_refs(conn, user_id, [source_ref])
        pending = snapshot.interrupts[0].value if snapshot.interrupts else {}
        valid = pending.get("kind") == body.kind and pending.get("hash") == body.approval_hash
        event = audit.begin(conn, user_id=user_id, request_id=request_id, thread_id=thread_id.hex,
                            operation="approval", payload=body.model_dump(), allow_new=valid)
        if event.response is not None:
            _verify_refs(conn, user_id, event.cited)
            return event.response
        reply = web.recover_response(compiled, user_id=user_id, thread_id=thread_id.hex,
                                     audit_request_id=request_id.hex)
        if reply is None:
            reply = web.respond(compiled, user_id=user_id, thread_id=thread_id.hex,
                                audit_request_id=request_id.hex, **body.model_dump())
        state = compiled.get_state(runtime.config(thread_id.hex)).values
        approval = state.get("approvals", {}).get("goal" if body.kind == "goal" else "save_draft") or {}
        confirmed = body.action == "approve" and approval.get("by") == user_id
        cited = [ref for ref in ((state.get("comparison_context") or {}).get("source_experiment_id"),
                                state.get("experiment_id")) if type(ref) is int]
        functions = []
        if (body.kind == "plan" and confirmed and approval.get("hash") == body.approval_hash
                and (reply.get("pending") or {}).get("kind") == "draft"):
            create = state.get("create_request") or {}
            args = {key: create[key] for key in ("agent_version_id", "slot_id", "pack_version_id",
                                                "reps", "candidates", "budget_krw") if key in create}
            args.update(experiment_id=state["experiment_id"], approval_hash=body.approval_hash)
            functions.append(("create_experiment", args, True))
        return audit.complete(conn, request_id=request_id, thread_id=thread_id.hex, user_id=user_id,
                              text=history.encode(body.model_dump()), reply=reply, functions=functions,
                              cited=cited, confirmed=confirmed)


@router.post("/threads/from-result")
def start_from_result(body: ResultHandoffRequest):
    """Start a new approval-only prep thread from the last authorized SlotBot handoff."""
    user_id = _user()
    with _session(user_id) as (conn, compiled):
        history.require_visible(conn, user_id, UUID(hex=body.thread_id))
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
        check_result_access(conn, user_id, experiment_id)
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
        request_id = audit.key(user_id, body.thread_id, body.handoff_id, "handoff")
        event = audit.begin(conn, user_id=user_id, request_id=request_id, thread_id=handoff["id"],
                            operation="handoff", payload=body.model_dump())
        if event.response is not None:
            _verify_refs(conn, user_id, event.cited)
            return event.response
        reply = web.start(compiled, user_id=user_id, text=text, agent_version_id=agent_version_id,
                          slot_id=slot_id, pack_version_id=pack_version_id, comparison_context=comparison_context,
                          thread_id=handoff["id"])
        snapshot = compiled.get_state(runtime.config(handoff["id"]))
        if snapshot.next and not snapshot.interrupts:
            raise CheckError("invalid_spec", ["실험 준비 대화 복구 대기 중입니다. 새 요청을 보내지 말고 담당자에게 문의해 주세요."])
        return audit.complete(conn, request_id=request_id, thread_id=reply["thread_id"], user_id=user_id,
                              text=history.encode({"request": handoff["request"], "source_thread_id": body.thread_id,
                                                   "source_experiment_id": experiment_id}), reply=reply,
                              cited=[experiment_id])
