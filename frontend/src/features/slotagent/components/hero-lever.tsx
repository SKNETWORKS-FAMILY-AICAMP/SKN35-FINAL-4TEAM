"use client";

import { useEffect, useRef, useState, type CSSProperties, type MouseEvent, type PointerEvent } from "react";
import { candidates, type CandidateId } from "@/features/slotagent/mocks/demo";

/*
 * 홈 첫 화면의 레버 장면. 아치 레일 위 도구 묶음 세 개 중 꼭대기에 있는 것이 '끼운 도구'.
 * 레버를 당기면(끌어내리기, 누르기, 키보드) 묶음이 레일을 돌아 다음 묶음이 꼭대기에 멈춘다.
 * 레버를 못 찾는 사람을 위해 묶음을 직접 눌러도 바뀐다.
 * 좌표는 780×460 논리 좌표이고, 화면에서는 퍼센트와 컨테이너 단위로 늘고 준다.
 */
const W = 780, H = 460;
const RAIL: [number, number][] = [[40, 350], [170, 170], [380, 170], [520, 400]];
const RAIL_PATH = "M 40 350 C 170 170, 380 170, 520 400";
const PIVOT = { x: 520, y: 400 };
const REST = 30, MAX = 100, PULL = 76; // 레버 각도(도). PULL 을 넘겨 놓아야 돌아간다

function bezier(t: number): [number, number] {
  const u = 1 - t, [a, b, c, d] = RAIL;
  const f = (i: 0 | 1) => u * u * u * a[i] + 3 * u * u * t * b[i] + 3 * u * t * t * c[i] + t * t * t * d[i];
  return [f(0), f(1)];
}
// 서버와 브라우저가 같은 자리를 그리도록 DOM 없이 길이표를 만든다.
const table = (() => {
  const rows: { len: number; x: number; y: number }[] = [];
  let len = 0, prev = bezier(0);
  for (let i = 0; i <= 400; i++) {
    const p = bezier(i / 400);
    len += Math.hypot(p[0] - prev[0], p[1] - prev[1]);
    rows.push({ len, x: p[0], y: p[1] });
    prev = p;
  }
  return rows;
})();
const LENGTH = table[table.length - 1].len;
const PEAK = table.reduce((a, b) => (b.y < a.y ? b : a)).len;
const SLOTS = [PEAK * 0.3, PEAK, PEAK + (LENGTH - PEAK) * 0.6]; // 왼쪽, 꼭대기(끼운 자리), 오른쪽

function pointAt(d: number) {
  const len = Math.max(0, Math.min(LENGTH, d));
  let i = 1;
  while (i < table.length - 1 && table[i].len < len) i++;
  const a = table[i - 1], b = table[i], k = b.len === a.len ? 0 : (len - a.len) / (b.len - a.len);
  return { x: a.x + (b.x - a.x) * k, y: a.y + (b.y - a.y) * k };
}
const peakPoint = pointAt(PEAK);
const pct = (v: number, of: number) => `${Math.round((v / of) * 10000) / 100}%`;

/** 묶음이 u 칸째에 있을 때의 자리. 오른쪽 끝 칸에서 다음으로 넘어갈 땐 레버 쪽으로 빠졌다가 왼쪽 끝에서 다시 들어온다. */
function place(u: number) {
  const f = ((u % 3) + 3) % 3, seg = Math.floor(f), t = f - seg;
  let d: number, opacity = 1;
  if (seg < 2) d = SLOTS[seg] + (SLOTS[seg + 1] - SLOTS[seg]) * t;
  else if (t < 0.5) { d = SLOTS[2] + (LENGTH - SLOTS[2]) * t * 2; opacity = 1 - t * 2; }
  else { d = SLOTS[0] * (t - 0.5) * 2; opacity = (t - 0.5) * 2; }
  const p = pointAt(d);
  return { left: pct(p.x, W), top: pct(p.y, H), opacity: Math.round(opacity * 100) / 100, turn: Math.max(0.08, Math.abs(Math.cos(Math.PI * u))), z: Math.round(p.y) };
}

const mod3 = (n: number) => ((n % 3) + 3) % 3;
const stillMotion = () => typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

type Props = {
  ring: CandidateId[];
  inserted: CandidateId;
  onInsert: (id: CandidateId) => void;
  onSpinning: (spinning: boolean) => void;
};

export function HeroLever({ ring, inserted, onInsert, onSpinning }: Props) {
  const [offset, setOffset] = useState(() => mod3(1 - ring.indexOf(inserted)));
  const [busy, setBusy] = useState(false);
  const [used, setUsed] = useState(false); // 한 번 당기면 레버 흔들기만 멈춘다. 말풍선과 점선 화살표는 계속 둔다
  const scene = useRef<HTMLDivElement>(null);
  const arm = useRef<HTMLDivElement>(null);
  const coins = useRef<(HTMLButtonElement | null)[]>([]);
  const frame = useRef(0);
  const live = useRef({ offset, busy: false, drag: null as null | { angle: number; moved: boolean } });
  live.current.offset = offset;
  useEffect(() => () => cancelAnimationFrame(frame.current), []);

  const atPeak = (off: number) => ring[mod3(1 - off)];

  function paint(off: number) {
    ring.forEach((_, i) => {
      const el = coins.current[i];
      if (!el) return;
      const p = place(i + off);
      Object.assign(el.style, { left: p.left, top: p.top, opacity: String(p.opacity), zIndex: String(p.z) });
      el.style.setProperty("--turn", String(p.turn));
    });
  }

  function roll(steps: number, ms: number, ease: (x: number) => number) {
    if (live.current.busy || steps === 0) return;
    live.current.busy = true; setBusy(true); onSpinning(true);
    const from = live.current.offset, duration = stillMotion() ? 0 : ms, start = performance.now();
    const tick = (now: number) => {
      const x = duration ? Math.min(1, (now - start) / duration) : 1;
      paint(from + steps * ease(x));
      if (x < 1) { frame.current = requestAnimationFrame(tick); return; }
      const end = from + steps;
      live.current.offset = end; live.current.busy = false;
      setOffset(end); setBusy(false); onSpinning(false); onInsert(atPeak(end));
    };
    frame.current = requestAnimationFrame(tick);
  }
  const spin = () => { setUsed(true); roll(7, 2200, (x) => 1 - Math.pow(1 - x, 4)); }; // 두 바퀴 돌고 다음 묶음에서 멈춤
  const pickCoin = (i: number) => {
    const steps = mod3(1 - live.current.offset - i);
    roll(steps, 650 + steps * 250, (x) => (x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2));
  };

  const setAngle = (a: number) => arm.current?.style.setProperty("--lever-a", `${a}deg`);
  function angleOf(event: PointerEvent) {
    const box = scene.current!.getBoundingClientRect();
    const x = ((event.clientX - box.left) / box.width) * W - PIVOT.x, y = ((event.clientY - box.top) / box.height) * H - PIVOT.y;
    return Math.max(REST, Math.min(MAX, (Math.atan2(x, -y) * 180) / Math.PI));
  }
  function pullOnce() {
    if (live.current.busy) return;
    arm.current?.classList.add("back");
    setAngle(MAX);
    window.setTimeout(() => { setAngle(REST); spin(); }, stillMotion() ? 0 : 240);
  }
  const knob = {
    onPointerDown(event: PointerEvent<HTMLButtonElement>) {
      if (live.current.busy) return;
      live.current.drag = { angle: REST, moved: false };
      event.currentTarget.setPointerCapture(event.pointerId);
      arm.current?.classList.remove("back");
      setUsed(true);
    },
    onPointerMove(event: PointerEvent<HTMLButtonElement>) {
      const drag = live.current.drag;
      if (!drag) return;
      drag.angle = angleOf(event); drag.moved ||= drag.angle > REST + 4;
      setAngle(drag.angle);
    },
    onPointerUp() {
      const drag = live.current.drag;
      if (!drag) return;
      live.current.drag = null;
      arm.current?.classList.add("back");
      setAngle(REST);
      if (drag.angle >= PULL) spin(); else if (!drag.moved) pullOnce();
    },
    onPointerCancel() { live.current.drag = null; arm.current?.classList.add("back"); setAngle(REST); },
    // 포인터 클릭은 onPointerUp 에서 처리. 키보드와 보조기기의 누르기(detail 0)만 여기서 받는다.
    onClick(event: MouseEvent) { if (event.detail === 0) pullOnce(); },
  };

  return (
    <div className={`hm-lever ${busy ? "spinning" : ""} ${used ? "used" : ""}`}>
      <div className="hm-scene" ref={scene}>
        <svg className="hm-rail" viewBox={`0 0 ${W} ${H}`} aria-hidden="true">
          <path d={RAIL_PATH} className="shade" transform="translate(0 10)" />
          <path d={RAIL_PATH} className="body" />
          <path d={RAIL_PATH} className="line" />
          <path d="M 655 228 A 220 220 0 0 1 738 404" className="guide" markerEnd="url(#hm-tip)" />
          <defs><marker id="hm-tip" viewBox="0 0 10 10" refX="5" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0 0 10 5 0 10z" /></marker></defs>
        </svg>
        <span className="hm-seat" aria-hidden="true" style={{ left: pct(peakPoint.x, W), top: pct(peakPoint.y, H) }}><span>끼운 도구</span></span>
        <div role="group" aria-labelledby="hm-hint">
          {ring.map((id, i) => {
            const c = candidates[id], p = place(i + offset);
            return (
              <button key={id} ref={(el) => { coins.current[i] = el; }} type="button" className={`hm-coin ${atPeak(offset) === id ? "in" : ""}`}
                style={{ left: p.left, top: p.top, opacity: p.opacity, zIndex: p.z, "--turn": p.turn } as CSSProperties}
                aria-pressed={inserted === id} disabled={busy} onClick={() => pickCoin(i)}>
                <span className="disc" aria-hidden="true">
                  {id === "A" ? <ToolMark name="custom" /> : <b>{c.size}</b>}
                  <span className="marks"><ToolMark name="github" /><ToolMark name="slack" /></span>
                </span>
                <span className="cap"><strong>{c.name}</strong> <small>도구 {c.size}개</small></span>
              </button>
            );
          })}
        </div>
        <span className="hm-base" aria-hidden="true"><b>SlotAgent</b><i /></span>
        <div className="hm-arm back tease" ref={arm} style={{ left: pct(PIVOT.x, W), top: pct(PIVOT.y, H) }}>
          <span className="stick" aria-hidden="true" />
          <button type="button" className="knob" aria-label="레버 당기기, 다음 도구 묶음으로 바꾸기" disabled={busy} {...knob} />
        </div>
        <span className="hm-pivot" aria-hidden="true" style={{ left: pct(PIVOT.x, W), top: pct(PIVOT.y, H) }} />
        <span className="hm-bubble" aria-hidden="true">아래로 당겨서 도구 바꾸기</span>
      </div>
      <button type="button" className="hm-btn quiet hm-spin" disabled={busy} onClick={() => pullOnce()}>레버 당겨서 다른 도구로 바꾸기</button>
    </div>
  );
}

/** 예시 에이전트가 쓰는 서비스(GitHub, Slack)의 공식 로고와, 직접 만든 묶음 도구 표시. */
function ToolMark({ name }: { name: "github" | "slack" | "custom" }) {
  if (name === "github") return <svg className="mark" viewBox="0 0 24 24"><path fill="currentColor" d="M12 .297c-6.63 0-12 5.373-12 12 0 5.303 3.438 9.8 8.205 11.385.6.113.82-.258.82-.577 0-.285-.01-1.04-.015-2.04-3.338.724-4.042-1.61-4.042-1.61C4.422 18.07 3.633 17.7 3.633 17.7c-1.087-.744.084-.729.084-.729 1.205.084 1.838 1.236 1.838 1.236 1.07 1.835 2.809 1.305 3.495.998.108-.776.417-1.305.76-1.605-2.665-.3-5.466-1.332-5.466-5.93 0-1.31.465-2.38 1.235-3.22-.135-.303-.54-1.523.105-3.176 0 0 1.005-.322 3.3 1.23.96-.267 1.98-.399 3-.405 1.02.006 2.04.138 3 .405 2.28-1.552 3.285-1.23 3.285-1.23.645 1.653.24 2.873.12 3.176.765.84 1.23 1.91 1.23 3.22 0 4.61-2.805 5.625-5.475 5.92.42.36.81 1.096.81 2.22 0 1.606-.015 2.896-.015 3.286 0 .315.21.69.825.57C20.565 22.092 24 17.592 24 12.297c0-6.627-5.373-12-12-12" /></svg>;
  if (name === "slack") return <svg className="mark" viewBox="0 0 122.8 122.8"><path fill="#e01e5a" d="M25.8 77.6c0 7.1-5.8 12.9-12.9 12.9S0 84.7 0 77.6s5.8-12.9 12.9-12.9h12.9v12.9zm6.5 0c0-7.1 5.8-12.9 12.9-12.9s12.9 5.8 12.9 12.9v32.3c0 7.1-5.8 12.9-12.9 12.9s-12.9-5.8-12.9-12.9V77.6z" /><path fill="#36c5f0" d="M45.2 25.8c-7.1 0-12.9-5.8-12.9-12.9S38.1 0 45.2 0s12.9 5.8 12.9 12.9v12.9H45.2zm0 6.5c7.1 0 12.9 5.8 12.9 12.9s-5.8 12.9-12.9 12.9H12.9C5.8 58.1 0 52.3 0 45.2s5.8-12.9 12.9-12.9h32.3z" /><path fill="#2eb67d" d="M97 45.2c0-7.1 5.8-12.9 12.9-12.9s12.9 5.8 12.9 12.9-5.8 12.9-12.9 12.9H97V45.2zm-6.5 0c0 7.1-5.8 12.9-12.9 12.9s-12.9-5.8-12.9-12.9V12.9C64.7 5.8 70.5 0 77.6 0s12.9 5.8 12.9 12.9v32.3z" /><path fill="#ecb22e" d="M77.6 97c7.1 0 12.9 5.8 12.9 12.9s-5.8 12.9-12.9 12.9-12.9-5.8-12.9-12.9V97h12.9zm0-6.5c-7.1 0-12.9-5.8-12.9-12.9s5.8-12.9 12.9-12.9h32.3c7.1 0 12.9 5.8 12.9 12.9s-5.8 12.9-12.9 12.9H77.6z" /></svg>;
  return <svg className="mark big" viewBox="0 0 24 24"><path fill="currentColor" d="M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4z" /><path fill="currentColor" opacity=".45" d="M13 13h7v7h-7z" /></svg>;
}
