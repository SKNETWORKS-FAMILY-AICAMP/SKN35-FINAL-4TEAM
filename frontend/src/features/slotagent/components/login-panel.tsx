"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { CircleCheck, ChevronRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import { type AuthOptions, type Me, type Provider, getAccount, startLogin } from "../auth";
import { AgentList } from "./agent-list";
import { LogoutConfirm } from "./logout-confirm";
import { ProviderLogo } from "./provider-logo";
import { subscribe } from "../payment";
import { readDemo } from "../storage";

// 아래 동의 문구의 버전. 문구를 바꾸면 이 값과 서버의 SLOTAGENT_CONSENT_VERSION 을 같이 올립니다.
// 서버 버전과 다르면 화면의 문구가 서버가 요구하는 문서가 아니므로, 동의를 받지 않고 기존 계정 로그인만 열어 둡니다.
const CONSENT_VERSION = "draft-1";
const NAMES: Record<Provider, string> = { google: "Google", naver: "네이버", github: "GitHub" };
const ERRORS: Record<string, string> = {
  consent_required: "가입하려면 개인정보 수집·이용에 동의해야 해요. 아래에서 동의한 뒤 다시 눌러 주세요.",
  cancelled: "로그인을 취소했어요. 다시 하려면 아래에서 골라 주세요.",
  expired: "로그인 시간이 지났어요. 다시 시도해 주세요.",
  already_linked: "이 로그인은 이미 다른 SlotAgent 계정에 연결돼 있거나, 이 계정에 같은 서비스의 다른 로그인이 붙어 있어요. 아래 연결된 로그인을 확인하고 다른 로그인을 골라 주세요.",
  login_required: "로그인이 끝나 있었어요. 다시 로그인한 뒤 연결해 주세요.",
};

const PAYMENTS: Record<string, string> = {
  done: "구독이 시작됐어요. 테스트 결제라 실제 돈은 나가지 않았어요.",
  cancelled: "결제를 취소했어요.",
  unknown: "결제가 승인됐는지 확인하지 못했어요. 잠시 뒤 이 페이지를 새로 고쳐 요금제가 구독으로 바뀌었는지 먼저 확인해 주세요. 바뀌었다면 다시 결제하지 않아도 돼요.",
};

// 서버 문구는 개발자용(합니다체)이라 그대로 보여 주지 않는다.
const friendly = (message: string) => /니다\.?$/.test(message.trim()) ? "요청을 처리하지 못했어요. 잠시 뒤 다시 시도해 주세요." : message;
const paymentTone = (result: string) => result === "done" ? "ok" : result === "cancelled" ? "calm" : "";

export function LoginPanel() {
  const params = useSearchParams();
  const failure = params.get("error");
  const payment = params.get("payment");
  const [account, setAccount] = useState<{ options: AuthOptions; me: Me | null } | null>(null);
  const [agreed, setAgreed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [down, setDown] = useState(false);
  const [asked, setAsked] = useState(false); // 동의하지 않고 로그인 버튼을 눌렀다
  const [pending, setPending] = useState<string | null>(null); // 지금 이동 중인 버튼
  const [error, setError] = useState(failure ? ERRORS[failure] ?? "로그인하지 못했어요. 잠시 뒤 다시 시도해 주세요." : "");

  useEffect(() => { document.documentElement.dataset.theme = readDemo()?.theme ?? "light"; }, []); // 홈에서 고른 테마
  useEffect(() => {
    let active = true;
    getAccount().then((value) => { if (active) setAccount(value); })
      .catch(() => { if (active) { setDown(true); setError("로그인 서버에 연결할 수 없어요. 잠시 뒤 다시 시도해 주세요."); } });
    return () => { active = false; };
  }, []);

  const consent = useRef<HTMLInputElement>(null);
  const terms = useRef<HTMLDialogElement>(null);
  const signedOut = account !== null && !account.me;
  const consentNeeded = (failure === "consent_required" || asked) && !agreed;
  const serverVersion = account?.options.consent_version ?? null;
  const stale = serverVersion !== null && serverVersion !== CONSENT_VERSION; // 화면의 동의 문구가 서버 문서와 다르다
  useEffect(() => { if (signedOut && failure === "consent_required") consent.current?.focus(); }, [signedOut, failure]);

  /** 처음 온 사람이 소셜 로그인을 한 바퀴 돌고서야 동의하라는 말을 듣지 않도록, 누르기 전에 동의를 받는다. */
  function signIn(name: Provider) {
    if (stale) { run(() => startLogin(name, {}), name); return; }
    if (!agreed) { setAsked(true); setError(""); consent.current?.focus(); return; }
    run(async () => {
      try { await startLogin(name, { consent_version: CONSENT_VERSION }); } catch (err) {
        // 서버의 동의 문서가 그사이 바뀌었으면, 동의를 거두고 기존 계정 로그인만 남긴다.
        const latest = await getAccount().catch(() => null);
        if (latest && latest.options.consent_version !== CONSENT_VERSION) {
          setAgreed(false); setAccount(latest);
          throw new Error("동의 문서가 새로 바뀌었어요. 이미 가입한 계정이면 그대로 로그인할 수 있어요.");
        }
        throw err;
      }
    }, name);
  }

  async function run(action: () => Promise<unknown>, key: string | null = null) {
    setBusy(true);
    setPending(key);
    setError("");
    try { await action(); } catch (err) {
      setError(friendly(err instanceof Error ? err.message : "요청을 처리하지 못했어요."));
      setBusy(false);
      setPending(null);
      // 눌렀던 버튼이 다시 켜지기 전이라 초점이 사라지지 않게 오류 문구로 옮긴다
      requestAnimationFrame(() => document.getElementById("login-error")?.focus());
    }
  }
  useEffect(() => { document.title = account?.me ? "내 계정 · SlotAgent" : "로그인 · SlotAgent"; }, [account]);

  const me = account?.me;
  const providers = account?.options.providers ?? [];
  const off = account !== null && !providers.length;
  const linkFailed = failure === "login_required" && !!me; // 로그인한 채로 연결하다 시간이 지났다
  return (
    <>
      <header className="hm-bar"><Link href="/" className="hm-brand"><span className="slot-logo" />SlotAgent</Link></header>
      <div className="hm-auth-body">
      <div className="hm-auth-title">
        <h1>{me ? "내 계정" : "로그인"}</h1>
        <p>{me ? "요금제와 연결된 로그인, 등록한 에이전트를 관리해요." : off ? "지금은 로그인을 쓰지 않는 환경이에요. 로그인 없이도 예시 비교는 해 볼 수 있어요." : "내 에이전트와 실험을 내 계정에 따로 보관해요. 처음 오셨어도 같은 버튼으로 가입해요."}</p>
      </div>
      <div className="hm-auth-panel">
      {error && <div id="login-error" role="alert" tabIndex={-1} className={`banner mb-4 ${failure === "cancelled" ? "calm" : ""}`}>{linkFailed && error === ERRORS.login_required ? "연결 요청 시간이 지났어요. 아래에서 다시 연결해 주세요." : error}{down && <Button variant="outline" onClick={() => window.location.reload()}>다시 시도하기</Button>}</div>}
      {payment && <p role="status" className={`banner mb-4 ${paymentTone(payment)}`}>{payment === "done" && <CircleCheck size={18} aria-hidden="true" />}{PAYMENTS[payment] ?? "결제하지 못했어요. 다시 시도해 주세요."}</p>}
      {!account && !error && <p role="status" className="muted">확인하고 있어요.</p>}
      {off && <section className="card" aria-label="로그인 없이 쓰기"><p>로그인 없이 예시 에이전트로 비교 흐름과 결과를 볼 수 있어요.</p><Link href="/?view=test" className="hm-auth-demo">로그인 없이 예시로 비교해 보기</Link></section>}
      {down && <Link href="/?view=test" className="hm-auth-demo">로그인 없이 예시로 비교해 보기</Link>}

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
          <div className="hm-auth-foot"><LogoutConfirm next="/login" /></div>
        </section>
      )}
      {me && <AgentList />}

      {account && !me && providers.length > 0 && (
        <section className="card" aria-label="로그인 방법">
          <div className="hm-consent">
            {stale ? <p className="small muted">새 개인정보 수집·이용 동의 문서를 준비하고 있어요. 지금은 이미 가입한 계정으로만 로그인할 수 있어요.</p> : <>
            <p className="small muted">로그인하려면 동의가 필요해요. 이미 가입했다면 동의 기록이 새로 남지 않아요.</p>
            <div className={`hm-consent-row mt-2 ${consentNeeded ? "needed" : ""}`}>
              <label>
                <input ref={consent} type="checkbox" aria-invalid={consentNeeded || undefined} aria-describedby={consentNeeded ? (asked ? "consent-ask" : "login-error") : undefined} checked={agreed} onChange={(event) => { setAgreed(event.target.checked); if (event.target.checked) setAsked(false); }} />
                <span>개인정보 수집·이용 동의 (필수)</span>
              </label>
              <button type="button" className="hm-consent-more" aria-label="동의 내용 보기" aria-haspopup="dialog" onClick={() => terms.current?.showModal()}>
                내용 보기<ChevronRight size={18} aria-hidden="true" />
              </button>
            </div>
            <p className="hm-consent-sum">로그인 서비스 번호, 이름, 이메일을 가입과 로그인에만 써요. 동의 문구는 검토 전 초안이고 보관 기간은 아직 정하지 않았어요.</p>
            {asked && !agreed && <p id="consent-ask" role="alert" className="hm-consent-ask">먼저 동의해 주세요. 동의하면 바로 이어서 로그인할 수 있어요.</p>}
            </>}
            <dialog ref={terms} className="confirm-dialog" aria-labelledby="terms-title" onClick={(e) => { if (e.target === e.currentTarget) terms.current?.close(); }}>
              <h2 id="terms-title">개인정보 수집·이용 동의</h2>
              <p className="small">초안이에요. 팀·법률 검토 전이라 내용이 바뀔 수 있어요. 문서 버전 {CONSENT_VERSION}</p>
              <dl className="friendly-facts mt-4">
                <dt>수집 항목</dt><dd>로그인 서비스 이름과 그 서비스의 사용자 번호, 이름, 이메일(서비스가 주는 경우)</dd>
                <dt>이용 목적</dt><dd>가입과 로그인, 내 에이전트와 실험을 다른 사용자와 구분</dd>
                <dt>보관 기간</dt><dd>확정 전</dd>
                <dt>거부할 권리</dt><dd>동의하지 않아도 되지만 가입할 수 없어요.</dd>
              </dl>
              <div className="confirm-actions">
                <Button variant="outline" autoFocus onClick={() => terms.current?.close()}>닫기</Button>
                <Button onClick={() => { setAgreed(true); terms.current?.close(); consent.current?.focus(); }}>동의하기</Button>
              </div>
            </dialog>
          </div>
          <div className="hm-providers">
            {providers.map((name) => (
              <Button key={name} variant="outline" disabled={busy && pending !== name} aria-disabled={pending === name || undefined} aria-busy={pending === name || undefined}
                onClick={() => { if (!busy) signIn(name); }}>
                <ProviderLogo name={name} /><span>{pending === name ? `${NAMES[name]}로 이동하는 중…` : `${NAMES[name]}로 계속하기`}</span>
              </Button>
            ))}
          </div>
          <Link href="/?view=test" className="hm-auth-demo">로그인 없이 예시로 비교해 보기</Link>
        </section>
      )}
      </div>
      </div>
    </>
  );
}
