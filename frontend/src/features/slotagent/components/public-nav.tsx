"use client";

import Link from "next/link";
import { useEffect, useRef } from "react";

type Here = "home" | "method" | "faq" | "contact" | "pricing";

/** 로그인 전에 보이는 소개 메뉴. 무엇을 하는지 → 어떻게 믿을 수 있는지 → 어떻게 쓰는지 → 궁금한 점 → 요금 순서로 둔다. 예시 비교는 로그인한 뒤에만 연다. */
export function PublicNav({ here }: { here: Here }) {
  // 휴대폰에서는 메뉴 줄이 옆으로 넘친다. 지금 페이지 메뉴가 화면 밖에 있으면 줄만 옆으로 밀어 보이게 한다(페이지는 움직이지 않는다).
  const nav = useRef<HTMLElement>(null);
  useEffect(() => {
    const box = nav.current, on = box?.querySelector<HTMLElement>("[aria-current=\"page\"]");
    if (box && on && box.scrollWidth > box.clientWidth) box.scrollLeft = on.offsetLeft - (box.clientWidth - on.offsetWidth) / 2;
  }, [here]);
  const flow = here === "home"
    ? <a href="#hm-flow" onClick={(e) => { e.preventDefault(); document.getElementById("hm-flow")?.scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" }); }}>작동 방식</a>
    : <Link href="/#hm-flow">작동 방식</Link>;
  return <nav ref={nav} className="hm-pubnav" aria-label="서비스 안내">
    {flow}
    <Link href="/method" aria-current={here === "method" ? "page" : undefined}>평가 방법</Link>
    <Link href="/faq" aria-current={here === "faq" ? "page" : undefined}>자주 묻는 질문</Link>
    <Link href="/pricing" aria-current={here === "pricing" ? "page" : undefined}>요금제</Link>
  </nav>;
}

export type AppDestination = "test" | "agents" | "history";
const appLinks: [AppDestination, string][] = [["test", "새 비교"], ["agents", "내 에이전트"], ["history", "비교 기록"]];  // 설정은 프로필 메뉴에서 연다

/** 로그인한 뒤의 주 메뉴. 홈에서는 화면만 바꾸고(onNavigate), 다른 페이지에서는 해당 화면 주소로 간다. 요금제도 같은 줄에 둔다. */
export function AppNav({ onNavigate, here, pricing = true }: { onNavigate?: (view: AppDestination) => void; here?: "faq" | "pricing"; pricing?: boolean }) {
  return <nav aria-label="주 메뉴">
    {appLinks.map(([id, label]) => onNavigate
      ? <button key={id} type="button" onClick={() => onNavigate(id)}>{label}</button>
      : <Link key={id} href={`/?view=${id}`}>{label}</Link>)}
    <Link href="/faq" aria-current={here === "faq" ? "page" : undefined}>자주 묻는 질문</Link>
    {pricing && <Link href="/pricing" aria-current={here === "pricing" ? "page" : undefined}>요금제</Link>}
  </nav>;
}
