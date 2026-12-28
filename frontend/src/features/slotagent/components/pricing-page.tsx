"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Check } from "lucide-react";
import { getAccount, type Me } from "../auth";
import { usePageFade } from "../page-fade";
import { type AccountState } from "./account-link";
import { PublicHeader } from "./public-header";
import { ScrollTopButton } from "./scroll-top";

// 요금제 안내. 로그인 전에도 볼 수 있다. 숫자는 서버 제한(backend eng_limits.py)과 같게 둔다.
// Plus 가격은 서버가 알려 줄 때만 보여 준다. 지금은 로그인한 사용자 정보(subscription_krw)로만 내려온다.

export function PricingPage() {
  usePageFade();
  const [account, setAccount] = useState<AccountState>({ status: "checking" });
  const [price, setPrice] = useState<number | null>(null);
  useEffect(() => {
    let active = true;
    getAccount().then(({ options, me }) => {
      if (!active) return;
      setAccount(me ? { status: "in", me } : { status: options.providers.length ? "out" : "off" });
      // 서버가 로그인 전에도 가격을 알려 주면(options.subscription_krw) 그 값을 쓴다
      const offered = (options as { subscription_krw?: unknown }).subscription_krw;
      setPrice(me?.subscription_krw ?? (typeof offered === "number" ? offered : null));
    }).catch(() => { if (active) setAccount({ status: "out" }); });
    return () => { active = false; };
  }, []);

  const me: Me | null = account.status === "in" ? account.me : null;
  const plus = me?.plan === "subscription";
  // 로그인 여부를 확인하는 동안에는 가격·버튼을 그리지 않는다. 비로그인용 버튼과 "가격 준비 중"이 잠깐 보였다가 바뀌지 않게
  const checking = account.status === "checking";
  // 확인하는 동안에는 빈칸 대신 가격·버튼 모양의 자리만 보여 준다(같은 높이라 확인 뒤 화면이 밀리지 않는다)
  const wait = (shape: "price" | "button") => <span className={`hm-skel ${shape}`} aria-hidden="true" />;
  const priceText = checking ? wait("price") : price === null ? "가격 준비 중" : `${price.toLocaleString("ko-KR")}원`;
  // 로그인 전이면 로그인부터, 로그인했으면 결제 페이지로
  const freeAction = checking ? wait("button") : account.status === "off" ? <Link className="hm-btn quiet" href="/?view=test">예시로 비교해 보기</Link>
    : me ? (plus ? null : <span className="hm-plan-now">현재 사용 중인 요금제</span>)
    : <Link className="hm-btn quiet" href="/login">무료로 시작하기</Link>;
  const plusAction = checking ? wait("button") : account.status === "off" ? null
    : plus ? <span className="hm-plan-now">현재 사용 중인 요금제</span>
    : price === null ? null // 가격이 정해지기 전에는 시작 버튼을 두지 않는다. 아래 "가격은 정해지면 알려 드립니다"만 보인다
    : <Link className="hm-btn" href={me ? "/checkout" : "/login"}>{me ? "Plus로 업그레이드" : "Plus 시작하기"}</Link>;

  return <>
    <PublicHeader account={account} here="pricing" />
    <main className="hm-pricing">
      <div className="hm-pricing-title">
        <h1>첫 평가는 무료입니다</h1>
        <p>무료로 먼저 평가해 보고, 팀에서 계속 쓸 때 Plus로 넘어오십시오.</p>
      </div>

      <div className="hm-plans">
        <section className={`hm-plan ${me && !plus ? "now" : ""}`} aria-labelledby="plan-free">
          <h2 id="plan-free">Free</h2>
          <p className="hm-plan-for">내 에이전트를 평가해 보는 분</p>
          <p className="hm-plan-price">0원</p>
          <ul>
            <li><Check size={18} aria-hidden="true" /><span><b>무료 비교 최대 3회</b><small className="hm-plan-sub">연결한 로그인 서비스마다 1회씩이라, 하나만 연결하면 1회입니다.</small></span></li>
            <li><Check size={18} aria-hidden="true" /><span>에이전트 <b>3개</b>까지 등록</span></li>
            <li><Check size={18} aria-hidden="true" /><span>비교 결과·리포트 <b>최초 최종 분석 후 7일</b> 조회</span></li>
            <li><Check size={18} aria-hidden="true" /><span>설정 파일을 올려 연결</span></li>
          </ul>
          {freeAction}
        </section>
        <section className={`hm-plan plus ${plus ? "now" : ""} ${price === null && !checking ? "tbd" : ""}`} aria-labelledby="plan-plus">
          <h2 id="plan-plus">Plus</h2>
          <p className="hm-plan-for">다른 에이전트와도 견줘 보는 팀</p>
          <p className={`hm-plan-price ${price === null && !checking ? "tbd" : ""}`} aria-busy={checking || undefined}>{priceText}{price !== null && <small> / 30일</small>}</p>
          <ul>
            <li><Check size={18} aria-hidden="true" /><span><b>Free 기능 전부</b> + 내 에이전트 평가 <b>제한 없음</b></span></li>
            <li><Check size={18} aria-hidden="true" /><span><b>다른 에이전트와 비교</b> (내 다른 에이전트·다른 사용자의 에이전트·외부 CLI 에이전트)</span></li>
            <li><Check size={18} aria-hidden="true" /><span>에이전트 <b>제한 없이</b> 등록</span></li>
            <li><Check size={18} aria-hidden="true" /><span>구독 중 과거 비교 결과·리포트 <b>기간 제한 없이</b> 조회</span></li>
            <li><Check size={18} aria-hidden="true" /><span>Free 연결 방식 + <b>Runner</b></span></li>
          </ul>
          {plusAction}
          {price === null && !checking && account.status !== "off" && <p className="hm-plan-note">가격은 정해지면 알려 드립니다.</p>}
        </section>
      </div>
      <p className="hm-plan-consent">평가와 비교는 요금제와 상관없이 <b>개인정보 수집·이용에 동의한 계정</b>에서만 쓸 수 있습니다. 가입할 때 한 번만 물어봅니다.</p>

    </main>
    <ScrollTopButton guest />
  </>;
}
