"""SlotBot's shared question endpoint."""

import os
from datetime import timedelta, timezone
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, ConfigDict, StringConstraints

from slotagent.api import eng_experiments, eng_limits, intake_chat
from slotagent.api.eng_intake import _user
from slotagent.api.intake_chat import ChatText, Id, check_chat_text
from slotagent.chatbot import audit, guide, history, insight_answer, results
from slotagent.chatbot import router as slotbot
from slotagent.chatbot.guide_answer import GuideAnswerer
from slotagent.common import db
from slotagent.common.checks import CheckError
from slotagent.common.llm import ProviderModel
from slotagent.orchestrator import runtime

router = APIRouter(prefix="/api/chat")
ThreadId = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]
RECENT_EXPERIMENT_LIMIT = 10


class ConversationTitle(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=70)]


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    text: ChatText
    experiment_id: Id | None = None
    thread_id: ThreadId | None = None
    request_id: ThreadId | None = None


def _label_roles(conn, experiment_id: int, user_id: int) -> list[tuple[str, str]]:
    if not 1 <= experiment_id <= runtime.BIGINT or conn.execute(
        "SELECT 1 FROM sa_experiments WHERE experiment_id=%s AND created_by=%s", (experiment_id, user_id),
    ).fetchone() is None:
        raise CheckError("not_found", ["실험을 찾을 수 없습니다."])
    return conn.execute(
        "SELECT label, role FROM sa_experiment_candidates WHERE experiment_id=%s ORDER BY label", (experiment_id,),
    ).fetchall()


def _subscription_reply(thread_id: str) -> dict:
    return {
        "thread_id": thread_id, "route": "result", "intents": ["result"],
        "aspects": [], "candidates": [], "source": "rules", "sections": [],
        "message": eng_limits.SUBSCRIPTION_MESSAGE,
        "next_action": {"label": "Plus 구독 안내", "href": "/pricing"},
    }


def _recent_experiments(conn, user_id: int) -> dict:
    rows = conn.execute(
        "SELECT experiment_id, status, created_at FROM sa_experiments "
        "WHERE created_by=%s ORDER BY created_at DESC, experiment_id DESC LIMIT %s",
        (user_id, RECENT_EXPERIMENT_LIMIT),
    ).fetchall()
    items = []
    locked_count = 0
    for experiment_id, status, created_at in rows:
        if eng_limits.session.public_url():
            try:
                eng_limits.check_result_access(conn, user_id, experiment_id)
            except CheckError as exc:
                if exc.code != "subscription_required":
                    raise
                locked_count += 1
                continue
        items.append({"experiment_id": experiment_id, "status": status, "created_at": created_at.isoformat()})
    return {"experiments": items, "limit": RECENT_EXPERIMENT_LIMIT, "locked_count": locked_count}


def _latest_completed_experiment(conn, user_id: int) -> int | None:
    """Resolve the latest completed owned experiment, without bypassing access checks."""
    row = conn.execute(
        """SELECT e.experiment_id FROM sa_experiments e
           JOIN sa_analyses a ON a.experiment_id=e.experiment_id AND NOT a.is_interim
           WHERE e.created_by=%s AND e.status='done'
           GROUP BY e.experiment_id ORDER BY min(a.created_at) DESC, e.experiment_id DESC LIMIT 1""",
        (user_id,),
    ).fetchone()
    return row[0] if row else None


def _comparison_completed_at_kst(conn, experiment_id: int, user_id: int) -> str | None:
    """Match the comparison history's first final-analysis completion timestamp."""
    row = conn.execute(
        """SELECT min(a.created_at) FROM sa_analyses a
           JOIN sa_experiments e ON e.experiment_id=a.experiment_id
           WHERE e.experiment_id=%s AND e.created_by=%s AND NOT a.is_interim""",
        (experiment_id, user_id),
    ).fetchone()
    date = row[0] if row else None
    if date is None or date.tzinfo is None:
        return None
    return date.astimezone(timezone(timedelta(hours=9))).strftime("%Y-%m-%d %H:%M")


def _policy_table(data: dict, headers: list[str], rows: list[list[str]], note: str) -> dict:
    # Same response contract for all authoritative membership tables, including history.
    answer = "\n".join(" | ".join(row) for row in (headers, *rows)) + "\n" + note
    return {**data, "found": True, "answer": answer, "authoritative_policy": True,
            "table": {"headers": headers, "rows": rows, "note": note}}


def _read_guide(query: dict) -> dict:
    # The enforced access rule is more authoritative than an unrelated FAQ.
    if slotbot.plus_features_question(query["text"]):
        data = guide.retrieve(query)
        answer = ("Plus 전용 기능은 다른 에이전트와 비교(본인 소유 포함), 정식 외부 에이전트 평가, "
                  "Runner 등록·설치 명령 발급·연결·실행입니다. Plus 활성 구독 중 등록·비교 시작 횟수 제한이 없고 "
                  "본인 실험 결과와 리포트는 기간 제한 없이 조회할 수 있습니다. "
                  "Free에서도 동일 에이전트의 도구·지시문 비교는 연결한 로그인 서비스마다 1회(최대 3회) 가능합니다. "
                  "외부 API A/B 참고용 진단은 별도 기능입니다.")
        if guide.table_requested(query["text"]):
            return _policy_table(data, ["기능", "Plus 이용 범위"], [
                ["에이전트 간 비교(본인 소유 포함)", "Plus 전용"],
                ["정식 외부 에이전트 평가", "Plus 전용"],
                ["Runner 등록·설치 명령 발급·연결·실행", "Plus 전용"],
                ["등록·비교 시작 횟수", "제한 없음"],
                ["본인 실험 결과·리포트 조회", "활성 구독 중 기간 제한 없음"],
            ], "Free에서도 동일 에이전트 도구·지시문 비교는 연결한 로그인 서비스마다 1회(최대 3회) 가능하며, "
               "서버 지정 외부 API A/B 참고용 진단은 로그인한 Free 회원도 이용할 수 있습니다.")
        return {**data, "found": True, "answer": answer, "authoritative_policy": True}
    if slotbot.external_plan_question(query["text"]):
        answer = (eng_limits.EXTERNAL_AGENT_MESSAGE +
                  " 동일 에이전트의 도구·지시문 후보 비교는 Free에서도 연결한 로그인 서비스마다 1회(최대 3회) 가능합니다.")
        if slotbot.api_diagnostic_plan_question(query["text"]):
            answer = ("외부 API A/B 참고용 진단은 정식 외부 에이전트 평가와 별개입니다. "
                      "현재 서버 지정 API 진단은 로그인 후 무료 회원도 이용할 수 있으며 정식 점수·승자·교체 판정은 제공하지 않습니다. " + answer)
        return {"found": True, "lines": [answer], "citations": [],
                "answer": answer, "authoritative_policy": True}
    data = guide.retrieve(query)
    if slotbot.plan_comparison_question(query["text"]):
        # Use the policy module's enforced limits plus the public retention FAQ.
        # A predictable, readable comparison is preferable to an unrelated experiment query.
        summary = (
            "항목 | 무료(Free) | 유료(Plus)\n"
            f"에이전트 등록 | 최대 {eng_limits.FREE_AGENTS}개 | 제한 없음\n"
            "동일 에이전트의 도구·지시문 비교 | 연결한 로그인 서비스마다 1회(최대 3회) | 제한 없음\n"
            "에이전트 간 비교(본인 소유 포함) | 이용 불가 | 이용 가능\n"
            "연결 | 파일 명세 | 파일 명세 + Runner\n"
            "실험 결과·리포트 조회 | 최초 최종 분석 후 7일 | 활성 구독 중 기간 제한 없음\n"
            "정식 외부 에이전트 평가 | 이용 불가 | 이용 가능\n"
            "일반 SlotBot 대화 이력 | 기간 제한 없음 | 기간 제한 없음\n"
            "조회 권한이 없는 실험을 인용한 대화는 보호되고 구독 만료 시 무료 조회 기준이 적용됩니다."
        )
        rows = [line.split(" | ") for line in summary.splitlines() if line.count(" | ") == 2]
        return _policy_table(data, rows[0], rows[1:], summary.splitlines()[-1])
    return data


@router.get("/experiments/{experiment_id}/summary")
def experiment_summary(request: Request, response: Response, experiment_id: int):
    """Read an opening summary without creating a chat turn or invoking a model."""
    response.headers["Cache-Control"] = "no-store"
    user_id = _user()
    with request.app.state.connect() as conn:
        if not 1 <= experiment_id <= runtime.BIGINT:
            raise CheckError("not_found", ["실험을 찾을 수 없습니다."])
        eng_limits.check_result_access(conn, user_id, experiment_id)
        result = results.answer(conn, experiment_id, user_id, "실험 결과 요약",
                                aspects=["concise_summary"], candidates=[])
    if result.get("analysis_id") is None:
        return {"status": "not_ready", "message": result["message"], "lines": [], "notes": []}
    return {"status": "ready", "analysis_id": result["analysis_id"],
            "message": "저장된 최종 분석 결과를 요약했어요.",
            "lines": result["metrics"][1:], "notes": result["notes"]}


@router.post("/ask")
def ask(request: Request, body: Question):
    user_id = _user()
    check_chat_text(body.text)
    request_id = UUID(body.request_id) if body.request_id else uuid4()
    thread_id = body.thread_id or audit.key(user_id, request_id.hex, "ask-thread").hex
    model = os.environ.get("SLOTAGENT_CHAT_MODEL", "").strip()
    provider = os.environ.get("SLOTAGENT_CHAT_PROVIDER", "openai")
    client = ProviderModel() if model else None
    classifier = slotbot.LLMRouter(client, provider, model) if client is not None else None
    functions = []
    cited = set()

    with request.app.state.connect() as conn, runtime.checkpointer(db.get_database_url()) as saver:
        blocked = False

        def allowed(experiment_id):
            nonlocal blocked
            try:
                eng_limits.check_result_access(conn, user_id, experiment_id)
            except CheckError as exc:
                if exc.code != "subscription_required":
                    raise
                blocked = True
                return False
            return True

        def read_result(query):
            if not allowed(query["experiment_id"]):
                return None
            insight_aspects = {"problem_analysis", "improve_candidate"}
            regular_aspects = [aspect for aspect in query["aspects"] if aspect not in insight_aspects]
            if set(query["aspects"]) & insight_aspects:
                observation = insight_answer.answer(conn, query["experiment_id"], user_id,
                                                    candidates=query["candidates"], offer="improve_candidate" in query["aspects"])
                if regular_aspects:
                    result = results.answer(conn, query["experiment_id"], user_id, query["text"],
                                            aspects=regular_aspects, candidates=query["candidates"])
                    result = insight_answer.combine(result, observation)
                else:
                    result = observation
            else:
                result = results.answer(
                    conn, query["experiment_id"], user_id, query["text"],
                    aspects=query["aspects"], candidates=query["candidates"],
                )
            functions.append(("get_results", {key: query[key] for key in
                              ("experiment_id", "aspects", "candidates")}, None))
            if isinstance(result, dict) and result.get("experiment_id") == query["experiment_id"]:
                cited.add(query["experiment_id"])
                if "message" not in result and type(result.get("analysis_id")) is int:
                    result = {**result, "comparison_completed_at_kst": _comparison_completed_at_kst(
                        conn, query["experiment_id"], user_id,
                    )}
            return result

        readers = slotbot.Readers(
            result=read_result,
            guide=_read_guide,
            status=lambda query: (eng_experiments.status(conn, query["experiment_id"])
                                  if allowed(query["experiment_id"]) else None),
            experiments=lambda query: _recent_experiments(conn, user_id),
        )
        graph = slotbot.build(classifier=classifier, readers=readers).compile(checkpointer=saver)

        # Serialize reads and writes to this thread across API workers.
        with conn.transaction():
            lock_key = UUID(hex=thread_id).int >> 65
            conn.execute("SELECT pg_advisory_xact_lock(%s)", (lock_key,))
            history.require_visible(conn, user_id, UUID(hex=thread_id))
            config = runtime.config(thread_id)
            stored = graph.get_state(config).values
            if (body.thread_id or stored) and (stored.get("user_id") != user_id or (
                    "scope" not in stored and stored.get("audit_request_id") != request_id.hex)):
                raise CheckError("not_found", ["대화를 찾을 수 없습니다."])

            previous_id = (stored.get("scope") or {}).get("experiment_id")
            experiment_id = slotbot.mentioned_experiment(body.text) or body.experiment_id or previous_id
            # A visible result page is authoritative unless the user names another experiment.
            # Only a general-chat latest request needs an account-level lookup.
            if (body.experiment_id is None and slotbot.latest_result_request(body.text)
                    and not slotbot.mentioned_experiment(body.text)):
                experiment_id = _latest_completed_experiment(conn, user_id)
            label_roles = _label_roles(conn, experiment_id, user_id) if experiment_id is not None else []
            labels = [label for label, _ in label_roles]
            candidate_labels = [label for label, role in label_roles if role == "candidate"]
            baseline_labels = [label for label, role in label_roles if role == "baseline"]
            # Independent transaction: a failure before completion must leave durable intent.
            with request.app.state.connect() as journal_conn:
                event = audit.begin(journal_conn, user_id=user_id, request_id=request_id, thread_id=thread_id,
                                    operation="ask", payload=body.model_dump(exclude={"request_id"}))
            if event.response is not None:
                for ref in event.cited:
                    allowed(ref)
                return _subscription_reply(thread_id) if blocked else event.response
            answer = None
            if event.existing:
                for snapshot in graph.get_state_history(config):
                    value = snapshot.values
                    if value.get("audit_request_id") == request_id.hex and value.get("reply"):
                        answer = value["reply"]
                        break
            if answer is None:
                answer = slotbot.ask(
                    graph, body.text, user_id=user_id, thread_id=thread_id,
                    context={"experiment_id": experiment_id, "labels": labels,
                             "candidate_labels": candidate_labels, "baseline_labels": baseline_labels},
                    audit_request_id=request_id.hex,
                )
            else:
                # Recover the already-completed, read-only graph turn; do not execute it again.
                for section in answer.get("sections", []):
                    query = section.get("query") or {}
                    data = section.get("data") or {}
                    if section.get("kind") == "result" and section.get("available") and query.get("experiment_id"):
                        allowed(query["experiment_id"])
                        functions.append(("get_results", {k: query[k] for k in
                                          ("experiment_id", "aspects", "candidates")}, None))
                        if data.get("experiment_id") == query["experiment_id"]:
                            cited.add(query["experiment_id"])
                    if section.get("kind") == "status" and section.get("available"):
                        allowed(section["experiment_id"])
                    if section.get("kind") == "experiments" and section.get("available"):
                        for item in data.get("experiments", []):
                            allowed(item["experiment_id"])
                    if section.get("kind") == "prep" and section.get("handoff"):
                        allowed(section["handoff"]["experiment_id"])
            # Handoff/checkpoint replay can contain result-derived information;
            # independently recheck every referenced experiment before returning.
            for section in answer.get("sections", []):
                if section.get("kind") == "prep" and section.get("handoff"):
                    allowed(section["handoff"]["experiment_id"])
            if blocked:
                answer = _subscription_reply(thread_id)
                functions.clear()
                cited.clear()
            elif any(section.get("kind") == "experiments" and (section.get("data") or {}).get("locked_count")
                     for section in answer.get("sections", [])):
                answer = {**answer, "message": eng_limits.SUBSCRIPTION_MESSAGE,
                          "next_action": {"label": "Plus 구독 안내", "href": "/pricing"}}
            elif any(section.get("kind") in {"result", "status", "experiments"} and section.get("available")
                     for section in answer.get("sections", [])) and eng_limits.subscription_expired(conn, user_id):
                # Recent results are still accessible; renewal is optional and never blocks them.
                answer = {**answer, "message": (answer.get("message", "") + " 구독 기간이 만료되었어요. "
                                                "과거 결과도 보려면 Plus 구독을 갱신해 주세요.").strip(),
                          "next_action": {"label": "Plus 구독 갱신", "href": "/pricing"}}
    # Generate only after the checkpoint and DB transaction have closed.
    # Never feed experimental data, user IDs or saved chat state to the answer model.
    if client is not None:
        generator = GuideAnswerer(client, provider, model)
        answer = {**answer, "sections": [
            {**section, "data": generator.generate((section.get("query") or {}).get("text", body.text),
                                                   section["data"])}
            if section.get("kind") == "guide" and isinstance(section.get("data"), dict)
            and not section["data"].get("authoritative_policy")
            and not section["data"].get("authoritative_guide")
            else section
            for section in answer["sections"]
        ]}
    reply = {"thread_id": thread_id, **answer, "sections": [dict(section) for section in answer["sections"]]}
    for section in reply["sections"]:
        # Log the logical read action once, including on checkpoint replay.
        # Internal retrieval probes are not independent user-facing calls.
        if section.get("kind") == "guide":
            # Keep the original user message, but audit the actual retrieval input.
            query = section.get("query") or {}
            functions.append(("search_guide", {"text": query.get("text", body.text)}, None))
            section.pop("query", None)
        elif section.get("kind") == "status" and section.get("available"):
            functions.append(("get_status", {"experiment_id": section["experiment_id"]}, None))
            cited.add(section["experiment_id"])
        elif section.get("kind") == "experiments" and section.get("available"):
            # Existing audit-only read action; no new DB function enum or LLM tool.
            functions.append(("get_results", {"scope": "recent_experiments", "limit": RECENT_EXPERIMENT_LIMIT}, None))
            cited.update(item["experiment_id"] for item in section["data"]["experiments"])
        elif section.get("kind") == "prep" and section.get("handoff"):
            cited.add(section["handoff"]["experiment_id"])
    with request.app.state.connect() as conn:
        return audit.complete(conn, request_id=request_id, thread_id=thread_id, user_id=user_id,
                              text=body.text, reply=reply, functions=functions, cited=cited)


@router.get("/history")
def list_history(request: Request, limit: Annotated[int, Query(ge=1, le=100)] = 50,
                 slotbot_only: bool = False,
                 before: Annotated[int | None, Query(gt=0, le=runtime.BIGINT)] = None):
    user_id = _user()
    with request.app.state.connect() as conn:
        if not slotbot_only:
            return {"conversations": history.conversations(conn, user_id, limit)}
        rows = history.slotbot_conversations(conn, user_id, limit + 1, before)
        visible = rows[:limit]
        for row in visible:
            for ref in row.pop("cited_experiment_ids"):
                try:
                    eng_limits.check_result_access(conn, user_id, ref)
                except CheckError as exc:
                    if exc.code not in {"not_found", "subscription_required"}:
                        raise
                    row["title"] = "이전 실험 대화"
                    break
        return {"conversations": visible,
                "next_before": visible[-1]["cursor"] if len(rows) > limit else None}


@router.get("/history/pending")
def pending_history(request: Request, limit: Annotated[int, Query(ge=1, le=100)] = 50):
    with request.app.state.connect() as conn:
        return {"pending": audit.pending(conn, _user(), limit)}


@router.post("/history/recover/{request_id}")
def recover_history(request: Request, request_id: UUID):
    """Explicit retry of an already accepted request; never impersonate another user."""
    user_id = _user()
    with request.app.state.connect() as conn:
        conversation_id, operation, payload = audit.request_to_recover(conn, user_id, request_id)
        history.require_visible(conn, user_id, conversation_id)
    if operation == "ask":
        return ask(request, Question(**payload, request_id=request_id.hex))
    if operation == "result":
        return intake_chat.ask_result(request, payload["experiment_id"],
                                      intake_chat.ResultQuestion(text=payload["text"], request_id=request_id.hex))
    if operation == "start":
        return intake_chat.start_thread(intake_chat.StartRequest(**payload, request_id=request_id.hex))
    if operation == "handoff":
        return intake_chat.start_from_result(intake_chat.ResultHandoffRequest(**payload))
    if operation == "approval":
        return intake_chat.answer_thread(conversation_id, intake_chat.AnswerRequest(**payload))
    raise CheckError("invalid_spec", ["복구할 수 없는 요청 유형입니다."])


@router.patch("/history/{conversation_id}")
def rename_history(request: Request, conversation_id: UUID, body: ConversationTitle):
    title = " ".join(body.title.split())
    with request.app.state.connect() as conn:
        history.manage(conn, _user(), conversation_id, title=title)
    return {"conversation_id": conversation_id.hex, "title": title}


@router.delete("/history/{conversation_id}")
def delete_history(request: Request, conversation_id: UUID):
    with request.app.state.connect() as conn:
        history.manage(conn, _user(), conversation_id)
    return {"conversation_id": conversation_id.hex, "deleted": True}


@router.get("/history/{conversation_id}")
def read_history(request: Request, conversation_id: UUID,
                 limit: Annotated[int, Query(ge=1, le=200)] = 100,
                 before: Annotated[int | None, Query(gt=0, le=runtime.BIGINT)] = None):
    user_id = _user()
    with request.app.state.connect() as conn:
        rows = history.messages(conn, user_id, conversation_id, limit, before)
        hidden = set()
        subscription_hidden = set()
        for experiment_id in {ref for row in rows for ref in row["cited_experiment_ids"]}:
            try:
                eng_limits.check_result_access(conn, user_id, experiment_id)
            except CheckError as exc:
                if exc.code not in {"not_found", "subscription_required"}:
                    raise
                hidden.add(experiment_id)
                if exc.code == "subscription_required":
                    subscription_hidden.add(experiment_id)
        # A cited turn may contain results anywhere in its text or function args.
        # Redact the whole affected row instead of exposing stale facts or hiding the entire conversation.
        for row in rows:
            if hidden.intersection(row["cited_experiment_ids"]):
                row.update(content=(eng_limits.SUBSCRIPTION_MESSAGE
                                    if subscription_hidden.intersection(row["cited_experiment_ids"])
                                    else "조회할 수 없는 실험을 인용한 메시지입니다."),
                           function_name=None, function_args=None, cited_experiment_ids=[],
                           user_confirmed=None, redacted=True)
        return {"conversation_id": str(conversation_id), "messages": rows}
