"use client";

import Link from "next/link";
import { PolicyLinks } from "./policy-dialogs";
import { useEffect, useRef, useState } from "react";
import { ArrowUp, ExternalLink, Moon, Sun } from "lucide-react";
import { AccountButton, showsMenu, type AccountState } from "./account-link";
import { candidates, won, type CandidateId } from "@/features/slotagent/mocks/demo";
import { detailMetrics } from "@/features/slotagent/mocks/result-detail";
import { signed } from "@/features/slotagent/mocks/example-verdict";
import { CountUp } from "./count-up";
import { StepPicks } from "./step-picks";
import { SpecRead } from "./spec-read";
import { HeroFlow } from "./hero-flow";
import { HomeIntro } from "./home-intro";
import { AppNav, PublicNav } from "./public-nav";

type Destination = "test" | "agents" | "history" | "account";
type Props = {
  account: AccountState;
  theme: "light" | "dark";
  dailyCalls: number;
  onTheme: () => void;
  onNavigate: (view: Destination) => void;
  onStart: () => void;
  /** 예시 에이전트를 불러온 채로 새 비교를 연다 */
  onExample: () => void;
  onRegister: () => void;
};

const order: CandidateId[] = ["B", "C", "A"];
const sourceNote = "연습용 GitHub 데이터로 46문제를 2번씩 푼 예시예요 · 채점 확인 전";

// 판정 구간은 규칙을 설명하려고 그린 값이며 측정 결과가 아닙니다. 축은 -15 ~ +15%p.
const verdicts = [
  { name: "채택", tone: "adopt", from: 2, to: 11, rule: "기준보다 성능이 우수하고 채택 조건을 충족했어요." },
  { name: "조건부 채택", tone: "cond", from: -3, to: 8, rule: "성능 저하가 허용 범위 이내이며, 사전에 설정한 비용 또는 속도 등의 개선 조건을 충족했어요." },
  { name: "판단 보류", tone: "hold", from: -9, to: 9, rule: "현재 근거만으로는 채택 여부를 결정하기 어려워 추가 확인이 필요해요." },
  { name: "기각", tone: "reject", from: -14, to: -6, rule: "성능 저하 또는 금지 행동 등의 기각 기준에 해당해 교체를 권장하지 않아요." },
];
// 1단계 그림. public/examples/agent-spec.json 의 앞부분을 줄여 보여 준다.
const tones: Record<CandidateId, string> = { B: "base", C: "cond", A: "hold" };
const heroReason: Record<CandidateId, string> = {
  B: "다른 도구와 견줄 기준이에요.",
  C: "확신하긴 이르지만, 비용이 줄었어요.",
  A: "비용은 줄었지만, 더 많이 틀릴 수 있어요.",
};
const onAxis = (value: number) => `${((value + 15) / 30) * 100}%`;
const callOptions = [100, 300, 500, 1000];

export function HomePage({ account, theme, dailyCalls, onTheme, onNavigate, onStart, onExample, onRegister }: Props) {
  const [inserted, setInserted] = useState<CandidateId>("B"); // 첫 화면은 지금 쓰는 도구 26개에서 시작해 저절로 넘어간다
  const [calls, setCalls] = useState(Math.min(dailyCalls, 1000));
  const [spinning, setSpinning] = useState(false);
  const base = candidates.B;
  const options = [...new Set([...callOptions, calls])].sort((a, b) => a - b);

  const root = useRef<HTMLDivElement>(null);
  const path = useRef<HTMLDivElement>(null);
  const board = useRef<HTMLDivElement>(null);
  // 결과 표: 처음 보일 때 파란 띠가 한 줄씩 읽고 내려간 뒤, 가장 나은 줄만 잠깐 밝게 두고 결정 막대를 펼친다(한 번만).
  // 움직임 줄이기·JS 없는 화면에서는 결정 막대가 처음부터 펼쳐져 있다(CSS 기본값)
  useEffect(() => {
    const node = board.current;
    if (!node) return;
    const band = node.querySelector<HTMLElement>(".hm-scan");
    const rows = [...node.querySelectorAll<HTMLElement>("tbody tr")];
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches || !("IntersectionObserver" in window) || !band || !rows.length) { node.classList.add("decided"); return () => node.classList.remove("decided"); }
    const timers: number[] = [];
    const later = (ms: number, f: () => void) => { timers.push(window.setTimeout(f, ms)); };
    const io = new IntersectionObserver(([e]) => {
      if (!e.isIntersecting) return;
      io.disconnect();
      rows.forEach((tr, i) => later(1100 + i * 750, () => {
        const a = tr.getBoundingClientRect(), b = node.getBoundingClientRect();
        band.style.transform = `translateY(${a.top - b.top}px)`; band.style.height = `${a.height}px`;
        node.classList.add("scanning");
      }));
      later(1100 + rows.length * 750, () => {
        node.classList.remove("scanning"); node.classList.add("decided");
        rows.forEach((tr) => tr.classList.add(tr.dataset.id === "C" ? "best" : "dim"));
      });
      later(1100 + rows.length * 750 + 2800, () => rows.forEach((tr) => tr.classList.remove("dim")));
    }, { threshold: 0.4 });
    io.observe(node);
    return () => { io.disconnect(); timers.forEach(clearTimeout); node.classList.remove("scanning", "decided"); rows.forEach((tr) => tr.classList.remove("best", "dim")); };
  }, []);
  // 단계 세로선: 선 끝은 늘 화면 높이의 60% 지점. 그 지점을 지난 단계 번호가 켜진다. 움직임 줄이기면 처음부터 다 그려져 있다(CSS 기본값)
  useEffect(() => {
    const el = path.current;
    if (!el || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const steps = [...el.querySelectorAll<HTMLElement>(".hm-chapter")];
    let frame = 0;
    const draw = () => {
      frame = 0;
      const box = el.getBoundingClientRect(), tip = window.innerHeight * 0.6;
      const drawn = Math.min(box.height, Math.max(0, tip - box.top));
      el.style.setProperty("--drawn", `${drawn}px`);
      steps.forEach((step) => { const no = step.querySelector(".hm-step-no"); if (no) step.classList.toggle("reached", no.getBoundingClientRect().top + 22 <= tip); });
    };
    const ask = () => { if (!frame) frame = requestAnimationFrame(draw); };
    el.classList.add("drawing");
    draw();
    window.addEventListener("scroll", ask, { passive: true });
    window.addEventListener("resize", ask);
    return () => { cancelAnimationFrame(frame); window.removeEventListener("scroll", ask); window.removeEventListener("resize", ask); el.classList.remove("drawing"); steps.forEach((step) => step.classList.remove("reached")); };
  }, []);
  // 스크롤 모션: 아래 영역이 화면에 들어오면 한 번 떠오른다. 움직임 줄이기를 켠 사람과 JS 없이 본 화면은 처음부터 다 보인다.
  useEffect(() => {
    const el = root.current;
    if (!el || window.matchMedia("(prefers-reduced-motion: reduce)").matches || !("IntersectionObserver" in window)) return;
    const groups = [".hm-sec > h2", ".hm-sec > .hm-intro", ".hm-chapter-text > *", ".hm-chapter-visual", ".hm-board", ".hm-rule-head", ".hm-verdicts > div", ".hm-end > *"];
    const items = groups.flatMap((sel) => [...el.querySelectorAll<HTMLElement>(sel)].map((item, i) => { item.style.setProperty("--i", String(i % 4)); return item; }));
    // 이미 보이는 곳은 숨기지 않는다 (뒤로 가기로 돌아와 중간에서 열릴 때)
    const shown = (item: HTMLElement) => item.getBoundingClientRect().top < window.innerHeight * 0.9;
    items.forEach((item) => item.classList.add("rv", ...(shown(item) ? ["in"] : [])));
    el.classList.add("motion");
    const seen = new IntersectionObserver((entries) => entries.forEach((e) => {
      if (e.isIntersecting) { e.target.classList.add("in"); seen.unobserve(e.target); }
    }), { rootMargin: "0px 0px -12% 0px" });
    items.filter((item) => !item.classList.contains("in")).forEach((item) => seen.observe(item));
    return () => { seen.disconnect(); el.classList.remove("motion"); items.forEach((item) => item.classList.remove("rv", "in")); };
  }, []);

  // 맨 위로: 첫 화면을 지나 내려가면 나타난다. 누르면 맨 위로 올라가고 초점은 첫 제목으로 옮긴다.
  const [far, setFar] = useState(false);
  useEffect(() => {
    const check = () => setFar(window.scrollY > window.innerHeight * 0.8);
    check();
    window.addEventListener("scroll", check, { passive: true });
    return () => window.removeEventListener("scroll", check);
  }, []);
  function toTop() {
    window.scrollTo({ top: 0, behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    document.getElementById("hm-title")?.focus({ preventScroll: true });
  }

  // 로그인 전이면 로그인부터, 로그인했으면 바로 등록 화면
  const register = (className: string) => account.status === "out"
    ? <Link href="/login" className={className}>내 에이전트 등록하기</Link>
    : <button type="button" className={className} onClick={onRegister}>내 에이전트 등록하기</button>;

  return <div className="hm" id="v-home" ref={root}>
    <HomeIntro root={root} />
    <div className="hm-open">
      <header className="hm-bar">
        <span className="hm-brand"><span className="slot-logo" />SlotAgent</span>
        {showsMenu(account) && <AppNav onNavigate={onNavigate} />}
        {account.status === "out" && <PublicNav here="home" />}
        <div className="hm-tools">{showsMenu(account) && <Link href="/pricing" className="hm-price-link">요금제</Link>}<AccountButton account={account} /><button type="button" className="theme-button" aria-label={theme === "light" ? "어두운 테마로 변경" : "밝은 테마로 변경"} onClick={onTheme}>{theme === "light" ? <Moon size={21} /> : <Sun size={21} />}</button></div>
      </header>

      <section className="hm-hero" aria-labelledby="hm-title">
        <div className="hm-lead">
          <h1 id="hm-title" tabIndex={-1}>바꾸기 전, <span>시험해 보세요</span></h1>
          <p>에이전트 도구 하나만 바꿔서 같은 문제로 시험해요.<br />바꿔도 될지 판정해 드려요.</p>
          <div className="hm-actions">{showsMenu(account) && <button type="button" className="hm-btn" onClick={onStart}>첫 비교 시작하기</button>}{register(showsMenu(account) ? "hm-btn quiet" : "hm-btn")}{account.status === "out" && <a className="hm-btn quiet" href="/?view=result&example=1">예시 결과 바로 보기</a>}</div>
          <p className="hm-source">{sourceNote}</p>
        </div>
        <div className="hm-stage flow">
          <HeroFlow inserted={inserted} reasons={heroReason} onInsert={setInserted} onSpinning={setSpinning} />
        </div>
      </section>
    </div>

    <section className="hm-sec hm-flow" aria-labelledby="hm-flow">
      <h2 id="hm-flow">등록부터 결정까지</h2>
      <p className="hm-intro">처음 쓰는 순서대로 보여 드릴게요. 쓰고 있는 에이전트 설정은 어느 단계에서도 바뀌지 않아요.</p>
    </section>

    {/* 세 단계: 내려가는 만큼 왼쪽 세로선이 그려지고, 선이 닿은 단계의 번호가 켜진다 */}
    <div className="hm-path" ref={path}>
    <span className="hm-path-line" aria-hidden="true"><i /></span>
    <section className="hm-sec hm-chapter" aria-labelledby="hm-step1">
      <div className="hm-chapter-text">
        <p className="hm-step-no"><b>1</b>에이전트 등록</p>
        <h2 id="hm-step1">에이전트를 등록해요</h2>
        <p>에이전트의 이름, 모델, 지시, 도구를 SlotAgent 형식의 설정 파일(JSON·YAML)에 적어 올려요. 예시 파일을 받아 내 에이전트 정보로 채우면 돼요.</p>
        <div className="hm-chips"><a href="/examples/agent-spec.json" download>JSON 예시 받기</a><a href="/examples/agent-spec.yaml" download>YAML 예시 받기</a><span>내 PC에서 실행해 연결 · Plus</span></div>
      </div>
      <SpecRead />
    </section>

    <section className="hm-sec hm-chapter" aria-labelledby="hm-step2">
      <div className="hm-chapter-text">
        <p className="hm-step-no"><b>2</b>도구와 예산 정하기</p>
        <h2 id="hm-step2">바꿔 볼 도구와 예산을 정해요</h2>
        <p>지금 쓰는 도구를 기준으로 두고 바꿔 볼 후보를 골라요. 문제 수와 예산도 정해요. 예상 비용이 예산을 넘으면 시작하지 않아요.</p>
        <p className="hm-step-tip">맨 위 장면에서 도구 묶음이 바뀌던 게 바로 이 단계예요.</p>
      </div>
      <StepPicks />
    </section>

    <section className="hm-sec hm-chapter wide" aria-labelledby="hm-step3">
      <div className="hm-chapter-text">
        <p className="hm-step-no"><b>3</b>결과 보고 결정</p>
        <h2 id="hm-step3">결과를 보고 결정해요</h2>
        <p>지금 쓰는 도구를 기준으로 후보마다 정답률, 비용, 판정을 한 표로 보여 줘요. 표에서 도구 묶음을 누르면 맨 위 장면도 함께 바뀌어요.</p>
      </div>
      <div className="hm-board" ref={board}>
      <span className="hm-scan" aria-hidden="true" />
        <div className="hm-board-top">
          <b>우리 팀 GitHub 도우미</b><span>GPT-4.1 mini · 도구마다 92번 답함</span>
          <label>하루 사용 <select value={calls} onChange={(e) => setCalls(Number(e.target.value))}>{options.map((n) => <option key={n} value={n}>{n.toLocaleString("ko-KR")}회</option>)}</select></label>
        </div>
        <table aria-label="도구 묶음별 결과">
          <thead><tr><th scope="col">도구 묶음</th><th scope="col">정답률</th><th scope="col">한 달 비용</th><th scope="col">판정</th><th scope="col">주로 틀린 이유</th></tr></thead>
          <tbody>{order.map((id) => {
            const r = candidates[id], dc = r.correct - base.correct, dm = (r.perRun - base.perRun) * calls * 30, [reason, count] = detailMetrics[id].failures[0];
            return <tr key={id} data-id={id} className={inserted === id ? "on" : ""}>
              <th scope="row"><button type="button" aria-pressed={inserted === id} disabled={spinning} onClick={() => setInserted(id)}><i className={`hm-dot ${tones[id]}`} aria-hidden="true" />{r.name}<small>도구 {r.size}개</small></button></th>
              <td><span className="hm-meter" aria-hidden="true"><i style={{ width: `${r.correct / r.total * 100}%` }} /></span><CountUp value={r.correct / r.total * 100} format={(n) => `${n.toFixed(1)}%`} />{id !== "B" && <em className={dc > 0 ? "up" : dc < 0 ? "down" : ""}>{signed(dc)}번</em>}</td>
              <td><CountUp value={r.perRun * calls * 30} format={won} />{id !== "B" && <em className={dm < 0 ? "up" : dm > 0 ? "down" : ""}>{dm < 0 ? "−" : "+"}{won(Math.abs(dm))}</em>}</td>
              <td><span className={`hm-badge ${tones[id]}`}>{r.label}</span></td>
              <td className="hm-why-cell">{reason} {count}번</td>
            </tr>;
          })}</tbody>
        </table>
        <div className="hm-decide">
          <span className="hm-badge cond">{candidates.C.label}</span>
          <p><b>{candidates.C.name}</b>으로 바꾸면 정답이 {candidates.C.total}번 중 <b>{candidates.C.correct - base.correct}번 더</b> 맞고, 한 달 <b>{won((base.perRun - candidates.C.perRun) * calls * 30)}</b> 덜 들어요. 조건을 확인하고 바꿔 보세요.</p>
        </div>
      </div>
      <div className="hm-rule-head">
        <h3 id="hm-rule">점수가 올라도 바로 바꾸라고 하지 않아요</h3>
        <p>같은 문제도 다시 풀면 점수가 조금씩 달라져요. 그 흔들림까지 따져서 아래 넷 중 하나로 알려 드려요. <Link href="/method">평가 방법 자세히 보기</Link></p>
      </div>
      <div className="hm-verdicts">{verdicts.map((v) => <div key={v.name}>
        <h3><i className={`hm-dot ${v.tone}`} aria-hidden="true" />{v.name}</h3>
        <div className="hm-axis" aria-hidden="true"><i className="zero" /><b className={v.tone} style={{ left: onAxis(v.from), right: `calc(100% - ${onAxis(v.to)})` }} /></div>
        <p>{v.rule}</p>
      </div>)}</div>
    </section>
    </div>

    <section className="hm-end" aria-labelledby="hm-end">
      <h2 id="hm-end">지금 쓰는 도구,<br />오늘 비교해 보세요</h2>
      <div className="hm-actions">{register("hm-btn")}{account.status !== "out" ? <button type="button" className="hm-btn quiet" onClick={onExample}>예시로 비교해 보기</button> : <a className="hm-btn quiet" href="/?view=result&example=1">예시 결과 바로 보기</a>}</div>
    </section>
    <footer className="hm-footer">
      <div className="hm-footer-in">
        <div className="hm-footer-brand">
          <span className="hm-footer-mark" aria-hidden="true"><span className="slot-logo" /></span>
          <div><b>SlotAgent</b><p>SK네트웍스 Family AI 캠프 35기 4팀</p></div>
        </div>
        <nav className="hm-footer-links" aria-label="바닥글">
          <div><h2>서비스 안내</h2><ul><li><a href="#hm-flow">작동 방식</a></li><li><Link href="/method">평가 방법</Link></li></ul></div>
          <div><h2>사용 자료</h2><ul><li><a href="/?view=result&example=1">예시 결과 보기</a></li><li><a href="/examples/agent-spec.json" download>예시 파일 다운로드</a></li></ul></div>
          <div><h2>도움말</h2><ul><li><Link href="/faq">자주 묻는 질문</Link></li><li><Link href="/contact">문의 · 오류 제보</Link></li><li><a href="https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM" target="_blank" rel="noopener noreferrer">GitHub <ExternalLink size={15} aria-hidden="true" /><span className="sr-only"> (새 창)</span></a></li></ul></div>
        </nav>
        <div className="hm-footer-bottom">
          <p>© 2026 SlotAgent</p>
          <ul aria-label="정책"><PolicyLinks /></ul>
        </div>
      </div>
    </footer>
    <button type="button" className={`hm-top ${far ? "on" : ""} ${showsMenu(account) ? "" : "guest"}`} aria-label="맨 위로" aria-hidden={!far || undefined} tabIndex={far ? undefined : -1} onClick={toTop}><ArrowUp size={20} aria-hidden="true" /></button>
  </div>;
}
