"use client";

import Link from "next/link";

type Here = "home" | "method" | "pricing";

/** 로그인 전에 보이는 소개 메뉴. 무엇을 하는지 → 어떻게 믿을 수 있는지 → 요금 순서로 둔다. 예시 비교는 로그인한 뒤에만 연다. */
export function PublicNav({ here }: { here: Here }) {
  const flow = here === "home"
    ? <a href="#hm-flow" onClick={(e) => { e.preventDefault(); document.getElementById("hm-flow")?.scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" }); }}>작동 방식</a>
    : <Link href="/#hm-flow">작동 방식</Link>;
  return <nav className="hm-pubnav" aria-label="서비스 안내">
    {flow}
    <Link href="/method" aria-current={here === "method" ? "page" : undefined}>평가 방법</Link>
    <Link href="/pricing" aria-current={here === "pricing" ? "page" : undefined}>요금제</Link>
  </nav>;
}

export type AppDestination = "test" | "agents" | "history";
const appLinks: [AppDestination, string][] = [["test", "새 비교"], ["agents", "내 에이전트"], ["history", "비교 기록"]];  // 설정은 프로필 메뉴에서 연다

/** 로그인한 뒤의 주 메뉴. 홈에서는 화면만 바꾸고(onNavigate), 다른 페이지에서는 해당 화면 주소로 간다. 요금제도 같은 줄에 둔다. */
export function AppNav({ onNavigate, here }: { onNavigate?: (view: AppDestination) => void; here?: "pricing" }) {
  return <nav aria-label="주 메뉴">
    {appLinks.map(([id, label]) => onNavigate
      ? <button key={id} type="button" onClick={() => onNavigate(id)}>{label}</button>
      : <Link key={id} href={`/?view=${id}`}>{label}</Link>)}
    <Link href="/pricing" aria-current={here === "pricing" ? "page" : undefined}>요금제</Link>
  </nav>;
}
