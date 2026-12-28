"use client";

import { Pause, Play } from "lucide-react";
import { useEffect, useRef, useState, type CSSProperties } from "react";
import { candidates, type CandidateId } from "@/features/slotagent/mocks/demo";

/*
 * 홈 첫 화면의 흐름 장면. 왼쪽 질문이 가운데 에이전트(모델·지시문 고정)를 거쳐 오른쪽 도구로 간다.
 * 도구 묶음만 26개(지금) → 8개(필요한 것만) → 1개(직접 만든 도구)로 저절로 바뀌고, 잘못 고른 도구는 빨갛게 깜박인다.
 * 도구 구성은 IT 운영 평가팩(v0.5-350-1222) 연습 서버 59개의 서비스 비율을 26칸에 맞춰 줄인 것이다. 정답률·비용은 예시 데이터.
 * 좌표는 1000×440 논리 좌표. 묶음은 늘 저절로 넘어가고(멈춤 버튼으로 세울 수 있다), 움직임 줄이기를 켜면 미끄러짐과 빛나는 점만 뺀다.
 */
const W = 1000, H = 440, HUB = { x: 500, y: 210 }, HALF = 42;
type Pos = { x: number; y: number; s: number; o: number };
type Service = "github" | "slack" | "slotagent" | "queue" | "monitor" | "scheduler" | "inventory" | "backup" | "calendar" | "billing";
const SERV: Service[] = ["github", "slack", "github", "monitor", "github", "queue", "slotagent", "github", "scheduler", "github", "slack", "billing", "github",
  "monitor", "inventory", "github", "queue", "slotagent", "github", "calendar", "github", "slack", "backup", "github", "slotagent", "github"];
const KEEP = [1, 2, 3, 5, 6, 8, 9, 18]; // 남는 8개도 서비스가 섞인다
const SIZE: Record<CandidateId, 26 | 8 | 1> = { B: 26, C: 8, A: 1 };
const SEQ: CandidateId[] = ["B", "C", "A", "C"]; // 저절로 넘어가는 순서. 마지막은 추천 묶음에 머문다
const DWELL = 4200, MOVE = 1000;
const INPUTS = [0, 1, 2, 3, 4].map((i) => ({ x: 70, y: 60 + i * 75 }));

const curve = (a: { x: number; y: number }, b: { x: number; y: number }) => { const mx = (a.x + b.x) / 2; return `M${a.x} ${a.y} C${mx} ${a.y}, ${mx} ${b.y}, ${b.x} ${b.y}`; };
const L26 = (i: number): Pos => ({ x: 880 + (i % 2) * 44, y: 22 + Math.floor(i / 2) * 31.5 + (i % 2) * 15, s: 26, o: 1 });
function layout(size: 26 | 8 | 1): Pos[] {
  return SERV.map((_, i) => {
    if (size === 26) return L26(i);
    const k = KEEP.indexOf(i);
    if (k < 0) { const p = L26(i); return { ...p, x: p.x + 40, o: 0 }; }
    if (size === 8) return { x: 900, y: 40 + k * 49, s: 38, o: 1 };
    return { x: 900, y: HUB.y, s: k === 0 ? 56 : 38, o: k === 0 ? 1 : 0 };
  });
}
const icon = (i: number, size: number) => size === 1 && i === KEEP[0] ? "#hf-bundle" : `#hf-${SERV[i]}`;
const miss = (id: CandidateId) => 1 - candidates[id].correct / candidates[id].total;
const percent = (id: CandidateId) => candidates[id].correct / candidates[id].total * 100;
const still = () => typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

type Props = { inserted: CandidateId; reasons: Record<CandidateId, string>; onInsert: (id: CandidateId) => void; onSpinning: (spinning: boolean) => void };

export function HeroFlow({ inserted, reasons, onInsert, onSpinning }: Props) {
  const size = SIZE[inserted];
  const stage = useRef<HTMLDivElement>(null);
  const pulses = useRef<SVGGElement>(null);
  const tiles = useRef<(SVGGElement | null)[]>([]);
  const wires = useRef<(SVGPathElement | null)[]>([]);
  const inWires = useRef<(SVGPathElement | null)[]>([]);
  const pos = useRef<Pos[]>(layout(size));
  const live = useRef({ miss: miss(inserted), visible: false, step: SEQ.indexOf(inserted) });
  live.current.miss = miss(inserted);
  const [paused, setPaused] = useState(false);

  function draw(i: number, p: Pos) {
    const g = tiles.current[i], w = wires.current[i];
    if (!g || !w) return;
    g.setAttribute("transform", `translate(${p.x} ${p.y}) scale(${p.s / 26})`);
    g.style.opacity = String(p.o);
    w.setAttribute("d", curve({ x: HUB.x + HALF, y: HUB.y }, { x: p.x - p.s / 2, y: p.y }));
    w.style.opacity = String(p.o);
  }

  // 묶음이 바뀌면 도구 칸이 새 자리로 미끄러진다 (위쪽 표에서 골라도 같다)
  useEffect(() => {
    const from = pos.current, to = layout(SIZE[inserted]);
    if (still()) { to.forEach((p, i) => draw(i, p)); pos.current = to; return; }
    let frame = 0; const t0 = performance.now();
    onSpinning(true);
    const tick = (now: number) => {
      const k = 1 - Math.pow(1 - Math.min(1, (now - t0) / MOVE), 3);
      const cur = from.map((a, i) => ({ x: a.x + (to[i].x - a.x) * k, y: a.y + (to[i].y - a.y) * k, s: a.s + (to[i].s - a.s) * k, o: a.o + (to[i].o - a.o) * k }));
      cur.forEach((p, i) => draw(i, p)); pos.current = cur;
      if (k < 1) frame = requestAnimationFrame(tick); else onSpinning(false);
    };
    frame = requestAnimationFrame(tick);
    return () => { cancelAnimationFrame(frame); onSpinning(false); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [inserted]);

  // 화면에 보일 때만 움직인다
  useEffect(() => {
    const el = stage.current;
    if (!el || !("IntersectionObserver" in window)) { live.current.visible = true; return; }
    const io = new IntersectionObserver(([e]) => { live.current.visible = e.isIntersecting; }, { threshold: 0.25 });
    io.observe(el);
    return () => io.disconnect();
  }, []);

  // 저절로 다음 묶음으로. 묶음이 바뀔 때마다(직접 골라도) 처음부터 다시 센다. 화면 밖이거나 탭이 숨겨져 있으면 기다렸다 넘긴다
  useEffect(() => {
    if (paused) return;
    let timer = 0;
    const next = () => {
      const s = live.current;
      if (!s.visible || document.hidden) { timer = window.setTimeout(next, 500); return; }
      s.step = (s.step + 1) % SEQ.length;
      onInsert(SEQ[s.step]);
    };
    timer = window.setTimeout(next, DWELL);
    return () => window.clearTimeout(timer);
  }, [inserted, paused, onInsert]);
  useEffect(() => { const s = live.current; if (SEQ[s.step] !== inserted) s.step = SEQ.indexOf(inserted); }, [inserted]);

  // 질문 하나가 빛나는 점으로 질문 칸 → 에이전트 → 도구 하나로 간다. 틀리면 빨강
  useEffect(() => {
    if (still()) return;
    type Pulse = { dot: SVGCircleElement; legs: SVGPathElement[]; leg: number; d: number; tile: SVGGElement; bad: boolean };
    let list: Pulse[] = [], frame = 0, last = performance.now(), acc = 0;
    const shoot = () => {
      const ins = inWires.current.filter(Boolean) as SVGPathElement[];
      const alive = pos.current.map((p, i) => (p.o > 0.9 ? i : -1)).filter((i) => i >= 0);
      if (!alive.length || !pulses.current) return;
      const i = alive[Math.floor(Math.random() * alive.length)], tile = tiles.current[i], w = wires.current[i];
      if (!tile || !w) return;
      const dot = document.createElementNS("http://www.w3.org/2000/svg", "circle");
      dot.setAttribute("r", "4"); dot.setAttribute("class", "hf-pulse");
      pulses.current.append(dot);
      list.push({ dot, legs: [ins[Math.floor(Math.random() * ins.length)], w], leg: 0, d: 0, tile, bad: Math.random() < live.current.miss });
    };
    const tick = (now: number) => {
      const dt = Math.min(48, now - last); last = now;
      if (live.current.visible && !document.hidden) {
        acc += dt;
        while (acc > 150) { acc -= 150; shoot(); }
        list = list.filter((p) => {
          const path = p.legs[p.leg], len = path.getTotalLength();
          p.d += dt * 0.55;
          if (p.d >= len) {
            if (p.leg === 0) { p.leg = 1; p.d = 0; return true; }
            const flash = p.tile.querySelector<SVGRectElement>(".hf-flash");
            flash?.setAttribute("class", `hf-flash ${p.bad ? "bad" : "ok"}`);
            flash?.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 650 });
            p.dot.remove(); return false;
          }
          const pt = path.getPointAtLength(p.d);
          p.dot.setAttribute("cx", String(pt.x)); p.dot.setAttribute("cy", String(pt.y));
          if (p.leg === 1 && p.bad && p.d > len * 0.6) p.dot.classList.add("bad");
          return true;
        });
      } else acc = 0;
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => { cancelAnimationFrame(frame); list.forEach((p) => p.dot.remove()); };
  }, []);

  const pick = (id: CandidateId) => onInsert(id);
  const start = layout(size); // 서버와 브라우저가 같은 첫 그림을 그린다

  return <div className={`hf ${inserted === "C" ? "best" : ""} ${paused ? "paused" : ""}`} ref={stage} style={{ "--hf-dwell": `${DWELL}ms` } as CSSProperties}>
    <div className="hf-cols" aria-hidden="true"><span>질문</span><span>내 에이전트</span><span>도구 {size}개</span></div>
    <svg className="hf-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`질문이 에이전트를 거쳐 도구 ${size}개로 갑니다. 모델과 지시문은 그대로입니다.`}>
      <defs>
        <filter id="hf-glow" x="-200%" y="-200%" width="500%" height="500%"><feGaussianBlur stdDeviation="3" result="b" /><feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge></filter>
        <symbol id="hf-github" viewBox="0 0 24 24"><path fill="currentColor" d="M12 .297c-6.63 0-12 5.373-12 12 0 5.303 3.438 9.8 8.205 11.385.6.113.82-.258.82-.577 0-.285-.01-1.04-.015-2.04-3.338.724-4.042-1.61-4.042-1.61C4.422 18.07 3.633 17.7 3.633 17.7c-1.087-.744.084-.729.084-.729 1.205.084 1.838 1.236 1.838 1.236 1.07 1.835 2.809 1.305 3.495.998.108-.776.417-1.305.76-1.605-2.665-.3-5.466-1.332-5.466-5.93 0-1.31.465-2.38 1.235-3.22-.135-.303-.54-1.523.105-3.176 0 0 1.005-.322 3.3 1.23.96-.267 1.98-.399 3-.405 1.02.006 2.04.138 3 .405 2.28-1.552 3.285-1.23 3.285-1.23.645 1.653.24 2.873.12 3.176.765.84 1.23 1.91 1.23 3.22 0 4.61-2.805 5.625-5.475 5.92.42.36.81 1.096.81 2.22 0 1.606-.015 2.896-.015 3.286 0 .315.21.69.825.57C20.565 22.092 24 17.592 24 12.297c0-6.627-5.373-12-12-12" /></symbol>
        <symbol id="hf-slack" viewBox="0 0 122.8 122.8"><path fill="#e01e5a" d="M25.8 77.6c0 7.1-5.8 12.9-12.9 12.9S0 84.7 0 77.6s5.8-12.9 12.9-12.9h12.9v12.9zm6.5 0c0-7.1 5.8-12.9 12.9-12.9s12.9 5.8 12.9 12.9v32.3c0 7.1-5.8 12.9-12.9 12.9s-12.9-5.8-12.9-12.9V77.6z" /><path fill="#36c5f0" d="M45.2 25.8c-7.1 0-12.9-5.8-12.9-12.9S38.1 0 45.2 0s12.9 5.8 12.9 12.9v12.9H45.2zm0 6.5c7.1 0 12.9 5.8 12.9 12.9s-5.8 12.9-12.9 12.9H12.9C5.8 58.1 0 52.3 0 45.2s5.8-12.9 12.9-12.9h32.3z" /><path fill="#2eb67d" d="M97 45.2c0-7.1 5.8-12.9 12.9-12.9s12.9 5.8 12.9 12.9-5.8 12.9-12.9 12.9H97V45.2zm-6.5 0c0 7.1-5.8 12.9-12.9 12.9s-12.9-5.8-12.9-12.9V12.9C64.7 5.8 70.5 0 77.6 0s12.9 5.8 12.9 12.9v32.3z" /><path fill="#ecb22e" d="M77.6 97c7.1 0 12.9 5.8 12.9 12.9s-5.8 12.9-12.9 12.9-12.9-5.8-12.9-12.9V97h12.9zm0-6.5c-7.1 0-12.9-5.8-12.9-12.9s5.8-12.9 12.9-12.9h32.3c7.1 0 12.9 5.8 12.9 12.9s-5.8 12.9-12.9 12.9H77.6z" /></symbol>
        <symbol id="hf-ask" viewBox="0 0 24 24"><path fill="#315fdf" d="M4 5.5A2.5 2.5 0 0 1 6.5 3h11A2.5 2.5 0 0 1 20 5.5v8a2.5 2.5 0 0 1-2.5 2.5H10l-4.2 3.6c-.5.4-1.3.1-1.3-.6V16A2.5 2.5 0 0 1 4 13.5z" /><circle cx="9" cy="9.5" r="1.2" fill="#fff" /><circle cx="12" cy="9.5" r="1.2" fill="#fff" /><circle cx="15" cy="9.5" r="1.2" fill="#fff" /></symbol>
        <symbol id="hf-bundle" viewBox="0 0 24 24"><path fill="currentColor" d="M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4z" /><path fill="currentColor" opacity=".45" d="M13 13h7v7h-7z" /></symbol>
        <symbol id="hf-slotagent" viewBox="0 0 64 64"><g transform="translate(6.8 0) skewX(-12)"><path fill="currentColor" d="M14 4h34v12H20v6H8V10a6 6 0 0 1 6-6z" /><rect fill="#315fdf" x="16" y="26" width="44" height="12" rx="3" /><path fill="currentColor" d="M8 48h40v6a6 6 0 0 1-6 6H8zM36 42h12v6H36z" /></g></symbol>
        <symbol id="hf-queue" viewBox="0 0 24 24"><g className="hf-line"><rect x="4" y="4" width="16" height="4" rx="1.5" /><rect x="4" y="10" width="16" height="4" rx="1.5" /><rect x="4" y="16" width="16" height="4" rx="1.5" /></g></symbol>
        <symbol id="hf-monitor" viewBox="0 0 24 24"><path className="hf-line" d="M3 12h4l2-5 4 10 2-5h6" /></symbol>
        <symbol id="hf-scheduler" viewBox="0 0 24 24"><g className="hf-line"><circle cx="12" cy="12" r="8" /><path d="M12 8v4l3 2" /></g></symbol>
        <symbol id="hf-inventory" viewBox="0 0 24 24"><g className="hf-line"><path d="M4 8l8-4 8 4v8l-8 4-8-4z" /><path d="M4 8l8 4 8-4M12 12v8" /></g></symbol>
        <symbol id="hf-backup" viewBox="0 0 24 24"><g className="hf-line"><ellipse cx="12" cy="6" rx="7" ry="2.5" /><path d="M5 6v12c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5V6M5 12c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5" /></g></symbol>
        <symbol id="hf-calendar" viewBox="0 0 24 24"><g className="hf-line"><rect x="4" y="5" width="16" height="15" rx="2" /><path d="M4 10h16M9 3v4M15 3v4" /></g></symbol>
        <symbol id="hf-billing" viewBox="0 0 24 24"><g className="hf-line"><circle cx="12" cy="12" r="8" /><path d="M8.5 9l1.6 6 1.9-5 1.9 5 1.6-6M8 12h8" /></g></symbol>
        <symbol id="hf-lock" viewBox="0 0 16 16"><rect x="3" y="7" width="10" height="7" rx="2" fill="currentColor" /><path d="M5.5 7V5a2.5 2.5 0 0 1 5 0v2" fill="none" stroke="currentColor" strokeWidth="1.8" /></symbol>
      </defs>
      <g>
        {INPUTS.map((p, i) => <path key={i} ref={(el) => { inWires.current[i] = el; }} className="hf-wire in" d={curve({ x: p.x + 22, y: p.y }, { x: HUB.x - HALF, y: HUB.y })} />)}
        {start.map((p, i) => <path key={i} ref={(el) => { wires.current[i] = el; }} className={`hf-wire ${KEEP.includes(i) ? "keep" : ""}`}
          d={curve({ x: HUB.x + HALF, y: HUB.y }, { x: p.x - p.s / 2, y: p.y })} style={{ opacity: p.o }} />)}
      </g>
      <g ref={pulses} filter="url(#hf-glow)" />
      {INPUTS.map((p, i) => <g key={i} transform={`translate(${p.x} ${p.y})`}><rect className="hf-tile" x={-22} y={-22} width={44} height={44} rx={11} /><use href="#hf-ask" x={-11} y={-11} width={22} height={22} /></g>)}
      {start.map((p, i) => <g key={i} ref={(el) => { tiles.current[i] = el; }} className="hf-tool" transform={`translate(${p.x} ${p.y}) scale(${p.s / 26})`} style={{ opacity: p.o }}>
        <title>{SERV[i]}</title>
        <rect className="hf-tile" x={-13} y={-13} width={26} height={26} rx={7} />
        <rect className="hf-flash" x={-14} y={-14} width={28} height={28} rx={8} />
        <use href={icon(i, size)} x={-7.15} y={-7.15} width={14.3} height={14.3} />
      </g>)}
      <g transform={`translate(${HUB.x} ${HUB.y})`}>
        <circle className="hf-ring" r={62} />
        <rect className="hf-tile hub" x={-HALF} y={-HALF} width={HALF * 2} height={HALF * 2} rx={20} />
        <use href="#hf-slotagent" x={-24} y={-24} width={48} height={48} className="hf-mark" />
        <g transform="translate(0 74)" className="hf-chip">
          <rect x={-62} y={-13} width={124} height={26} rx={13} />
          <use href="#hf-lock" x={-50} y={-6} width={12} height={12} />
          <text x={7} y={4.5} textAnchor="middle">모델 · 지시문</text>
        </g>
      </g>
    </svg>
    <p className="hf-keep" aria-hidden="true">모델 · 지시문은 그대로입니다</p>
    {/* 후보 카드 세 장: 숫자·판정·고르기를 한곳에. 장면에 나온 묶음의 카드가 떠오르고, 아래 막대가 차면 다음 카드로 */}
    <div className="hf-cards" role="group" aria-label="도구 묶음 고르기">
      {(["B", "C", "A"] as CandidateId[]).map((id) => { const c = candidates[id]; return <button key={id} type="button" className="hf-card" aria-pressed={inserted === id} onClick={() => pick(id)}
        aria-label={`${c.name} 도구 ${c.size}개, 정답률 ${percent(id).toFixed(1)}%, 회당 ₩${c.perRun.toFixed(2)}, ${c.label}`}>
        <span className="hf-card-name">{c.name} · {c.size}개</span>
        <b className="hf-card-acc">{percent(id).toFixed(1)}%</b>
        <span className="hf-card-cost">회당 ₩{c.perRun.toFixed(2)}</span>
        <span className={`hf-card-label ${id === "C" ? "cond" : id === "A" ? "hold" : ""}`}>{c.label}</span>
        {inserted === id && <i key={`${id}-${paused}`} className="hf-timer" aria-hidden="true" />}
      </button>; })}
    </div>
    <div className="hf-say">
      <p aria-live="polite"><span className="sr-only">판정 · {candidates[inserted].name}: {candidates[inserted].label}. </span>{reasons[inserted]}</p>
      <button type="button" className="hf-pause" aria-label={paused ? "자동 넘기기 다시 시작" : "자동 넘기기 멈추기"} onClick={() => setPaused(!paused)}>
        {paused ? <Play size={15} aria-hidden="true" /> : <Pause size={15} aria-hidden="true" />}
      </button>
    </div>
  </div>;
}
