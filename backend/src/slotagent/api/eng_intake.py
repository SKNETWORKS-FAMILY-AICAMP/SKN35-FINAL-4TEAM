"""① 등록·실험 초안 HTTP. 저장은 ④ intake.service 함수가 하고 여기서는 계약 검사·사용자·응답 모양만.

POST /api/agents                      에이전트 + 첫 버전 + 자리별 기준 후보 A
POST /api/slots/{slot_id}/candidates  기준이 아닌 후보
GET  /api/slots/{slot_id}/candidates  이 자리의 후보 목록 (오케스트레이터 후보 고르기)
POST /api/experiments                 실험 초안 (plan-proposal 응답 값 + proposal 출처, idempotency_key 선택)

로그인이 정해지기 전이라 만든 사람은 SLOTAGENT_USER_ID (MCP 서버와 같은 값). 없으면 501.
"""

import os
from typing import Annotated

from fastapi import APIRouter, Body, Path, Request

from slotagent.common import contracts
from slotagent.common.checks import CheckError
from slotagent.common.hashing import canonical_hash
from slotagent.intake import service

router = APIRouter(prefix="/api")
Id = Annotated[int, Path(ge=1, le=2**63 - 1)]


def _user() -> int:
    # shortcut: 환경 변수 하나로 사용자를 정함, 로그인이 정해지면 요청의 사용자로 바꿈
    user = os.environ.get("SLOTAGENT_USER_ID", "")
    if not user.isdigit():
        raise NotImplementedError("SLOTAGENT_USER_ID 가 없습니다.")
    return int(user)


def _checked(body, part: str) -> dict:
    # ④ 함수의 contracts.validate 는 ContractError(500) 라 여기서 먼저 422 로 돌려보냄
    if errs := contracts.errors("api", body, part=part):
        raise CheckError("invalid_spec", errs[:5])
    return body


@router.post("/agents")
def register_agent_route(request: Request, body: Annotated[dict, Body()]):
    req, user = _checked(body, "register_agent_request"), _user()
    with request.app.state.connect() as conn:
        return contracts.validate("api", service.register_agent(conn, req, user), part="register_agent_response")


@router.post("/slots/{slot_id}/candidates")
def register_candidate_route(request: Request, slot_id: Id, body: Annotated[dict, Body()]):
    req = _checked(body, "register_candidate_request")
    with request.app.state.connect() as conn:
        # 계약에 응답 모양이 없어 저장한 ID 만 돌려줌
        return {"candidate_id": service.register_candidate(conn, slot_id, req)}


@router.get("/slots/{slot_id}/candidates")
def list_candidates_route(request: Request, slot_id: Id):
    with request.app.state.connect() as conn:
        if conn.execute("SELECT 1 FROM sa_slots WHERE slot_id = %s", (slot_id,)).fetchone() is None:
            raise CheckError("not_found", ["존재하지 않는 Slot입니다."])
        rows = conn.execute(
            """SELECT candidate_id, label, name, component_kind, is_baseline, spec_hash
               FROM sa_candidates WHERE slot_id = %s ORDER BY candidate_id""",
            (slot_id,),
        ).fetchall()
    keys = ("candidate_id", "label", "name", "component_kind", "is_baseline", "spec_hash")
    return contracts.validate("api", {"slot_id": slot_id, "candidates": [dict(zip(keys, r, strict=True)) for r in rows]},
                              part="list_candidates_response")


@router.post("/experiments")
def create_experiment_route(request: Request, body: Annotated[dict, Body()]):
    req, user = _checked(body, "create_experiment_request"), _user()
    key = req.get("idempotency_key")
    with request.app.state.connect() as conn:
        if key is None:
            experiment_id, status = service.create_experiment_draft(conn, req, user), "draft"
        else:
            experiment_id, status = _create_once(conn, req, key, user)
    return contracts.validate("api", {"experiment_id": experiment_id, "status": status},
                              part="create_experiment_response")


def _create_once(conn, req: dict, key: str, user: int) -> tuple[int, str]:
    """같은 사용자·같은 키면 처음 실험을 돌려줌. 키와 실험은 한 트랜잭션 (④ 함수의 트랜잭션은 안쪽 savepoint)."""
    request_hash = canonical_hash({k: v for k, v in req.items() if k != "idempotency_key"})
    with conn.transaction():
        # 같은 키 동시 요청은 여기서 줄 세움 — 둘 다 "없음"을 보고 실험을 둘 만드는 것을 막음
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, %s))", (key, user))
        row = conn.execute(
            """SELECT k.experiment_id, k.request_hash, e.status FROM sa_create_keys AS k
               JOIN sa_experiments AS e USING (experiment_id) WHERE k.user_id = %s AND k.create_key = %s""",
            (user, key),
        ).fetchone()
        if row is not None:
            if row[1] != request_hash:
                raise CheckError("idempotency_conflict", ["같은 키로 다른 요청을 보냈습니다."])
            return row[0], row[2]
        experiment_id = service.create_experiment_draft(conn, req, user)
        conn.execute(
            "INSERT INTO sa_create_keys (user_id, create_key, experiment_id, request_hash) VALUES (%s, %s, %s, %s)",
            (user, key, experiment_id, request_hash),
        )
    return experiment_id, "draft"
