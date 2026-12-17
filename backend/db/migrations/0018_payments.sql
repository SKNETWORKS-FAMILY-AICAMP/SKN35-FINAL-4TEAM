-- 구독 테스트 결제 기록 (① 초안 12/17, 팀 확인 전). 카드 정보는 받지도 저장하지도 않음.

CREATE TABLE sa_payments (
  payment_id  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id     bigint NOT NULL REFERENCES sa_users(user_id),
  order_id    text NOT NULL UNIQUE,
  amount_krw  int NOT NULL CHECK (amount_krw > 0),
  status      text NOT NULL DEFAULT 'ready' CHECK (status IN ('ready', 'paid', 'failed')),
  payment_key text UNIQUE,
  created_at  timestamptz NOT NULL DEFAULT now(),
  paid_at     timestamptz,
  CONSTRAINT sa_payments_paid CHECK ((status = 'paid') = (paid_at IS NOT NULL) AND (status <> 'paid' OR payment_key IS NOT NULL))
);
COMMENT ON TABLE sa_payments IS '구독 결제 주문. 지금은 토스페이먼츠 테스트 키로만 (실제 돈 안 나감)';
COMMENT ON COLUMN sa_payments.order_id IS '우리가 만든 주문번호 (짐작할 수 없는 난수)';
COMMENT ON COLUMN sa_payments.amount_krw IS '주문할 때의 구독 가격. 결제창에서 돌아온 금액이 이 값과 다르면 승인하지 않음';
COMMENT ON COLUMN sa_payments.payment_key IS '토스페이먼츠 결제 키. 조회·취소에 씀';
