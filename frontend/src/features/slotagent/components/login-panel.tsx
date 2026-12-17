"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { type AuthOptions, type Me, type Provider, getAccount, logout, startLogin } from "../auth";
import { AgentList } from "./agent-list";
import { subscribe } from "../payment";

// 아래 동의 문구의 버전. 문구를 바꾸면 이 값과 서버의 SLOTAGENT_CONSENT_VERSION 을 같이 올립니다.
const CONSENT_VERSION = "draft-1";
const NAMES: Record<Provider, string> = { google: "Google", naver: "네이버", github: "GitHub" };
const ERRORS: Record<string, string> = {
  consent_required: "처음 오셨네요. 아래 개인정보 수집·이용에 동의한 뒤 다시 눌러 주세요.",
  cancelled: "로그인을 취소했어요.",
  expired: "로그인 시간이 지났어요. 다시 시도해 주세요.",
  already_linked: "이미 다른 계정에 연결됐거나, 같은 서비스의 다른 계정이 연결돼 있어요.",
  login_required: "로그인이 끝나 있었어요. 다시 로그인한 뒤 연결해 주세요.",
};

const PAYMENTS: Record<string, string> = {
  done: "구독이 시작됐어요. 테스트 결제라 실제 돈은 나가지 않았어요.",
  cancelled: "결제를 취소했어요.",
  unknown: "결제가 승인됐는지 확인하지 못했어요. 다시 결제하기 전에 관리자에게 알려 주세요.",
};

export function LoginPanel() {
  const params = useSearchParams();
  const failure = params.get("error");
  const payment = params.get("payment");
  const [account, setAccount] = useState<{ options: AuthOptions; me: Me | null } | null>(null);
  const [agreed, setAgreed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(failure ? ERRORS[failure] ?? "로그인하지 못했어요. 잠시 뒤 다시 시도해 주세요." : "");

  useEffect(() => {
    let active = true;
    getAccount().then((value) => { if (active) setAccount(value); })
      .catch(() => { if (active) setError("로그인 서버에 연결할 수 없어요."); });
    return () => { active = false; };
  }, []);

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try { await action(); } catch (err) {
      setError(err instanceof Error ? err.message : "요청을 처리하지 못했어요.");
      setBusy(false);
    }
  }

  const me = account?.me;
  const providers = account?.options.providers ?? [];
  return (
    <>
      <header className="screen-title"><h1>{me ? "내 계정" : "로그인"}</h1></header>
      {error && <p role="alert" className="banner mb-4">{error}</p>}
      {payment && <p role="status" className="banner mb-4">{PAYMENTS[payment] ?? "결제하지 못했어요. 다시 시도해 주세요."}</p>}
      {!account && !error && <p role="status" className="muted">확인하고 있어요.</p>}
      {account && !providers.length && <p className="card">이 서버는 로그인을 켜지 않았어요.</p>}

      {me && (
        <section className="card" aria-label="계정 정보">
          <dl className="friendly-facts">
            <dt>이름</dt><dd>{me.name}</dd>
            <dt>이메일</dt><dd>{me.email ?? "받지 않음"}</dd>
            <dt>요금제</dt><dd>{me.plan === "subscription"
              ? `구독${me.plan_expires_at ? ` (${new Date(me.plan_expires_at).toLocaleDateString("ko-KR")}까지)` : ""}` : "무료"}</dd>
            <dt>남은 비교</dt><dd>{me.comparisons_left === null ? "제한 없음" : `${me.comparisons_left}회`}</dd>
          </dl>
          {me.plan === "free" && me.subscription_krw !== null && (
            <div className="mt-4">
              <Button disabled={busy} onClick={() => run(async () => { await subscribe(); setBusy(false); })}>
                {me.subscription_krw.toLocaleString("ko-KR")}원으로 30일 구독하기
              </Button>
              <p className="small muted mt-2">테스트 결제예요. 실제 돈은 나가지 않고, 30일 뒤 자동으로 다시 결제되지 않아요.</p>
            </div>
          )}
          <h2 className="mt-5">연결된 로그인</h2>
          {me.plan === "free" && <p className="small muted">로그인을 하나 연결할 때마다 무료 비교가 1회 늘어나요.</p>}
          <ul>
            {[...new Set([...me.providers, ...providers])].map((name) => (
              <li key={name} className="row my-2">
                <span>{NAMES[name]}</span>
                {me.providers.includes(name)
                  ? <span className="small muted ml-auto">연결됨</span>
                  : <Button size="sm" variant="outline" className="ml-auto" disabled={busy}
                      aria-label={`${NAMES[name]} 연결하기`} onClick={() => run(() => startLogin(name, { link: true }))}>연결하기</Button>}
              </li>
            ))}
          </ul>
          <Button variant="outline" className="mt-4" disabled={busy}
            onClick={() => run(async () => { await logout(); window.location.assign("/login"); })}>로그아웃</Button>
        </section>
      )}
      {me && <AgentList />}

      {account && !me && providers.length > 0 && (
        <section className="card" aria-label="로그인 방법">
          <div className="grid gap-2">
            {providers.map((name) => (
              <Button key={name} variant="outline" disabled={busy}
                onClick={() => run(() => startLogin(name, agreed ? { consent_version: CONSENT_VERSION } : {}))}>
                {NAMES[name]}로 계속하기
              </Button>
            ))}
          </div>
          <p className="small muted mt-5">처음이라면 아래에 동의해 주세요. 이미 가입했다면 바로 로그인하면 돼요.</p>
          <label className="row mt-2">
            <input type="checkbox" checked={agreed} onChange={(event) => setAgreed(event.target.checked)} />
            개인정보 수집·이용에 동의해요
          </label>
          <details className="small mt-2">
            <summary>동의 내용 보기 (초안, 팀·법률 검토 전)</summary>
            <dl className="friendly-facts mt-2">
              <dt>수집 항목</dt><dd>로그인 서비스 이름과 그 서비스의 사용자 번호, 이름, 이메일(서비스가 주는 경우)</dd>
              <dt>이용 목적</dt><dd>가입과 로그인, 내 에이전트와 실험을 다른 사용자와 구분</dd>
              <dt>보관 기간</dt><dd>확정 전</dd>
              <dt>거부할 권리</dt><dd>동의하지 않아도 되지만 가입할 수 없어요.</dd>
            </dl>
          </details>
        </section>
      )}
      <Button asChild variant="ghost"><Link href="/">SlotAgent 홈</Link></Button>
    </>
  );
}
