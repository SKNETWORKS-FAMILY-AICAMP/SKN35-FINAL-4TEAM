"""웹 챗봇의 목표·계획 승인과 실행 화면 인계."""

from uuid import uuid4

from slotagent.common.checks import CheckError
from slotagent.orchestrator import runtime


def _view(graph, thread_id: str) -> dict:
    state = graph.get_state(runtime.config(thread_id))
    pending = state.interrupts[0].value if state.interrupts else None
    if pending and pending["kind"] == "run":
        pending = {"kind": "draft", **pending["summary"]}
    return {"thread_id": thread_id, "pending": pending}


def start(graph, *, user_id: int, text: str, agent_version_id: int, slot_id: int, pack_version_id: int,
          comparison_context: dict | None = None, thread_id: str | None = None, split: str | None = None,
          selected_candidate_ids: list[int] | None = None, focus: list[str] | None = None) -> dict:
    if thread_id is not None:
        existing = graph.get_state(runtime.config(thread_id)).values
        if existing:
            if existing.get("user_id") != user_id:
                raise CheckError("not_found", ["대화를 찾을 수 없습니다."])
            return _view(graph, thread_id)
    thread_id = thread_id or uuid4().hex
    runtime.step(graph, {
        "user_id": user_id, "text": text, "agent_version_id": agent_version_id,
        "slot_id": slot_id, "pack_version_id": pack_version_id,
        **({"split": split} if split is not None else {}),
        **({"comparison_context": comparison_context} if comparison_context else {}),
        **({"selected_candidate_ids": selected_candidate_ids} if selected_candidate_ids is not None else {}),
        **({"selected_focus": focus} if focus is not None else {}),
    }, thread_id)
    return _view(graph, thread_id)


def respond(graph, *, user_id: int, thread_id: str, kind: str, action: str, approval_hash: str | None = None,
            audit_request_id: str | None = None) -> dict:
    state = graph.get_state(runtime.config(thread_id))
    if state.values.get("user_id") != user_id:
        raise CheckError("not_found", ["대화를 찾을 수 없습니다."])
    pending = state.interrupts[0].value if state.interrupts else {}
    if (pending.get("kind") == "run" and kind == "plan" and action == "approve"
            and approval_hash and state.values.get("approval_hash") == approval_hash):
        return _view(graph, thread_id)
    if (kind not in {"goal", "plan"} or action not in {"approve", "reject"}
            or pending.get("kind") != kind or pending.get("hash") != approval_hash):
        raise CheckError("invalid_spec", ["현재 대기 중인 목표 또는 계획을 확인해 주세요."])
    runtime.resume(graph, thread_id, {"action": action, "by": user_id, "hash": approval_hash,
                                      "audit_request_id": audit_request_id})
    return _view(graph, thread_id)


def recover_response(graph, *, user_id: int, thread_id: str, audit_request_id: str) -> dict | None:
    """Return a verified previously accepted approval without resuming the graph."""
    state = graph.get_state(runtime.config(thread_id))
    if state.values.get("user_id") != user_id:
        raise CheckError("not_found", ["대화를 찾을 수 없습니다."])
    if state.values.get("last_audit_request_id") != audit_request_id:
        return None
    if state.next and not state.interrupts:
        # Only the previously approved, idempotent draft operation may resume.
        # HttpBackend sends the persisted create_key; the product DB atomically
        # deduplicates it against the original draft. Never resume run approval.
        values = state.values
        approval = values.get("approvals", {}).get("save_draft") or {}
        if (state.next in (("save_draft",), ("run_ok",))
                and approval.get("by") == user_id
                and approval.get("audit_request_id") == audit_request_id
                and approval.get("hash") == values.get("approval_hash")
                and values.get("create_key") and values.get("create_request")):
            runtime.step(graph, None, thread_id)
            state = graph.get_state(runtime.config(thread_id))
        if state.next and not state.interrupts:
            raise CheckError("invalid_spec", ["승인 복구 대기 중입니다. 새 승인이나 실행은 하지 말고 담당자에게 문의해 주세요."])
    return _view(graph, thread_id)
