"""[①] 로그인 세션. 요청마다 쿠키를 여기에 두고, 사용자 번호가 필요한 곳에서 읽습니다.

SLOTAGENT_PUBLIC_URL(화면 주소) 이 있으면 로그인 모드, 없으면 지금처럼 SLOTAGENT_USER_ID 하나로 씁니다.
DB 에는 쿠키 값의 해시만 있습니다 (sa_user_sessions).
"""

from __future__ import annotations

import hashlib
import os
from contextvars import ContextVar
from urllib.parse import urlsplit

# (DB 연결 함수, 쿠키 값). api.eng_app 의 미들웨어가 요청마다 넣음
current: ContextVar[tuple | None] = ContextVar("slotagent_session", default=None)


class LoginRequired(Exception):
    """로그인하지 않았거나 세션이 끝난 요청."""


def public_url() -> str | None:
    url = os.environ.get("SLOTAGENT_PUBLIC_URL", "").strip().rstrip("/")
    if not url:
        return None
    parts = urlsplit(url)
    local = parts.scheme == "http" and parts.hostname in {"localhost", "127.0.0.1"}
    if not (parts.scheme == "https" or local) or not parts.hostname or url != f"{parts.scheme}://{parts.netloc}" \
            or "@" in parts.netloc or url != url.lower():
        raise ValueError("SLOTAGENT_PUBLIC_URL 은 https://주소 (내 PC 는 http://localhost:포트) 만, 소문자로 경로 없이 적으세요.")
    return url


def cookie_name(kind: str = "session") -> str:
    # __Host- 는 HTTPS 에서만 되고, 하위 도메인이 같은 이름의 쿠키를 심지 못하게 함
    return ("__Host-" if (public_url() or "").startswith("https://") else "") + f"slotagent_{kind}"


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def user_id() -> int:
    connect, token = current.get() or (None, None)
    if not token:
        raise LoginRequired
    with connect() as conn:
        row = conn.execute(
            "SELECT user_id FROM sa_user_sessions WHERE token_hash=%s AND expires_at > now()", (token_hash(token),)
        ).fetchone()
    if row is None:
        raise LoginRequired
    return row[0]


def forwarded_headers() -> dict[str, str]:
    """API 서버가 자기 API 를 다시 부를 때(챗봇) 같은 사용자로 부르기 위한 헤더."""
    _, token = current.get() or (None, None)
    return {"Cookie": f"{cookie_name()}={token}", "Origin": public_url()} if token else {}
