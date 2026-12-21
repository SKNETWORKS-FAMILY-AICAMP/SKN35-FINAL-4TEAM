"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowRight, Bot, Check, ChevronRight, FileText, FlaskConical, Github, History, Home, Moon, Plus, ShieldCheck, Sun, UserRound } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Registration } from "@/features/slotagent/components/registration";
import { TrialSettings } from "./trial-settings";
import { ResultDetails, EvaluationContext, SummaryEvidence } from "./result-details";
import Link from "next/link";
import { AccountButton, showsMenu, useAccount } from "./account-link";
import { DemoChat } from "@/features/slotagent/components/demo-chat";
import { HomePage } from "./home-page";
import { LiveRun } from "./live-run";
import { LiveResult } from "./live-result";
import { bestCandidate, candidates, percent, sampleAgent, steps, won, defaultDesign, type TrialDesign, type CandidateId, type DemoAgent, type DemoComparison } from "@/features/slotagent/mocks/demo";
import { exampleLimits, explainVerdict, slowAnswers, verdictFor } from "@/features/slotagent/mocks/example-verdict";
import { RangeFigure } from "./range-figure";
import { readDemo, saveDemo } from "@/features/slotagent/storage";

type View = "home" | "test" | "agents" | "history" | "account";
const navigation = [{ id: "home", label: "홈", icon: Home }, { id: "test", label: "새 비교", icon: Plus }, { id: "agents", label: "내 에이전트", icon: Bot }, { id: "history", label: "비교 기록", icon: History }, { id: "account", label: "설정", icon: UserRound }] as const;
/** 주소에서 화면을 가르는 부분만 뽑는다. 에이전트·후보 선택(agent, pick)만 바뀌면 방문 기록을 늘리지 않는다. */
function screenKey(search: string) {
  const query = new URLSearchParams(search);
  return ["view", "step", "experiment", "example", "id"].map((name) => query.get(name) ?? "").join("|");
}
function ScreenTitle({ title, children }: { title: string; children?: React.ReactNode }) { return <div className="screen-title"><h1 tabIndex={-1}>{title}</h1>{children && <p className="muted">{children}</p>}</div>; }

export function SlotAgentApp() {
  const account = useAccount();
  const [view, setView] = useState<View>("home");
  const [step, setStep] = useState(0);
  const [reached, setReached] = useState(0);
  const [agents, setAgents] = useState<DemoAgent[]>([]);
  const [history, setHistory] = useState<DemoComparison[]>([]);
  const [selected, setSelected] = useState("sample");
  const [selectedCandidates, setSelectedCandidates] = useState<CandidateId[]>(["C", "A"]);
  const [preference, setPreference] = useState("cost");
  const [targets, setTargets] = useState<string[]>(["run"]);
  const [design, setDesign] = useState<TrialDesign>({ ...defaultDesign });
  const [dailyCalls, setDailyCalls] = useState(300);
  const [theme, setTheme] = useState<"light" | "dark">("light");
  const [detail, setDetail] = useState(false);
  const [ready, setReady] = useState(false);
  const [registering, setRegistering] = useState(false);
  const [running, setRunning] = useState(false);
  const [progress, setProgress] = useState(0);
  const [comparison, setComparison] = useState<DemoComparison | null>(null);
  const [toast, setToast] = useState("");
  const [storageWarning, setStorageWarning] = useState(false);
  const [liveId, setLiveId] = useState<number | null>(null); // ?experiment=번호 면 3단계를 실제 API 로 돌림
  const showLiveResult = useCallback(() => { setStep(4); setReached(4); }, []);
  const current = agents.find((a) => a.id === selected) || sampleAgent;
  const capable = current.method !== "api" && !current.serverVersionId && current.tools.includes("GitHub");
  const main = useRef<HTMLElement>(null);
  const shownScreen = useRef<string | null>(null);
  const pendingRun = useRef<DemoComparison | null>(null);
  const [restored, setRestored] = useState(0); // 주소에서 화면을 되살린 횟수
  const replaceNext = useRef(true); // 되살린 직후에는 새 기록을 쌓지 않고 주소만 고친다

  useEffect(() => {
    const saved = readDemo();
    if (saved) { setAgents(saved.agents); setHistory(saved.history); setDailyCalls(saved.dailyCalls); setTheme(saved.theme); }
    restore(window.location.search, saved?.agents ?? [], saved?.history ?? [], saved?.dailyCalls ?? 300);
    setReady(true);
  // 처음 열 때 한 번만 되살린다.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  // 화면마다 주소를 준다: 뒤로 가기, 새로고침, 예시 결과 링크가 동작한다.
  const url = screenUrl();
  useEffect(() => {
    if (!ready) return;
    const now = window.location.search;
    const push = !replaceNext.current && screenKey(now) !== screenKey(url);
    replaceNext.current = false;
    if (now !== url) window.history[push ? "pushState" : "replaceState"](null, "", window.location.pathname + url);
  }, [ready, url, restored]);
  // 리스너는 한 번만 붙인다. 그릴 때마다 다시 붙이면 Next 가 먼저 화면을 갱신하는 사이에 뒤로 가기를 놓친다.
  const onPop = useRef<() => void>(() => {});
  useEffect(() => {
    onPop.current = () => {
      // 예시 시험 중에 뒤로 가면 시험만 멈추고 시험 정하기에 남는다.
      if (running) { window.history.pushState(null, "", window.location.pathname + url); stopRun(); return; }
      restore(window.location.search, agents, history, dailyCalls);
    };
  });
  useEffect(() => {
    const listener = () => onPop.current();
    window.addEventListener("popstate", listener);
    return () => window.removeEventListener("popstate", listener);
  }, []);
  useEffect(() => { if (view === "account" && (account.status === "out" || account.status === "off")) setView("home"); }, [view, account.status]);
  useEffect(() => {
    if (!ready) return; // 저장한 테마를 읽기 전에는 layout 이 적용한 테마를 건드리지 않는다
    document.documentElement.dataset.theme = theme;
    setStorageWarning(!saveDemo({ agents, history, dailyCalls, theme }));
  }, [agents, history, dailyCalls, theme, ready]);
  useEffect(() => { if (toast) { const timer = setTimeout(() => setToast(""), 4000); return () => clearTimeout(timer); } }, [toast]);
  useEffect(() => {
    const now = `${view}|${step}|${registering}`, before = shownScreen.current;
    shownScreen.current = now;
    if (before === null || before === now) return; // 처음 열 때는 초점을 옮기지 않아 메뉴부터 차례로 이동한다
    main.current?.querySelector<HTMLElement>("h1")?.focus({ preventScroll: true });
    window.scrollTo({ top: 0, behavior: "instant" });
  }, [view, step, registering]);
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => setProgress((p) => Math.min(100, p + 4)), 220);
    return () => window.clearInterval(timer);
  }, [running]);
  useEffect(() => {
    if (!running || progress < 100 || !pendingRun.current) return;
    const completed = pendingRun.current;
    pendingRun.current = null;
    setRunning(false); setComparison(completed); setHistory((prev) => [completed, ...prev].slice(0, 50)); setStep(4); setReached(4); setToast("비교가 끝났어요. 예시 결과를 확인해 주세요.");
  }, [progress, running]);

  function screenUrl() {
    if (registering) return "?view=register";
    if (view === "home") return "";
    if (view !== "test") return `?view=${view}`;
    if (liveId) return `?experiment=${liveId}${step === 3 ? "" : `&step=${step + 1}`}`;
    if (step === 4 && comparison) return comparison.id === "example" ? "?view=result&example=1" : `?view=result&id=${comparison.id}`;
    const shown = Math.min(step, 2); // 예시 시험 재생은 따로 주소를 두지 않는다
    return `?view=test&step=${shown + 1}${selected === "sample" ? "" : `&agent=${encodeURIComponent(selected)}`}${shown ? `&pick=${selectedCandidates.join("")}` : ""}`;
  }
  function showComparison(result: DemoComparison) {
    setComparison(result); setSelected(result.agent.id); setSelectedCandidates(result.candidates); setPreference(result.preference); setTargets(result.targets); setDesign(result.design || { ...defaultDesign });
    setView("test"); setStep(4); setReached(4);
  }
  function restore(search: string, knownAgents: DemoAgent[], knownHistory: DemoComparison[], calls: number) {
    const query = new URLSearchParams(search);
    const wanted = query.get("view"), stepNumber = Number(query.get("step"));
    const asked = Number.isInteger(stepNumber) && stepNumber >= 1 && stepNumber <= 5 ? stepNumber - 1 : null;
    replaceNext.current = true; setRestored((n) => n + 1);
    const experiment = Number(query.get("experiment"));
    if (Number.isSafeInteger(experiment) && experiment > 0) {
      const next = asked ?? 3;
      setRegistering(false); setLiveId(experiment); setView("test"); setStep(next); setReached((prev) => Math.max(prev, next, 3));
      return;
    }
    setLiveId(null); setRegistering(wanted === "register");
    if (wanted === "register") { setView("agents"); return; }
    if (wanted === "result") {
      const found = query.get("example") ? exampleComparison(calls) : knownHistory.find((item) => item.id === query.get("id"));
      if (found) { showComparison(found); return; }
      setView("history"); setToast("이 결과는 비교를 실행한 브라우저에서만 볼 수 있어요.");
      return;
    }
    if (wanted === "test") {
      const agent = knownAgents.find((item) => item.id === query.get("agent"));
      const known = agent || !query.get("agent");
      const picks = (["C", "A"] as CandidateId[]).filter((id) => query.get("pick")?.includes(id));
      const target = agent ?? sampleAgent;
      const comparable = target.method !== "api" && !target.serverVersionId && target.tools.includes("GitHub");
      let next = known ? Math.min(asked ?? 0, 2) : 0;
      if (next === 2 && (!comparable || !picks.length)) next = 1;
      setSelected(target.id); if (query.has("pick")) setSelectedCandidates(picks);
      setView("test"); setStep(next); setReached((prev) => Math.max(prev, next));
      return;
    }
    setView(wanted === "agents" || wanted === "history" || wanted === "account" ? wanted : "home");
  }
  function navigate(next: View) {
    if (running) { setToast("실행 중인 비교를 완료하거나 중단한 뒤 이동해 주세요."); return; }
    setRegistering(false); setLiveId(null); setView(next);
    if (next === "test") { setStep(0); setReached(0); setComparison(null); }
  }
  function go(next: number) { if (running) return; setStep(next); setReached((prev) => Math.max(prev, next)); }
  function ensureSample() { setAgents((prev) => prev.some((a) => a.id === "sample") ? prev : [sampleAgent, ...prev]); setSelected("sample"); }
  function makeComparison(agent = current): DemoComparison { return { id: crypto.randomUUID(), agent: { ...agent }, candidates: [...selectedCandidates], preference, targets: [...targets], date: new Date().toLocaleString("ko-KR", { timeZone: "Asia/Seoul" }), dailyCalls, design: { ...design } }; }
  function startComparison() {
    if (liveId) { setStep(3); setReached(3); return; }
    if (!selectedCandidates.length || !capable) return;
    pendingRun.current = makeComparison(); setComparison(null); setProgress(0); setRunning(true); setStep(3); setReached(3);
  }
  function exampleComparison(calls = dailyCalls): DemoComparison { return { ...makeComparison(sampleAgent), id: "example", candidates: ["C", "A"], preference: "cost", dailyCalls: calls }; }
  function preview() { setRegistering(false); showComparison(exampleComparison()); }
  function openRegistration() { setView("agents"); setRegistering(true); }
  function stopRun() { pendingRun.current = null; setRunning(false); setProgress(0); setStep(2); setReached(2); setToast("예시 시험을 중단했어요. 설정을 확인하고 다시 시작할 수 있어요."); }
  function toggleCandidate(id: CandidateId) { setSelectedCandidates((prev) => prev.includes(id) ? prev.filter((c) => c !== id) : [...prev, id]); setReached(1); }
  function chooseAgent(id: string) { setSelected(id); setReached(0); setComparison(null); }
  const allCandidates: CandidateId[] = ["B", ...selectedCandidates];
  const showSteps = view === "test" && !registering;
  const onHome = view === "home" && !registering;

  return <>
    <a className="skip-link" href="#main-content" onClick={(e) => { e.preventDefault(); main.current?.querySelector<HTMLElement>("h1")?.focus(); }}>본문으로 건너뛰기</a>
    <nav className={`menu ${onHome ? "on-home" : ""} ${showsMenu(account) ? "" : "guest"}`} aria-label="주 메뉴">
      <a className="side-brand" href="#" onClick={(e) => { e.preventDefault(); navigate("home"); }}><span className="slot-logo" />SlotAgent</a>
      <span className="side-tagline">바꾸기 전에, 먼저 시험해 봐요</span>
      {navigation.filter((item) => item.id === "home" || (item.id === "account" ? account.status === "in" : showsMenu(account))).map((item) => <button key={item.id} data-v={item.id} className={view === item.id ? "on" : ""} aria-current={view === item.id ? "page" : undefined} onClick={() => navigate(item.id)}><item.icon size={20} strokeWidth={1.7} />{item.label}</button>)}
      <div className="side-safe"><strong><ShieldCheck size={17} /> 원래 설정은 안전해요</strong><p>도구를 바꾸기 전,<br />복사한 환경에서 먼저 시험해요.</p></div>
      {account.status === "in" && <div className="side-team"><span className="service-icon"><UserRound size={18} /></span><div><span className="side-name">{account.me.name}</span><small>{account.me.plan === "subscription" ? "구독" : "무료"} 요금제</small></div></div>}
    </nav>
    {!onHome && <header className="top"><div className="topin"><button type="button" className="mobile-brand" aria-label="SlotAgent 홈으로" onClick={() => navigate("home")}><span className="slot-logo" />SlotAgent</button><span className="breadcrumb">우리 팀 작업 공간 <ChevronRight size={12} className="inline mx-2" /> {navigation.find((n) => n.id === view)?.label}</span>{view === "test" && step === 4 && !registering && comparison && (<div className="toggle" aria-label="보기 방식">{[false, true].map((value) => <button key={String(value)} className={detail === value ? "on" : ""} aria-pressed={detail === value} onClick={() => setDetail(value)}>{value ? "자세히 보기" : "쉽게 보기"}</button>)}</div>)}<AccountButton account={account} /><button className="theme-button" aria-label={theme === "light" ? "어두운 테마로 변경" : "밝은 테마로 변경"} onClick={() => setTheme(theme === "light" ? "dark" : "light")}>{theme === "light" ? <Moon size={21} /> : <Sun size={21} />}</button></div>
      {showSteps && <nav className="steps" aria-label="비교 단계">{steps.map((label, index) => <button key={label} className={`step ${step === index ? "on" : ""} ${index < step ? "done" : ""}`} aria-current={step === index ? "step" : undefined} disabled={running || index > reached || (index === 4 && !liveId && !comparison)} onClick={() => go(index)}><span className="n">{index < step ? <Check size={13} /> : index + 1}</span>{label}</button>)}</nav>}
    </header>}
    <div className={onHome ? "home-wrap" : "wrap"}><main ref={main} id="main-content">
      {storageWarning && <div className="banner" role="status">브라우저 저장 공간을 사용할 수 없어 새로고침하면 변경 내용이 사라질 수 있어요.</div>}
      {registering ? <Registration onCancel={() => setRegistering(false)} onSave={(agent) => { setAgents((prev) => [...prev.filter((a) => a.id !== agent.id), agent]); setSelected(agent.id); setRegistering(false); setView(agent.serverVersionId ? "agents" : "test"); if (agent.serverVersionId) setSelected("sample"); setStep(0); setReached(0); setToast(agent.serverVersionId ? "구성 명세를 서버에 등록했어요." : "등록 정보를 저장했어요. 비교할 에이전트를 확인해 주세요."); }} /> : <>
        {view === "home" && <HomePage account={account} theme={theme} dailyCalls={dailyCalls} onTheme={() => setTheme(theme === "light" ? "dark" : "light")} onNavigate={navigate} onStart={() => navigate("test")} onRegister={openRegistration} onPreview={preview} />}

        {view === "agents" && <><div className="heading-row"><ScreenTitle title="내 에이전트">우리 팀 에이전트와 연결 정보를 한곳에서 확인해요.</ScreenTitle><Button onClick={() => setRegistering(true)}><Plus size={16} /> 에이전트 등록</Button></div>{!agents.length ? <div className="card empty"><Bot size={44} /><h2>첫 에이전트를 등록해 볼까요?</h2><p>API, 설정 파일, Runner 중 편한 방식으로 시작해요.</p><Button onClick={() => setRegistering(true)}>에이전트 등록하기</Button><Button variant="outline" className="ml-3" onClick={() => { ensureSample(); setToast("예시 에이전트를 추가했어요."); }}>예시 에이전트 추가</Button></div> : <div className="agent-grid">{agents.map((a) => <article className="select-card" key={a.id}><div className="row"><span className="service-icon"><Bot size={22} /></span><span className="pill b">{a.method === "example" ? "예시" : a.serverVersionId ? "서버 등록됨" : "등록 정보 저장됨"}</span></div><h3>{a.name}</h3><p>{a.job}</p><p>{a.model} · {a.discovery === "pending" ? "도구 탐색 대기" : `${a.tools.length}개 연결 구성`}</p><div className="service-tags">{a.tools.map((t, i) => <span className="pill" key={`${t}-${i}`}>{t}</span>)}</div>{a.serverVersionId ? <p className="small muted">서버 버전 #{a.serverVersionId}</p> : <Button className="mt-6" variant="outline" onClick={() => { chooseAgent(a.id); setView("test"); setStep(0); }}>이 에이전트로 비교</Button>}</article>)}<button className="agent-add" onClick={() => setRegistering(true)}><Plus size={24} /> 새 에이전트 등록</button></div>}</>}

        {view === "test" && <>
          {step === 0 && <><ScreenTitle title="어떤 에이전트를 비교할까요?">연결된 에이전트를 고르거나, 예시로 먼저 시작해요.</ScreenTitle><div className="agent-grid">{[...agents.filter((a) => !a.serverVersionId), ...(!agents.some((a) => a.id === "sample") ? [sampleAgent] : [])].map((a) => <button key={a.id} className={`select-card ${selected === a.id ? "selected" : ""}`} aria-pressed={selected === a.id} onClick={() => chooseAgent(a.id)}><div className="row"><span className="service-icon"><Bot size={22} /></span><span className={`pill ${a.method === "example" ? "b" : ""}`}>{a.method === "example" ? "예시 에이전트" : "등록한 에이전트"}</span></div><h3>{a.name}</h3><p>{a.job}</p><div className="service-tags">{a.tools.map((tool, i) => <span className="pill" key={`${tool}-${i}`}>{tool}</span>)}{!a.tools.length && <span className="pill">도구 탐색 대기</span>}</div></button>)}<button className="agent-add" onClick={() => setRegistering(true)}><Plus size={24} /> 새 에이전트 연결</button></div><p className="note mt-6">예시 에이전트는 실제 연결 없이 화면 흐름을 확인할 수 있어요.</p><div className="page-actions"><Button variant="outline" onClick={() => navigate("home")}>홈으로</Button><Button onClick={() => { if (selected === "sample") ensureSample(); go(1); }}>이 에이전트로 계속하기 <ArrowRight size={16} /></Button></div></>}

          {step === 1 && <><ScreenTitle title="어떤 도구를 바꿔 볼까요?">연결된 자리에서 비교할 후보를 골라 주세요.</ScreenTitle><div className="card"><div className="row"><span className="service-icon"><Github size={23} /></span><div><h2>GitHub 조회</h2><p className="small muted">이슈 · PR · 배포 기록을 읽어오는 자리</p></div><span className="pill b ml-auto">{capable ? "비교할 수 있어요" : current.method === "api" ? "진단만 가능" : "도구 정보 미확인"}</span></div></div><p className="small muted mb-5">지금 쓰는 도구는 비교 기준으로 항상 포함돼요.</p><div className="grid g3">{(["B", "C", "A"] as CandidateId[]).map((id) => <label className={`select-card ${id !== "B" && selectedCandidates.includes(id) ? "selected" : ""}`} key={id}><div className="row"><span className={`pill ${id === "C" ? "b" : ""}`}>{id === "B" ? "비교 기준" : id === "C" ? "추천 후보" : "비교 후보"}</span><input aria-label={`${candidates[id].name} 비교에 포함`} type="checkbox" checked={id === "B" || selectedCandidates.includes(id)} disabled={id === "B" || !capable} onChange={() => toggleCandidate(id)} /></div><h3>{candidates[id].name}</h3><strong className="text-3xl">{candidates[id].size}<small className="text-sm font-normal muted ml-1">개 도구</small></strong><p>{candidates[id].description}</p></label>)}</div>{!capable && <div className="banner mt-6">{current.method === "api" ? "API 연결은 현재 상태를 진단하는 방식이에요. 자리 교체 판정은 제공하지 않으며, 실제 진단 연결은 준비 중이에요." : "GitHub 도구 정보가 없어 이 자리를 비교할 수 없어요."} <button className="underline" onClick={() => { ensureSample(); setReached(1); }}>예시 에이전트로 전환하기</button></div>}{!selectedCandidates.length && <p className="err mt-4" role="alert">비교할 후보를 한 개 이상 선택해 주세요.</p>}<div className="page-actions"><Button variant="outline" onClick={() => go(0)}>이전</Button><Button disabled={!capable || !selectedCandidates.length} onClick={() => go(2)}>이 후보들로 시험 정하기 <ArrowRight size={16} /></Button></div></>}

          {step === 2 && <TrialSettings agentName={current.name} ids={allCandidates} preference={preference} targets={targets} design={design} onPreference={(v) => { setPreference(v); setReached(2); }} onTargets={(v) => { setTargets(v); setReached(2); }} onDesign={(v) => { setDesign(v); setReached(2); }} onBack={() => go(1)} onStart={startComparison} />}

          {step === 3 && liveId && <LiveRun experimentId={liveId} onBack={() => go(2)} onComplete={reached < 4 ? showLiveResult : undefined} />}
          {step === 3 && !liveId && <><ScreenTitle title="같은 문제로, 공정하게 비교하고 있어요">예시 기록을 재생하고 있어요. 외부 도구를 호출하지 않아요.</ScreenTitle><div className="run-layout"><section className="card">{allCandidates.map((id) => <div className="run-candidate" key={id}><div className="row"><b>{candidates[id].name} {candidates[id].size}개</b><small>{Math.round(progress * 0.92)} / 92회</small></div><div className="meter" role="progressbar" aria-label={`${candidates[id].name} 진행률`} aria-valuenow={progress} aria-valuemin={0} aria-valuemax={100}><span style={{ width: `${progress}%` }} /></div><div className="run-dots" aria-hidden="true">{Array.from({ length: 46 }, (_, i) => <i key={i} className={i < progress * 0.46 ? "completed" : ""} />)}</div></div>)}</section><aside className="run-side"><div className="run-stat"><p>실제 청구 비용</p><strong>0원</strong><small>예시 실행 · 실제 과금이 없어요</small></div><div className="run-stat"><p>비교 진행률</p><strong>{progress}%</strong><small>같은 문제를 후보마다 두 번씩 풀어요</small></div></aside></div><section className="card run-records"><h2>실시간 시험 기록 <span className="pill b">예시 재생</span></h2><div className="runlog" aria-label="예시 시험 기록">{Array.from({ length: Math.max(1, Math.floor(progress / 7)) }, (_, i) => <p key={i}><span className="muted">[예시 {(i + 1).toString().padStart(2, "0")}]</span> {candidates[allCandidates[i % allCandidates.length]].name} · {["배포 버전 확인", "이슈에 연결된 PR 찾기", "실패한 실행 확인", "담당자 조회"][i % 4]} <span style={{ color: i % 4 === 2 ? "var(--amber)" : "var(--green)" }}>— {i % 4 === 2 ? "검토 필요" : "채점 완료"}</span></p>)}</div></section><div className="page-actions"><Button variant="outline" onClick={stopRun}>시험 중단</Button><span className="small muted">현재 설정은 안전해요.</span><Button variant="outline" onClick={() => setProgress(100)}>완료 예시 보기</Button></div></>}

          {step === 4 && liveId && <LiveResult key={liveId} experimentId={liveId} />}
          {step === 4 && !liveId && comparison && <Results comparison={comparison} detail={detail} />}
        </>}

        {view === "history" && <><ScreenTitle title="비교 기록">어떤 선택을 했는지, 그 이유까지 남겨요.</ScreenTitle><section className="card"><h2>최근 비교 <span className="pill">{history.length}건</span></h2>{!history.length ? <div className="empty"><History size={40} /><h3>아직 비교 기록이 없어요</h3><p>첫 비교를 끝내면 이 브라우저에 기록이 남아요.</p><Button onClick={() => navigate("test")}>새 비교 시작하기</Button></div> : <div className="tw"><table className="history-table"><thead><tr><th>에이전트</th><th>바꿔 본 도구</th><th>판정</th><th>완료일</th><th><span className="sr-only">결과</span></th></tr></thead><tbody>{history.map((h) => <tr key={h.id}><td>{h.agent.name}</td><td>GitHub · {candidates[bestCandidate(h.candidates)].size}개</td><td><span className="pill b">{verdictFor(h)}</span></td><td>{h.date}</td><td><Button size="sm" variant="outline" onClick={() => showComparison(h)}>결과 다시 보기</Button></td></tr>)}</tbody></table></div>}<p className="note mt-5">이 브라우저에 최근 50건을 보관해요. 홈의 결과 미리보기는 기록에 추가되지 않아요.</p></section></>}

        {view === "account" && account.status === "in" && <><ScreenTitle title="설정">계정과 화면 설정을 확인해요.</ScreenTitle><section className="card account-settings"><h2>내 계정</h2><div className="setting-row"><b>{account.me.name}</b><div className="row"><span>{account.me.plan === "subscription" ? "구독" : "무료"} 요금제{account.me.comparisons_left === null ? "" : ` · 남은 비교 ${account.me.comparisons_left}회`}</span><Button asChild size="sm" variant="outline"><Link href="/login">내 계정 보기</Link></Button></div></div></section><section className="card account-settings"><h2>화면 설정</h2><div className="setting-row"><b>테마</b><div className="row"><span>{theme === "light" ? "밝은 화면" : "어두운 화면"}</span><Button size="sm" variant="outline" onClick={() => setTheme(theme === "light" ? "dark" : "light")}>테마 바꾸기</Button></div></div><div className="setting-row"><b>보기 방식</b><div className="row"><span>{detail ? "자세히 보기" : "쉽게 보기"}</span><Button size="sm" variant="outline" onClick={() => setDetail(!detail)}>보기 바꾸기</Button></div></div></section><section className="card"><h2>비용 계산 기준</h2><div className="field mt-5"><label htmlFor="daily-calls">하루에 에이전트를 몇 번 쓰나요?</label><input id="daily-calls" type="number" min={1} max={100000} value={dailyCalls} onChange={(e) => { const n = Number(e.target.value); if (Number.isInteger(n) && n >= 1 && n <= 100000) setDailyCalls(n); }} /><small>1~100,000회 · 새 비교 결과의 한 달 예상 비용을 이 값으로 계산해요. 기존 기록은 당시 기준을 유지해요.</small></div></section><section className="card"><h2>체험 모드 안내</h2><p className="small muted">등록 정보와 비교 기록은 이 브라우저에 저장돼요. 실제 API 연결·도구 실행·결제·공유 링크 발급은 아직 연결되지 않았어요.</p></section></>}
      </>}
    </main></div>
    <DemoChat home={onHome} getComparison={() => onHome ? exampleComparison() : comparison} />
    {toast && <div className="toast" role="status">{toast}</div>}
  </>;
}

function Results({ comparison, detail }: { comparison: DemoComparison; detail: boolean }) {
  const { best, after, gap, range, verdict, criterion, checks, reason, need, caution } = explainVerdict(comparison);
  const monthly = (id: CandidateId) => candidates[id].perRun * comparison.dailyCalls * 30;
  const kpis = [
    { name: "정답률", value: `${percent("B")} → ${percent(best)}`, hint: gap > 0 ? `예시에서 ${gap}번 더 맞혔어요 · 아직 확실하지 않아요` : `예시에서 ${-gap}번 덜 맞혔어요 · 더 나빠질 수도 있어요` },
    { name: "한 달 예상 비용", value: `${won(monthly("B"))} → ${won(monthly(best))}`, hint: `예시 단가로 계산하면 ${won(monthly("B") - monthly(best))} 덜 들어요` },
    { name: "답변까지 걸리는 시간", value: `${candidates.B.seconds}초 → ${after.seconds}초`, hint: `중앙값 기준 · ${slowAnswers(best)}` },
  ];
  return <><div className="demo-result-screen">
    <EvaluationContext comparison={comparison} />
    <section className="result-verdict">
      <div className="result-answer">
        <h1 tabIndex={-1}>{verdict}</h1>
        <p className="result-target">{after.name} {after.size}개로 바꾸는 경우 · 고른 기준: <b>{criterion}</b></p>
        <p>{reason}</p>
        {need && <p>{need}</p>}
      </div>
      <RangeFigure range={range} />
      <dl className="result-checks" aria-label="판정에 쓴 조건">{checks.map((check) => <div key={check.question}><dt>{check.question}</dt><dd><b className={check.pass ? "yes" : "no"}>{check.pass ? "네" : "아니요"}</b> {check.value}</dd></div>)}</dl>
    </section>
    <div className="grid g3 result-kpis">{kpis.map((kpi, i) => <article className={`card result-kpi ${i === 1 ? "money" : ""}`} key={kpi.name}><p>{kpi.name}</p><strong>{kpi.value}</strong><small>{kpi.hint}</small></article>)}</div>
    <section className="result-warning"><strong>조심할 점 · {caution.title}</strong><p>{caution.body}</p></section>
    <div className="section-row"><h2>후보를 나란히 보면</h2><small>같은 46문항 · 2회 반복 · 후보당 92회</small></div>
    <div className="grid g3">{(["B", ...comparison.candidates] as CandidateId[]).map((id) => <article key={id} className={`result-candidate ${id === best ? "best" : ""}`}><h3>{candidates[id].name} {candidates[id].size}개</h3><span className="result-label">{id === best ? verdict : candidates[id].label}</span><p>정답률 {percent(id)}　월 {won(monthly(id))}</p><small>{id === "B" ? "기준을 그대로 유지해요" : id === best ? "조건과 위험 요인을 함께 확인해요" : "비교 후보의 장단점을 살펴봐요"}</small></article>)}</div>
    {detail && <ResultDetails comparison={comparison} />}
    <section className="result-limits"><h2>이 예시를 볼 때 알아 두세요</h2><ul>{exampleLimits.map(([title, text]) => <li key={title}><strong>{title}</strong> {text}</li>)}</ul></section>
    <div className="page-actions"><Button onClick={() => window.print()}><FileText size={16} /> 예시 PDF로 저장</Button></div>
    <p className="prototype-note">예시 비교 데이터 · 하루 {comparison.dailyCalls.toLocaleString("ko-KR")}회 사용 가정 · 실제 연결이나 결제는 발생하지 않아요.</p>
  </div><DemoPrintReport comparison={comparison} /></>;
}

function DemoPrintReport({ comparison }: { comparison: DemoComparison }) {
  const { best, after, verdict, criterion, reason, need, caution } = explainVerdict(comparison);
  return <article className="summary-paper demo-print-report"><p className="small">SlotAgent / 교체 판단 요약</p><h1 tabIndex={-1}>{comparison.agent.name}</h1><p className="lead">GitHub 연결 · 26개에서 {after.size}개로</p><section className="summary-callout"><small>예시 판정 · 고른 기준: {criterion}</small><h2>{verdict}</h2><p>{reason}{need && ` ${need}`}</p></section><h3>성능과 비용을 함께 살펴봐요</h3><dl>{[["정답률", `${percent("B")} → ${percent(best)}`], ["한 달 예상 비용", `${won(candidates.B.perRun * comparison.dailyCalls * 30)} → ${won(after.perRun * comparison.dailyCalls * 30)}`], ["답변 시간(중앙값)", `${candidates.B.seconds}초 → ${after.seconds}초`]].map(([k, v]) => <div key={k} className="contents"><dt>{k}</dt><dd>{v}</dd></div>)}</dl><p className="note">{slowAnswers(best)}.</p><SummaryEvidence comparison={comparison} /><hr /><h3>바꾸기 전에 확인해 주세요</h3><p><b>{caution.title}.</b> {caution.body}</p><h3>이 예시를 볼 때 알아 두세요</h3><ul className="summary-limits">{exampleLimits.map(([title, text]) => <li key={title}><b>{title}</b> {text}</li>)}</ul><p className="prototype-note">46문항 × 2회 · 후보당 92회 · 하루 {comparison.dailyCalls.toLocaleString("ko-KR")}회 사용 가정</p><p className="prototype-note">채점 검증 전 · 예시 데이터 · 실제 설정을 변경하지 않았어요</p><p className="prototype-note">{comparison.date}</p></article>;
}

