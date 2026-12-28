"use client";

import { useEffect, useState, type RefObject } from "react";

/** 스크롤 모션: 고른 요소가 화면에 들어오면 한 번 떠오른다(home.css 의 .hm.motion .rv).
 *  움직임 줄이기를 켠 사람과 JS 없이 본 화면은 처음부터 다 보인다. 이미 보이는 곳은 숨기지 않는다. */
export function useReveal(root: RefObject<HTMLElement | null>, selectors: string[]) {
  const key = selectors.join("|");
  useEffect(() => {
    const el = root.current, host = el?.closest<HTMLElement>(".hm");
    if (!el || !host || window.matchMedia("(prefers-reduced-motion: reduce)").matches || !("IntersectionObserver" in window)) return;
    const items = key.split("|").flatMap((sel) => [...el.querySelectorAll<HTMLElement>(sel)].map((item, i) => { item.style.setProperty("--i", String(i % 4)); return item; }));
    const shown = (item: HTMLElement) => item.getBoundingClientRect().top < window.innerHeight * 0.9;
    items.forEach((item) => item.classList.add("rv", ...(shown(item) ? ["in"] : [])));
    host.classList.add("motion");
    const seen = new IntersectionObserver((entries) => entries.forEach((e) => {
      if (e.isIntersecting) { e.target.classList.add("in"); seen.unobserve(e.target); }
    }), { rootMargin: "0px 0px -12% 0px" });
    items.filter((item) => !item.classList.contains("in")).forEach((item) => seen.observe(item));
    return () => { seen.disconnect(); host.classList.remove("motion"); items.forEach((item) => item.classList.remove("rv", "in")); };
  }, [root, key]);
}

/** 맨 위로 버튼을 보일지: 첫 화면 높이의 80%를 지나 내려가면 true. */
export function useScrolledFar() {
  const [far, setFar] = useState(false);
  useEffect(() => {
    const check = () => setFar(window.scrollY > window.innerHeight * 0.8);
    check();
    window.addEventListener("scroll", check, { passive: true });
    return () => window.removeEventListener("scroll", check);
  }, []);
  return far;
}

/** 맨 위로 올라가고, 초점은 첫 제목으로 옮긴다(키보드로 누른 사람이 제자리를 잃지 않게). */
export function scrollToTop(titleId: string) {
  window.scrollTo({ top: 0, behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  document.getElementById(titleId)?.focus({ preventScroll: true });
}
