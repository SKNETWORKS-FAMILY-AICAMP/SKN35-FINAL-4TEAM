"""[①] POST /api/experiments/plan-proposal. 응답 모양(api plan_proposal_response)은 ①이 책임.

값을 만드는 본체는 common.proposal.propose (④ 저장 함수도 같은 함수로 다시 만들어 비교하므로 common 에 둠, 3차 5).
응답에는 as_of(제안 시각)가 있고 plan 에는 proposal 칸이 없음. ④는 create 요청에 proposal = {request, as_of} 를 넣음.
HTTP 로는 내 에이전트의 자리만. 남의 자리와 없는 자리는 같은 404.
③ sample_size 가 구현 전이면 파일럿 계획과 warnings 를 돌려줌.
"""
from typing import Annotated

from fastapi import APIRouter, Body, Request

from slotagent.api import eng_limits
from slotagent.api.eng_intake import _checked, _user, check_slot_owner
from slotagent.common import contracts
from slotagent.common.checks import CheckError
from slotagent.common.proposal import propose

router = APIRouter(prefix="/api/experiments")


def handle(conn, req: dict) -> dict:
    if errs := contracts.errors("api", req, part="plan_proposal_request"):
        raise CheckError("invalid_spec", errs[:5])
    return contracts.validate("api", propose(conn, req), part="plan_proposal_response")


@router.post("/plan-proposal")
def plan_proposal_route(request: Request, body: Annotated[dict, Body()]):
    req, user = _checked(body, "plan_proposal_request"), _user()
    with request.app.state.connect() as conn, conn.transaction():
        check_slot_owner(conn, req["slot_id"], user)
        eng_limits.check_candidate_selection(conn, user, req["slot_id"], req["candidate_ids"])
        return handle(conn, req)
