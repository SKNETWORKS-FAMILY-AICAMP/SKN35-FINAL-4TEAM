"use client";

import { useEffect } from "react";

// 홈 ↔ 로그인처럼 주소가 바뀌는 이동에서 새 페이지가 서서히 나타나게 한다.
// 처음 사이트를 열 때는 이미 그려진 화면을 다시 숨기면 깜빡이므로, 사이트 안에서 옮겨 왔을 때만 움직인다.
// (모듈 값은 새로 고치면 초기화되고, 사이트 안 이동에서는 남는다.)
let shown: string | null = null; // 마지막으로 그린 주소. 개발 모드에서 효과가 두 번 돌아도 같은 주소면 다시 움직이지 않는다

export function usePageFade() {
  useEffect(() => {
    const path = window.location.pathname, before = shown;
    shown = path;
    if (before === null || before === path || window.matchMedia("(prefers-reduced-motion: reduce)").matches || typeof document.body.animate !== "function") return;
    document.body.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 300, easing: "cubic-bezier(.2, .7, .2, 1)" });
  }, []);
}
