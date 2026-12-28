"use client";

import { usePageFade } from "@/features/slotagent/page-fade";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { ArrowLeft, CircleCheck, Moon, Sun } from "lucide-react";
import { Button } from "@/components/ui/button";
import { type AuthOptions, type Me, type PendingSignup, type Provider, SignupExpired, cancelSignup, finishSignup, getAccount, getSignup, startLogin } from "../auth";
import { AgentList } from "./agent-list";
import { LoginMark, LoginOrbits } from "./login-orbits";
import { LogoutConfirm } from "./logout-confirm";
import { ProviderLogo } from "./provider-logo";
import { subscribe } from "../payment";
import { readDemo, saveDemo } from "../storage";

// 아래 동의 문구의 버전. 문구를 바꾸면 이 값과 서버의 SLOTAGENT_CONSENT_VERSION 을 같이 올립니다.
// 서버 버전과 다르면 화면의 문구가 서버가 요구하는 문서가 아니므로, 동의를 받지 않고 기존 계정 로그인만 열어 둡니다.
const CONSENT_VERSION = "draft-2";
// 동의는 소셜 로그인을 다녀온 뒤 새 사용자에게만 묻는다. 서버가 처음 온 사람을 저장하지 않고 consent_required 로 돌려보내면
// 동의를 받고 같은 서비스로 한 번 더 다녀온다. 어느 서비스였는지는 이 탭에만 잠깐 적어 둔다.
const LAST_PROVIDER = "slotagent-login-provider";
// 운영팀이 보유 기간과 삭제 기한을 정하면 이 문구를 바꾸고 CONSENT_VERSION 과 서버 버전을 같이 올린다.
const NAMES: Record<Provider, string> = { google: "Google", naver: "NAVER", github: "GitHub" };
const ERRORS: Record<string, string> = {
  cancelled: "로그인을 취소했어요. 다시 하려면 아래에서 골라 주세요.",
  expired: "로그인 시간이 지났어요. 다시 시도해 주세요.",
  already_linked: "이 계정에는 같은 서비스의 다른 로그인이 이미 연결돼 있어요. 아래 연결된 로그인을 확인해 주세요.",
  other_account_used: "이 로그인으로 만든 다른 계정에 에이전트나 이용 기록이 있어 옮기지 못했어요. 그 계정이 필요 없다면 그 로그인으로 들어가 탈퇴한 뒤 다시 연결해 주세요. 탈퇴하면 그 계정의 기록은 다시 볼 수 없어요.",
  join_not_found: "그 로그인으로 가입한 계정이 없어요. 다른 서비스를 고르거나 새로 가입해 주세요.",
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
  usePageFade();
  const params = useSearchParams();
  const failure = params.get("error");
  const payment = params.get("payment");
  const signup = params.get("signup") === "1"; // 서버가 처음 다녀온 결과를 보관하고 돌려보냈다
  const need = params.get("need") === "1"; // 로그인이 필요한 화면에서 보내졌다. 왜 왔는지 알린다
  const [account, setAccount] = useState<{ options: AuthOptions; me: Me | null } | null>(null);
  const [busy, setBusy] = useState(false);
  const [down, setDown] = useState(false);
  const [last, setLast] = useState<Provider | null>(null); // 방금 다녀온 로그인 서비스
  const [skipped, setSkipped] = useState(false); // 가입 동의를 취소했다
  const [waiting, setWaiting] = useState<PendingSignup | null | undefined>(undefined); // 서버가 보관한 가입 대기. undefined 는 확인 중
  const [ended, setEnded] = useState(false); // 가입 대기가 없거나 시간이 지났다
  const [pending, setPending] = useState<string | null>(null); // 지금 이동 중인 버튼
  const [error, setError] = useState(failure && failure !== "consent_required" ? ERRORS[failure] ?? "로그인하지 못했어요. 잠시 뒤 다시 시도해 주세요." : "");
  useEffect(() => { const saved = sessionStorage.getItem(LAST_PROVIDER); if (saved === "google" || saved === "naver" || saved === "github") setLast(saved); }, []);

  const [theme, setTheme] = useState<"light" | "dark">("light");
  useEffect(() => { const saved = readDemo()?.theme ?? "light"; document.documentElement.dataset.theme = saved; setTheme(saved); }, []); // 홈에서 고른 테마
  function toggleTheme() {
    const next = theme === "light" ? "dark" : "light";
    document.documentElement.dataset.theme = next; setTheme(next);
    saveDemo({ ...(readDemo() ?? { agents: [], history: [], dailyCalls: 300 }), theme: next });
  }
  useEffect(() => {
    let active = true;
    getAccount().then((value) => { if (active) setAccount(value); })
      .catch(() => { if (active) { setDown(true); setError("로그인 서버에 연결할 수 없어요. 잠시 뒤 다시 시도해 주세요."); } });
    return () => { active = false; };
  }, []);

  const joinTitle = useRef<HTMLHeadingElement>(null);
  const signedOut = account !== null && !account.me;
  const serverVersion = account?.options.consent_version ?? null;
  const stale = serverVersion !== null && serverVersion !== CONSENT_VERSION; // 화면의 동의 문구가 서버 문서와 다르다
  const joining = signedOut && (failure === "consent_required" || signup) && !skipped && !ended; // 소셜 로그인을 다녀온 새 사용자
  useEffect(() => {
    if (!signup || !signedOut) return;
    let active = true;
    getSignup().then((value) => { if (!active) return; if (value) setWaiting(value); else expire(); })
      .catch((err) => { if (active) { setEnded(true); setError(err instanceof Error ? err.message : "가입 정보를 불러오지 못했어요."); } });
    return () => { active = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [signup, signedOut]);
  function expire() {
    setEnded(true); setError(new SignupExpired().message);
    window.history.replaceState(null, "", "/login");
    requestAnimationFrame(() => document.getElementById("login-error")?.focus());
  }
  function decline() {
    if (signup) cancelSignup();
    setSkipped(true); window.history.replaceState(null, "", "/login");
  }
  /** 서버가 보관한 가입 대기에 동의를 붙여 가입을 마친다. 소셜 로그인을 다시 다녀오지 않는다. */
  async function agree() {
    setBusy(true); setPending("signup"); setError("");
    try { await finishSignup(CONSENT_VERSION); } catch (err) {
      setBusy(false); setPending(null);
      if (err instanceof SignupExpired) { expire(); return; }
      const latest = await getAccount().catch(() => null);
      if (latest && latest.options.consent_version !== CONSENT_VERSION) { setAccount(latest); setError("동의 문서가 새로 바뀌었어요. 이미 가입한 계정이면 그대로 로그인할 수 있어요."); }
      else setError(friendly(err instanceof Error ? err.message : "가입하지 못했어요."));
      requestAnimationFrame(() => document.getElementById("login-error")?.focus());
    }
  }
  useEffect(() => { if (joining) joinTitle.current?.focus(); }, [joining]);
  // 주소로 받은 오류는 처음부터 화면에 있어 화면 읽기 프로그램이 놓칠 수 있으니 그 문구로 초점을 옮긴다.
  const loaded = account !== null || down;
  useEffect(() => { if (loaded && failure && failure !== "consent_required") document.getElementById("login-error")?.focus(); }, [loaded, failure]);

  /** 동의 없이 바로 로그인한다. 이미 가입한 사람은 그대로 들어가고, 처음 온 사람은 돌아와서 동의 화면을 본다. */
  function signIn(name: Provider) {
    sessionStorage.setItem(LAST_PROVIDER, name);
    run(() => startLogin(name, {}), name);
  }
  /** 동의를 받고 같은 서비스로 한 번 더 다녀와 가입을 마친다. */
  function join(name: Provider) {
    sessionStorage.setItem(LAST_PROVIDER, name);
    run(async () => {
      try { await startLogin(name, { consent_version: CONSENT_VERSION }); } catch (err) {
        // 서버의 동의 문서가 그사이 바뀌었으면, 동의를 거두고 기존 계정 로그인만 남긴다.
        const latest = await getAccount().catch(() => null);
        if (latest && latest.options.consent_version !== CONSENT_VERSION) {
          setAccount(latest);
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
  // 계정을 확인하는 동안. 상단 이름 버튼으로 들어오는 경우가 많아 로그인 화면(궤도 애니메이션) 대신 내 계정 모양의 자리 표시를 보여 준다
  const checking = !account && !error;
  const joinWith = last && providers.includes(last) ? [last] : providers; // 어느 서비스였는지 모르면 모두 보여 준다
  return (
    <>
      {!me && !checking && <LoginOrbits />}
      <header className="hm-bar">{(me || checking) ? <Link href="/" className="hm-brand"><span className="slot-logo" />SlotAgent</Link> : <Link href="/" className="hm-auth-home"><ArrowLeft size={16} aria-hidden="true" />홈으로</Link>}{/* 로그인 전에는 가운데 제목이 로고라 겹치지 않게 숨긴다 */}
        <div className="hm-tools"><button type="button" className="theme-button" aria-label={theme === "light" ? "어두운 테마로 변경" : "밝은 테마로 변경"} onClick={toggleTheme}>{theme === "light" ? <Moon size={21} aria-hidden="true" /> : <Sun size={21} aria-hidden="true" />}</button></div>
      </header>
      <main className={`hm-auth-body ${me || checking ? "" : "solo"}`}>{/* 로그인 전에는 제목과 카드를 가운데 한 줄로 */}
      {checking ? <div className="hm-auth-title" aria-hidden="true"><span className="hm-skel heading" /><span className="hm-skel line" /></div> : <div className="hm-auth-title">
        <h1>{me ? "내 계정" : <><Link href="/" className="hm-auth-brand"><LoginMark />SlotAgent</Link><span className="sr-only"> 로그인</span></>}</h1>
        <p>{me ? "요금제와 연결된 로그인, 등록한 에이전트를 관리해요." : off ? "지금은 로그인을 쓰지 않는 환경이에요. 로그인 없이도 예시 비교는 해 볼 수 있어요." : <>로그인하면 내 에이전트와 비교 결과를 저장하고 다시 확인할 수 있어요.<br />계정이 없다면 로그인과 함께 회원가입돼요.</>}</p>
      </div>}
      <div className="hm-auth-panel">
      {need && signedOut && !error && !joining && <div className="banner calm mb-4" role="status"><b>이 화면은 로그인이 필요해요.</b> 새 비교와 에이전트 등록은 로그인한 뒤에 쓸 수 있어요. <a className="underline" href="/?view=result&example=1">예시 결과는 로그인 없이 볼 수 있어요</a>.</div>}
      {error && <div id="login-error" role="alert" tabIndex={-1} className={`banner mb-4 ${failure === "cancelled" ? "calm" : ""}`}>{linkFailed && error === ERRORS.login_required ? "연결 요청 시간이 지났어요. 아래에서 다시 연결해 주세요." : error}{down && <Button variant="outline" onClick={() => window.location.reload()}>다시 시도하기</Button>}</div>}
      {payment && <p role="status" className={`banner mb-4 ${paymentTone(payment)}`}>{payment === "done" && <CircleCheck size={18} aria-hidden="true" />}{PAYMENTS[payment] ?? "결제하지 못했어요. 다시 시도해 주세요."}</p>}
      {checking && <div role="status" className="card hm-auth-wait"><span className="sr-only">불러오는 중…</span>
        <span className="hm-skel title" aria-hidden="true" />
        {[0, 1, 2, 3].map((row) => <span key={row} className="hm-skel fact" aria-hidden="true" />)}
        <span className="hm-skel title gap" aria-hidden="true" />
        {[0, 1, 2].map((row) => <span key={row} className="hm-skel fact" aria-hidden="true" />)}
      </div>}
      {off && <section className="card" aria-label="로그인 없이 쓰기"><p>로그인 없이 예시 에이전트로 비교 흐름과 결과를 볼 수 있어요.</p><Link href="/?view=test" className="hm-auth-demo">로그인 없이 예시로 비교해 보기</Link></section>}
      {down && <Link href="/?view=test" className="hm-auth-demo">로그인 없이 예시로 비교해 보기</Link>}

      {me && (
        <section className="card" aria-labelledby="account-title">
          <h2 id="account-title" className="hm-card-title">계정 정보</h2>
          <dl className="friendly-facts">
            <dt>이름</dt><dd>{me.name}</dd>
            <dt>이메일</dt><dd>{me.email ?? "로그인 서비스가 알려 주지 않았어요"}</dd>
            <dt>요금제</dt><dd>{me.plan === "subscription"
              ? `Plus${me.plan_expires_at ? ` (${new Date(me.plan_expires_at).toLocaleDateString("ko-KR")}까지)` : ""}` : "Free"}</dd>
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
          {me.plan === "free" && <p className="small muted">로그인 서비스를 연결할 때마다 무료 비교가 1회 늘어나요(최대 3회).</p>}
          <ul>
            {[...new Set([...me.providers, ...providers])].map((name) => (
              <li key={name} className="row my-2">
                <span className="hm-linked"><ProviderLogo name={name} />{NAMES[name]}</span>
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
      {me && <AgentList subscribed={me.plan === "subscription"} />}

      {joining && providers.length > 0 && (stale ? (
        <section className="card" aria-labelledby="join-title">
          <h2 id="join-title" ref={joinTitle} tabIndex={-1} className="hm-card-title">아직 가입할 수 없어요</h2>
          <p className="muted">새 개인정보 수집·이용 동의 문서를 준비하고 있어요. 지금은 이미 가입한 계정으로만 로그인할 수 있어요.</p>
          <Link href="/login" className="hm-auth-demo" onClick={() => setSkipped(true)}>다른 계정으로 로그인하기</Link>
        </section>
      ) : (
        <section className="card hm-join" aria-labelledby="join-title">
          <h2 id="join-title" ref={joinTitle} tabIndex={-1} className="hm-card-title">회원가입</h2>
          {waiting && <p className="hm-join-who"><ProviderLogo name={waiting.provider} /><span>{NAMES[waiting.provider]} 계정{waiting.email ? ` ${waiting.email}` : ""}으로 가입해요.</span></p>}
          <p className="muted">가입하려면 개인정보 수집·이용에 한 번만 동의해 주세요. 다음부터는 묻지 않아요.</p>
          <div className="hm-terms mt-4" role="region" aria-labelledby="terms-title" tabIndex={0}>
            <h3 id="terms-title">개인정보 수집·이용 안내</h3>
            <h4>회원가입·로그인</h4>
            <dl className="friendly-facts">
              <dt>수집 항목</dt><dd>로그인 서비스 이름과 그 서비스의 사용자 번호, 이름, 이메일(서비스가 주는 경우)</dd>
              <dt>이용 목적</dt><dd>회원 식별, 사용자별 에이전트와 비교 기록 관리</dd>
              <dt>보유·이용 기간</dt><dd>회원 탈퇴 시까지. 단, 아래 기록은 탈퇴 뒤에도 남습니다.</dd>
              <dt>탈퇴 뒤 1년</dt><dd>무료 비교를 사용한 로그인의 암호화한 확인값. 다시 가입할 때 무료 횟수를 중복으로 주지 않기 위해 보관합니다.</dd>
              <dt>탈퇴 뒤 계속</dt><dd>에이전트·비교·챗봇 대화와 동의·결제 기록. 이름과 이메일은 지우고 보관하며, 직접 적은 내용은 그대로 남습니다.</dd>
              <dt>동의 거부</dt><dd>동의를 거부할 수 있습니다. 거부 시 회원가입 및 서비스를 이용할 수 없습니다.</dd>
            </dl>
          </div>
          {signup ? <div className="hm-providers">
            <Button disabled={busy || !waiting} aria-busy={pending === "signup" || undefined} onClick={() => { if (!busy) agree(); }}>
              <span>{pending === "signup" ? "가입하는 중…" : waiting === undefined ? "가입 정보를 확인하고 있어요…" : "동의하고 가입하기"}</span>
            </Button>
            <Button variant="outline" className="hm-join-skip" disabled={busy} onClick={decline}>동의하지 않기</Button>
            {waiting && providers.length > 1 && <>
              <p className="small muted mt-4">이미 다른 서비스로 가입했다면 그 계정으로 로그인해 주세요. 새 계정을 만들지 않고 {NAMES[waiting.provider]} 로그인을 연결해요.</p>
              {providers.filter((name) => name !== waiting.provider).map((name) => (
                <Button key={name} variant="outline" disabled={busy} aria-busy={pending === name || undefined}
                  onClick={() => run(() => startLogin(name, { join: true }), name)}>
                  <ProviderLogo name={name} /><span>{pending === name ? `${NAMES[name]}로 이동하는 중…` : `${NAMES[name]} 계정에 연결하기`}</span>
                </Button>
              ))}
            </>}
          </div> : <div className="hm-providers">
            {joinWith.map((name) => (
              <Button key={name} disabled={busy && pending !== name} aria-disabled={pending === name || undefined} aria-busy={pending === name || undefined}
                onClick={() => { if (!busy) join(name); }}>
                <ProviderLogo name={name} /><span>{pending === name ? `${NAMES[name]}로 이동하는 중…` : `동의하고 ${NAMES[name]}로 가입하기`}</span>
              </Button>
            ))}
            <Button variant="outline" className="hm-join-skip" disabled={busy} onClick={decline}>동의하지 않기</Button>
          </div>}
        </section>
      ))}

      {account && !me && !joining && providers.length > 0 && (
        <section className="card hm-auth-methods" aria-label="로그인 방법">
          <div className="hm-providers">
            {providers.map((name) => (
              <Button key={name} variant="outline" disabled={busy && pending !== name} aria-disabled={pending === name || undefined} aria-busy={pending === name || undefined}
                onClick={() => { if (!busy) signIn(name); }}>
                <ProviderLogo name={name} /><span>{pending === name ? `${NAMES[name]}로 이동하는 중…` : `${NAMES[name]}로 계속하기`}</span>
              </Button>
            ))}
          </div>
          <p className="small muted mt-2">{stale ? "새 동의 문서를 준비하고 있어서 지금은 이미 가입한 계정으로만 로그인할 수 있어요." : "처음이면 로그인한 뒤 개인정보 수집·이용 동의를 한 번 받아요."}</p>
          <p className="small muted mt-2 hm-auth-plans">무료 비교는 로그인 서비스를 연결할 때마다 1회(최대 3회)예요. <Link href="/pricing">요금제 보기</Link></p>
          {skipped && <p role="status" className="small muted mt-2">동의하지 않아 가입하지 않았어요. 저장한 정보는 없어요.</p>}
        </section>
      )}
      </div>
      </main>
    </>
  );
}
