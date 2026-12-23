"use client";

import { useLayoutEffect, useRef, useState, type RefObject } from "react";
import {
  BookOpen, Calendar, ChartColumn, Cloud, Code, Database, FileText, Folder, GitBranch, Github, Globe, Image,
  Link, Lock, Mail, MapPin, MessageSquare, Search, Slack, Table, Terminal, Users, Zap, type LucideIcon,
} from "lucide-react";

/*
 * 홈 첫 진입 인트로 (약 4.2초, 세션당 한 번). 모든 시간은 SLOW 배로 늘려 튼다.
 * 도구 타일 격자가 켜지고 → S의 남색 두 조각이 맞물리고 → 격자 속 파란 GitHub 타일이 날아와 S의 빈 가운데에 끼워지고
 * → 워드마크가 한 글자씩 나온 뒤 → 로고가 헤더의 실제 로고 자리로 내려앉으며 히어로가 떠오른다.
 * 틀지 말지는 layout.tsx 의 첫 스크립트가 정해 <html data-intro="1"> 로 알린다(그려지기 전에 히어로를 숨겨 깜빡이지 않게).
 * 누르기·키·휠 중 하나만 있어도 끝 장면으로 건너뛴다.
 */
export const INTRO_SEEN_KEY = "slotagent-intro-seen";
// 마지막 Github 가 '바꿔 끼울 도구'. 아이콘은 종류별로 한 번만 그려 두고, 타일 100여 개는 그 마크업을 복사해 한 번에 넣는다
// (타일마다 React 컴포넌트로 그리면 첫 프레임이 0.2초가량 멈춘다)
const ICONS: LucideIcon[] = [Database, Search, Mail, Calendar, FileText, Cloud, Code, Table, Slack, Folder, Link, Terminal,
  GitBranch, MessageSquare, Image, ChartColumn, Lock, Globe, BookOpen, Users, Zap, MapPin, Github];
const PICK_ICON = ICONS.length - 1;
const EASE = "cubic-bezier(.2, .8, .2, 1)";
const SLOW = 1.6; // 처음 2.6초 짜리로 짠 장면을 이만큼 늘려 튼다. "너무 빨리 끝난다"는 의견에 따라 1 → 1.6
const GAP = 84; // 타일 간격(px). 타일 수가 곧 비용이라 화면을 다 채우지 않고 로고 둘레만 깐다

type Tile = { x: number; y: number; d: number; a: number; icon: number; pick: boolean };
type Scene = { tiles: Tile[]; cx: number; cy: number };

function layout(): Scene {
  const cx = window.innerWidth / 2, cy = Math.min(window.innerHeight * 0.44, 380);
  const c0 = Math.floor(-cx / GAP) - 1, c1 = Math.ceil((window.innerWidth - cx) / GAP) + 1;
  const r0 = Math.floor(-cy / GAP) - 1, r1 = Math.ceil((window.innerHeight - cy) / GAP) + 1;
  const tiles: Tile[] = [];
  let best = Infinity, bi = 0, i = 0;
  for (let r = r0; r <= r1; r++) for (let c = c0; c <= c1; c++) {
    const ox = c * GAP + (r % 2 ? GAP / 2 : 0), oy = r * GAP;
    const x = cx + ox - 28, y = cy + oy - 28, d = Math.hypot(ox, oy);
    // 가운데는 비우고 바깥으로 갈수록 옅게. 예전엔 격자 전체에 원형 마스크를 씌웠는데, 마스크는 매 프레임 다시 그려야 해서 타일마다 투명도를 정해 둔다
    const a = d < 100 ? 0 : d < 190 ? (d - 100) / 90 : Math.max(0, 1 - (d - 190) / 420);
    if (a < 0.12 || x < -56 || y < -56 || x > window.innerWidth || y > window.innerHeight) continue;
    const near = Math.hypot(ox - 210, oy + 70); // 로고 오른쪽 위에 있는 타일 하나를 '바꿔 끼울 도구'로 고른다
    if (near < best) { best = near; bi = i; }
    tiles.push({ x, y, d, a, icon: (i * 7 + (r - r0) * 3) % PICK_ICON, pick: false });
    i++;
  }
  tiles[bi] = { ...tiles[bi], icon: PICK_ICON, pick: true };
  return { tiles, cx, cy };
}

export function HomeIntro({ root }: { root: RefObject<HTMLDivElement | null> }) {
  const [scene, setScene] = useState<Scene | null>(null);
  const layer = useRef<HTMLDivElement>(null);

  // 그려지기 전에 정한다. 이번 세션에 이미 봤으면 다시 틀지 않는다.
  useLayoutEffect(() => {
    if (document.documentElement.dataset.intro !== "1") return;
    if (window.scrollY > 0 || typeof document.body.animate !== "function") { delete document.documentElement.dataset.intro; return; }
    try { sessionStorage.setItem(INTRO_SEEN_KEY, "1"); } catch { /* 저장소가 막혀도 인트로는 한 번 튼다 */ }
    setScene(layout());
  }, []);

  useLayoutEffect(() => {
    const el = layer.current, page = root.current;
    if (!scene || !el || !page) return;
    const q = <T extends Element>(sel: string, from: ParentNode = el) => [...from.querySelectorAll<T>(sel)];
    const one = <T extends Element>(sel: string, from: ParentNode = el) => from.querySelector<T>(sel)!;
    const anims: Animation[] = [];
    const an = (target: Element, frames: Keyframe[], o: KeyframeAnimationOptions) => {
      const a = target.animate(frames, { fill: "both", easing: EASE, ...o, duration: Number(o.duration ?? 0) * SLOW, delay: (o.delay ?? 0) * SLOW });
      a.pause(); // 첫 장면만 그려 두고, 페이지가 붙는 무거운 첫 프레임이 지난 뒤 한꺼번에 튼다
      anims.push(a);
      return a;
    };
    const html = document.documentElement;
    const lockup = one<HTMLDivElement>(".hm-intro-lockup"), bar = one<SVGRectElement>(".hm-intro-bar");
    const fly = one<HTMLDivElement>(".hm-intro-fly"), ring = one<HTMLDivElement>(".hm-intro-ring");
    const tag = one<HTMLParagraphElement>(".hm-intro-tag"), grid = one<HTMLDivElement>(".hm-intro-grid");
    const brand = one<HTMLElement>(".hm-brand", page);
    const svgs = q<SVGSVGElement>(".hm-intro-icons svg").map((s) => s.outerHTML);
    grid.innerHTML = scene.tiles.map((t) => `<div class="hm-intro-tile" style="left:${t.x}px;top:${t.y}px">${svgs[t.icon]}</div>`).join("");
    const tileEls = q<HTMLDivElement>(".hm-intro-tile"), pickEl = tileEls[scene.tiles.findIndex((t) => t.pick)];

    // 0. 로고는 헤더의 실제 로고 자리에 두고, 화면 가운데로 옮겨 키운 모습에서 출발한다
    const target = brand.getBoundingClientRect();
    Object.assign(lockup.style, { left: `${target.left}px`, top: `${target.top}px`, height: `${target.height}px` });
    const lr = lockup.getBoundingClientRect(), mark = one<SVGSVGElement>("svg", lockup).getBoundingClientRect();
    const sc = Math.min(2.2, (window.innerWidth - 48) / lr.width);
    const ox = lr.left + lr.width / 2, oy = lr.top + lr.height / 2, px = mark.left + mark.width / 2;
    const farLogo = `translate(${scene.cx - ox - sc * (px - ox)}px, ${scene.cy - oy}px) scale(${sc})`;
    const farAll = `translate(${scene.cx - ox}px, ${scene.cy - oy}px) scale(${sc})`;
    an(lockup, [{ transform: farLogo }, { transform: farLogo, offset: .55, easing: EASE }, { transform: farAll, offset: .66 },
      { transform: farAll, offset: .76, easing: EASE }, { transform: "none" }], { duration: 2500, easing: "linear" });
    tag.style.top = `${scene.cy + 64}px`;

    // 1. 도구 격자가 가운데서 바깥으로 물결처럼 켜진다
    tileEls.forEach((t, i) => an(t, [{ opacity: 0, transform: "scale(.5)" }, { opacity: scene.tiles[i].a, transform: "none" }], { duration: 500, delay: Math.min(scene.tiles[i].d * 1.1, 700) }));
    // 2. S의 위·아래 남색 조각이 맞물린다
    an(one(".hm-intro-top"), [{ transform: "translateX(-46px)", opacity: 0 }, { transform: "none", opacity: 1 }], { duration: 520, delay: 350 });
    an(one(".hm-intro-bottom"), [{ transform: "translateX(46px)", opacity: 0 }, { transform: "none", opacity: 1 }], { duration: 520, delay: 350 });
    // 3. 파란 타일이 켜졌다가(0.65초) S의 빈 가운데로 날아가 막대가 된다(0.9~1.32초). 떠난 자리엔 점선 빈칸이 남는다
    const lit = { background: "var(--intro-b)", borderColor: "var(--intro-b)", color: "var(--paper)" };
    an(pickEl, [{ background: "var(--intro-tile)", borderColor: "var(--intro-line)", color: "var(--intro-ico)" }, lit], { duration: 220, delay: 650 });
    an(pickEl, [lit, { background: "transparent", borderColor: "var(--intro-b)", borderStyle: "dashed", color: "transparent" }], { duration: 200, delay: 1330, fill: "forwards" });
    an(pickEl, [{ visibility: "hidden" }, { visibility: "hidden" }], { duration: 430, delay: 900, easing: "linear", fill: "none" });
    // 날아가는 타일은 위치·크기를 바꾸면 매 프레임 레이아웃을 다시 계산하므로, 자리는 고정하고 transform 으로만 옮기고 줄인다
    const to = bar.getBoundingClientRect(), pick = scene.tiles.find((t) => t.pick)!;
    const barW = to.width - to.height * Math.tan(Math.PI / 15), bx = to.left + to.width / 2 - 28 - pick.x, by = to.top + to.height / 2 - 28 - pick.y;
    Object.assign(fly.style, { left: `${pick.x}px`, top: `${pick.y}px` });
    an(fly, [
      { transform: "none" },
      { transform: `translate(${bx / 2}px, ${Math.min(0, by) - 50}px) skewX(-6deg) scale(.9, .6)`, offset: .5 },
      { transform: `translate(${bx}px, ${by}px) skewX(-12deg) scale(${barW / 56}, ${to.height / 56})` },
    ], { duration: 420, delay: 900, easing: "cubic-bezier(.5, 0, .2, 1)" });
    an(fly, [{ opacity: 1 }, { opacity: 1 }], { duration: 430, delay: 900, easing: "linear", fill: "none" });
    an(one("svg", fly), [{ opacity: 1 }, { opacity: 0 }], { duration: 200, delay: 900 });
    an(bar, [{ opacity: 0 }, { opacity: 1 }], { duration: 30, delay: 1320, easing: "linear" });
    // 끼워지는 순간: 막대가 살짝 지나쳤다 돌아오고, 고리가 퍼지며 격자가 한 번 출렁인다
    an(bar, [{ transform: "translateX(5px)" }, { transform: "translateX(-2px)" }, { transform: "none" }], { duration: 260, delay: 1320, composite: "add" });
    Object.assign(ring.style, { left: `${to.left + to.width / 2}px`, top: `${to.top + to.height / 2}px` });
    an(ring, [{ opacity: .7, transform: "scale(.3)" }, { opacity: 0, transform: "scale(5)" }], { duration: 700, delay: 1330, easing: "ease-out" });
    tileEls.forEach((t, i) => { if (t !== pickEl) an(t, [{ transform: "none" }, { transform: "translateY(-6px) scale(1.06)" }, { transform: "none" }], { duration: 420, delay: 1330 + scene.tiles[i].d * 0.9, easing: "ease-out", fill: "none" }); });
    // 4. 워드마크가 한 글자씩, 대표 문구가 잠깐
    q(".hm-intro-word span").forEach((s, i) => an(s, [{ opacity: 0, transform: "translateY(10px)" }, { opacity: 1, transform: "none" }], { duration: 320, delay: 1380 + i * 40 }));
    an(tag, [{ opacity: 0, transform: "translateY(8px)" }, { opacity: 1, transform: "none", offset: .35 }, { opacity: 1, transform: "none", offset: .7 }, { opacity: 0, transform: "translateY(-8px)" }], { duration: 900, delay: 1450, easing: "ease-in-out" });
    // 5. 로고가 헤더로 내려앉는 동안 인트로 층이 걷히고, 실제 히어로가 아래에서 떠오른다
    let reveal = 0;
    an(grid, [{ opacity: 1 }, { opacity: 0 }], { duration: 650, delay: 1950 });
    an(one(".hm-intro-back"), [{ opacity: 1 }, { opacity: 0 }], { duration: 550, delay: 1950 });
    const settle: Keyframe[] = [{ opacity: 0 }, { opacity: 0, offset: .999 }, { opacity: 1 }];
    an(brand, settle, { duration: 2500, easing: "linear", fill: "backwards" });
    q<HTMLElement>(".hm-bar > :not(.hm-brand)", page).forEach((x) => an(x, [{ opacity: 0 }, { opacity: 1 }], { duration: 400, delay: 2250, fill: "backwards" }));
    q<HTMLElement>(".hm-lead > *", page).forEach((x, i) => an(x, [{ opacity: 0, transform: "translateY(36px)" }, { opacity: 1, transform: "none" }], { duration: 620, delay: 2000 + i * 90, fill: "backwards" }));
    q<HTMLElement>(".hm-stage", page).forEach((x) => an(x, [{ opacity: 0, transform: "translateY(60px) scale(.96)" }, { opacity: 1, transform: "none" }], { duration: 720, delay: 2150, fill: "backwards" }));
    const last = an(lockup, [{ opacity: 1 }, { opacity: 1 }], { duration: 2600, easing: "linear" });

    let ended = false, f1 = 0, f2 = 0;
    f1 = requestAnimationFrame(() => { f2 = requestAnimationFrame(() => {
      anims.forEach((a) => a.play());
      reveal = window.setTimeout(() => { delete html.dataset.intro; }, 1900 * SLOW);
    }); });
    const end = () => {
      if (ended) return;
      ended = true;
      window.clearTimeout(reveal);
      delete html.dataset.intro;
      setScene(null);
    };
    last.onfinish = end;
    // 끝 알림(onfinish)은 다음 프레임에야 오므로, 건너뛸 때는 기다리지 않고 바로 정리한다
    const skip = () => { anims.forEach((a) => { try { a.finish(); } catch { /* 이미 끝났거나 취소됨 */ } }); end(); };
    const events = ["pointerdown", "keydown", "wheel", "touchmove"] as const;
    events.forEach((e) => window.addEventListener(e, skip, { passive: true }));
    return () => {
      events.forEach((e) => window.removeEventListener(e, skip));
      cancelAnimationFrame(f1); cancelAnimationFrame(f2);
      window.clearTimeout(reveal);
      last.onfinish = null;
      anims.forEach((a) => a.cancel());
      delete html.dataset.intro;
    };
  }, [scene, root]);

  if (!scene) return null;
  return <div className="hm-intro-layer" ref={layer} aria-hidden="true">
    <div className="hm-intro-back" />
    <div className="hm-intro-icons" hidden>{ICONS.map((Icon, i) => <Icon key={i} size={24} strokeWidth={1.8} />)}</div>
    <div className="hm-intro-grid" />
    <div className="hm-intro-lockup">
      <svg viewBox="0 0 64 64"><g transform="translate(6.8 0) skewX(-12)">
        <path className="hm-intro-top" d="M14 4h34v12H20v6H8V10a6 6 0 0 1 6-6z" />
        <rect className="hm-intro-bar" x="16" y="26" width="44" height="12" rx="3" />
        <path className="hm-intro-bottom" d="M8 48h40v6a6 6 0 0 1-6 6H8zM36 42h12v6H36z" />
      </g></svg>
      <span className="hm-intro-word">{[..."SlotAgent"].map((c, i) => <span key={i}>{c}</span>)}</span>
    </div>
    <p className="hm-intro-tag">바꾸기 전, 시험해 보세요</p>
    <div className="hm-intro-fly"><Github size={24} strokeWidth={1.8} /></div>
    <div className="hm-intro-ring" />
  </div>;
}
