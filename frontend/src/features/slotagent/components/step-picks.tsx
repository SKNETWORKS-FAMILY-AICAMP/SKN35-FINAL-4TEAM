"use client";

import { useEffect, useRef, useState } from "react";
import { candidates, won, type CandidateId } from "../mocks/demo";

/*
 * 홈 2단계 오른쪽 그림: 커서가 후보 두 개에 체크하면 예상 비용 막대가 예산 안에서 차오르고,
 * "시험 계획 확인하기"가 켜져 눌린다. 비용은 후보마다 실제 1회 비용 × 46문제 × 2번을 더한다.
 * 서버·JS 없는 화면·움직임 줄이기에서는 다 고른 마지막 모습만 보여 준다. 화면 밖에서는 쉰다.
 */
const ORDER: CandidateId[] = ["B", "C", "A"];
const TONES: Record<CandidateId, string> = { B: "base", C: "cond", A: "hold" };
const RUNS = 46 * 2;
const BUDGET = 1000;

export function StepPicks() {
  const box = useRef<HTMLElement>(null);
  const cursor = useRef<HTMLSpanElement>(null);
  const [picked, setPicked] = useState(3); // 기준 포함 고른 묶음 수
  const [ready, setReady] = useState(true);
  const [press, setPress] = useState(false);
  const [click, setClick] = useState(0);

  useEffect(() => {
    const node = box.current, cur = cursor.current;
    if (!node || !cur || window.matchMedia("(prefers-reduced-motion: reduce)").matches || !("IntersectionObserver" in window)) return;
    let alive = true, seen = false;
    const io = new IntersectionObserver(([e]) => { seen = e.isIntersecting; }, { threshold: 0.3 });
    io.observe(node);
    node.classList.add("playing");
    const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
    const until = async () => { while (alive && (!seen || document.hidden)) await sleep(300); };
    const aim = (el: Element | null, dx?: number) => {
      if (!el) return;
      const a = el.getBoundingClientRect(), b = node.getBoundingClientRect();
      cur.style.transform = `translate(${a.left - b.left + (dx ?? a.width / 2)}px, ${a.top - b.top + a.height / 2}px)`;
    };
    const tap = async () => { setClick((n) => n + 1); await sleep(250); };
    (async () => {
      while (alive) {
        cur.style.transition = "none"; cur.style.transform = `translate(${node.clientWidth - 40}px, ${node.clientHeight - 30}px)`; void cur.offsetWidth; cur.style.transition = "";
        await until(); if (!alive) return;
        setPicked(1); setReady(false);
        await sleep(900);
        for (const n of [2, 3]) {
          aim(node.querySelector(`[data-pick="${n}"] .hm-pk-box`)); await sleep(800); if (!alive) return;
          await tap(); setPicked(n); await sleep(700);
        }
        setReady(true); await sleep(400);
        aim(node.querySelector(".hm-pk-go")); await sleep(800); if (!alive) return;
        await tap(); setPress(true); await sleep(200); setPress(false);
        await sleep(2600);
      }
    })();
    return () => { alive = false; io.disconnect(); node.classList.remove("playing"); };
  }, []);

  const chosen = ORDER.slice(0, picked);
  const est = chosen.reduce((s, id) => s + candidates[id].perRun * RUNS, 0);

  return (
    <figure ref={box} className="hm-chapter-visual hm-picks">
      <figcaption>비교할 도구 묶음 <span>46문제 × 2번</span></figcaption>
      <p className="sr-only">지금 쓰는 도구를 기준으로 두고 필요한 것만, 직접 만든 도구를 후보로 고릅니다. 예상 비용은 약 {won(ORDER.reduce((s, id) => s + candidates[id].perRun * RUNS, 0))}으로 예산 {won(BUDGET)} 안입니다. (예시)</p>
      <div aria-hidden="true">
        <ul>{ORDER.map((id, i) => (
          <li key={id} data-pick={i + 1} className={i === 0 ? "keep" : i < picked ? "on" : ""}>
            <span className="hm-pk-box"><svg viewBox="0 0 16 16"><path d="M3.5 8.5l3 3 6-7" /></svg></span>
            <i className={`hm-dot ${TONES[id]}`} /><b>{candidates[id].name}</b><span>{id === "B" ? "기준" : "후보"} · 도구 {candidates[id].size}개</span>
          </li>))}
        </ul>
        <div className="hm-pk-meter">
          <p><span>예상 비용 <b className="num">약 {won(est)}</b></span><span className="num">예산 {won(BUDGET)}</span></p>
          <span className="hm-pk-track"><i style={{ width: `${Math.min(1, est / BUDGET) * 100}%` }} /></span>
        </div>
        <div className="hm-pk-foot"><span className="num">{RUNS * picked}회 답합니다</span><span className={`hm-pk-go ${ready ? "ready" : ""} ${press ? "press" : ""}`}>시험 계획 확인하기 →</span></div>
        <span ref={cursor} className={`hm-pk-cursor ${click % 2 ? "c1" : click ? "c2" : ""}`}><svg viewBox="0 0 24 24"><path d="M4 3l15 8-6.5 1.6L10 19z" /></svg></span>
      </div>
    </figure>
  );
}
