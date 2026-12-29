"use client";

import { ArrowUp } from "lucide-react";
import { useScrolledFar } from "../scroll-motion";

/** 메인 페이지와 같은 맨 위로 버튼(home.css 의 .hm-top). 첫 화면 높이의 80%를 지나 내려간 긴 화면에서만 나타난다.
 *  누르면 맨 위로 올라가고 초점은 본문 첫 제목으로 옮긴다. guest: 휴대폰 아래 메뉴가 없는 화면(버튼을 조금 더 아래에 둔다). */
export function ScrollTopButton({ guest = false }: { guest?: boolean }) {
  const far = useScrolledFar();
  function toTop() {
    window.scrollTo({ top: 0, behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    const title = document.querySelector<HTMLElement>("main h1") ?? document.querySelector<HTMLElement>("h1");
    if (!title) return;
    if (!title.hasAttribute("tabindex")) title.setAttribute("tabindex", "-1");
    title.focus({ preventScroll: true });
  }
  return <button type="button" className={`hm-top ${far ? "on" : ""} ${guest ? "guest" : ""}`} aria-label="맨 위로" aria-hidden={!far || undefined} tabIndex={far ? undefined : -1} onClick={toTop}><ArrowUp size={20} aria-hidden="true" /></button>;
}
