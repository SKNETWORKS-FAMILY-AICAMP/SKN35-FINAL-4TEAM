"""① 소셜 가입·로그인·세션: 제공자는 MockTransport 가짜, DB 는 임시 실제 DB. 바깥으로 나가는 요청 없음."""

import base64
import hashlib
from urllib.parse import parse_qs, urlsplit

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient
from test_eng_api import draft as draft
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.api import eng_auth
from slotagent.api.eng_app import create_app
from slotagent.common import session
from slotagent.orchestrator.http import HttpBackend

PUBLIC = "https://slot.example.test"
PEOPLE = {   # 제공자 프로필 응답. code 로 사람을 고름
    "google": lambda who: {"sub": f"g-{who}", "email": "same@example.test", "name": who},
    "naver": lambda who: {"resultcode": "00", "response": {"id": f"n-{who}", "email": "same@example.test"}},
    "github": lambda who: {"id": sum(map(ord, who)), "login": who, "name": None, "email": None},
}


@pytest.fixture
def provider(monkeypatch):
    """코드 교환에서 client_secret·redirect_uri·PKCE 를 실제로 검사하는 가짜 제공자."""
    state = {"calls": 0, "challenge": None, "broken": None}

    def answer(request):
        state["calls"] += 1
        name = next(n for n, p in eng_auth.PROVIDERS.items() if str(request.url) in (p.token, p.profile))
        if request.method == "POST":
            form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            assert form["client_secret"] == f"{name}-secret" and form["grant_type"] == "authorization_code"
            assert form["redirect_uri"] == f"{PUBLIC}/api/auth/{name}/callback"
            if eng_auth.PROVIDERS[name].pkce:
                digest = hashlib.sha256(form["code_verifier"].encode()).digest()
                assert base64.urlsafe_b64encode(digest).rstrip(b"=").decode() == state["challenge"]
            if state["broken"] == "token":
                return httpx.Response(200, json={"error": "bad_code", "error_description": "SECRET_DETAIL"})
            return httpx.Response(200, json={"access_token": form["code"]})
        if state["broken"] == "profile":
            return httpx.Response(200, json={"response": {}})
        return httpx.Response(200, json=PEOPLE[name](request.headers["authorization"].removeprefix("Bearer ")))

    for name in eng_auth.PROVIDERS:
        monkeypatch.setenv(f"SLOTAGENT_{name.upper()}_CLIENT_ID", f"{name}-id")
        monkeypatch.setenv(f"SLOTAGENT_{name.upper()}_CLIENT_SECRET", f"{name}-secret")
    monkeypatch.setenv("SLOTAGENT_PUBLIC_URL", PUBLIC)
    monkeypatch.setenv("SLOTAGENT_CONSENT_VERSION", "v1")
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")   # 로그인 모드에서는 이 값을 쓰면 안 됨
    monkeypatch.setattr(eng_auth, "_http", lambda: httpx.Client(transport=httpx.MockTransport(answer)))
    return state


@pytest.fixture
def browser(engine_db, provider):
    app = create_app(lambda: psycopg.connect(engine_db, autocommit=True))
    return lambda: TestClient(app, base_url=PUBLIC, headers={"Origin": PUBLIC}, follow_redirects=False,
                              raise_server_exceptions=False)


def begin(client, provider, name, **body):
    response = client.post(f"/api/auth/{name}/login", json=body)
    assert response.status_code == 200, response.text
    query = {k: v[0] for k, v in parse_qs(urlsplit(response.json()["authorize_url"]).query).items()}
    provider["challenge"] = query.get("code_challenge")
    return query


def finish(client, name, who, state):
    response = client.get(f"/api/auth/{name}/callback", params={"code": who, "state": state})
    assert response.status_code == 303 and response.headers["location"].startswith(PUBLIC + "/")
    return parse_qs(urlsplit(response.headers["location"]).query).get("error", [None])[0]


def login(client, provider, name, who, **body):
    return finish(client, name, who, begin(client, provider, name, **body)["state"])


def users(conn):
    return conn.execute("SELECT count(*) FROM sa_users").fetchone()[0]


@pytest.mark.parametrize("name", ["google", "naver", "github"])
def test_first_login_needs_consent_then_finds_same_account(browser, provider, experiment, name):
    conn, _ = experiment
    who, before, client = f"first-{name}", users(conn), browser()
    assert client.get("/api/auth/me").status_code == 401
    assert login(client, provider, name, who) == "consent_required"
    assert users(conn) == before and client.get("/api/auth/me").status_code == 401
    assert login(client, provider, name, who, consent_version="v1") is None
    me = client.get("/api/auth/me").json()
    assert (me["plan"], me["providers"]) == ("free", [name]) and me["name"]
    assert me["email"] == (None if name == "github" else "same@example.test")
    assert conn.execute("SELECT document_version, agreed FROM sa_user_consents WHERE user_id=%s",
                        (me["user_id"],)).fetchall() == [("v1", True)]
    other = browser()
    assert login(other, provider, name, who) is None   # 두 번째부터는 동의 없이 같은 계정
    assert other.get("/api/auth/me").json()["user_id"] == me["user_id"] and users(conn) == before + 1


def test_cookie_is_protected_and_only_hash_is_stored(browser, provider, experiment):
    conn, _ = experiment
    client = browser()
    state = begin(client, provider, "google", consent_version="v1")["state"]
    response = client.get("/api/auth/google/callback", params={"code": "cookie", "state": state})
    cookie = next(c for c in response.headers.get_list("set-cookie") if c.startswith("__Host-slotagent_session="))
    assert all(part in cookie for part in ("HttpOnly", "Secure", "SameSite=lax", "Path=/")) and "Domain" not in cookie
    token = client.cookies["__Host-slotagent_session"]
    stored = [h for (h,) in conn.execute("SELECT token_hash FROM sa_user_sessions")]
    assert token not in stored and session.token_hash(token) in stored


def test_wrong_state_or_provider_never_reaches_provider(browser, provider):
    client = browser()
    begin(client, provider, "google", consent_version="v1")
    assert finish(client, "google", "x", "forged") == "expired"
    state = begin(client, provider, "google", consent_version="v1")["state"]
    assert finish(client, "naver", "x", state) == "expired"
    state = begin(client, provider, "google", consent_version="v1")["state"]
    assert finish(browser(), "google", "x", state) == "expired"   # 남이 시작한 로그인 주소를 받아 연 경우
    assert provider["calls"] == 0


@pytest.mark.parametrize("broken", ["token", "profile"])
def test_provider_failure_creates_nothing_and_hides_detail(browser, provider, experiment, caplog, broken):
    conn, _ = experiment
    before, provider["broken"] = users(conn), broken
    for name in eng_auth.PROVIDERS:
        assert login(browser(), provider, name, "broken", consent_version="v1") == "provider_failed"
    assert users(conn) == before and "SECRET_DETAIL" not in caplog.text


def test_google_and_github_ask_which_account(browser, provider):
    asked = {name: begin(browser(), provider, name).get("prompt") for name in eng_auth.PROVIDERS}
    assert asked == {"google": "select_account", "naver": None, "github": "select_account"}


def test_same_email_is_not_merged_but_link_joins(browser, provider, experiment):
    conn, _ = experiment
    first, second = browser(), browser()
    login(first, provider, "google", "link-a", consent_version="v1")
    login(second, provider, "naver", "link-b", consent_version="v1")
    a, b = (c.get("/api/auth/me").json() for c in (first, second))
    assert a["email"] == b["email"] and a["user_id"] != b["user_id"]
    assert login(first, provider, "github", "link-a", link=True) is None
    assert first.get("/api/auth/me").json()["providers"] == ["github", "google"]
    conn.execute("INSERT INTO sa_agents(owner_id, name) VALUES (%s, 'b 것')", (b["user_id"],))
    assert login(first, provider, "naver", "link-b", link=True) == "other_account_used"   # 기록이 있는 계정은 안 옮김
    assert second.get("/api/auth/me").json()["providers"] == ["naver"]
    assert login(first, provider, "github", "another", link=True) == "already_linked"  # 같은 제공자 두 번째
    again = browser()
    assert login(again, provider, "github", "link-a") is None
    assert again.get("/api/auth/me").json()["user_id"] == a["user_id"]
    assert browser().post("/api/auth/github/login", json={"link": True}).status_code == 401


def test_link_takes_over_an_empty_split_account(browser, provider, experiment):
    """로그인마다 계정이 따로 만들어진 사람: 빈 계정은 연결하기로 한 계정에 모임."""
    conn, _ = experiment
    first, second = browser(), browser()
    login(first, provider, "google", "split", consent_version="v1")
    login(second, provider, "naver", "split", consent_version="v1")
    a, b = (c.get("/api/auth/me").json() for c in (first, second))
    assert login(first, provider, "naver", "split", link=True) is None
    me = first.get("/api/auth/me").json()
    assert (me["user_id"], me["providers"], me["comparisons_left"]) == (a["user_id"], ["google", "naver"], 2)
    assert second.get("/api/auth/me").status_code == 401   # 닫힌 계정의 세션도 끝남
    assert conn.execute("SELECT email, withdrawn_at IS NOT NULL FROM sa_users WHERE user_id=%s", (b["user_id"],)).fetchone() == (None, True)
    login(second, provider, "naver", "split")
    assert second.get("/api/auth/me").json()["user_id"] == a["user_id"]
    third = browser()   # 같은 제공자의 다른 로그인은 여전히 못 붙이고, 그 계정도 그대로
    login(third, provider, "naver", "split-2", consent_version="v1")
    assert login(first, provider, "naver", "split-2", link=True) == "already_linked"
    assert third.get("/api/auth/me").status_code == 200


def test_logout_and_expiry_end_session(browser, provider, experiment):
    conn, _ = experiment
    client = browser()
    login(client, provider, "google", "logout", consent_version="v1")
    token = client.cookies["__Host-slotagent_session"]
    stolen = {"Cookie": f"__Host-slotagent_session={token}"}
    assert client.post("/api/auth/logout").status_code == 204
    assert browser().get("/api/auth/me", headers=stolen).status_code == 401   # 쿠키만이 아니라 서버에서도 끝남
    login(client, provider, "google", "logout")
    conn.execute("UPDATE sa_user_sessions SET expires_at=now() WHERE token_hash=%s",
                 (session.token_hash(client.cookies["__Host-slotagent_session"]),))
    assert client.get("/api/auth/me").status_code == 401


def test_two_people_cannot_touch_each_others_experiment(browser, provider, draft):
    conn, exp = draft
    owner, stranger = browser(), browser()
    login(owner, provider, "google", "owner", consent_version="v1")
    login(stranger, provider, "google", "stranger", consent_version="v1")
    conn.execute("UPDATE sa_experiments SET created_by=%s WHERE experiment_id=%s",
                 (owner.get("/api/auth/me").json()["user_id"], exp))
    url = f"/api/experiments/{exp}"
    for client, code in ((browser(), 401), (stranger, 404)):
        assert [client.post(f"{url}/run").status_code, client.get(f"{url}/status").status_code,
                client.get(f"{url}/results").status_code, client.post(f"{url}/stop").status_code] == [code] * 4
    assert owner.get(f"{url}/status").json()["status"] == "draft"
    for headers in ({"Origin": "https://evil.example"}, {"Origin": "null"}):
        assert owner.post(f"{url}/run", headers=headers).status_code == 403
    assert owner.post(f"{url}/run").status_code == 200
    assert owner.post(f"{url}/stop").json()["status"] == "stopped"


def test_chatbot_calls_api_as_the_same_user(browser, provider, draft, engine_db):
    """챗봇은 API 서버 안에서 HTTP 로 자기 API 를 다시 부름: 쿠키를 넘겨야 같은 사용자로 확인됨."""
    conn, exp = draft
    client = browser()
    login(client, provider, "google", "chat", consent_version="v1")
    conn.execute("UPDATE sa_experiments SET created_by=%s WHERE experiment_id=%s",
                 (client.get("/api/auth/me").json()["user_id"], exp))
    inner = TestClient(client.app, base_url="http://127.0.0.1:8000")
    reset = session.current.set((None, client.cookies["__Host-slotagent_session"]))
    try:
        backend = HttpBackend(inner)
    finally:
        session.current.reset(reset)
    assert backend.status(exp)["status"] == "draft" and backend.run(exp)["status"] == "running"


def test_chat_history_is_private_to_logged_in_user(browser, provider, draft, monkeypatch):
    """Real login cookies and product DB; no paid model or external provider calls."""
    from contextlib import nullcontext
    from uuid import uuid4

    from langgraph.checkpoint.memory import InMemorySaver

    from slotagent.api import chat

    conn, exp = draft
    owner, stranger = browser(), browser()
    login(owner, provider, "google", "chat-history-owner", consent_version="v1")
    login(stranger, provider, "google", "chat-history-stranger", consent_version="v1")
    conn.execute("UPDATE sa_experiments SET created_by=%s WHERE experiment_id=%s",
                 (owner.get("/api/auth/me").json()["user_id"], exp))
    saver = InMemorySaver()
    monkeypatch.setattr(chat.db, "get_database_url", lambda: "unused")
    monkeypatch.setattr(chat.runtime, "checkpointer", lambda _: nullcontext(saver))
    monkeypatch.delenv("SLOTAGENT_CHAT_MODEL", raising=False)
    request_id = uuid4().hex
    result = owner.post("/api/chat/ask", json={"text": "실험 상태 알려줘", "experiment_id": exp, "request_id": request_id})
    assert result.status_code == 200, result.text
    thread = result.json()["thread_id"]
    conn.execute("SET session_replication_role=replica")
    try:
        conn.execute("UPDATE sa_chat_messages SET created_at=now()-interval '365 days' WHERE conversation_id=%s", (thread,))
        conn.execute("UPDATE sa_chat_audit_requests SET created_at=now()-interval '365 days' WHERE conversation_id=%s", (thread,))
    finally:
        conn.execute("SET session_replication_role=DEFAULT")
    assert owner.get(f"/api/chat/history/{thread}").status_code == 200
    assert stranger.get(f"/api/chat/history/{thread}").status_code == 404
    assert stranger.get("/api/chat/history").json() == {"conversations": []}
    assert stranger.post(f"/api/chat/history/recover/{request_id}").status_code == 404
    assert owner.post(f"/api/chat/history/recover/{request_id}").json() == result.json()
    followup = owner.post("/api/chat/ask", json={"text": "실험 상태 알려줘", "thread_id": thread})
    assert followup.status_code == 200 and followup.json()["thread_id"] == thread
    assert stranger.post("/api/chat/ask", json={"text": "실험 상태 알려줘", "thread_id": thread}).status_code == 404
    assert stranger.post("/api/chat/ask", json={"text": "실험 상태 알려줘", "experiment_id": exp}).status_code == 404
    assert browser().get(f"/api/chat/history/{thread}").status_code == 401


def test_chat_history_redacts_unavailable_experiment_without_hiding_conversation(browser, provider, draft):
    from uuid import uuid4

    from slotagent.chatbot import history

    conn, exp = draft
    owner = browser()
    login(owner, provider, "google", "chat-retention-owner", consent_version="v1")
    uid = owner.get("/api/auth/me").json()["user_id"]
    conn.execute("UPDATE sa_experiments SET created_by=%s WHERE experiment_id=%s", (uid, exp))
    thread = uuid4().hex
    history.record_turn(conn, thread_id=thread, user_id=uid, text="old fact", reply={"cost": 12345},
                        functions=[("get_results", {"experiment_id": exp}, None)], cited=[exp])
    history.record_turn(conn, thread_id=thread, user_id=uid, text="guide", reply={"answer": "guide answer"})

    conn.execute("SET session_replication_role=replica")
    try:
        conn.execute("UPDATE sa_chat_messages SET created_at=now()-interval '365 days' WHERE conversation_id=%s", (thread,))
    finally:
        conn.execute("SET session_replication_role=DEFAULT")
    visible = owner.get(f"/api/chat/history/{thread}")
    assert visible.status_code == 200 and "12345" in visible.text and "old fact" in visible.text
    stranger = conn.execute("INSERT INTO sa_users(name) VALUES ('other') RETURNING user_id").fetchone()[0]
    conn.execute("UPDATE sa_experiments SET created_by=%s WHERE experiment_id=%s", (stranger, exp))
    listed = owner.get("/api/chat/history").json()["conversations"]
    assert any(row["conversation_id"].replace("-", "") == thread for row in listed)
    detail = owner.get(f"/api/chat/history/{thread}")
    assert detail.status_code == 200, detail.text
    rows = detail.json()["messages"]
    assert len(rows) == 5 and all(row["redacted"] for row in rows[:3])
    assert all(row["cited_experiment_ids"] == [] and row["function_args"] is None for row in rows[:3])
    assert "12345" not in detail.text and "old fact" not in detail.text
    assert rows[3]["content"] == "guide" and "guide answer" in rows[4]["content"]


def test_not_configured_or_bad_public_url(browser, provider, monkeypatch):
    client = browser()
    assert client.get("/api/auth/options").json() == {"providers": ["google", "naver", "github"], "consent_version": "v1", "subscription_krw": None}
    assert client.post("/api/auth/google/login", json={"consent_version": "old"}).status_code == 422
    assert client.post("/api/diagnostics/external/compare", json={"questions": ["x"], "read_only_confirmed": True}).status_code == 401
    monkeypatch.delenv("SLOTAGENT_NAVER_CLIENT_SECRET")
    assert client.get("/api/auth/options").json()["providers"] == ["google", "github"]
    assert client.post("/api/auth/naver/login", json={}).status_code == 501
    assert client.post("/api/auth/kakao/login", json={}).status_code == 422
    for bad in ("http://slot.example.test", "https://x.test/path", "https://u@x.test", "slot.example.test"):
        monkeypatch.setenv("SLOTAGENT_PUBLIC_URL", bad)
        with pytest.raises(ValueError):
            create_app()


SECRET = "s" * 40


def counts(conn):
    return [conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("sa_users", "sa_user_identities", "sa_user_consents")]


def test_new_user_signs_up_once_after_coming_back(browser, provider, experiment, monkeypatch):
    """가입 대기: 동의 없이 다녀온 새 사람은 서명 쿠키에만 담기고, 동의하면 다시 다녀오지 않고 가입."""
    conn, _ = experiment
    monkeypatch.setenv("SLOTAGENT_AUTH_SECRET", SECRET)
    client, before = browser(), counts(conn)
    state = begin(client, provider, "google")["state"]
    response = client.get("/api/auth/google/callback", params={"code": "pending", "state": state})
    assert response.headers["location"] == PUBLIC + "/login?signup=1" and counts(conn) == before
    cookie = next(c for c in response.headers.get_list("set-cookie") if c.startswith("__Host-slotagent_signup="))
    assert all(part in cookie for part in ("HttpOnly", "Secure", "Max-Age=600"))
    assert client.get("/api/auth/signup").json() == {"provider": "google", "name": "pending", "email": "same@example.test"}
    saved = client.cookies["__Host-slotagent_signup"]

    assert client.post("/api/auth/signup", json={"consent_version": "old"}).status_code == 422   # 버전이 다르면 저장 안 함
    assert counts(conn) == before
    assert client.post("/api/auth/signup", json={"consent_version": "v1"}).json() == {"signed_up": True}
    me = client.get("/api/auth/me").json()
    assert (me["name"], me["providers"]) == ("pending", ["google"]) and counts(conn) == [n + 1 for n in before]
    assert conn.execute("SELECT document_version FROM sa_user_consents WHERE user_id=%s", (me["user_id"],)).fetchall() == [("v1",)]
    assert "__Host-slotagent_signup" not in client.cookies

    replay = browser()   # 같은 가입 대기를 다시 쓸 수 없음
    replay.cookies.set("__Host-slotagent_signup", saved)
    assert replay.post("/api/auth/signup", json={"consent_version": "v1"}).status_code == 404
    assert replay.get("/api/auth/me").status_code == 401
    other = browser()   # 기존 사용자는 동의 없이 바로 로그인, 가입 대기 없음
    assert login(other, provider, "google", "pending") is None and "__Host-slotagent_signup" not in other.cookies


def test_waiting_signup_joins_existing_account(browser, provider, experiment, monkeypatch):
    conn, _ = experiment
    monkeypatch.setenv("SLOTAGENT_AUTH_SECRET", SECRET)
    login(browser(), provider, "google", "join", consent_version="v1")
    client, before = browser(), users(conn)
    login(client, provider, "naver", "join")   # 가입 대기
    state = begin(client, provider, "github", join=True)["state"]   # 가입한 적 없는 로그인을 고름
    response = client.get("/api/auth/github/callback", params={"code": "join", "state": state})
    assert response.headers["location"] == PUBLIC + "/login?error=join_not_found&signup=1"
    assert client.get("/api/auth/signup").json()["provider"] == "naver" and users(conn) == before
    state = begin(client, provider, "google", join=True)["state"]
    response = client.get("/api/auth/google/callback", params={"code": "join", "state": state})
    assert response.headers["location"] == PUBLIC + "/login"
    assert client.get("/api/auth/me").json()["providers"] == ["google", "naver"] and users(conn) == before
    assert client.get("/api/auth/signup").status_code == 404
    assert login(client, provider, "google", "join", join=True) == "expired"   # 가입 대기 없이는 안 됨


def test_forged_expired_or_cancelled_signup_is_refused(browser, provider, experiment, monkeypatch):
    conn, _ = experiment
    monkeypatch.setenv("SLOTAGENT_AUTH_SECRET", SECRET)
    before = counts(conn)
    forged = eng_auth._pending_cookie("google", ("victim", "v@example.test", "남"), b"x" * 40)   # 다른 비밀값
    client = browser()
    client.cookies.set("__Host-slotagent_signup", forged)
    assert client.get("/api/auth/signup").status_code == 404
    assert client.post("/api/auth/signup", json={"consent_version": "v1"}).status_code == 404
    payload, _, sig = eng_auth._pending_cookie("google", ("me", None, "나"), SECRET.encode()).partition(".")
    tampered = base64.urlsafe_b64encode(base64.urlsafe_b64decode(payload).replace(b'"me"', b'"victim"')).decode()
    client.cookies.set("__Host-slotagent_signup", f"{tampered}.{sig}")
    assert client.post("/api/auth/signup", json={"consent_version": "v1"}).status_code == 404
    monkeypatch.setattr(eng_auth, "SIGNUP_SECONDS", -1)
    client.cookies.set("__Host-slotagent_signup", eng_auth._pending_cookie("google", ("late", None, "늦음"), SECRET.encode()))
    assert client.post("/api/auth/signup", json={"consent_version": "v1"}).status_code == 404
    monkeypatch.setattr(eng_auth, "SIGNUP_SECONDS", 600)
    assert counts(conn) == before

    client = browser()   # 동의하지 않기 뒤에는 가입 안 됨
    state = begin(client, provider, "naver")["state"]
    assert finish(client, "naver", "declined", state) is None and client.get("/api/auth/signup").status_code == 200
    assert client.delete("/api/auth/signup").status_code == 204
    assert client.post("/api/auth/signup", json={"consent_version": "v1"}).status_code == 404 and counts(conn) == before
    monkeypatch.setenv("SLOTAGENT_AUTH_SECRET", "short")   # 비밀값이 없거나 짧으면 지금 방식
    assert login(browser(), provider, "naver", "declined") == "consent_required"
