"""① 내 도구로 문제를 만들고 구성을 비교하는 길. 본체는 orchestrator.customer_tasks (12/27).

GET  /api/slots/{slot_id}/own-tasks           쓸 수 있는지, 주소를 적을 도구 서버 이름
POST /api/slots/{slot_id}/own-tasks/draft     문제 초안 만들기 시작 → job_id
POST /api/slots/{slot_id}/own-tasks/compare   확인한 문제로 구성 비교 시작 → job_id
GET  /api/own-tasks/{job_id}                  상태나 결과

DB 에 저장하지 않습니다. 문제와 결과는 화면이 갖고 있다가 비교할 때 다시 보내고, 정답은 그때 사용자의 서버에서 다시 계산해 맞춰 봅니다.
서버에 SLOTAGENT_OWN_TASKS=1 을 넣은 곳에서만 켜집니다 (12/27 지금은 IT 운영 평가팩 비교만 정식으로 제공).
접속 키도 저장하지 않습니다. 채택·기각은 내지 않으며 평가팩 실험·리포트와 이어지지 않습니다.
"""
from __future__ import annotations

import logging
import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal
from threading import Lock
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from slotagent.api import eng_limits
from slotagent.api.eng_intake import Id, _user, check_slot_owner
from slotagent.common import proposal, session
from slotagent.common.checks import CheckError
from slotagent.common.llm import Price, ProviderModel
from slotagent.common.snapshot import SnapshotError, build_config_snapshot, model_names
from slotagent.engine import fixed_tools
from slotagent.engine.loop import RunCancelled, ToolEnvironmentError
from slotagent.orchestrator import customer_tasks as ct
from slotagent.orchestrator.customer_web import WebServers

log = logging.getLogger(__name__)


def _enabled() -> None:
    if os.environ.get("SLOTAGENT_OWN_TASKS") != "1":
        raise CheckError("not_found", ["내 도구로 문제를 만드는 기능은 지금 쓰지 않습니다."])


router = APIRouter(prefix="/api", dependencies=[Depends(_enabled)])

DRAFT_MODEL = {"provider": "openai", "model": "gpt-6.2-sol", "runtime": {"max_output_tokens": 16000, "reasoning_effort": "medium"}}
DRAFT_KRW, COMPARE_KRW = 200, 500          # 한 번에 쓰는 상한. 이미 보낸 호출만큼은 넘을 수 있음
USER_DAILY_KRW, TOTAL_DAILY_KRW = 1000, 5000
MAX_TASKS = 10
KEEP = 100

# shortcut: 작업과 하루 사용액을 API 프로세스 메모리에만 둠. 다시 켜면 돌던 작업은 사라지고 사용액은 0부터. 저장이 필요해지면 DB 표로.
_jobs: dict[str, dict] = {}
_spent: dict[tuple, Decimal] = {}
_lock = Lock()
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="own-tasks")


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Server(_Body):
    url: str = Field(min_length=1, max_length=2048)
    token: str = Field(default="", max_length=4096, repr=False)


class Task(_Body):
    code: str = Field(pattern=r"^Q\d{2}$")
    prompt: str = Field(min_length=1, max_length=6000)
    expected: dict[str, Any] = Field(min_length=1, max_length=20)
    evidence: dict[str, dict] = Field(min_length=1, max_length=20)


Servers = Annotated[dict[str, Server], Field(min_length=1, max_length=5)]


class DraftBody(_Body):
    servers: Servers
    purpose: str = Field(min_length=1, max_length=500)
    count: int = Field(default=5, ge=1, le=MAX_TASKS)


class CompareBody(_Body):
    servers: Servers
    tasks: list[Task] = Field(min_length=1, max_length=MAX_TASKS)
    candidate_ids: list[int] = Field(min_length=1, max_length=2)
    reps: int = Field(default=1, ge=1, le=3)


def _served(snap: dict) -> list[dict]:
    """사용자 서버로 가는 조회 도구. 쓰기는 가짜 결과, 자체 조회 도구는 고정 응답이라 서버로 가지 않음."""
    return [t for t in snap["tools"] if t["access"] == "read" and not fixed_tools.is_fixed_read(t)]


def _baseline(conn, slot_id: int) -> tuple[dict, str]:
    connection, purpose, candidate = conn.execute(
        """SELECT v.connection_type, a.purpose, c.candidate_id FROM sa_slots s JOIN sa_agent_versions v USING (agent_version_id)
           JOIN sa_agents a USING (agent_id) JOIN sa_candidates c ON c.slot_id=s.slot_id AND c.is_baseline WHERE s.slot_id=%s""",
        (slot_id,)).fetchone()
    if connection != "spec_upload":
        raise CheckError("invalid_spec", ["파일로 등록한 에이전트만 내 도구로 시험할 수 있습니다. 러너로 연결한 에이전트는 러너에서 실행합니다."])
    snap = _snapshot(conn, candidate)
    if not _served(snap):
        raise CheckError("invalid_spec", ["이 에이전트에는 도구 서버의 조회 도구가 없어 문제를 만들 수 없습니다."])
    if any(not t["origin"].startswith("mcp:") for t in _served(snap)):
        raise CheckError("invalid_spec", ["MCP 서버의 도구만 내 도구로 시험할 수 있습니다."])
    return snap, purpose or ""


def _snapshot(conn, candidate_id: int) -> dict:
    try:
        snap, _ = build_config_snapshot(conn, candidate_id)
    except SnapshotError as exc:
        raise CheckError("invalid_spec", [str(exc)]) from None
    if (snap.get("whole_agent") or {}).get("run_by") == "cli":
        raise CheckError("invalid_spec", ["외부 CLI 에이전트는 내 도구로 시험할 수 없습니다."])
    # 모든 구성에 똑같이: 답은 제출 도구로 받고, 서버는 화면에서 받은 주소로 연결
    return {**snap, "runtime": {**snap["runtime"], "answer_tool": True, "require_tool_call": True},
            "mcp_servers": [{**s, "transport": "http"} for s in snap.get("mcp_servers", [])]}


def _names(snap: dict) -> list[str]:
    return sorted({t["origin"][4:] for t in _served(snap)})


def _data(snap: dict, servers: dict[str, Server]) -> dict:
    if set(servers) != set(_names(snap)):
        raise CheckError("invalid_spec", [f"도구 서버 주소가 필요합니다: {', '.join(_names(snap))}"])
    try:
        connection = WebServers({name: s.model_dump() for name, s in servers.items()}, public=bool(session.public_url()))
    except ValueError as exc:
        raise CheckError("invalid_spec", [str(exc)]) from None
    return {"servers": connection.specs, "connection": connection, "tools": _served(snap)}


def _prices(conn, names: list[str]) -> dict[str, Price]:
    out, now = {}, datetime.now(UTC)
    for name in names:
        found = proposal.setting_at(conn, "price." + name, now)
        if not found:
            raise CheckError("invalid_spec", [f"가격을 모르는 모델이라 비용을 막을 수 없습니다: {name}"])
        out[name] = Price(Decimal(str(found["in_per_1k_krw"])), Decimal(str(found["out_per_1k_krw"])))
    return out


def _start(user: int, budget: int, work) -> dict:
    today = datetime.now(UTC).date()
    with _lock:
        if any(j["user"] == user and j["status"] == "running" for j in _jobs.values()):
            raise CheckError("limit_exceeded", ["먼저 시작한 작업이 끝난 뒤에 다시 시도해 주세요."])
        for key in [k for k in _spent if k[-1] != today]:
            del _spent[key]
        left = min(USER_DAILY_KRW - _spent.get((user, today), 0), TOTAL_DAILY_KRW - _spent.get(("all", today), 0))
        if left <= 0:
            raise CheckError("limit_exceeded", ["오늘 쓸 수 있는 비용을 모두 썼습니다. 내일 다시 시도해 주세요."])
        while len(_jobs) >= KEEP and (old := next((k for k, j in _jobs.items() if j["status"] != "running"), None)):
            del _jobs[old]
        job_id = secrets.token_urlsafe(16)
        _jobs[job_id] = {"user": user, "status": "running"}
    _pool.submit(_run, job_id, user, today, ct.Meter(min(budget, left)), work)
    return {"job_id": job_id}


def _run(job_id: str, user: int, today, meter: ct.Meter, work) -> None:
    try:
        done = {"status": "done", "result": work(meter)}
    except ct.TaskError as exc:
        done = {"status": "failed", "message": str(exc)}
    except ToolEnvironmentError as exc:
        done = {"status": "failed", "message": f"도구 서버를 쓰지 못했습니다. {exc.detail or ''}".strip()}
    except RunCancelled:
        done = {"status": "failed", "message": "정해 둔 비용 상한에 닿아 멈췄습니다."}
    except Exception as exc:   # 뒤에서 도는 일이라 여기서 안 잡으면 화면이 끝없이 기다림. 문구에는 주소가 섞일 수 있어 종류만
        log.error("own-tasks failed: %s", type(exc).__name__)
        done = {"status": "failed", "message": "처리하지 못했습니다. 잠시 뒤 다시 시도해 주세요."}
    with _lock:
        for key in ((user, today), ("all", today)):
            _spent[key] = _spent.get(key, Decimal(0)) + meter.spent
        _jobs[job_id] = {"user": user, "spent_krw": float(meter.spent), **done}


@router.get("/slots/{slot_id}/own-tasks")
def own_tasks_route(request: Request, slot_id: Id):
    with request.app.state.connect() as conn:
        check_slot_owner(conn, slot_id, _user())
        snap, purpose = _baseline(conn, slot_id)
    return {"servers": _names(snap), "read_tools": len(_served(snap)), "purpose": purpose, "public_only": bool(session.public_url()),
            "draft_limit_krw": DRAFT_KRW, "compare_limit_krw": COMPARE_KRW}


@router.post("/slots/{slot_id}/own-tasks/draft")
def own_tasks_draft_route(request: Request, slot_id: Id, body: DraftBody):
    user = _user()
    with request.app.state.connect() as conn:
        check_slot_owner(conn, slot_id, user)
        data = _data(_baseline(conn, slot_id)[0], body.servers)
        price = _prices(conn, [DRAFT_MODEL["model"]])[DRAFT_MODEL["model"]]

    def work(meter):
        out = ct.draft(data, purpose=body.purpose, count=body.count, setup=DRAFT_MODEL, model=ProviderModel(), price=price, meter=meter)
        return {"tasks": [{"code": t["code"], "prompt": t["prompt"], "evidence": t["evidence"],
                           "expected": {c["spec"]["key"]: c["spec"]["expected"] for c in t["conditions"]}} for t in out["tasks"][:MAX_TASKS]],
                "rejected": [r["reason"] for r in out["rejected"]]}
    return _start(user, DRAFT_KRW, work)


@router.post("/slots/{slot_id}/own-tasks/compare")
def own_tasks_compare_route(request: Request, slot_id: Id, body: CompareBody):
    user = _user()
    with request.app.state.connect() as conn:
        check_slot_owner(conn, slot_id, user)
        base, _ = _baseline(conn, slot_id)
        rows = conn.execute("SELECT candidate_id, name FROM sa_candidates WHERE slot_id=%s AND (is_baseline OR candidate_id=ANY(%s)) "
                            "ORDER BY is_baseline DESC, candidate_id", (slot_id, body.candidate_ids)).fetchall()
        if len(rows) != len(set(body.candidate_ids)) + 1:
            raise CheckError("not_found", ["비교할 후보를 찾을 수 없습니다."])
        eng_limits.check_candidate_selection(conn, user, slot_id, body.candidate_ids)
        snaps = {str(i): _snapshot(conn, i) for i, _ in rows}
        if any(not set(_names(s)) <= set(_names(base)) for s in snaps.values()):
            raise CheckError("invalid_spec", ["같은 도구 서버를 쓰는 후보만 비교할 수 있습니다."])
        data = _data(base, body.servers)
        prices = _prices(conn, sorted({m for s in snaps.values() for m in model_names(s)}))
    data["tasks"] = [ct.confirmed(t.code, t.prompt, t.expected, t.evidence) for t in body.tasks]

    def work(meter):
        out = ct.compare_snapshots(data, snaps, reps=body.reps, model=ProviderModel(), price=prices, meter=meter)
        names, summary = {str(i): name for i, name in rows}, out["summary"]
        return {"tasks_compared": summary["tasks_compared"], "tasks_left_out": summary["tasks_left_out"], "data_changed": out["data_changed"],
                "setups": [{"candidate_id": int(i), "name": names[i], **values} for i, values in summary["setups"].items()],
                "rows": [{"candidate_id": int(r["label"]), "task": r["task"], "rep": r["rep"], "matches": r.get("matches"),
                          "status": r["status"], "answer": r.get("answer")} for r in out["rows"]]}
    return _start(user, COMPARE_KRW, work)


@router.get("/own-tasks/{job_id}")
def own_tasks_job_route(job_id: str):
    user = _user()
    with _lock:
        job = _jobs.get(job_id)
    if job is None or job["user"] != user:
        raise CheckError("not_found", ["작업을 찾을 수 없습니다. 서버가 다시 켜졌다면 다시 시작해 주세요."])
    return {k: v for k, v in job.items() if k != "user"}
