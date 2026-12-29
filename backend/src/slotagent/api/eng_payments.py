"""① 구독 테스트 결제 (토스페이먼츠 결제창, 한 번 결제에 30일). 카드 정보는 결제창에서만 받습니다.

POST /api/payments           주문 저장 → 결제창을 여는 값. 화면이 결제창을 띄움
GET  /api/payments/success   결제창이 돌려보내는 곳. 금액을 확인하고 승인한 뒤 화면 /checkout?payment=<결과> 로
GET  /api/payments/fail      취소·실패로 돌아오는 곳

테스트 키(test_ck_·test_sk_)만 받습니다. 실제 결제를 열려면 자동결제·환불·승인 결과 재확인이 먼저 필요합니다.
결제창을 다녀오는 사이 로그인이 끝나도 되게, 사용자는 세션이 아니라 주문번호로 찾습니다 (혜택은 주문한 사람에게만 감).
"""

from __future__ import annotations

import logging
import os
import secrets

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse

from slotagent.common import session

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/payments")
CONFIRM = "https://api.tosspayments.com/v1/payments/confirm"
DAYS = 30
TRIES = 3


def _keys() -> tuple[str, str] | None:
    client, secret = (os.environ.get(f"SLOTAGENT_TOSS_{part}_KEY", "").strip() for part in ("CLIENT", "SECRET"))
    return (client, secret) if client.startswith("test_ck_") and secret.startswith("test_sk_") else None


def price() -> int | None:
    """구독 가격(원). 로그인·가격·테스트 키 중 하나라도 없으면 None = 결제를 켜지 않은 서버."""
    won = os.environ.get("SLOTAGENT_SUBSCRIPTION_KRW", "").strip()
    return int(won) if session.public_url() and _keys() and won.isascii() and won.isdigit() and int(won) > 0 else None


def _http() -> httpx.Client:
    return httpx.Client(timeout=30)


def _back(result: str) -> RedirectResponse:
    return RedirectResponse(f"{session.public_url()}/checkout?payment={result}", 303, headers={"Cache-Control": "no-store"})


def _confirm(payment_key: str, order_id: str, amount: int) -> str:
    """done 승인 / failed 거절 / unknown 승인됐는지 모름. 같은 멱등 키라 다시 보내도 두 번 결제되지 않음."""
    with _http() as http:
        for _ in range(TRIES):
            try:
                answer = http.post(CONFIRM, auth=(_keys()[1], ""), headers={"Idempotency-Key": order_id},
                                   json={"paymentKey": payment_key, "orderId": order_id, "amount": amount})
                if answer.status_code == 200:
                    data = answer.json()
                    same = (data["status"], data["orderId"], data["totalAmount"]) == ("DONE", order_id, amount)
                    return "done" if same else "unknown"
                if answer.status_code < 500 and answer.status_code not in (409, 429):
                    log.warning("결제 승인 거절: %s", answer.status_code)
                    return "failed"
            except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                log.warning("결제 승인 응답 오류: %s", type(exc).__name__)
    return "unknown"


@router.post("")
def create_route(request: Request):
    user, amount = session.user_id() if session.public_url() else None, price()
    if user is None or amount is None:
        raise NotImplementedError("결제 설정이 없습니다.")
    order_id = secrets.token_hex(24)
    with request.app.state.connect() as conn:
        conn.execute("INSERT INTO sa_payments(user_id, order_id, amount_krw) VALUES (%s,%s,%s)", (user, order_id, amount))
    public = session.public_url()
    return JSONResponse({"client_key": _keys()[0], "order_id": order_id, "order_name": f"SlotAgent 구독 {DAYS}일",
                         "amount_krw": amount, "success_url": f"{public}/api/payments/success",
                         "fail_url": f"{public}/api/payments/fail"}, headers={"Cache-Control": "no-store"})


@router.get("/success")
def success_route(request: Request, orderId: str = "", paymentKey: str = "", amount: str = ""):  # noqa: N803 (토스가 정한 이름)
    if price() is None:
        raise NotImplementedError("결제 설정이 없습니다.")
    with request.app.state.connect() as conn:
        row = conn.execute("""SELECT amount_krw, status, user_id FROM sa_payments JOIN sa_users USING (user_id)
                               WHERE order_id=%s AND withdrawn_at IS NULL""", (orderId,)).fetchone()
        if row is None or not paymentKey or len(paymentKey) > 200 or amount != str(row[0]):
            return _back("failed")
        if row[1] == "paid":   # 새로고침
            return _back("done")
        result = _confirm(paymentKey, orderId, row[0])
        # shortcut: unknown 은 ready 로 남기고 자동으로 다시 확인하지 않음, 실제 결제를 열기 전에 결제 조회·웹훅 추가
        if result == "failed":
            conn.execute("UPDATE sa_payments SET status='failed' WHERE order_id=%s AND status='ready'", (orderId,))
        if result == "done":
            with conn.transaction():
                # 돌아온 요청이 겹쳐도 paid 로 바꾼 하나만 기간을 늘림
                if conn.execute("""UPDATE sa_payments SET status='paid', paid_at=now(), payment_key=%s
                                    WHERE order_id=%s AND status<>'paid'""", (paymentKey, orderId)).rowcount:
                    conn.execute("""UPDATE sa_users SET plan='subscription',
                                           plan_expires_at=greatest(plan_expires_at, now()) + make_interval(days => %s)
                                     WHERE user_id=%s""", (DAYS, row[2]))
    return _back(result)


@router.get("/fail")
def fail_route(request: Request, code: str = "", orderId: str = ""):  # noqa: N803
    with request.app.state.connect() as conn:
        conn.execute("UPDATE sa_payments SET status='failed' WHERE order_id=%s AND status='ready'", (orderId,))
    return _back("cancelled" if code == "PAY_PROCESS_CANCELED" else "failed")
