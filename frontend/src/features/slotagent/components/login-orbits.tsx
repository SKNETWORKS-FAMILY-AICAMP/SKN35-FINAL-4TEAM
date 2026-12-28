"use client";

import { useEffect, useRef } from "react";

// 로그인 화면 뒤의 궤도. 궤도 위 짧은 호가 천천히 돌고, 마우스를 따라 살짝 반대로 움직인다.
// 로그인 버튼에 올리면 더 또렷해지는 효과는 home.css 의 :has() 로 처리한다.
const RINGS = [300, 372, 452, 542, 644, 758, 884, 1000];

export function LoginOrbits() {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let frame = 0, px = 0, py = 0, tx = 0, ty = 0;
    const move = (e: PointerEvent) => { tx = (e.clientX / window.innerWidth) * 2 - 1; ty = (e.clientY / window.innerHeight) * 2 - 1; };
    const tick = () => {
      px += (tx - px) * 0.05; py += (ty - py) * 0.05;
      el.style.setProperty("--tx", `${(px * -14).toFixed(2)}px`);
      el.style.setProperty("--ty", `${(py * -10).toFixed(2)}px`);
      frame = requestAnimationFrame(tick);
    };
    window.addEventListener("pointermove", move);
    frame = requestAnimationFrame(tick);
    return () => { window.removeEventListener("pointermove", move); cancelAnimationFrame(frame); };
  }, []);

  return <div ref={ref} className="hm-orbits" aria-hidden="true">
    <svg viewBox="0 0 2000 2000">
      <defs>
        <linearGradient id="hm-orbit-arc" gradientUnits="userSpaceOnUse" x1="300" y1="300" x2="1700" y2="1700">
          <stop offset="0" className="a" /><stop offset=".55" className="b" /><stop offset="1" className="c" />
        </linearGradient>
      </defs>
      <circle className="wave" cx="1000" cy="1000" r="760" />
      <circle className="wave late" cx="1000" cy="1000" r="760" />
      {RINGS.map((r, i) => {
        const len = 9 + (i % 3) * 5;
        return <g key={r}>
          <circle className="base" cx="1000" cy="1000" r={r} />
          <circle className={`arc${i % 2 ? " rev" : ""}`} cx="1000" cy="1000" r={r} pathLength={100} strokeDasharray={`${len} ${100 - len}`}
            style={{ animationDuration: `${38 + i * 12}s`, animationDelay: `${-i * 7.3}s` }} />
        </g>;
      })}
    </svg>
  </div>;
}

/** 로그인 화면 제목의 로고. 가운데 막대(바꿔 보는 한 자리)가 옆에서 들어와 끼워진다. */
export function LoginMark() {
  return <svg className="hm-auth-mark" viewBox="0 0 64 64" aria-hidden="true">
    <g transform="translate(6.8 0) skewX(-12)">
      <path className="fix" d="M14 4h34v12H20v6H8V10a6 6 0 0 1 6-6z" />
      <rect className="slot" x="16" y="26" width="44" height="12" rx="3" />
      <path className="fix" d="M8 48h40v6a6 6 0 0 1-6 6H8zM36 42h12v6H36z" />
    </g>
  </svg>;
}
