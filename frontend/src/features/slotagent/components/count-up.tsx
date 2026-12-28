"use client";

import { useEffect, useRef, useState } from "react";

/*
 * 화면에 처음 들어올 때 0에서 값까지 세어 올라가는 숫자.
 * 서버와 JS 없는 화면, 움직임 줄이기를 켠 사람, 이미 보이는 자리에서는 처음부터 최종 값을 보여 준다.
 * 한 번 센 뒤에는 값이 바뀌면(예: 하루 사용 횟수) 바로 새 값을 보여 준다.
 */
export function CountUp({ value, format, duration = 1100 }: { value: number; format: (n: number) => string; duration?: number }) {
  const el = useRef<HTMLSpanElement>(null);
  const [shown, setShown] = useState<number | null>(null); // null 이면 최종 값
  const done = useRef(false);
  const target = useRef(value);
  target.current = value; // 세는 도중 값이 바뀌어도(하루 사용 횟수 변경) 새 값까지 센다

  useEffect(() => {
    const node = el.current;
    if (!node || done.current) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches || !("IntersectionObserver" in window)
      || node.getBoundingClientRect().top < window.innerHeight * 0.9) { done.current = true; return; }
    setShown(0);
    let frame = 0;
    const io = new IntersectionObserver(([e]) => {
      if (!e.isIntersecting) return;
      io.disconnect();
      const t0 = performance.now();
      const tick = (now: number) => {
        const k = Math.min(1, (now - t0) / duration);
        setShown(target.current * (1 - Math.pow(1 - k, 3)));
        if (k < 1) frame = requestAnimationFrame(tick); else { done.current = true; setShown(null); }
      };
      frame = requestAnimationFrame(tick);
    }, { rootMargin: "0px 0px -12% 0px" });
    io.observe(node);
    return () => { io.disconnect(); cancelAnimationFrame(frame); };
    // 처음 한 번만 센다
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return <span ref={el} className="hm-count">{format(shown ?? value)}</span>;
}
