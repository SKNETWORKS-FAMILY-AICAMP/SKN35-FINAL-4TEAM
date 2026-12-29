// ① 구독 테스트 결제 (backend api/eng_payments.py). 카드 정보는 토스페이먼츠 결제창에서만 받습니다.
type Order = { client_key: string; order_id: string; order_name: string; amount_krw: number; success_url: string; fail_url: string };
type Toss = { (clientKey: string): { payment(options: { customerKey: string }): { requestPayment(request: object): Promise<void> } }; ANONYMOUS: string };
declare global { interface Window { TossPayments?: Toss } }

function loadToss() {
  return new Promise<Toss>((resolve, reject) => {
    if (window.TossPayments) return resolve(window.TossPayments);
    const script = document.createElement("script");
    script.src = "https://js.tosspayments.com/v2/standard";
    const failed = () => { script.remove(); reject(new Error("결제창을 불러오지 못했습니다. 잠시 뒤 다시 시도해 주십시오.")); };
    script.onload = () => (window.TossPayments ? resolve(window.TossPayments) : failed());
    script.onerror = failed;
    document.head.append(script);
  });
}

/** 결제창을 엽니다. 결제가 끝나면 서버를 거쳐 /checkout?payment=<결과> 로 돌아옵니다. */
export async function subscribe() {
  const toss = await loadToss();
  const res = await fetch("/api/payments", { method: "POST" });
  const order = await res.json().catch(() => null) as (Order & { message?: string }) | null;
  if (!res.ok || !order) throw new Error(order?.message ?? `요청 실패 (${res.status})`);
  await toss(order.client_key).payment({ customerKey: toss.ANONYMOUS }).requestPayment({
    method: "CARD",
    amount: { currency: "KRW", value: order.amount_krw },
    orderId: order.order_id,
    orderName: order.order_name,
    successUrl: order.success_url,
    failUrl: order.fail_url,
  });
}
