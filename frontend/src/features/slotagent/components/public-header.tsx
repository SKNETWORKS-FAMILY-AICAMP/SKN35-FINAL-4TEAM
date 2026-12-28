"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Moon, Sun } from "lucide-react";
import { readDemo, saveDemo } from "../storage";
import { AccountButton, showsMenu, type AccountState } from "./account-link";
import { AppNav, PublicNav } from "./public-nav";

/** 요금제·평가 방법처럼 로그인 전에도 여는 소개 페이지의 머리글. 테마는 홈에서 고른 값을 함께 쓴다. */
export function PublicHeader({ account, here }: { account: AccountState; here: "method" | "faq" | "contact" | "pricing" }) {
  const [theme, setTheme] = useState<"light" | "dark">("light");
  useEffect(() => { const saved = readDemo()?.theme ?? "light"; document.documentElement.dataset.theme = saved; setTheme(saved); }, []);
  function toggleTheme() {
    const next = theme === "light" ? "dark" : "light";
    document.documentElement.dataset.theme = next; setTheme(next);
    saveDemo({ ...(readDemo() ?? { agents: [], history: [], dailyCalls: 300 }), theme: next });
  }
  return <header className="hm-bar">
    <Link href="/" className="hm-brand"><span className="slot-logo" />SlotAgent</Link>
    {/* 로그인했으면 홈과 같은 주 메뉴, 로그인 전이면 소개 메뉴. 확인하는 동안에는 어느 쪽도 그리지 않아 잘못된 메뉴가 잠깐 보이지 않게 한다 */}
    {showsMenu(account) ? <AppNav here={here === "pricing" || here === "faq" ? here : undefined} /> : account.status === "out" && <PublicNav here={here} />}
    <div className="hm-tools">{showsMenu(account) && <Link href="/pricing" className="hm-price-link">요금제</Link>}<AccountButton account={account} /><button type="button" className="theme-button" aria-label={theme === "light" ? "어두운 테마로 변경" : "밝은 테마로 변경"} onClick={toggleTheme}>{theme === "light" ? <Moon size={21} aria-hidden="true" /> : <Sun size={21} aria-hidden="true" />}</button></div>
  </header>;
}
