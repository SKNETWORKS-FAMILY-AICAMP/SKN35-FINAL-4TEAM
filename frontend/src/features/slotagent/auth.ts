// ① 소셜 로그인 API (backend api/eng_auth.py). 세션은 HttpOnly 쿠키라 화면 코드에서는 읽을 수 없습니다.
export type Provider = "google" | "naver" | "github";
export type AuthOptions = { providers: Provider[]; consent_version: string | null };
export type Me = { user_id: number; name: string; email: string | null; plan: "free" | "subscription"; providers: Provider[];
  /** 무료에서 남은 비교 횟수. 구독이면 null */
  comparisons_left: number | null;
  plan_expires_at: string | null;
  /** 30일 구독 가격(원). 결제를 켜지 않은 서버면 null */
  subscription_krw: number | null };

async function send(path: string, init?: RequestInit) {
  const res = await fetch(`/api/auth/${path}`, init);
  const data = await res.json().catch(() => null);
  if (!res.ok && res.status !== 401) throw new Error(data?.message ?? `요청 실패 (${res.status})`);
  return { ok: res.ok, data };
}

/** me 가 null 이면 로그인 전, providers 가 비면 로그인을 켜지 않은 서버 */
export async function getAccount(): Promise<{ options: AuthOptions; me: Me | null }> {
  const options: AuthOptions = (await send("options")).data;
  if (!options.providers.length) return { options, me: null };
  const me = await send("me");
  return { options, me: me.ok ? me.data : null };
}

export async function startLogin(provider: Provider, body: { consent_version?: string; link?: boolean }) {
  const { ok, data } = await send(`${provider}/login`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (!ok) throw new Error(data?.message ?? "로그인하지 못했어요. 잠시 뒤 다시 시도해 주세요.");
  window.location.assign(data.authorize_url);
}

export const logout = () => send("logout", { method: "POST" });
