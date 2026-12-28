"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { Check, CircleCheck } from "lucide-react";
import { getAccount, type Me } from "../auth";
import { usePageFade } from "../page-fade";
import { subscribe } from "../payment";
import { type AccountState } from "./account-link";
import { PolicyLink } from "./policy-dialogs";
import { PublicHeader } from "./public-header";

// Plus 결제 페이지. 요금제 화면의 '업그레이드'와 앱 안의 Plus 안내가 이리로 온다.
// 결제창(토스페이먼츠)을 다녀오면 서버가 /login?payment=<결과> 로 보내고, 로그인 화면이 이 페이지로 다시 넘긴다(app/login/page.tsx).
// 기능 목록은 pricing-page.tsx 의 Plus 카드와 같게 둔다.

const RESULTS: Record<string, string> = {
  cancelled: "결제를 취소했습니다. 다시 하려면 아래에서 결제해 주십시오.",
  unknown: "결제가 승인됐는지 확인하지 못했습니다. 잠시 뒤 이 페이지를 새로 고쳐 요금제가 Plus로 바뀌었는지 먼저 확인해 주십시오. 바뀌었다면 다시 결제하지 않아도 됩니다.",
};
const FEATURES = [
  <><b>Free 기능 전부</b> + 내 에이전트 평가 <b>제한 없음</b></>,
  <><b>다른 에이전트와 비교</b> (내 다른 에이전트·다른 사용자의 에이전트·외부 CLI 에이전트)</>,
  <>에이전트 <b>제한 없이</b> 등록</>,
  <>구독 중 과거 비교 결과·리포트 <b>기간 제한 없이</b> 조회</>,
  <>Free 연결 방식 + <b>Runner</b></>,
];
const day = (iso: string) => new Date(iso).toLocaleDateString("ko-KR");

export function CheckoutPage() {
  usePageFade();
  const result = useSearchParams().get("payment");
  const [account, setAccount] = useState<AccountState>({ status: "checking" });
  const [agreed, setAgreed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    getAccount().then(({ options, me }) => { if (active) setAccount(me ? { status: "in", me } : { status: options.providers.length ? "out" : "off" }); })
      .catch(() => { if (active) setAccount({ status: "out" }); });
    return () => { active = false; };
  }, []);

  async function pay() {
    setBusy(true); setError("");
    // 결제창으로 넘어가면 이 페이지를 떠난다. 창을 닫거나 실패하면 버튼을 다시 연다
    try { await subscribe(); } catch (err) { setError(err instanceof Error ? err.message : "결제창을 열지 못했습니다. 잠시 뒤 다시 시도해 주십시오."); }
    setBusy(false);
  }

  const me: Me | null = account.status === "in" ? account.me : null;
  const done = result === "done" || (me?.plan === "subscription" && result !== null);
  const failed = result !== null && !done ? RESULTS[result] ?? "결제하지 못했습니다. 다시 시도해 주십시오." : "";

  let body: ReactNode;
  if (account.status === "checking") {
    body = <div role="status" className="hm-plan hm-checkout-card"><span className="sr-only">불러오는 중…</span>
      <span className="hm-skel price" aria-hidden="true" /><span className="hm-skel button" aria-hidden="true" /></div>;
  } else if (account.status === "off") {
    body = <Notice title="지금은 결제를 쓰지 않는 환경입니다">로그인 없이 예시 비교는 해 볼 수 있습니다.<Link className="hm-btn quiet" href="/?view=test">예시로 비교해 보기</Link></Notice>;
  } else if (!me) {
    body = <Notice title="로그인하고 결제해 주십시오">Plus는 계정에 붙는 요금제라 로그인한 뒤에 결제할 수 있습니다. 계정이 없다면 로그인과 함께 가입됩니다.<Link className="hm-btn" href="/login">로그인하기</Link></Notice>;
  } else if (me.plan === "subscription") {
    body = <Notice ok={done} title={done ? "Plus 구독이 시작되었습니다" : "이미 Plus를 쓰고 있습니다"}>
      {me.plan_expires_at ? `${day(me.plan_expires_at)}까지 이용할 수 있습니다.` : "이용 기간 동안 Plus 기능을 쓸 수 있습니다."} 자동으로 다시 결제되지 않아서 해지할 필요가 없습니다.
      {done && " 테스트 결제라 실제 돈은 나가지 않았습니다."}
      <Link className="hm-btn" href="/">SlotAgent로 돌아가기</Link>
    </Notice>;
  } else if (me.subscription_krw === null) {
    body = <Notice title="아직 결제를 받지 않습니다">Plus 가격이 정해지면 이 페이지에서 바로 결제할 수 있습니다.<Link className="hm-btn quiet" href="/pricing">요금제 보기</Link></Notice>;
  } else {
    const price = me.subscription_krw.toLocaleString("ko-KR");
    body = <section className="hm-plan plus hm-checkout-card" aria-labelledby="checkout-item">
      <h2 id="checkout-item">Plus 30일 이용권</h2>
      <p className="hm-plan-for">{me.name} · {me.email ?? "이메일 없음"}</p>
      <ul>{FEATURES.map((text, i) => <li key={i}><Check size={18} aria-hidden="true" /><span>{text}</span></li>)}</ul>
      <dl className="hm-checkout-sum">
        <dt>이용 기간</dt><dd>결제한 날부터 30일</dd>
        <dt>다음 결제</dt><dd>없음 · 자동으로 다시 결제되지 않습니다</dd>
        <dt>결제 수단</dt><dd>카드 (토스페이먼츠 결제창)</dd>
        <dt className="total">결제 금액</dt><dd className="total">{price}원</dd>
      </dl>
      <label className="hm-checkout-agree">
        <input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} />
        <span>주문 내용을 확인했고 결제에 동의합니다.</span>
      </label>
      <div className="hm-checkout-policy">결제하면 <PolicyLink id="terms" /> 제4조(요금제)가 적용됩니다.</div>
      {error && <p role="alert" className="banner mt-3">{error}</p>}
      <button type="button" className="hm-btn" disabled={!agreed || busy} onClick={pay}>{busy ? "결제창 여는 중…" : `${price}원 결제하기`}</button>
      <p className="hm-plan-note">테스트 결제입니다. 실제 돈은 나가지 않습니다. 카드 정보는 토스페이먼츠 결제창에서만 입력하고 SlotAgent는 받지 않습니다.</p>
    </section>;
  }

  return <>
    <PublicHeader account={account} here="pricing" />
    <main className="hm-pricing hm-checkout">
      <div className="hm-pricing-title">
        <h1>Plus 결제</h1>
        <p>30일 동안 다른 에이전트와의 비교까지 모두 쓸 수 있습니다.</p>
      </div>
      {failed && <p role="status" className={`banner mb-4 ${result === "cancelled" ? "calm" : ""}`}>{failed}</p>}
      {body}
      {me?.plan !== "subscription" && account.status !== "checking" && <p className="hm-plan-consent"><Link className="underline" href="/pricing">Free와 Plus 비교해 보기</Link></p>}
    </main>
  </>;
}

function Notice({ title, ok = false, children }: { title: string; ok?: boolean; children: ReactNode }) {
  return <section className="hm-plan hm-checkout-card hm-checkout-notice" aria-labelledby="checkout-notice">
    {ok && <CircleCheck size={32} aria-hidden="true" className="hm-checkout-ok" />}
    <h2 id="checkout-notice">{title}</h2>
    <div className="hm-checkout-text">{children}</div>
  </section>;
}
