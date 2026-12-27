"use client";

import Link from "next/link";
import { ChevronRight, CreditCard, LogOut, Moon, Settings, Sun, UserRound } from "lucide-react";
import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { LogoutConfirm } from "./logout-confirm";
import type { Me } from "../auth";

/** 사이드바 왼쪽 아래 프로필. 누르면 위로 계정 메뉴(내 계정·요금제·설정·테마·로그아웃)가 열립니다. */
export function ProfileMenu({ me, onSettings, theme, onTheme }: { me: Me; onSettings: () => void; theme: "light" | "dark"; onTheme: (value: "light" | "dark") => void }) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const menuId = useId();
  const askLogout = useRef<(() => void) | null>(null);
  const subscribed = me.plan === "subscription";

  const items = () => [...(menu.current?.querySelectorAll<HTMLElement>("[role=menuitem]") ?? [])];
  function close(focusTrigger = true) { setOpen(false); if (focusTrigger) trigger.current?.focus(); }

  // 열리면 첫 항목에 초점. 바깥을 누르면 닫는다.
  useEffect(() => {
    if (!open) return;
    items()[0]?.focus();
    const away = (e: PointerEvent) => { if (!root.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("pointerdown", away);
    return () => document.removeEventListener("pointerdown", away);
  }, [open]);

  function onKey(e: KeyboardEvent) {
    const list = items(), at = list.indexOf(document.activeElement as HTMLElement);
    const move = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: list.length - 1 }[e.key];
    if (e.key === "Escape") { e.preventDefault(); close(); }
    else if (e.key === "Tab") setOpen(false);
    else if (move !== undefined) { e.preventDefault(); list[(move + list.length) % list.length]?.focus(); }
  }

  return <div className="side-team profile" ref={root}>
    {open && <div className="profile-menu" role="menu" id={menuId} aria-label="계정 메뉴" ref={menu} onKeyDown={onKey}>
      <div className="profile-head">
        <span className="profile-avatar" aria-hidden="true">{me.name.trim().charAt(0) || <UserRound size={16} />}</span>
        <div><b>{me.name}</b>{me.email && <small>{me.email}</small>}</div>
      </div>
      <Link role="menuitem" href="/login" onClick={() => close(false)}><UserRound size={16} aria-hidden="true" />내 계정</Link>
      <Link role="menuitem" href="/pricing" onClick={() => close(false)}><CreditCard size={16} aria-hidden="true" />요금제<span className={`profile-badge ${subscribed ? "on" : ""}`}>{subscribed ? "Plus" : "Free"}</span></Link>
      <button role="menuitem" type="button" onClick={() => { close(); onSettings(); }}><Settings size={16} aria-hidden="true" />설정</button>
      <button role="menuitem" type="button" onClick={() => onTheme(theme === "light" ? "dark" : "light")}>{theme === "light" ? <Moon size={16} aria-hidden="true" /> : <Sun size={16} aria-hidden="true" />}{theme === "light" ? "어두운 테마로 변경" : "밝은 테마로 변경"}</button>
      <hr />
      <button role="menuitem" type="button" className="profile-out" onClick={() => { setOpen(false); askLogout.current?.(); }}><LogOut size={16} aria-hidden="true" />로그아웃</button>
    </div>}
    {/* 확인 창은 메뉴가 닫혀도 남아 있어야 해서 메뉴 밖에 둔다 */}
    <LogoutConfirm askRef={askLogout} />
    <button ref={trigger} type="button" className="profile-trigger" aria-haspopup="menu" aria-expanded={open} aria-controls={open ? menuId : undefined}
      onClick={() => setOpen(!open)}>
      <span className="service-icon"><UserRound size={18} /></span>
      <div><span className="side-name">{me.name}</span><small>{subscribed ? "Plus" : "Free"} 요금제</small></div>
      <ChevronRight size={16} aria-hidden="true" className="profile-chevron" />
    </button>
  </div>;
}
