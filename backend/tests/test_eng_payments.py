"""① 구독 테스트 결제: 토스페이먼츠 승인은 MockTransport 가짜, DB 는 임시 실제 DB. 바깥 요청 없음."""

import base64
import json
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from test_eng_api import draft as draft
from test_eng_limits import member as member
from test_eng_worker import engine_db as engine_db
from test_eng_worker import experiment as experiment

from slotagent.api import eng_payments


@pytest.fixture
def toss(monkeypatch):
    """answers 를 차례로 돌려주는 승인 API. 비면 정상 승인."""
    state = {"answers": [], "sent": []}

    def answer(request):
        assert str(request.url) == eng_payments.CONFIRM
        assert base64.b64decode(request.headers["authorization"].removeprefix("Basic ")) == b"test_sk_secret:"
        body = json.loads(request.content)
        assert request.headers["idempotency-key"] == body["orderId"]
        state["sent"].append(body)
        next_answer = state["answers"].pop(0) if state["answers"] else {}
        if isinstance(next_answer, Exception):
            raise next_answer
        if isinstance(next_answer, int):
            return httpx.Response(next_answer, json={"code": "X", "message": "SECRET_DETAIL"})
        return httpx.Response(200, json={"status": "DONE", "orderId": body["orderId"], "totalAmount": body["amount"], **next_answer})

    monkeypatch.setenv("SLOTAGENT_TOSS_CLIENT_KEY", "test_ck_client")
    monkeypatch.setenv("SLOTAGENT_TOSS_SECRET_KEY", "test_sk_secret")
    monkeypatch.setenv("SLOTAGENT_SUBSCRIPTION_KRW", "9900")
    monkeypatch.setattr(eng_payments, "_http", lambda: httpx.Client(transport=httpx.MockTransport(answer)))
    return state


def order(client):
    response = client.post("/api/payments")
    assert response.status_code == 200, response.text
    return response.json()


def back(client, order_id, amount="9900", key=None):
    response = client.get("/api/payments/success", params={"orderId": order_id, "amount": amount, "paymentKey": f"pay-{order_id}" if key is None else key},
                          follow_redirects=False)
    assert response.status_code == 303
    return response.headers["location"].rpartition("=")[2]


def days(conn, user):
    return conn.execute("SELECT round(extract(epoch FROM plan_expires_at - now()) / 86400)::int FROM sa_users WHERE user_id=%s",
                        (user,)).fetchone()[0]


def status(conn, order_id):
    return conn.execute("SELECT status FROM sa_payments WHERE order_id=%s", (order_id,)).fetchone()[0]


def test_payment_gives_thirty_days_once(member, toss):
    conn, _, user, client = member
    assert client.get("/api/auth/me").json()["subscription_krw"] == 9900
    first = order(client)
    assert first["client_key"] == "test_ck_client" and first["amount_krw"] == 9900 and "secret" not in str(first)
    assert 10 <= len(first["order_id"]) <= 64
    assert back(client, first["order_id"]) == "done" and days(conn, user) == 30
    me = client.get("/api/auth/me").json()
    assert me["plan"] == "subscription" and me["plan_expires_at"] and me["comparisons_left"] is None
    assert back(client, first["order_id"]) == "done" and days(conn, user) == 30   # 새로고침
    assert len(toss["sent"]) == 1
    assert back(client, order(client)["order_id"]) == "done" and days(conn, user) == 60   # 남은 기간에 이어 붙임


def test_expired_subscription_starts_from_now(member, toss):
    conn, _, user, client = member
    conn.execute("UPDATE sa_users SET plan='subscription', plan_expires_at=now()-interval '100 days' WHERE user_id=%s", (user,))
    assert client.get("/api/auth/me").json()["plan_expires_at"] is None
    assert back(client, order(client)["order_id"]) == "done" and days(conn, user) == 30


def test_changed_amount_or_unknown_order_is_never_confirmed(member, toss):
    conn, _, user, client = member
    mine = order(client)["order_id"]
    for args in ((mine, "100"), (mine, "9900.0"), (mine, ""), ("nope", "9900")):
        assert back(client, *args) == "failed"
    assert back(client, mine, key="") == "failed"
    assert toss["sent"] == [] and days(conn, user) is None and status(conn, mine) == "ready"


def test_refusal_and_lost_answers(member, toss, caplog):
    conn, _, user, client = member
    refused = order(client)["order_id"]
    toss["answers"] = [400]
    assert back(client, refused) == "failed" and status(conn, refused) == "failed"
    lost = order(client)["order_id"]
    toss["answers"] = [httpx.ReadTimeout("x"), 500, 409]
    assert back(client, lost) == "unknown" and status(conn, lost) == "ready" and days(conn, user) is None
    toss["answers"] = [{"totalAmount": 1}]
    assert back(client, lost) == "unknown" and days(conn, user) is None
    toss["answers"] = [httpx.ReadTimeout("x")]   # 한 번 끊겨도 같은 멱등 키로 다시 확인
    assert back(client, lost) == "done" and days(conn, user) == 30
    assert "SECRET_DETAIL" not in caplog.text


def test_two_returns_at_once_extend_once(member, toss):
    conn, _, user, client = member
    mine = order(client)["order_id"]
    with ThreadPoolExecutor(4) as pool:
        assert set(pool.map(lambda _: back(client, mine), range(4))) == {"done"}
    assert days(conn, user) == 30


def test_cancel_and_fail_return(member, toss):
    conn, _, _, client = member
    mine = order(client)["order_id"]
    for code, result in (("PAY_PROCESS_CANCELED", "cancelled"), ("REJECT_CARD_COMPANY", "failed")):
        response = client.get("/api/payments/fail", params={"code": code, "orderId": mine}, follow_redirects=False)
        assert response.headers["location"].endswith(f"/checkout?payment={result}")
    assert status(conn, mine) == "failed"


@pytest.mark.parametrize(("name", "value"), [
    ("SLOTAGENT_TOSS_SECRET_KEY", "live_sk_secret"), ("SLOTAGENT_TOSS_CLIENT_KEY", "live_ck_client"),
    ("SLOTAGENT_TOSS_SECRET_KEY", ""), ("SLOTAGENT_SUBSCRIPTION_KRW", ""), ("SLOTAGENT_SUBSCRIPTION_KRW", "0"),
])
def test_live_keys_or_missing_settings_turn_payment_off(member, toss, monkeypatch, name, value):
    _, _, _, client = member
    monkeypatch.setenv(name, value)
    assert client.get("/api/auth/me").json()["subscription_krw"] is None
    assert client.post("/api/payments").status_code == 501


def test_payment_needs_login(member, toss):
    client = member[3]
    assert client.post("/api/payments", headers={"Cookie": ""}).status_code == 401
    assert client.post("/api/payments", headers={"Origin": "https://evil.example"}).status_code == 403


def test_withdrawn_user_is_never_charged(member, toss):
    conn, _, user, client = member
    order_id = order(client)["order_id"]
    assert client.get("/api/auth/options").json()["subscription_krw"] == 9900   # 로그인 전에도 보이는 가격
    conn.execute("UPDATE sa_users SET email=NULL, withdrawn_at=now() WHERE user_id=%s", (user,))
    assert back(client, order_id) == "failed" and toss["sent"] == []
