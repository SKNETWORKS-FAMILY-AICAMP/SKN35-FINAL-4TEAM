"""① 러너 연결 코드 (④ login CLI 와 12/21 합의, D:/final_test/to_role4/runner_login_api_reply_1221.md).

POST /api/agents/{agent_id}/runner/link-code   웹 로그인. 내 러너 에이전트(이름만 등록한 것, cli 포함)에 1회용 코드(10분) 발급. 옛 코드는 무효
POST /runner/v1/login                          코드 + 공개키 → 러너 토큰. 코드 소비와 토큰 발급은 한 트랜잭션
GET  /runner/v1/status                         러너 토큰 확인(doctor). DB 를 바꾸지 않고 임대도 안 함
GET  /runner/v1/plan                           Plus 인지. 이 PC 에서만 하는 시험(eng_cli_runner --own-tasks)을 시작하기 전에 봄

login 실패는 코드가 없음·만료·사용됨·보관된 에이전트를 모두 같은 401 로 돌려줌 (밖에서 코드·에이전트 유무를 모르게).
다시 login 하면 옛 토큰·공개키는 바뀌고, 옛 러너의 임대는 만료 뒤 다시 배정됨 (재연결 = 복구 수단).
"""

import base64
import binascii
import secrets
from typing import Annotated

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import APIRouter, Header, Path, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from slotagent.api import eng_intake, eng_limits
from slotagent.common import session
from slotagent.common.checks import CheckError
from slotagent.common.snapshot import HARNESS_VERSION
from slotagent.intake.runner_credentials import issue, token_hash
from slotagent.runner_signing import key_id

router = APIRouter()
Id = Annotated[int, Path(ge=1, le=2**63 - 1)]


def _error(status: int, code: str) -> JSONResponse:
    return JSONResponse({"code": code}, status_code=status)


@router.post("/api/agents/{agent_id}/runner/link-code")
def link_code_route(request: Request, agent_id: Id):
    user = eng_intake._user()
    with request.app.state.connect() as conn, conn.transaction():
        eng_limits.check_runner_link(conn, user)   # 탈퇴와 같은 순서(사용자 → 에이전트)로 잠금
        row = conn.execute(
            """SELECT a.archived_at IS NOT NULL FROM sa_agents a WHERE a.agent_id=%s AND a.owner_id=%s
                 AND coalesce((SELECT v.connection_type FROM sa_agent_versions v WHERE v.agent_id=a.agent_id
                               ORDER BY v.version_no DESC LIMIT 1), 'cli') IN ('runner', 'cli')
               FOR UPDATE""", (agent_id, user)).fetchone()
        if row is None:  # 남의 것·없는 것·러너 연결이 아닌 것은 같은 404
            raise CheckError("not_found", ["러너 연결 에이전트가 없습니다."])
        if row[0]:
            raise CheckError("invalid_spec", [eng_intake.ARCHIVED])
        return new_code(conn, agent_id)


def new_code(conn, agent_id: int) -> dict:
    code = secrets.token_urlsafe(16)  # 128비트
    expires_at = conn.execute(
        """UPDATE sa_agents SET runner_link_code_hash=%s, runner_link_expires_at=now() + interval '10 minutes'
           WHERE agent_id=%s RETURNING runner_link_expires_at""", (token_hash(code), agent_id)).fetchone()[0]
    return {"connection_code": code, "expires_at": expires_at.isoformat()}


def _token(conn, agent_id: int, public_key: bytes) -> str:
    """러너 토큰. ④ issue 는 러너로 등록한 버전이 있어야 해서, 이름만 등록했거나 고객 PC 의 에이전트(cli)는 여기서 같은 칸을 채움.
    shortcut: ④ 가 issue 의 조건을 넓히면 이 갈래를 지움."""
    if conn.execute("SELECT 1 FROM sa_agent_versions WHERE agent_id=%s AND connection_type='runner' LIMIT 1", (agent_id,)).fetchone():
        return issue(conn, agent_id, public_key)
    token = secrets.token_urlsafe(32)
    conn.execute("""UPDATE sa_agents SET runner_token_hash=%s, runner_public_key=%s, runner_token_revoked_at=NULL
                    WHERE agent_id=%s""", (token_hash(token), public_key, agent_id))
    return token


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    connection_code: str = Field(min_length=1, max_length=200)
    public_key_base64: str = Field(min_length=1, max_length=200)


@router.post("/runner/v1/login")
def login_route(request: Request, body: LoginRequest):
    try:  # 키를 먼저 보고 코드를 소비함 (잘못된 키로 코드를 날리지 않게)
        public_key = base64.b64decode(body.public_key_base64, validate=True)
        Ed25519PublicKey.from_public_bytes(public_key)
    except (binascii.Error, ValueError):
        return _error(422, "invalid_public_key")
    with request.app.state.connect() as conn, conn.transaction():
        row = conn.execute(
            """UPDATE sa_agents SET runner_link_code_hash=NULL, runner_link_expires_at=NULL
               WHERE runner_link_code_hash=%s AND runner_link_expires_at > now() AND archived_at IS NULL
               RETURNING agent_id""", (token_hash(body.connection_code),)).fetchone()
        if row is None:
            return _error(401, "link_code_invalid")
        token = _token(conn, row[0], public_key)
    return {"agent_id": row[0], "runner_token": token, "key_id": key_id(Ed25519PublicKey.from_public_bytes(public_key))}


@router.get("/runner/v1/status")
def status_route(request: Request, authorization: Annotated[str | None, Header()] = None):
    scheme, _, token = (authorization or "").partition(" ")
    row = None
    if scheme.lower() == "bearer" and token:  # 인증 조건은 lease 와 같게 (intake_runner_app.runner_router)
        with request.app.state.connect() as conn:
            row = conn.execute(
                """SELECT agent_id, runner_public_key FROM sa_agents
                   WHERE runner_token_hash=%s AND runner_token_revoked_at IS NULL AND runner_public_key IS NOT NULL""",
                (token_hash(token),)).fetchone()
    if row is None:
        return _error(401, "runner_unauthorized")
    return {"agent_id": row[0], "key_id": key_id(Ed25519PublicKey.from_public_bytes(row[1])),
            "harness_version": HARNESS_VERSION}


@router.get("/runner/v1/plan")
def plan_route(request: Request, authorization: Annotated[str | None, Header()] = None):
    scheme, _, token = (authorization or "").partition(" ")
    with request.app.state.connect() as conn:
        row = conn.execute(
            f"""SELECT {eng_limits.PLAN} <> 'free' FROM sa_agents a JOIN sa_users u ON u.user_id=a.owner_id
                WHERE a.runner_token_hash=%s AND a.runner_token_revoked_at IS NULL AND a.runner_public_key IS NOT NULL""",
            (token_hash(token),)).fetchone() if scheme.lower() == "bearer" and token else None
    if row is None:
        return _error(401, "runner_unauthorized")
    return {"plus": row[0] or not session.public_url()}
