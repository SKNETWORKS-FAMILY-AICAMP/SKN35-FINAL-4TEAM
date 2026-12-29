"use client";

import { useEffect, useRef, useState } from "react";
import { usePathname, useSearchParams } from "next/navigation";
import Link from "next/link";
import { Bot, X } from "lucide-react";
import { getAccount } from "../auth";
import { ChatPanel } from "./chat-panel";
import { PublicBot } from "./public-bot";
import { PilotChat } from "./pilot-chat";
import { SlotBotLauncher } from "./slotbot-launcher";
import { useSlotBotSetupContext } from "./slotbot-setup-context";

type Identity = { kind: "checking" | "guest" | "error" } | { kind: "member"; id: number } | { kind: "local" };
const PUBLIC_DEMO_PATHS = new Set(["/method", "/pricing", "/faq", "/contact"]);
const OPEN_EVENT = "slotagent:open-slotbot";
export const openSlotBot = () => window.dispatchEvent(new Event(OPEN_EVENT));

function owner(identity: Identity) {
  return identity.kind === "member" ? String(identity.id) : identity.kind === "local" ? "local" : null;
}

/** The root layout keeps one authenticated widget alive across client navigation. */
export function GlobalSlotBot() {
  const pathname = usePathname();
  const query = useSearchParams();
  // Authentication, consent and account management share /login. Unmount the
  // widget here so its background authentication checks and chat UI stop too.
  if (pathname === "/login" || pathname.startsWith("/login/") ||
      (pathname === "/" && query.get("view") === "account")) return null;
  return <ActiveSlotBot pathname={pathname} />;
}

function ActiveSlotBot({ pathname }: { pathname: string }) {
  const query = useSearchParams();
  const raw = pathname === "/" ? query.get("experiment") : null;
  const number = raw && /^[1-9]\d*$/.test(raw) ? Number(raw) : NaN;
  const experimentId = Number.isSafeInteger(number) ? number : undefined;
  const [identity, setIdentity] = useState<Identity>({ kind: "checking" });
  const [open, setOpen] = useState(false);
  const [started, setStarted] = useState(false);
  const setupContext = useSlotBotSetupContext();
  // 비교 만들기 화면(/live 또는 앱 안 시험하기 2단계)이 고른 내용을 올려 둘 때만 있다. 화면을 떠나면 비워진다
  const setup = setupContext;
  const setupKey = setup ? JSON.stringify(setup) : null;
  const [activeSetupKey, setActiveSetupKey] = useState<string | null>(null);
  const showSetup = !!setupKey && activeSetupKey === setupKey;
  const opener = useRef<HTMLButtonElement>(null);
  const sequence = useRef(0);

  async function refresh(): Promise<Identity> {
    const seq = ++sequence.current;
    let next: Identity;
    try {
      const { options, me } = await getAccount();
      next = me ? { kind: "member", id: me.user_id } : options.providers.length ? { kind: "guest" } : { kind: "local" };
    } catch { next = { kind: "error" }; }
    if (seq === sequence.current) setIdentity(next);
    return seq === sequence.current ? next : { kind: "checking" };
  }

  useEffect(() => {
    void refresh();
    const focus = () => { void refresh(); };
    window.addEventListener("focus", focus);
    return () => { ++sequence.current; window.removeEventListener("focus", focus); };
  }, [pathname]);

  useEffect(() => { setActiveSetupKey(null); }, [setupKey]);

  function show() { setStarted(true); setOpen(true); void refresh(); }
  useEffect(() => {
    const listener = () => show();
    window.addEventListener(OPEN_EVENT, listener);
    return () => window.removeEventListener(OPEN_EVENT, listener);
  }, []);

  function close() { setOpen(false); opener.current?.focus(); }
  const account = owner(identity);
  // Keep the existing explicitly labelled example for non-members on demo screens.
  // A real experiment URL always uses the authenticated widget (or login prompt).
  if (identity.kind === "checking" || (pathname === "/" && experimentId === undefined && (identity.kind !== "member" || query.get("view") === "result"))) return null;

  // One launcher per page: guests get the public example; authenticated users get the real API.
  if (identity.kind === "guest" && PUBLIC_DEMO_PATHS.has(pathname)) return <PublicBot />;

  return <>
    <SlotBotLauncher buttonRef={opener} className="global-slotbot-fab" open={open} controls="global-slotbot" onClick={() => open ? close() : show()} />
    {started && <aside id="global-slotbot" className="chat open global-slotbot" hidden={!open}
      aria-label="SlotBot 채팅" onKeyDown={(event) => { if (event.key === "Escape") close(); }}>
      <header><div className="slotbot-head"><span className="slotbot-avatar is-lg" aria-hidden="true"><Bot size={20} /></span><div><b>SlotBot</b><p className="small muted">{account && experimentId !== undefined ? `실험 #${experimentId}` : "AI 평가 어시스턴트"}</p></div></div>
        <button aria-label="SlotBot 닫기" onClick={close}><X size={20} /></button></header>
      {account ? <>
        {setup && <div className="slotbot-mode" role="group" aria-label="챗봇 기능 선택">
          <button type="button" aria-pressed={!showSetup} onClick={() => setActiveSetupKey(null)}>일반 질문</button>
          <button type="button" aria-pressed={showSetup} onClick={() => setActiveSetupKey(setupKey)}>실험 초안 만들기</button>
        </div>}
        <div className="slotbot-mode-panel" hidden={showSetup}>
          {open && <ChatPanel key={`${account}:${experimentId ?? "general"}`} experimentId={experimentId}
            storageOwner={account} floating active={open} authorize={async () => owner(await refresh()) === account} />}
        </div>
        {setup && <div className="slotbot-mode-panel slotbot-setup-panel" hidden={!showSetup}>
          <PilotChat key={`${account}:${setupKey}`} context={setup} />
        </div>}
      </>
        : <div className="log"><p>{identity.kind === "error" ? "로그인 상태를 확인하지 못했습니다. 다시 시도해 주십시오." : "로그인하면 SlotBot으로 이용 방법을 묻고 내 실험을 조회할 수 있습니다."}</p>
          {identity.kind === "error" ? <button onClick={() => void refresh()}>다시 확인</button> : <Link href="/login">로그인하기</Link>}</div>}
    </aside>}
  </>;
}
