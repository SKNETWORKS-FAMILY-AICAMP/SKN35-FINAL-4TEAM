"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { getAccount, startLogin, type Me, type Provider } from "../auth";
import { ProviderLogo } from "./provider-logo";
import { WithdrawConfirm } from "./withdraw-confirm";

const PROVIDER_NAMES: Record<Provider, string> = { google: "Google", naver: "NAVER", github: "GitHub" };
export type Preference = "cost" | "speed" | "none";

/** 설정 화면. 다른 곳에서 할 수 없는 것만 둔다: 계정 정보·로그인 연결·하루 사용 횟수·회원 탈퇴.
 *  테마(머리글 버튼)·로그아웃(프로필 메뉴)·기준 선택(비교 설정 단계)·기록 삭제(비교 기록 화면)는 각자 자리에서 한다. */
export function AccountSettings({ me, dailyCalls, onDailyCalls }: { me: Me; dailyCalls: number; onDailyCalls: (value: number) => void }) {
  return <div className="settings-stack">
    <AccountCard me={me} />
    <section className="card settings-card settings-calls" aria-label="비용 계산 기준">
      <div className="settings-row">
        <div><b><label htmlFor="daily-calls">하루 사용 횟수</label></b><p className="small muted">1~100,000회 · 새 비교 결과의 한 달 예상 비용을 이 값으로 계산합니다. 기존 기록은 당시 기준을 유지합니다.</p></div>
        <div className="settings-control">
          <input id="daily-calls" className="settings-number" type="number" min={1} max={100000} value={dailyCalls}
            onChange={(e) => { const n = Number(e.target.value); if (Number.isInteger(n) && n >= 1 && n <= 100000) onDailyCalls(n); }} />
          <span className="muted">회 / 일</span>
        </div>
      </div>
    </section>
    <div className="settings-foot">
      <div><b>회원 탈퇴</b><p className="small muted">진행 중인 비교가 있으면 멈추거나 끝난 뒤에 탈퇴할 수 있습니다.</p></div>
      <WithdrawConfirm subscribed={me.plan === "subscription"} />
    </div>
  </div>;
}

/** 계정 카드: 이름·이메일 → 요금제 → 연결된 로그인. */
function AccountCard({ me }: { me: Me }) {
  const [offered, setOffered] = useState<Provider[]>([]); // 이 서버에서 켜 둔 로그인 서비스
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => { getAccount().then(({ options }) => setOffered(options.providers)).catch(() => undefined); }, []);
  async function link(name: Provider) {
    setBusy(true); setError("");
    try { await startLogin(name, { link: true }); } catch (err) { setError(err instanceof Error ? err.message : "연결하지 못했습니다. 잠시 뒤 다시 시도해 주십시오."); setBusy(false); }
  }
  const plus = me.plan === "subscription";
  const expires = me.plan_expires_at ? `${new Date(me.plan_expires_at).toLocaleDateString("ko-KR")}까지` : "";
  return <section className="card settings-card account-card" id="settings-account" aria-labelledby="settings-account-title">
    <h2 id="settings-account-title">{me.name}</h2>
    <p className="small muted account-email">{me.email ?? "로그인 서비스가 이메일을 알려 주지 않았습니다"}</p>
    <div className="account-plan">
      <div>
        <b>{plus ? "Plus" : "Free"}</b>
        <span className="small muted">{[plus && expires, me.comparisons_left === null ? "비교 제한 없음" : `남은 비교 ${me.comparisons_left}회`].filter(Boolean).join(" · ")}</span>
      </div>
      <div className="account-plan-actions">
        <Button asChild size="sm" variant="outline"><Link href="/pricing">요금제 보기</Link></Button>
        {!plus && me.subscription_krw !== null && <Button asChild size="sm"><Link href="/checkout">Plus로 업그레이드</Link></Button>}
      </div>
    </div>
    {plus && <p className="small muted account-plan-note">자동으로 다시 결제되지 않아서 해지할 필요가 없습니다.{"\n"}{me.plan_expires_at ? "이 날짜가 지나면" : "이용 기간이 끝나면"} Free로 돌아갑니다.</p>}
    <h3>연결된 로그인</h3>
    {me.plan === "free" && <p className="small muted">로그인 서비스를 연결할 때마다 무료 비교가 1회 늘어납니다(최대 3회).</p>}
    <ul className="account-links">
      {[...new Set([...me.providers, ...offered])].map((name) => <li key={name}>
        <span className="hm-linked"><ProviderLogo name={name} />{PROVIDER_NAMES[name]}</span>
        {me.providers.includes(name)
          ? <span className="small muted">연결됨</span>
          : <Button size="sm" variant="outline" disabled={busy} aria-label={`${PROVIDER_NAMES[name]} 연결하기`} onClick={() => link(name)}>연결하기</Button>}
      </li>)}
    </ul>
    {error && <p role="alert" className="small confirm-error">{error}</p>}
  </section>;
}
