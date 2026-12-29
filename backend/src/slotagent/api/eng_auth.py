"""① 소셜 가입·로그인 (구글·네이버·깃허브). 가입과 로그인은 같은 흐름입니다.

GET  /api/auth/options               켜진 제공자, 지금 동의 문서 버전, 구독 가격(결제를 안 켜면 null)
POST /api/auth/{provider}/login      {consent_version?, link?, join?} → {authorize_url}. 화면이 그 주소로 이동
GET  /api/auth/{provider}/callback   제공자가 돌려보내는 곳. 끝나면 화면 / 로 (계정 연결은 /login), 실패하면 /login?error=<코드> 로
GET  /api/auth/me                    로그인한 사용자
DELETE /api/auth/me                  탈퇴. 연결한 로그인을 모두 끊고 이름·이메일을 지움. 진행 중인 실험이 있으면 거절
POST /api/auth/logout
GET  /api/auth/signup                가입 대기의 {provider, name, email}. 없거나 만료면 404
POST /api/auth/signup                {consent_version} → 가입하고 세션 쿠키. 다시 소셜 로그인을 다녀오지 않음
DELETE /api/auth/signup              동의하지 않기: 가입 대기 쿠키를 지움

처음 온 사람은 로그인 요청에 지금 동의 문서 버전이 있어야 가입됩니다. 없으면 DB 에 아무것도 저장하지 않고,
SLOTAGENT_AUTH_SECRET 이 있으면 제공자 정보(ID·이메일·이름)를 그 비밀값으로 서명한 쿠키(10분)에만 담아 /login?signup=1 로,
없으면 consent_required 로 보냅니다 (② 12/21 요청). 서명이 없으면 남의 제공자 ID 로 계정을 미리 만들 수 있어 꼭 서명합니다.
같은 이메일이라고 계정을 합치지 않습니다. 다른 제공자를 붙이는 길은 두 가지입니다.
- 로그인한 채로 link=true. 그 로그인으로 따로 만든 계정이 있으면, 아무것도 안 쓴 계정일 때만 닫고 로그인을 옮깁니다.
- 가입 대기 중에 join=true 로 이미 가입한 제공자에 로그인하면, 새 계정을 만들지 않고 가입 대기를 그 계정에 붙입니다.
제공자 토큰은 사용자 정보를 한 번 읽는 데만 쓰고 저장하지 않습니다.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import time
from dataclasses import dataclass
from typing import Annotated, Literal
from urllib.parse import urlencode

import httpx
import psycopg
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, ConfigDict, StringConstraints

from slotagent.api import eng_limits, eng_payments
from slotagent.common import session
from slotagent.common.checks import CheckError

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/auth")
SESSION_SECONDS = 7 * 24 * 3600
LOGIN_SECONDS = 600
SIGNUP_SECONDS = 600
NO_STORE = {"Cache-Control": "no-store"}
ProviderName = Literal["google", "naver", "github"]


@dataclass(frozen=True)
class Provider:
    authorize: str
    token: str
    profile: str
    scope: str | None
    pkce: bool
    pick_account: bool = False   # 브라우저에 로그인이 남아 있어도 계정을 고르게 함


PROVIDERS = {
    "google": Provider("https://accounts.google.com/o/oauth2/v2/auth", "https://oauth2.googleapis.com/token",
                       "https://openidconnect.googleapis.com/v1/userinfo", "openid email profile", True, True),
    # 받을 항목은 네이버 앱 설정에서 정함. PKCE 지원은 확인하지 못해 state 와 client_secret 만 씀
    "naver": Provider("https://nid.naver.com/oauth2.0/authorize", "https://nid.naver.com/oauth2.0/token",
                      "https://openapi.naver.com/v1/nid/me", None, False),
    # 공개 정보만 읽음 (권한 요청 없음). 이메일을 숨긴 사람은 이메일이 비어 있음
    "github": Provider("https://github.com/login/oauth/authorize", "https://github.com/login/oauth/access_token",
                       "https://api.github.com/user", None, True, True),
}


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    consent_version: Annotated[str, StringConstraints(min_length=1, max_length=100)] | None = None
    link: bool = False
    join: bool = False


class Refused(Exception):
    """화면에 코드만 돌려주는 로그인 실패."""


def _credentials(provider: str) -> tuple[str, str] | None:
    pair = tuple(os.environ.get(f"SLOTAGENT_{provider.upper()}_CLIENT_{part}", "").strip() for part in ("ID", "SECRET"))
    return pair if all(pair) else None


def _consent_version() -> str:
    return os.environ.get("SLOTAGENT_CONSENT_VERSION", "").strip()


def _ready(provider: str) -> tuple[str, tuple[str, str]]:
    public, credentials = session.public_url(), _credentials(provider)
    if not public or not credentials or not _consent_version():
        raise NotImplementedError("로그인 설정이 없습니다.")
    return public, credentials


def _auth_secret() -> bytes | None:
    secret = os.environ.get("SLOTAGENT_AUTH_SECRET", "").strip()
    return secret.encode() if len(secret) >= 32 else None   # 짧거나 없으면 가입 대기를 안 씀(지금 방식)


def _sign(payload: bytes, secret: bytes) -> str:
    return base64.urlsafe_b64encode(hmac.new(secret, b"signup:" + payload, hashlib.sha256).digest()).decode()


def _pending_cookie(provider: str, profile: tuple[str, str | None, str], secret: bytes) -> str:
    subject, email, name = profile
    payload = base64.urlsafe_b64encode(json.dumps(
        {"provider": provider, "subject": subject, "email": email, "name": name,
         "exp": int(time.time()) + SIGNUP_SECONDS}).encode())
    return payload.decode() + "." + _sign(payload, secret)


def _read_pending(request: Request) -> dict | None:
    """서명과 만료가 맞는 가입 대기. 비밀값이 바뀌면 옛 쿠키는 모두 무효."""
    secret = _auth_secret()
    payload, _, signature = request.cookies.get(session.cookie_name("signup"), "").partition(".")
    if not secret or not payload or not hmac.compare_digest(signature.encode(), _sign(payload.encode(), secret).encode()):
        return None
    try:
        pending = json.loads(base64.urlsafe_b64decode(payload))
    except ValueError:
        return None
    if not isinstance(pending, dict) or pending.get("provider") not in PROVIDERS or pending.get("exp", 0) <= time.time():
        return None
    return pending


def _identity_hash(provider: str, subject: str, secret: bytes) -> str:
    # 제공자 ID 는 짧은 숫자일 수 있어 비밀값 없는 해시는 되짚을 수 있음. 비밀값을 바꾸면 예전 기록과 안 맞음
    return hmac.new(secret, f"withdrawn:{provider}:{subject}".encode(), hashlib.sha256).hexdigest()


def _http() -> httpx.Client:
    return httpx.Client(timeout=10)


def _set_cookie(response: Response, kind: str, value: str, seconds: int) -> None:
    name = session.cookie_name(kind)
    response.set_cookie(name, value, max_age=seconds, path="/", httponly=True, samesite="lax",
                        secure=name.startswith("__Host-"))


def _clear_cookie(response: Response, kind: str) -> None:
    name = session.cookie_name(kind)
    response.delete_cookie(name, path="/", httponly=True, samesite="lax", secure=name.startswith("__Host-"))


def _read_flow(request: Request) -> dict:
    try:
        flow = json.loads(base64.urlsafe_b64decode(request.cookies.get(session.cookie_name("login"), "")))
    except ValueError:
        return {}
    return flow if isinstance(flow, dict) else {}


def _profile(provider: str, code: str, state: str, verifier: str, redirect_uri: str) -> tuple[str, str | None, str]:
    """(제공자 쪽 ID, 이메일, 이름). 응답 원문은 개인정보라 로그에 남기지 않음."""
    spec, (client_id, secret) = PROVIDERS[provider], _credentials(provider)
    form = {"grant_type": "authorization_code", "client_id": client_id, "client_secret": secret, "code": code,
            "redirect_uri": redirect_uri}
    form |= {"code_verifier": verifier} if spec.pkce else {"state": state}
    try:
        with _http() as http:
            token = http.post(spec.token, data=form, headers={"Accept": "application/json"})
            token.raise_for_status()
            access = token.json()["access_token"]   # 200 으로 error 만 주는 제공자도 여기서 걸림
            answer = http.get(spec.profile, headers={"Authorization": f"Bearer {access}", "Accept": "application/json"})
            answer.raise_for_status()
            data = answer.json()
        if provider == "naver":
            data = data["response"]
        subject = data["sub" if provider == "google" else "id"]
        if isinstance(subject, bool) or not isinstance(subject, (str, int)) or not str(subject).strip():
            raise ValueError("id")
        name = data.get("name") or data.get("nickname") or data.get("login") or "사용자"
        return str(subject), data.get("email") or None, str(name)[:100]
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as exc:
        log.warning("소셜 로그인 실패: %s %s", provider, type(exc).__name__)
        raise Refused("provider_failed") from None


def _lock_identity(conn, provider: str, subject: str) -> None:
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"login:{provider}:{subject}",))


def _link(conn, provider: str, subject: str, user: int) -> None:
    # shortcut: 1년 지난 기록은 누가 가입·연결할 때 지움, 가입이 뜸해지면 정기 작업으로 옮김
    conn.execute("DELETE FROM sa_free_used_identities WHERE withdrawn_at < now() - interval '1 year'")
    secret = _auth_secret()
    conn.execute(
        """INSERT INTO sa_user_identities(user_id, provider, provider_subject, free_used)
           VALUES (%s, %s, %s, EXISTS (SELECT 1 FROM sa_free_used_identities WHERE identity_hash=%s))""",
        (user, provider, subject, _identity_hash(provider, subject, secret) if secret else None))


def _close_user(conn, user: int) -> None:
    """로그인 연결·세션·이름·이메일을 지움. 사용자 행과 동의 기록은 남김."""
    conn.execute("""INSERT INTO sa_user_consents(user_id, document_version, agreed)
                    SELECT user_id, document_version, false FROM sa_user_consents
                     WHERE user_id=%s ORDER BY user_consent_id DESC LIMIT 1""", (user,))
    conn.execute("DELETE FROM sa_user_identities WHERE user_id=%s", (user,))
    conn.execute("DELETE FROM sa_user_sessions WHERE user_id=%s", (user,))
    conn.execute("""UPDATE sa_users SET name='탈퇴한 사용자', email=NULL, password_hash=NULL, plan='free',
                           plan_expires_at=NULL, withdrawn_at=now() WHERE user_id=%s""", (user,))


def _take_over(conn, provider: str, subject: str, old: int, user: int) -> None:
    """이 로그인으로 따로 만든 계정이 비어 있으면 닫고 로그인을 옮김. 두 로그인을 모두 확인한 뒤에만 부름."""
    conn.execute("SELECT 1 FROM sa_users WHERE user_id=%s FOR UPDATE", (old,))   # 에이전트 등록도 이 행을 잠금
    if conn.execute("""SELECT EXISTS (SELECT 1 FROM sa_agents WHERE owner_id=%(u)s)
                           OR EXISTS (SELECT 1 FROM sa_experiments WHERE created_by=%(u)s)
                           OR EXISTS (SELECT 1 FROM sa_payments WHERE user_id=%(u)s)
                           OR EXISTS (SELECT 1 FROM sa_chat_messages WHERE user_id=%(u)s)
                           OR EXISTS (SELECT 1 FROM sa_chat_audit_requests WHERE user_id=%(u)s)
                           OR (SELECT count(*) FROM sa_user_identities WHERE user_id=%(u)s) > 1
                           OR (SELECT plan <> 'free' FROM sa_users WHERE user_id=%(u)s)""", {"u": old}).fetchone()[0]:
        raise Refused("other_account_used")
    conn.execute("UPDATE sa_user_identities SET user_id=%s WHERE provider=%s AND provider_subject=%s", (user, provider, subject))
    _close_user(conn, old)


def _sign_in(conn, provider: str, profile: tuple[str, str | None, str], flow: dict) -> str | None:
    """새 세션의 쿠키 값. 계정 연결이면 이미 로그인한 상태라 None. flow["signup"] 이면 새 계정만(가입 대기는 1회용)."""
    subject, email, name = profile
    with conn.transaction():
        # 같은 사람의 첫 로그인 두 개가 겹쳐 계정이 둘 생기는 것을 막음
        _lock_identity(conn, provider, subject)
        row = conn.execute("SELECT user_id FROM sa_user_identities WHERE provider=%s AND provider_subject=%s",
                           (provider, subject)).fetchone()
        if (link := flow.get("link")) is not None:
            if conn.execute("SELECT 1 FROM sa_users WHERE user_id=%s AND withdrawn_at IS NULL FOR SHARE", (link,)).fetchone() is None:
                raise Refused("login_required")   # 연결하러 다녀오는 사이 탈퇴함
            if row is None:
                _link(conn, provider, subject, link)
            elif row[0] != link:
                _take_over(conn, provider, subject, row[0], link)
            return None
        if row is not None:
            if flow.get("signup"):
                raise Refused("signup_used")
            user = row[0]
        else:
            if flow.get("join"):
                raise Refused("join_not_found")   # 이미 있는 계정을 찾으러 왔으므로 새로 만들지 않음
            if flow.get("consent") != _consent_version():
                raise Refused("consent_required")
            user = conn.execute("INSERT INTO sa_users(email, name) VALUES (%s,%s) RETURNING user_id",
                                (email, name)).fetchone()[0]
            _link(conn, provider, subject, user)
            conn.execute("INSERT INTO sa_user_consents(user_id, document_version, agreed) VALUES (%s,%s,true)",
                         (user, flow["consent"]))
        token = secrets.token_urlsafe(32)
        conn.execute("DELETE FROM sa_user_sessions WHERE user_id=%s AND expires_at <= now()", (user,))
        conn.execute("""INSERT INTO sa_user_sessions(user_id, token_hash, expires_at)
                        VALUES (%s, %s, now() + make_interval(secs => %s))""",
                     (user, session.token_hash(token), SESSION_SECONDS))
        return token


@router.get("/options")
def options_route():
    ready = session.public_url() and _consent_version()
    return {"providers": [name for name in PROVIDERS if ready and _credentials(name)],
            "consent_version": _consent_version() or None, "subscription_krw": eng_payments.price()}


@router.post("/{provider}/login")
def login_route(provider: ProviderName, body: LoginRequest):
    public, (client_id, _) = _ready(provider)
    if body.consent_version not in (None, _consent_version()):
        raise CheckError("invalid_spec", ["동의 문서가 바뀌었습니다. 다시 읽고 동의해 주세요."])
    spec, state, verifier = PROVIDERS[provider], secrets.token_urlsafe(32), secrets.token_urlsafe(48)
    flow = {"provider": provider, "state": state, "verifier": verifier, "consent": body.consent_version,
            "link": session.user_id() if body.link else None, "join": body.join}
    query = {"response_type": "code", "client_id": client_id, "state": state,
             "redirect_uri": f"{public}/api/auth/{provider}/callback"}
    if spec.scope:
        query["scope"] = spec.scope
    if spec.pick_account:
        query["prompt"] = "select_account"
    if spec.pkce:
        digest = hashlib.sha256(verifier.encode()).digest()
        query |= {"code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode(), "code_challenge_method": "S256"}
    response = JSONResponse({"authorize_url": f"{spec.authorize}?{urlencode(query)}"}, headers=NO_STORE)
    _set_cookie(response, "login", base64.urlsafe_b64encode(json.dumps(flow).encode()).decode(), LOGIN_SECONDS)
    return response


@router.get("/{provider}/callback")
def callback_route(request: Request, provider: ProviderName, code: str = "", state: str = "", error: str = ""):
    public, _ = _ready(provider)
    flow, token, failure, pending = _read_flow(request), None, None, None
    try:
        if flow.get("provider") != provider or not hmac.compare_digest(str(flow.get("state", "")).encode(), state.encode()):
            raise Refused("expired")
        if error or not code:
            raise Refused("cancelled")
        if flow.get("link") is not None and session.user_id() != flow["link"]:
            raise Refused("login_required")
        if flow.get("join") and (waiting := _read_pending(request)) is None:
            raise Refused("expired")
        profile = _profile(provider, code, state, str(flow.get("verifier", "")), f"{public}/api/auth/{provider}/callback")
        with request.app.state.connect() as conn:
            try:
                token = _sign_in(conn, provider, profile, flow)
                if flow.get("join"):
                    user = conn.execute("SELECT user_id FROM sa_user_identities WHERE provider=%s AND provider_subject=%s",
                                        (provider, profile[0])).fetchone()[0]
                    _sign_in(conn, waiting["provider"], (waiting["subject"], waiting["email"], waiting["name"]), {"link": user})
            except Refused as exc:
                if str(exc) != "consent_required" or not (secret := _auth_secret()):
                    raise
                pending = _pending_cookie(provider, profile, secret)   # DB 에는 아무것도 안 남음
    except Refused as exc:
        failure = str(exc)
    except session.LoginRequired:
        failure = "login_required"
    except psycopg.errors.UniqueViolation:   # 이 사용자에게 같은 제공자의 다른 계정이 이미 붙어 있음
        failure = "already_linked"
    joining = bool(flow.get("join"))
    target = f"/login?error={failure}" if failure else "/login?signup=1" if pending else "/" if token and not joining else "/login"
    if joining and failure and not token and _read_pending(request):
        target += "&signup=1"   # 가입 대기는 남아 있으니 가입 화면으로 돌려보냄
    response = RedirectResponse(public + target, 303, headers=NO_STORE)
    _clear_cookie(response, "login")
    if token:
        _set_cookie(response, "session", token, SESSION_SECONDS)
        if joining:
            _clear_cookie(response, "signup")
    if pending:
        _set_cookie(response, "signup", pending, SIGNUP_SECONDS)
    return response


EXPIRED = "가입 시간이 지났습니다. 다시 로그인해 주세요."


class SignupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    consent_version: Annotated[str, StringConstraints(min_length=1, max_length=100)]


@router.get("/signup")
def signup_route(request: Request):
    if (pending := _read_pending(request)) is None:
        raise CheckError("not_found", [EXPIRED])
    return JSONResponse({key: pending[key] for key in ("provider", "name", "email")}, headers=NO_STORE)


@router.post("/signup")
def signup_create_route(request: Request, body: SignupRequest):
    if body.consent_version != _consent_version():
        raise CheckError("invalid_spec", ["동의 문서가 바뀌었습니다. 다시 읽고 동의해 주세요."])
    if (pending := _read_pending(request)) is None:
        raise CheckError("not_found", [EXPIRED])
    profile = (pending["subject"], pending["email"], pending["name"])
    try:
        with request.app.state.connect() as conn:
            token = _sign_in(conn, pending["provider"], profile, {"consent": body.consent_version, "signup": True})
    except Refused:   # 그사이 가입됨 = 이미 쓴 가입 대기. 그 계정으로는 보통 로그인으로 들어감
        raise CheckError("not_found", [EXPIRED]) from None
    response = JSONResponse({"signed_up": True}, headers=NO_STORE)
    _clear_cookie(response, "signup")
    _set_cookie(response, "session", token, SESSION_SECONDS)
    return response


@router.delete("/signup", status_code=204)
def signup_cancel_route():
    response = Response(status_code=204, headers=NO_STORE)
    _clear_cookie(response, "signup")
    return response


@router.get("/me")
def me_route(request: Request):
    user = session.user_id()
    with request.app.state.connect() as conn:
        name, email, plan, expires, providers = conn.execute(
            f"""SELECT name, email, {eng_limits.PLAN}, plan_expires_at,
                      ARRAY(SELECT provider FROM sa_user_identities i WHERE i.user_id=u.user_id ORDER BY provider)
                 FROM sa_users u WHERE user_id=%s""", (user,)).fetchone()
        left = eng_limits.comparisons_left(conn, user) if plan == "free" else None   # None = 제한 없음
    return JSONResponse({"user_id": user, "name": name, "email": email, "plan": plan, "providers": providers,
                         "comparisons_left": left, "plan_expires_at": expires.isoformat() if plan == "subscription" else None,
                         "subscription_krw": eng_payments.price()}, headers=NO_STORE)


@router.delete("/me", status_code=204)
def withdraw_route(request: Request):
    user, secret = session.user_id(), _auth_secret()
    if not secret:
        raise NotImplementedError("탈퇴 설정이 없습니다.")
    with request.app.state.connect() as conn, conn.transaction():
        linked = """SELECT provider, provider_subject FROM sa_user_identities WHERE user_id=%s
                     ORDER BY free_used DESC, user_identity_id"""
        identities = conn.execute(linked, (user,)).fetchall()
        for provider, subject in sorted(identities):   # 같은 로그인으로 들어오는 요청과 겹치지 않게. 순서를 맞춰 교착을 피함
            _lock_identity(conn, provider, subject)
        # 실험 시작(eng_limits.check_run)도 이 행을 잠가, 확인한 뒤에 새로 시작되지 않음
        if conn.execute("SELECT withdrawn_at FROM sa_users WHERE user_id=%s FOR UPDATE", (user,)).fetchone()[0]:
            raise session.LoginRequired
        if conn.execute(linked, (user,)).fetchall() != identities:
            raise CheckError("invalid_spec", ["방금 로그인 연결이 바뀌었습니다. 다시 시도해 주세요."])
        if conn.execute("SELECT 1 FROM sa_experiments WHERE created_by=%s AND status IN ('locked', 'running') LIMIT 1",
                        (user,)).fetchone():
            raise CheckError("invalid_spec", ["진행 중인 실험이 있습니다. 멈추거나 끝난 뒤에 탈퇴해 주세요."])
        # 쓴 횟수만큼만 남겨, 다시 가입하면 탈퇴 전에 남아 있던 횟수만 이어짐
        used = len(identities) - eng_limits.comparisons_left(conn, user)
        for provider, subject in identities[:used]:
            conn.execute("""INSERT INTO sa_free_used_identities(identity_hash) VALUES (%s)
                            ON CONFLICT (identity_hash) DO UPDATE SET withdrawn_at=now()""",
                         (_identity_hash(provider, subject, secret),))
        conn.execute("""UPDATE sa_agents SET archived_at=coalesce(archived_at, now()),
                               runner_link_code_hash=NULL, runner_link_expires_at=NULL,
                               runner_token_revoked_at=CASE WHEN runner_token_hash IS NOT NULL
                                                            THEN coalesce(runner_token_revoked_at, now()) END
                         WHERE owner_id=%s""", (user,))
        conn.execute("""UPDATE sa_agent_version_shares SET revoked_at=now() WHERE revoked_at IS NULL AND agent_version_id IN
                          (SELECT v.agent_version_id FROM sa_agent_versions v JOIN sa_agents a USING (agent_id)
                            WHERE a.owner_id=%s)""", (user,))
        conn.execute("""UPDATE sa_reports SET share_revoked_at=now() WHERE share_token_hash IS NOT NULL AND share_revoked_at IS NULL
                          AND experiment_id IN (SELECT experiment_id FROM sa_experiments WHERE created_by=%s)""", (user,))
        _close_user(conn, user)
    response = Response(status_code=204, headers=NO_STORE)
    _clear_cookie(response, "session")
    return response


@router.post("/logout", status_code=204)
def logout_route(request: Request):
    if token := request.cookies.get(session.cookie_name()):
        with request.app.state.connect() as conn:
            conn.execute("DELETE FROM sa_user_sessions WHERE token_hash=%s", (session.token_hash(token),))
    response = Response(status_code=204, headers=NO_STORE)
    _clear_cookie(response, "session")
    return response
