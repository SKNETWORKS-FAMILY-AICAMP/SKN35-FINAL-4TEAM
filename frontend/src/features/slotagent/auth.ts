// ① 소셜 로그인 API (backend api/eng_auth.py). 세션은 HttpOnly 쿠키라 화면 코드에서는 읽을 수 없습니다.
export type Provider = "google" | "naver" | "github";
export type AuthOptions = { providers: Provider[]; consent_version: string | null };
export type Me = { user_id: number; name: string; email: string | null; plan: "free" | "subscription"; providers: Provider[];
  /** 무료에서 남은 비교 횟수. 구독이면 null */
  comparisons_left: number | null;
  plan_expires_at: string | null;
  /** 30일 구독 가격(원). 결제를 켜지 않은 서버면 null */
  subscription_krw: number | null };

/** 서버가 보낸 문구. 개발자용이라 로그인 화면은 그대로 보여 주지 않는다. */
export class ServerError extends Error {}

async function send(path: string, init?: RequestInit) {
  const res = await fetch(`/api/auth/${path}`, init);
  const data = await res.json().catch(() => null);
  if (!res.ok && res.status !== 401) throw data?.message ? new ServerError(data.message) : new Error(`요청 실패 (${res.status})`);
  return { ok: res.ok, data };
}

/** me 가 null 이면 로그인 전, providers 가 비면 로그인을 켜지 않은 서버 */
export async function getAccount(): Promise<{ options: AuthOptions; me: Me | null }> {
  const options: AuthOptions = (await send("options", { cache: "no-store" })).data;
  if (!options.providers.length) return { options, me: null };
  const me = await send("me", { cache: "no-store" });
  return { options, me: me.ok ? me.data : null };
}

export async function startLogin(provider: Provider, body: { consent_version?: string; link?: boolean; join?: boolean }) {
  const { ok, data } = await send(`${provider}/login`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (!ok) throw data?.message ? new ServerError(data.message) : new Error("로그인하지 못했습니다. 잠시 뒤 다시 시도해 주십시오.");
  window.location.assign(data.authorize_url);
}

export const logout = () => send("logout", { method: "POST" });

// 서버의 탈퇴 거절 문구는 개발자용이라, 화면에서는 같은 뜻의 쉬운 문구로 바꿔 보여 준다. 모르는 문구는 그대로 둔다.
const WITHDRAW_MESSAGES: [RegExp, string][] = [
  [/진행 중인 실험/, "진행 중인 비교가 있습니다. 비교를 멈추거나 끝난 뒤에 탈퇴해 주십시오."],
  [/로그인 연결이 바뀌었습니다/, "방금 로그인 연결이 바뀌었습니다. 다시 시도해 주십시오."],
  [/아직 준비되지 않은 기능/, "지금은 탈퇴할 수 없습니다. 잠시 뒤 다시 해 주십시오."],   // 서버에 탈퇴 비밀값이 없을 때(501)
];

/** 회원 탈퇴. 진행 중인 비교가 있으면 서버가 이유를 적어 거절한다. */
export async function withdraw() {
  let ok: boolean;
  try { ({ ok } = await send("me", { method: "DELETE" })); }
  catch (err) {
    const message = err instanceof Error ? err.message : "";
    throw new Error(WITHDRAW_MESSAGES.find(([pattern]) => pattern.test(message))?.[1] ?? message);
  }
  if (!ok) throw new Error("로그인이 끝나 있었습니다. 다시 로그인한 뒤 탈퇴해 주십시오.");
}

// 가입 대기: 처음 온 사람이 소셜 로그인을 다녀오면 서버가 서명한 쿠키(10분)에 제공자 정보만 담고 /login?signup=1 로 보낸다.
// 서버에 SLOTAGENT_AUTH_SECRET 이 없으면 이 흐름 대신 예전처럼 /login?error=consent_required 로 온다.
export type PendingSignup = { provider: Provider; name: string; email: string | null };
/** 가입 대기가 없거나 시간이 지나 서버가 404 를 주면 쓰는 오류 */
export class SignupExpired extends Error { constructor() { super("가입 시간이 지났습니다. 다시 로그인해 주십시오."); } }

/** 없거나 만료됐으면 null */
export async function getSignup(): Promise<PendingSignup | null> {
  const res = await fetch("/api/auth/signup", { cache: "no-store" });
  if (res.status === 404) return null;
  if (!res.ok) throw new Error("가입 정보를 불러오지 못했습니다. 잠시 뒤 다시 시도해 주십시오.");
  return res.json();
}

/** 동의하고 가입을 마친다. 성공하면 세션 쿠키가 생기고 홈으로 간다. */
export async function finishSignup(consentVersion: string) {
  const res = await fetch("/api/auth/signup", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ consent_version: consentVersion }),
  });
  if (res.status === 404) throw new SignupExpired();
  const data = await res.json().catch(() => null);
  if (!res.ok) throw data?.message ? new ServerError(data.message) : new Error("가입하지 못했습니다. 잠시 뒤 다시 시도해 주십시오.");
  window.location.assign("/");
}

/** 동의하지 않으면 가입 대기를 지운다. 실패해도 쿠키는 10분 뒤 사라진다. */
export const cancelSignup = () => fetch("/api/auth/signup", { method: "DELETE" }).catch(() => undefined);
