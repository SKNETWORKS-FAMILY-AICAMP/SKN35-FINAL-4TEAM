"use client";

import { usePageFade } from "@/features/slotagent/page-fade";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { ArrowRight, Bot, Laptop, Link2, Lock, Sparkles, Check, ChevronDown, ChevronLeft, ChevronRight, Wrench, CircleCheck, CirclePause, ClipboardList, FileText, GitCompareArrows, History, Home, Moon, PanelLeft, Plus, Search, Settings, ShieldCheck, Sun } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Stepper, StepperIndicator, StepperItem, StepperSeparator, StepperTitle, StepperTrigger } from "@/components/ui/stepper";
import { Registration, type RegistrationMethod } from "@/features/slotagent/components/registration";
import { TrialSettings } from "./trial-settings";
import { EXAMPLE_SLOT, EXAMPLE_VERSION, exampleAgentName, isExampleExperiment, setExampleScope } from "../example-backend";
import { ResultDetails, ExampleLimits, SummaryEvidence } from "./result-details";
import Link from "next/link";
import { showsMenu, useAccount, type AccountState } from "./account-link";
import { AgentDelete, AgentServerDelete, DeleteConfirm } from "./agent-delete";
import { AgentLimitDialog, FREE_AGENT_LIMIT, PlusCompareDialog } from "./agent-limit-dialog";
import { ProfileMenu } from "./profile-menu";
import { AccountSettings, type Preference } from "./account-settings";
import { DemoChat } from "@/features/slotagent/components/demo-chat";
import { HomePage } from "./home-page";
import { LiveRun } from "./live-run";
import { LiveResult } from "./live-result";
import { LiveSetup } from "./live-setup";
import { compareHref } from "../compare-href";
import { VERDICT_DESCRIPTION } from "../result-presentation";
import { PdfDownload } from "./report-download";
import { bestCandidate, candidates, percent, sampleAgent, steps, won, defaultDesign, type TrialDesign, type CandidateId, type DemoAgent, type DemoComparison } from "@/features/slotagent/mocks/demo";
import { exampleLimits, exampleRange, explainVerdict, rangeText, slowAnswers, verdictFor } from "@/features/slotagent/mocks/example-verdict";
import { RangeFigure } from "./range-figure";
import { readAgents, readDemo, readHistory, saveAgents, saveDemo, saveHistory } from "@/features/slotagent/storage";
import { type Agent, type ExperimentSummary, type ExperimentVerdict, listAgents, listExperiments } from "../api";
import { ScrollTopButton } from "./scroll-top";

type View = "home" | "test" | "agents" | "history" | "account";
const navigation = [{ id: "home", label: "홈", icon: Home }, { id: "test", label: "새 비교", icon: GitCompareArrows }, { id: "history", label: "비교 기록", icon: ClipboardList }, { id: "agents", label: "내 에이전트", icon: Bot }, { id: "account", label: "설정", icon: Settings }] as const;
/** 주소에서 화면을 가르는 부분만 뽑는다. 에이전트·후보 선택(agent, pick)만 바뀌면 방문 기록을 늘리지 않는다. */
function screenKey(search: string) {
  const query = new URLSearchParams(search);
  return ["view", "step", "experiment", "version", "slot", "example", "id", "method", "rstep"].map((name) => query.get(name) ?? "").join("|");
}
const RUN_FLAG = "slotagent-replaying"; // 예시 재생 중이었는지. 새로고침 뒤 안내에만 쓴다
const SIDE_CLOSED = "slotagent-side-closed"; // 왼쪽 메뉴를 접어 둔 상태. 다음 방문에도 그대로 둔다
const DRAFT = "slotagent-draft-v1"; // 새로 고쳐도 비교 설정이 남도록 탭 안에만 보관한다
/** 비교 기록·에이전트 목록의 주인. 로그인했으면 계정 ID, 로그인 전·로그인을 켜지 않은 서버는 공용 저장본(null), 확인 중이면 undefined. */
const dataOwnerOf = (account: AccountState): number | null | undefined => account.status === "in" ? account.me.user_id : account.status === "checking" ? undefined : null;
const loadOwned = (owner: number | null): { agents: DemoAgent[]; history: DemoComparison[] } => {
  if (owner !== null) return { agents: readAgents(owner), history: readHistory(owner) };
  const shared = readDemo();
  return { agents: shared?.agents ?? [], history: shared?.history ?? [] };
};
function readDraft(): { preference: string; targets: string[]; design: TrialDesign } | null {
  try {
    const v = JSON.parse(sessionStorage.getItem(DRAFT) || "null");
    const ok = v && ["cost", "speed", "none"].includes(v.preference) && Array.isArray(v.targets) && v.targets.every((t: unknown) => t === "run" || t === "people") && v.design && Number.isFinite(v.design.tasks) && Number.isFinite(v.design.repeats) && Number.isFinite(v.design.budget);
    return ok ? v : null;
  } catch { return null; }
}
function ScreenTitle({ title, children }: { title: string; children?: React.ReactNode }) { return <div className="screen-title"><h1 tabIndex={-1}>{title}</h1>{children && <p className="muted">{children}</p>}</div>; }

/** 서버에 등록한 에이전트의 바꿀 수 있는 자리마다 실제 비교 만들기로 가는 버튼. */
function CompareLinks({ agent, versionId, slots, locked, plusOnly = false }: { agent: string; locked: boolean; plusOnly?: boolean; versionId?: number | null; slots?: { id: number; name: string }[] }) {
  if (locked) return <p className="small muted">러너 연결은 Plus 요금제에서 쓸 수 있습니다. <Link className="underline" href="/pricing">요금제 보기</Link></p>;
  if (!versionId || !slots?.length) return <p className="small muted">이 에이전트에는 바꿔서 비교할 수 있는 부분이 없습니다.</p>;
  // "에이전트 전체" 자리는 도구가 아니라 에이전트끼리 겨루는 비교로 간다
  const text = (slot: { name: string }) => slot.name === "에이전트 전체" ? "에이전트 전체 비교" : `${slotLabel(slot.name)} 새 비교`;
  if (slots.length === 1) return <SingleCompare agent={agent} versionId={versionId} slot={slots[0]} text={text} plusOnly={plusOnly} />;
  return <CompareMenu agent={agent} versionId={versionId} slots={slots} text={text} plusOnly={plusOnly} />;
}

/** 서버가 주는 자리 이름의 서비스 표기를 화면용으로 맞춘다 (github 조회 → GitHub 조회). 모르는 이름은 그대로 둔다. */
const brandCase: Record<string, string> = { github: "GitHub", slack: "Slack", slotagent: "SlotAgent" };
const slotLabel = (name: string) => name.split(" ").map((w) => brandCase[w.toLowerCase()] ?? w).join(" ");

/** 바꿀 자리가 하나뿐이면 버튼 하나. Free 에서 에이전트끼리 비교면 이동 대신 Plus 안내를 연다. */
function SingleCompare({ agent, versionId, slot, text, plusOnly }: { agent: string; versionId: number; slot: { id: number; name: string }; text: (slot: { name: string }) => string; plusOnly: boolean }) {
  const [upsell, setUpsell] = useState(false);
  const gated = plusOnly && slot.name === "에이전트 전체";
  return <><Button asChild><a href={compareHref(versionId, slot.id)} aria-label={`${agent} ${text(slot)}${gated ? " (Plus 전용)" : ""}`}
    onClick={(e) => { if (gated) { e.preventDefault(); setUpsell(true); } }}>{gated && <Lock size={15} aria-hidden="true" />}{text(slot)}</a></Button>
    {gated && <PlusCompareDialog open={upsell} onClose={() => setUpsell(false)} />}</>;
}

/** 바꿀 자리가 여럿이면 버튼을 늘어놓지 않고 "새 비교" 메뉴 하나로 모은다. */
function CompareMenu({ agent, versionId, slots, text, plusOnly }: { agent: string; versionId: number; slots: { id: number; name: string }[]; text: (slot: { name: string }) => string; plusOnly: boolean }) {
  const [open, setOpen] = useState(false);
  const [upsell, setUpsell] = useState(false); // Free 에서 에이전트끼리 비교를 누르면 Plus 안내
  const box = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const menuId = useId();
  useEffect(() => {
    if (!open) return;
    const outside = (e: PointerEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const escape = (e: KeyboardEvent) => { if (e.key === "Escape") { setOpen(false); trigger.current?.focus(); } };
    document.addEventListener("pointerdown", outside); document.addEventListener("keydown", escape);
    box.current?.querySelector<HTMLElement>(".compare-menu-list a")?.focus();
    return () => { document.removeEventListener("pointerdown", outside); document.removeEventListener("keydown", escape); };
  }, [open]);
  const tools = slots.filter((slot) => slot.name !== "에이전트 전체"), whole = slots.filter((slot) => slot.name === "에이전트 전체");
  // 도구 줄은 이름만, 에이전트 전체 줄은 굵은 제목과 한 줄 설명(Free 는 Plus 전용 표시)
  const link = (slot: { id: number; name: string }) => {
    const isWhole = slot.name === "에이전트 전체", gated = isWhole && plusOnly;
    return <a key={slot.id} href={compareHref(versionId, slot.id)} aria-label={`${agent} ${text(slot)}`} className={isWhole ? "compare-menu-whole" : undefined}
      onClick={(e) => { if (gated) { e.preventDefault(); setOpen(false); setUpsell(true); } }}>
      {isWhole ? <Bot size={18} aria-hidden="true" /> : <Wrench size={15} aria-hidden="true" />}
      <span className="compare-menu-text">{isWhole ? <b>에이전트 전체 비교</b> : slotLabel(slot.name)}{isWhole && <small className={gated ? "plus-lock" : undefined}>{gated ? <><Lock size={12} aria-hidden="true" /> Plus 전용</> : "다른 에이전트와 성능 비교"}</small>}</span>
      <ChevronRight size={16} aria-hidden="true" />
    </a>;
  };
  return <div className="compare-menu" ref={box}>
    <Button ref={trigger} aria-expanded={open} aria-controls={menuId} aria-label={`${agent} 새 비교 메뉴`} onClick={() => setOpen(!open)}>새 비교 <ChevronDown size={16} aria-hidden="true" /></Button>
    {open && <div id={menuId} className="compare-menu-list">
      <p className="compare-menu-title">비교 대상 선택</p>
      {tools.length > 0 && <div className="compare-menu-tools"><p className="compare-menu-head"><span>Tool 비교</span><span>{tools.length}개</span></p>{tools.map(link)}</div>}
      {whole.length > 0 && <div className="compare-menu-foot">{whole.map(link)}</div>}
    </div>}
    {plusOnly && whole.length > 0 && <PlusCompareDialog open={upsell} onClose={() => { setUpsell(false); trigger.current?.focus(); }} />}
  </div>;
}

/** 내 에이전트 카드의 등록된 도구 펼치기. 이 브라우저에서 등록했으면 그때 적힌 도구 전부를, 서버 목록에서만 온 카드는
 *  서버가 도구 목록을 주지 않아(GET /api/agents) 바꿔서 비교할 수 있는 도구만 보여 준다. */
const agentMethod: Record<string, { label: string; icon: typeof FileText }> = { example: { label: "예시", icon: Sparkles }, file: { label: "설정 파일", icon: FileText }, api: { label: "API 주소", icon: Link2 }, runner: { label: "Runner", icon: Laptop } };
const agentState = { srv: "서버에 등록됨", local: "이 브라우저에만", ex: "예시" } as const;
/** 펼친 도구 목록은 카드 아래에 떠 있는 패널로 띄워 카드·화면이 밀리지 않게 한다. 바깥을 누르거나 Esc 로 닫는다. */
function AgentTools({ tools, slots, pending = false }: { tools?: string[]; slots?: { id: number; name: string }[]; pending?: boolean }) {
  const box = useRef<HTMLDetailsElement>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!open) return;
    const outside = (e: PointerEvent) => { if (box.current && !box.current.contains(e.target as Node)) box.current.open = false; };
    const escape = (e: KeyboardEvent) => { if (e.key === "Escape" && box.current) { box.current.open = false; box.current.querySelector("summary")?.focus(); } };
    document.addEventListener("pointerdown", outside); document.addEventListener("keydown", escape);
    return () => { document.removeEventListener("pointerdown", outside); document.removeEventListener("keydown", escape); };
  }, [open]);
  if (pending) return <p className="small muted agent-tools-note">도구를 아직 확인하지 못했습니다.</p>;
  const swappable = (slots ?? []).filter((s) => s.name !== "에이전트 전체");
  return <details className="agent-tools" ref={box} onToggle={(e) => setOpen(e.currentTarget.open)}>
    <summary>등록된 도구{tools && <> <b>{tools.length}개</b></>}</summary>
    <div className="agent-tools-pop">
      {tools ? (tools.length ? <ul>{tools.map((t, i) => <li key={`${t}-${i}`}>{t}</li>)}</ul> : <p className="small muted">설정 파일에 적힌 도구가 없습니다.</p>)
        : <>{swappable.length ? <><p className="small muted">바꿔서 비교할 수 있는 도구</p><ul>{swappable.map((s) => <li key={s.id}>{s.name}</li>)}</ul></> : null}
          <p className="small muted">다른 곳에서 등록한 에이전트라 전체 도구 목록은 아직 볼 수 없습니다.</p></>}
    </div></details>;
}

/** 도구 이름이 많으면 앞 8개만 보여 주고 나머지는 펼쳐 본다. */
function ToolTags({ tools }: { tools: string[] }) {
  const [all, setAll] = useState(false);
  const shown = all ? tools : tools.slice(0, 8);
  return <><div className="service-tags">{shown.map((t, i) => <span className="pill" key={`${t}-${i}`}>{t}</span>)}</div>
    {tools.length > 8 && <button type="button" className="tool-more" aria-expanded={all} onClick={() => setAll(!all)}>{all ? "접기" : `+${tools.length - 8}개 더 보기`}</button>}</>;
}

/** 비교 결과 조회 기한: Free 는 완료일부터 7일, Plus 는 구독 중이면 기한 없음 (pricing-page·faq-page 와 같게). 예전 기록은 "12월 24일 14:30" 글자에서 날짜를 읽는다(연도가 없어 올해로, 미래면 작년으로). */
const HISTORY_PAGE = 5; // 비교 기록 표 한 쪽에 보여 주는 줄 수
const FREE_KEEP_DAYS = 7;
function keepUntil(h: DemoComparison): Date | null {
  let done = h.doneAt ? new Date(h.doneAt) : null;
  if (!done) {
    const m = h.date.match(/(\d+)월\s*(\d+)일/);
    if (!m) return null;
    const now = new Date();
    done = new Date(now.getFullYear(), Number(m[1]) - 1, Number(m[2]));
    if (done > now) done.setFullYear(done.getFullYear() - 1);
  }
  return new Date(done.getTime() + FREE_KEEP_DAYS * 86_400_000);
}

const verdictTone = (v: string) => v === "채택" ? "go" : v === "조건부 채택" ? "think" : v === "판단 보류" ? "watch" : v === "진행 중" ? "run" : v === "기각" ? "keep" : "off";
const VERDICT_NAME: Record<ExperimentVerdict, string> = { adopt: "채택", conditional: "조건부 채택", hold: "판단 보류", reject: "기각" };
const inProgress = (x: ExperimentSummary) => x.status === "locked" || x.status === "running";
/** 서버 비교의 판정 이름표. 끝난 비교는 후보마다 받은 판정(①: 비교 전체가 아니라 후보마다 있다), 그 밖에는 상태를 보여 준다 */
function serverVerdicts(x: ExperimentSummary): string[] {
  if (inProgress(x)) return ["진행 중"];
  if (x.status === "stopped") return ["중단"];
  if (x.status === "failed") return ["실패"];
  if (x.expired) return ["기한 지남"];
  const names = [...new Set(x.candidates.filter((c) => c.role !== "baseline" && c.verdict).map((c) => VERDICT_NAME[c.verdict!]))];
  return names.length ? names : ["판정 없음"];
}
/** 서버 비교의 시각을 예시 기록과 같은 글꼴로("12월 24일 14:30") */
const whenText = (iso: string) => new Date(iso).toLocaleString("ko-KR", { timeZone: "Asia/Seoul", month: "long", day: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const daysLeft = (end: Date) => Math.ceil((end.getTime() - Date.now()) / 86_400_000);
/** 완료일 칸의 둘째 줄: 조회 기한. end 가 없으면 기한 없음(Plus), state 로 진행 중·기한 지남·알 수 없음을 나타낸다 */
function KeepCell({ end, state }: { end: Date | null; state?: "pending" | "expired" | "unknown" }) {
  // 칸 안 두 줄을 "완료 / 기한" 이름표로 나눈다. 이름표는 화면용이라 읽기 도구에서는 숨긴다(칸 이름이 완료일로 시작하도록)
  const tag = <i className="h-date-label" aria-hidden="true">기한</i>;
  if (state === "pending") return <span className="keep-until">{tag}<span className="muted">끝난 뒤 정해짐</span></span>;
  if (state === "unknown") return <span className="keep-until">{tag}<span className="muted">-</span></span>;
  if (!end) return state === "expired" ? <span className="keep-until gone">{tag}<span>기한 지남</span></span> : <span className="keep-until">{tag}<span>제한 없음</span></span>;
  const left = daysLeft(end);
  const day = end.toLocaleDateString("ko-KR", { timeZone: "Asia/Seoul", month: "long", day: "numeric" });
  if (left <= 0 || state === "expired") return <span className="keep-until gone">{tag}<span>{day}</span><small className="keep-left">기한 지남</small></span>;
  return <span className={`keep-until${left <= 2 ? " soon" : ""}`}>{tag}<span>{day}까지</span><small className="keep-left">{left}일 남음</small></span>;
}
/** 기한이 지난 Free 비교의 '결과 다시 보기'. 결과 API 가 403 subscription_required 를 내므로 열지 않고 구독 안내로 잇는다(①, 12/29) */
function ExpiredDialog({ item, onClose }: { item: ExperimentSummary | null; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const id = useId();
  const open = item !== null;
  useEffect(() => {
    const d = dialog.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  return <dialog ref={dialog} className="confirm-dialog limit-dialog" aria-labelledby={id} aria-describedby={`${id}-body`}
    onClose={onClose} onClick={(e) => { if (e.target === e.currentTarget) dialog.current?.close(); }}>
    <h2 id={id}>조회 기한이 지난 비교입니다</h2>
    <div id={`${id}-body`}>
      <p>Free 요금제는 비교 결과를 최초 최종 분석 완료일부터 {FREE_KEEP_DAYS}일 동안 볼 수 있습니다.{item && <><br />‘{item.agent_name}’ 비교(#{item.experiment_id})는 기한이 지나 결과와 리포트를 열 수 없습니다.</>}</p>
      <p className="small muted">Plus로 구독하면 기한이 지난 비교도 다시 볼 수 있습니다. 비교 자체는 지워지지 않았습니다.</p>
    </div>
    <div className="confirm-actions">
      <Button variant="outline" autoFocus onClick={() => dialog.current?.close()}>닫기</Button>
      <Button asChild><Link href="/pricing">Plus 구독 안내</Link></Button>
    </div>
  </dialog>;
}
type HistoryRow = {
  key: string; kind: "example" | "server"; agent: string; at: number; // at: 최신순 정렬용(만든·끝낸 시각)
  verdicts: string[]; left: number | null; // left: 조회 기한까지 남은 일. 기한이 없으면 null
  example?: DemoComparison; server?: ExperimentSummary;
};
/** 비교 기록: 서버의 실제 비교(로그인한 계정 것, 20건씩)와 이 브라우저에 남긴 예시 비교를 한 표에 보여 준다.
 *  위쪽 요약 숫자는 실제 비교만 센다. 정답률·한 번 비용은 목록 API 에 없어 실제 비교 줄에는 두지 않는다(①, 12/29). */
function HistoryView({ history, plus, signedIn, onNew, onShow, onOpen, onRemove }: { history: DemoComparison[]; plus: boolean; signedIn: boolean; onNew: () => void; onShow: (h: DemoComparison) => void; onOpen: (search: string) => void; onRemove: (id: string) => void }) {
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("all");
  const [sort, setSort] = useState<"new" | "keep">("new");
  const [server, setServer] = useState<ExperimentSummary[] | null>(null); // 아직 못 받았으면 null
  const [nextBefore, setNextBefore] = useState<number | null>(null);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(false);
  const [round, setRound] = useState(0);
  const [expired, setExpired] = useState<ExperimentSummary | null>(null);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  const load = useCallback((before: number | null) => {
    setLoading(true); setFailed(false);
    listExperiments(before).then((data) => {
      if (!alive.current) return;
      setServer((prev) => before === null ? data.experiments : [...(prev ?? []), ...data.experiments.filter((x) => !prev?.some((p) => p.experiment_id === x.experiment_id))]);
      setNextBefore(data.next_before);
    }).catch(() => { if (alive.current) setFailed(true); }).finally(() => { if (alive.current) setLoading(false); });
  }, []);
  useEffect(() => { if (signedIn) load(null); }, [signedIn, round, load]);
  const [page, setPage] = useState(0); // 표는 5건씩 끊어 보여 준다. 찾기·거르기·정렬이 바뀌면 첫 쪽으로
  useEffect(() => { setPage(0); }, [query, filter, sort]);
  const goPage = (n: number) => { // 쪽을 넘기면 표 머리가 화면 밖에 있을 때만 표 머리로 올린다 (휴대폰은 쪽 표시가 표 아래에 있다)
    setPage(n);
    const wrap = document.getElementById("history-table-wrap");
    if (wrap && wrap.getBoundingClientRect().top < 0) wrap.scrollIntoView({ block: "start" });
  };
  const base = candidates.B;
  const exampleRows: HistoryRow[] = history.map((h) => {
    const end = plus ? null : keepUntil(h);
    const at = h.doneAt ? new Date(h.doneAt).getTime() : end ? end.getTime() - FREE_KEEP_DAYS * 86_400_000 : 0;
    return { key: `example-${h.id}`, kind: "example", agent: h.agent.name, at, verdicts: [verdictFor(h)], left: end ? daysLeft(end) : null, example: h };
  });
  const serverRows: HistoryRow[] = (server ?? []).map((x) => {
    const end = x.view_expires_at ? new Date(x.view_expires_at) : null;
    return { key: `server-${x.experiment_id}`, kind: "server", agent: x.agent_name, at: new Date(x.created_at).getTime(), verdicts: serverVerdicts(x), left: end && !x.expired && !inProgress(x) ? daysLeft(end) : null, server: x };
  });
  const rows = [...serverRows, ...exampleRows].sort((a, b) => b.at - a.at);
  const firstLoading = signedIn && server === null && !failed;
  if (!rows.length) {
    if (firstLoading) return <section className="card"><p role="status" className="muted history-loading">비교 기록을 불러오고 있습니다.</p></section>;
    if (failed) return <section className="card"><div role="alert" className="banner history-alert">서버의 비교 기록을 불러오지 못했습니다.<Button variant="outline" size="sm" onClick={() => setRound((n) => n + 1)}>다시 불러오기</Button></div></section>;
    return <section className="card"><div className="empty"><History size={40} /><h3>아직 비교 기록이 없습니다</h3><p>첫 비교를 끝내면 여기에 기록이 남습니다.</p><Button onClick={onNew}>새 비교 시작하기</Button></div></section>;
  }
  // 요약 숫자는 실제 비교만 센다. 다음 쪽이 더 있으면 지금까지 받은 수에 + 를 붙인다
  const real = server ?? [];
  const more = nextBefore !== null;
  const changed = real.filter((x) => !x.expired && x.candidates.some((c) => c.role !== "baseline" && (c.verdict === "adopt" || c.verdict === "conditional"))).length;
  const running = real.filter(inProgress).length;
  const soon = plus ? 0 : serverRows.filter((r) => r.left !== null && r.left > 0 && r.left <= 3).length;
  const verdicts = [...new Set(rows.flatMap((r) => r.verdicts))];
  let shown = rows.filter((r) => (filter === "all" || r.verdicts.includes(filter)) && r.agent.toLowerCase().includes(query.trim().toLowerCase()));
  if (sort === "keep") shown = [...shown].sort((x, y) => (x.left ?? Infinity) - (y.left ?? Infinity));
  const pages = Math.max(1, Math.ceil(shown.length / HISTORY_PAGE)), current = Math.min(page, pages - 1);
  const pageRows = shown.slice(current * HISTORY_PAGE, (current + 1) * HISTORY_PAGE);
  const plain = (e: React.MouseEvent) => e.button === 0 && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey;
  return <>
    {real.length > 0 && <div className="history-kpis" aria-label="비교 기록 요약 (실제 비교만)">
      <div><small>비교한 횟수</small><b>{real.length}번{more ? " 이상" : ""}</b></div>
      <div><small>바꾸기를 권한 비교</small><b>{changed}번{more ? " 이상" : ""}</b></div>
      <div><small>진행 중</small><b className={running ? "run" : ""}>{running}건{more ? " 이상" : ""}</b></div>
      <div><small>{plus ? "조회 기한" : "3일 안에 기한 끝남"}</small><b className={soon ? "down" : ""}>{plus ? "제한 없음" : `${soon}건${more ? " 이상" : ""}`}</b></div>
    </div>}
    <section className="card history-card" aria-labelledby="history-list-title">
      <div className="history-head"><h2 id="history-list-title">최근 비교 <span className="pill">{rows.length}건{more ? " 이상" : ""}</span></h2>{exampleRows.length > 0 && real.length > 0 && <span className="small muted">예시 {exampleRows.length}건 포함</span>}</div>
      {failed && (real.length > 0 // 다음 쪽만 실패: 불러온 비교는 그대로 두고 그 쪽부터 이어 받는다 (①, 12/29)
        ? <div role="alert" className="banner history-alert">이전 비교를 더 불러오지 못했습니다. 지금까지 불러온 비교는 그대로 보입니다.<Button variant="outline" size="sm" onClick={() => load(nextBefore)}>다시 불러오기</Button></div>
        : <div role="alert" className="banner history-alert">서버의 비교 기록을 불러오지 못했습니다. 지금은 이 브라우저의 예시 기록만 보입니다.<Button variant="outline" size="sm" onClick={() => setRound((n) => n + 1)}>다시 불러오기</Button></div>)}
      <div className="history-tools">
        <label className="sr-only" htmlFor="history-search">에이전트 이름으로 찾기</label>
        <input id="history-search" type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="에이전트 이름으로 찾기" />
        <div className="history-filters" role="group" aria-label="판정으로 거르기">{["all", ...verdicts].map((v) => <button key={v} type="button" className={`history-filter${filter === v ? " on" : ""}`} aria-pressed={filter === v} onClick={() => setFilter(v)}>{v === "all" ? "전체" : v}</button>)}</div>
        <label className="sr-only" htmlFor="history-sort">정렬</label>
        <select id="history-sort" value={sort} onChange={(e) => setSort(e.target.value as typeof sort)}><option value="new">최신순</option><option value="keep">기한 임박순</option></select>
      </div>
      {!shown.length ? <p className="history-none">조건에 맞는 기록이 없습니다.</p> : <div className="tw" id="history-table-wrap"><table className="history-table" role="table">{/* 휴대폰에서는 CSS 로 줄마다 카드처럼 보인다. 표의 뜻은 role 로 지킨다 */}<thead role="rowgroup"><tr role="row"><th role="columnheader">에이전트</th><th role="columnheader">바꿔 본 것</th><th role="columnheader">판정</th><th role="columnheader">완료일 · 조회 기한</th><th role="columnheader"><span className="sr-only">결과</span></th></tr></thead><tbody role="rowgroup">{pageRows.map((r) => {
        if (r.example) {
          const h = r.example, pick = candidates[bestCandidate(h.candidates)];
          const before = base.correct / base.total * 100, after = pick.correct / pick.total * 100;
          return <tr role="row" key={r.key}>
            <td role="cell" className="h-agent-cell"><div className="h-agent"><span className="h-agent-name">{h.agent.name}</span><span className="pill a">예시 데이터</span></div></td>
            <td role="cell" data-label="바꿔 본 것"><span className="h-change"><span>GitHub {base.size} → {pick.size}개</span><small>정답률 {before.toFixed(1)}% → {after.toFixed(1)}% · 한 번 {pick.perRun.toFixed(2)}원</small></span></td>
            <td role="cell" data-label="판정"><span className={`verdict-tag ${verdictTone(r.verdicts[0])}`}>{r.verdicts[0]}</span></td>
            <td role="cell" data-label="완료일 · 조회 기한"><span className="h-date"><span className="h-date-done"><i className="h-date-label" aria-hidden="true">완료</i><span>{h.date}</span></span><KeepCell end={plus ? null : keepUntil(h)} state={plus || keepUntil(h) ? undefined : "unknown"} /></span></td>
            <td role="cell" className="h-actions"><div className="history-actions"><Button size="sm" variant="outline" onClick={() => onShow(h)}>결과 다시 보기</Button><DeleteConfirm label={`${h.date} ${h.agent.name} 비교 기록 삭제`} title="이 비교 기록을 삭제하시겠습니까?" onDelete={() => onRemove(h.id)}><p>{h.agent.name} · {h.date} 비교 기록을 이 브라우저에서 지웁니다. 지우면 되돌릴 수 없습니다.</p></DeleteConfirm></div></td>
          </tr>;
        }
        const x = r.server!;
        const picks = x.candidates.filter((c) => c.role !== "baseline");
        const multi = r.verdicts.length > 1; // 후보마다 다른 판정이면 후보 글자(B·C)로 묶어 보여 준다
        const pending = inProgress(x);
        const done = x.status === "done";
        const search = `?experiment=${x.experiment_id}${done ? "&step=5" : ""}`; // 완료는 결과(5단계), 진행 중·중단·실패는 진행 화면
        return <tr role="row" key={r.key}>
          <td role="cell" className="h-agent-cell"><div className="h-agent"><span className="h-agent-name">{x.agent_name}</span><small className="muted">비교 #{x.experiment_id}{x.agent_version > 1 && ` · v${x.agent_version}`}</small></div></td>
          <td role="cell" data-label="바꿔 본 것"><span className="h-change"><span>{x.slot_name}</span><small>{picks.length ? picks.map((c) => multi ? `${c.label} ${c.name}` : c.name).join(" · ") : "후보 없음"}</small></span></td>
          <td role="cell" data-label="판정"><span className="h-verdicts">{multi
            ? picks.filter((c) => c.verdict).map((c) => <span key={c.label} className={`verdict-tag ${verdictTone(VERDICT_NAME[c.verdict!])}`}>{c.label} {VERDICT_NAME[c.verdict!]}</span>)
            : <span className={`verdict-tag ${verdictTone(r.verdicts[0])}`}>{r.verdicts[0]}</span>}</span></td>
          <td role="cell" data-label={pending ? "시작일 · 조회 기한" : "완료일 · 조회 기한"}><span className="h-date"><span className="h-date-done"><i className="h-date-label" aria-hidden="true">{x.status === "done" ? "완료" : x.status === "stopped" ? "중단" : x.status === "failed" ? "실패" : "시작"}</i><span>{whenText(x.finished_at ?? x.created_at)}</span></span><KeepCell end={x.view_expires_at ? new Date(x.view_expires_at) : null} state={pending ? "pending" : x.expired ? "expired" : undefined} /></span></td>
          <td role="cell" className="h-actions"><div className="history-actions">{x.expired
            ? <Button size="sm" variant="outline" onClick={() => setExpired(x)}>결과 다시 보기</Button>
            : <Button asChild size="sm" variant="outline"><a href={`/${search}`} onClick={(e) => { if (plain(e)) { e.preventDefault(); onOpen(search); } }}>{done ? "결과 다시 보기" : "진행 화면 보기"}</a></Button>}</div></td>
        </tr>;
      })}</tbody></table></div>}
      {loading && <p role="status" className="muted history-loading">비교 기록을 불러오고 있습니다.</p>}
      {(pages > 1 || (more && !loading)) && <div className="history-foot">
        {pages > 1 && <nav className="review-tools-pager history-pager" aria-label="비교 기록 쪽 넘기기">
          <button type="button" aria-label="이전 5건" disabled={current === 0} onClick={() => goPage(current - 1)}><ChevronLeft size={16} aria-hidden="true" /></button>
          {pages <= 8 && <span className="review-tools-dots" aria-hidden="true">{Array.from({ length: pages }, (_, i) => <i key={i} className={i === current ? "on" : ""} />)}</span>}
          <span className="tool-quiet-page" aria-live="polite">{current + 1} / {pages}쪽 <span className="muted">· {current * HISTORY_PAGE + 1}–{current * HISTORY_PAGE + pageRows.length} / {shown.length}건</span></span>
          <button type="button" aria-label="다음 5건" disabled={current === pages - 1} onClick={() => goPage(current + 1)}><ChevronRight size={16} aria-hidden="true" /></button>
        </nav>}
        {more && !loading && <Button variant="outline" size="sm" onClick={() => load(nextBefore)}>이전 비교 더 보기</Button>}
      </div>}
    </section>
    <ExpiredDialog item={expired} onClose={() => setExpired(null)} />
  </>;
}

export function SlotAgentApp() {
  usePageFade();
  const account = useAccount();
  const [view, setView] = useState<View>("home");
  const [step, setStep] = useState(0);
  const [reached, setReached] = useState(0);
  const [agents, setAgents] = useState<DemoAgent[]>([]);
  const [serverAgents, setServerAgents] = useState<Agent[] | null>(null); // 계정에 등록된 목록. 다른 브라우저나 API 로 등록한 것도 있다
  const [agentsFailed, setAgentsFailed] = useState(false);
  const [agentsRound, setAgentsRound] = useState(0);
  const [history, setHistory] = useState<DemoComparison[]>([]);
  const [dataOwner, setDataOwner] = useState<number | null | undefined>(undefined); // 지금 agents·history 의 주인: 계정 ID, 공용 저장본(null), 아직 모름(undefined)
  const [selected, setSelected] = useState("sample");
  const [selectedCandidates, setSelectedCandidates] = useState<CandidateId[]>(["C", "A"]);
  const [preference, setPreference] = useState("cost");
  const [targets, setTargets] = useState<string[]>(["run"]);
  const [design, setDesign] = useState<TrialDesign>({ ...defaultDesign });
  const [dailyCalls, setDailyCalls] = useState(300);
  const [theme, setTheme] = useState<"light" | "dark">("light");
  const [sideClosed, setSideClosed] = useState(false); // 넓은 화면에서 왼쪽 메뉴를 접어 둔다
  useEffect(() => { try { setSideClosed(localStorage.getItem(SIDE_CLOSED) === "1"); } catch {} }, []);
  function toggleSide() {
    const next = !sideClosed; setSideClosed(next);
    try { localStorage.setItem(SIDE_CLOSED, next ? "1" : "0"); } catch {}
  }
  const [defaultPreference, setDefaultPreference] = useState<Preference>("cost"); // 설정에서 고른 기본 기준. 새 탭에서 비교 설정을 처음 채울 때 쓴다
  const [ready, setReady] = useState(false);
  const [registering, setRegistering] = useState(false);
  const [regPlace, setRegPlace] = useState<{ method: RegistrationMethod | null; step: number; agent?: number | null }>({ method: null, step: 0 }); // 등록 단계도 주소에 남겨 뒤로 가기로 오간다
  const [regDone, setRegDone] = useState(false); // 서버 등록을 마친 완료 화면
  const [limitOpen, setLimitOpen] = useState(false); // Free 에이전트 한도 안내 팝업
  const [running, setRunning] = useState(false);
  const [progress, setProgress] = useState(0);
  const [leaveTo, setLeaveTo] = useState<View | null>(null);
  const [comparison, setComparison] = useState<DemoComparison | null>(null);
  const [toast, setToast] = useState("");
  const [agentQuery, setAgentQuery] = useState(""); // 새 비교 1단계의 에이전트 이름 검색
  const [announce, setAnnounce] = useState(""); // 화면에는 띄우지 않고 화면 읽기 프로그램에만 알린다
  const [storageWarning, setStorageWarning] = useState(false);
  const [liveId, setLiveId] = useState<number | null>(null); // ?experiment=번호 면 3단계를 실제 API 로 돌림
  // 등록한 에이전트로 실제 비교를 만드는 중(?view=test&version=&slot=). 2단계 자리에 비교 만들기 화면을 그린다
  const [setup, setSetup] = useState<{ version: number; slot: number } | null>(null);
  const [setupRound, setSetupRound] = useState(0); // 같은 자리로 새 비교를 열 때 비교 만들기 화면을 새로 만들기 위한 번호
  const showLiveResult = useCallback(() => { setStep(4); setReached(4); }, []);
  const current = agents.find((a) => a.id === selected) || sampleAgent;
  const capable = current.method !== "api" && !current.serverVersionId && current.tools.includes("GitHub");
  const main = useRef<HTMLElement>(null);
  const shownScreen = useRef<string | null>(null);
  const pendingRun = useRef<DemoComparison | null>(null);
  const [restored, setRestored] = useState(0); // 주소에서 화면을 되살린 횟수
  const quietFocus = useRef(true); // 처음 열 때 주소로 되살린 화면은 초점을 옮기지 않아 메뉴부터 차례로 이동한다
  const replaceNext = useRef(true); // 되살린 직후에는 새 기록을 쌓지 않고 주소만 고친다
  const reviewSlot = useRef(false); // 시작 전 확인 화면의 방문 기록 자리. 비교 결과가 그 자리를 이어받아 뒤로 가기가 헛돌지 않는다

  useEffect(() => {
    if (ready) return;
    // 비교 기록·에이전트 목록은 계정마다 따로 저장한다. 주소가 기록 속 결과(id)나 에이전트(agent)를 가리키면 누구의 것인지 알 때까지 기다리고,
    // 다른 화면은 기다리지 않고 바로 되살린다(목록은 아래 효과가 계정 확인 뒤에 채운다).
    const owner = dataOwnerOf(account);
    const query = new URLSearchParams(window.location.search);
    if (owner === undefined && (query.has("id") || query.has("agent"))) return;
    const saved = readDemo();
    if (saved) { setDailyCalls(saved.dailyCalls); setTheme(saved.theme); if (saved.preference) setDefaultPreference(saved.preference); }
    const known = owner === undefined ? { agents: [], history: [] } : loadOwned(owner);
    if (owner !== undefined) { setAgents(known.agents); setHistory(known.history); setDataOwner(owner); }
    const draft = readDraft();
    if (draft) { setPreference(draft.preference); setTargets(draft.targets); setDesign(draft.design); }
    else if (saved?.preference) setPreference(saved.preference);
    restore(window.location.search, known.agents, known.history, saved?.dailyCalls ?? 300);
    setReady(true);
    if (!window.location.search) quietFocus.current = false; // 되살릴 화면이 없으면 다음 이동부터 초점을 옮긴다
  // 처음 열 때 한 번만 되살린다(결과 주소는 계정 확인 뒤 한 번).
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [account]);
  // 계정 확인이 끝나거나 다른 계정으로 바뀌면 그 계정의 기록·에이전트로 바꾼다. 바꾸기 전 것을 새 계정에 저장하지 않도록 주인을 함께 둔다.
  useEffect(() => {
    if (!ready) return;
    const owner = dataOwnerOf(account);
    if (owner === undefined || owner === dataOwner) return;
    const next = loadOwned(owner);
    setAgents(next.agents); setHistory(next.history); setDataOwner(owner);
    if (dataOwner !== undefined) setSelected("sample"); // 다른 계정으로 바뀌면 앞 계정에서 고른 에이전트를 들고 가지 않는다(처음 값으로)
  }, [ready, account, dataOwner]);
  // 화면마다 주소를 준다: 뒤로 가기, 새로고침, 예시 결과 링크가 동작한다.
  const url = screenUrl();
  const minRestored = useRef(0); // 뒤로 가기 직전에 밀려 있던 주소 맞추기는 이미 지난 화면의 것이라 버린다
  const pushed = useRef(0); // 앱 안에서 쌓은 방문 기록 수. 0이면 '이전으로'가 브라우저 밖으로 나가므로 뒤로 가기 대신 비교 기록으로 보낸다
  useEffect(() => {
    if (!ready || restored < minRestored.current) return;
    const now = window.location.search;
    const push = !replaceNext.current && !reviewSlot.current && screenKey(now) !== screenKey(url);
    replaceNext.current = false;
    if (!running) reviewSlot.current = false;
    if (now !== url) { window.history[push ? "pushState" : "replaceState"](null, "", window.location.pathname + url); if (push) pushed.current += 1; }
  }, [ready, url, restored]);
  // 리스너는 한 번만 붙인다. 그릴 때마다 다시 붙이면 Next 가 먼저 화면을 갱신하는 사이에 뒤로 가기를 놓친다.
  const onPop = useRef<() => void>(() => {});
  useEffect(() => {
    onPop.current = () => {
      // 예시 비교 중에 뒤로 가면 시험만 멈추고 비교 조건 정하기에 남는다.
      // 이미 비교 조건 정하기 기록으로 돌아왔으면 같은 기록을 또 쌓지 않는다.
      if (running) { if (screenKey(window.location.search) !== screenKey(url)) window.history.pushState(null, "", window.location.pathname + url); stopRun(); return; }
      minRestored.current = restored + 1;
      pushed.current = Math.max(0, pushed.current - 1);
      restore(window.location.search, agents, history, dailyCalls);
    };
  });
  useEffect(() => {
    const listener = () => onPop.current();
    window.addEventListener("popstate", listener);
    return () => window.removeEventListener("popstate", listener);
  }, []);
  // 비교 만들기 링크(/?view=test&version=&slot=)는 페이지를 새로 불러오지 않고 앱 안에서 연다.
  // 링크마다 처리를 붙이지 않고 한곳에서 받는다. 누른 쪽이 이미 막았거나(Plus 안내) 새 탭으로 여는 클릭은 그대로 둔다
  const onCompareLink = useRef<(search: string) => boolean>(() => false);
  useEffect(() => {
    onCompareLink.current = (search) => {
      if (running) return false; // 예시 재생 중에는 앱 이동 확인을 거치도록 보통 링크처럼 둔다
      window.history.pushState(null, "", "/" + search); pushed.current += 1;
      minRestored.current = restored + 1;
      restore(search, agents, history, dailyCalls);
      return true;
    };
  });
  useEffect(() => {
    const click = (e: MouseEvent) => {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      const link = e.target instanceof Element ? e.target.closest<HTMLAnchorElement>("a[href]") : null;
      if (!link || link.target || link.hasAttribute("download")) return;
      const to = new URL(link.href);
      if (to.origin !== window.location.origin || to.pathname !== "/" || to.searchParams.get("view") !== "test" || !to.searchParams.has("version")) return;
      if (onCompareLink.current(to.search)) e.preventDefault();
    };
    document.addEventListener("click", click);
    return () => document.removeEventListener("click", click);
  }, []);
  const signedIn = account.status === "in";
  useEffect(() => {
    if (registering || !signedIn) return;
    let active = true;
    listAgents().then((list) => { if (active) { setServerAgents(list); setAgentsFailed(false); } })
      .catch(() => { if (active) setAgentsFailed(true); });
    return () => { active = false; };
  }, [view, registering, signedIn, agentsRound]);
  // 이 브라우저에 연결 정보가 있는 에이전트는 그 카드로 보여 주고, 나머지만 서버 목록에서 더한다.
  // 예전에 등록해 번호나 자리가 빠진 카드는 서버 목록의 값으로 채운다.
  // 로그인했고 서버 목록을 받았으면, 서버에서 보관·삭제됐거나 다른 계정의 것인 카드는 빼서 서버 개수(Free 3개)와 맞춘다.
  const knownAgents = agents.flatMap((a) => {
    const saved = a.serverVersionId ? serverAgents?.find((s) => s.agent_id === a.serverAgentId || s.agent_version_id === a.serverVersionId) : undefined;
    if (a.serverVersionId && signedIn && serverAgents !== null && (!saved || saved.archived)) return [];
    return [saved?.agent_version_id ? { ...a, serverAgentId: saved.agent_id, serverVersionId: saved.agent_version_id, serverSlots: saved.slots } : a];
  });
  // Free 는 보관하지 않은 에이전트가 한도만큼 있으면 등록 대신 업그레이드 안내를 연다. 서버도 같은 기준으로 막는다(eng_limits.check_register)
  const atAgentLimit = account.status === "in" && account.me.plan === "free" && serverAgents !== null && serverAgents.filter((s) => !s.archived).length >= FREE_AGENT_LIMIT;
  const serverOnly = signedIn ? (serverAgents ?? []).filter((s) => !s.archived && !knownAgents.some((a) => a.serverAgentId === s.agent_id)) : [];
  // 러너는 구독에서만 쓴다. 구독이 끝나도 러너 에이전트는 목록에 남으므로 비교 만들기도 막는다.
  const free = account.status === "in" && account.me.plan === "free";
  const plus = account.status === "in" && account.me.plan === "subscription";
  const runnerIds = new Set(serverAgents?.filter((s) => s.runner).map((s) => s.agent_id));
  const isRunner = (id?: number) => id !== undefined && runnerIds.has(id);
  // 새 비교 1단계에 예시와 함께 보여 줄, 서버에 등록한 에이전트
  const registered = [
    ...knownAgents.filter((a) => a.serverVersionId).map((a) => ({ key: a.id, name: a.name, agentId: a.serverAgentId, versionId: a.serverVersionId, slots: a.serverSlots, runner: isRunner(a.serverAgentId), cli: false,
      model: a.model && a.model !== "미지정" ? a.model : null, toolCount: a.toolAccess?.length ?? a.tools.length, how: agentMethod[a.method]?.label ?? a.method })),
    ...serverOnly.map((s) => ({ key: `server-${s.agent_id}`, name: s.name, agentId: s.agent_id, versionId: s.agent_version_id, slots: s.slots, runner: s.runner, cli: s.cli ?? false,
      model: s.model_provider ?? null, toolCount: s.tools?.length ?? null, how: s.cli ? "내 PC 실행" : s.runner ? "Runner" : "설정 파일" })),
  ];
  // 이름 검색: 띄어쓰기·대소문자를 무시하고 이름에 들어 있으면 보여 준다. 고른 에이전트는 걸러져도 선택이 그대로다.
  const nameKey = (name: string) => name.replace(/\s+/g, "").toLowerCase();
  const matchesQuery = (name: string) => !agentQuery.trim() || nameKey(name).includes(nameKey(agentQuery));
  const agentsLoading = account.status === "checking" || (signedIn && !serverAgents && !agentsFailed);
  useEffect(() => { if (view === "account" && (account.status === "out" || account.status === "off")) setView("home"); }, [view, account.status]);
  // 등록은 서버에 저장하므로 로그인이 필요하다. 주소로 바로 들어와도 로그인 페이지로 보낸다 (뒤로 가기로 다시 오지 않게 replace).
  // 새 비교·내 에이전트·비교 기록도 로그인한 뒤에만 연다(예시 비교 포함). 로그인 전에 주소로 들어오면 로그인 페이지로 보낸다.
  // 예외: 예시 결과(example=1)는 누구나 읽기 전용으로 볼 수 있다. 제품이 무엇을 판정하는지 로그인 전에 보여 준다.
  const publicExample = view === "test" && step === 4 && comparison?.id === "example" && !registering;
  const needsLogin = (registering || view !== "home") && !publicExample;
  // 왜 로그인 화면으로 왔는지 알 수 있게 need=1 을 붙인다.
  useEffect(() => { if (needsLogin && account.status === "out") window.location.replace("/login?need=1"); }, [needsLogin, account.status]);
  useEffect(() => {
    if (!ready) return; // 저장한 테마를 읽기 전에는 layout 이 적용한 테마를 건드리지 않는다
    document.documentElement.dataset.theme = theme;
    // 로그인한 계정의 기록·에이전트는 계정별 칸에, 그 밖에는 예전처럼 공용 저장본에 둔다. 공용 저장본의 것은 계정 것으로 덮어쓰지 않는다.
    const shared = dataOwner === null ? { agents, history } : (() => { const s = readDemo(); return { agents: s?.agents ?? [], history: s?.history ?? [] }; })();
    const savedShared = saveDemo({ ...shared, dailyCalls, theme, preference: defaultPreference });
    const savedOwn = typeof dataOwner === "number" ? saveAgents(dataOwner, agents) && saveHistory(dataOwner, history) : true;
    setStorageWarning(!(savedShared && savedOwn));
  }, [agents, history, dataOwner, dailyCalls, theme, defaultPreference, ready]);
  useEffect(() => {
    if (!ready || comparison?.id === "example") return; // 예시 결과를 보는 동안에는 내 설정을 덮어쓰지 않는다
    try { sessionStorage.setItem(DRAFT, JSON.stringify({ preference, targets, design })); } catch { /* 저장할 수 없으면 새로 고칠 때 기본값으로 돌아간다 */ }
  }, [ready, preference, targets, design, comparison]);
  // 창 제목도 지금 화면을 말한다.
  useEffect(() => {
    const regName = regDone ? "등록 완료" : regPlace.method === "local" ? "러너로 내 에이전트 그대로 실행" : regPlace.method ? ["에이전트 소개", "도구 확인", "등록 전 확인"][regPlace.step] : "등록 방식 고르기";
    const name = registering ? `${regName} · 에이전트 등록` : view === "home" ? "" : view === "test" ? (step === 4 ? "비교 결과" : steps[step]) : navigation.find((n) => n.id === view)?.label;
    const want = name ? `${name} · SlotAgent` : "SlotAgent · 바꾸기 전, 시험부터";
    const apply = () => { if (document.title !== want) document.title = want; };
    apply();
    const watcher = new MutationObserver(apply); // Next 가 페이지 제목을 늦게 다시 써도 지금 화면 제목을 지킨다
    watcher.observe(document.head, { childList: true, subtree: true, characterData: true });
    return () => watcher.disconnect();
  }, [view, step, registering, regPlace, regDone]);
  // 좁은 화면에서 단계 줄이 옆으로 넘치면 지금 단계를 보이게 한다.
  useEffect(() => { document.querySelector<HTMLElement>('.steps [aria-current="step"]')?.scrollIntoView({ block: "nearest", inline: "center" }); }, [step, view]);
  useEffect(() => { if (toast) { const timer = setTimeout(() => setToast(""), 4000); return () => clearTimeout(timer); } }, [toast]);
  useEffect(() => {
    const now = `${view}|${step}|${registering}`, before = shownScreen.current;
    shownScreen.current = now;
    if (before === null || before === now) return; // 처음 열 때는 초점을 옮기지 않아 메뉴부터 차례로 이동한다
    if (quietFocus.current) { quietFocus.current = false; return; }
    main.current?.querySelector<HTMLElement>("h1")?.focus({ preventScroll: true });
    window.scrollTo({ top: 0, behavior: "instant" });
  }, [view, step, registering]);
  // 화면 전환 효과 (design-lab/page-transitions.html 에서 고른 조합).
  // 메뉴끼리 옮기면 살짝 떠오르며 나타나고, 같은 흐름 안에서 단계를 옮기면 앞은 오른쪽·뒤는 왼쪽에서 들어온다.
  // 상태를 그대로 두려고 화면을 다시 만들지 않고 main 에 들어오는 움직임만 입힌다. 움직임 줄이기를 켜면 바로 바뀐다.
  const flow = registering ? "reg" : view === "test" ? "test" : view;
  const flowStep = registering ? (regDone ? 4 : regPlace.method ? regPlace.step + 1 : 0) : view === "test" ? step : 0;
  const shownFlow = useRef<{ flow: string; step: number } | null>(null);
  useEffect(() => {
    const before = shownFlow.current;
    shownFlow.current = { flow, step: flowStep };
    const el = main.current;
    if (!before || !el || (before.flow === flow && before.step === flowStep)) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches || typeof el.animate !== "function") return;
    const ease = "cubic-bezier(.2, .7, .2, 1)";
    if (before.flow === flow) {
      const from = flowStep > before.step ? "40px" : "-40px";
      el.animate([{ opacity: 0, translate: `${from} 0` }, { opacity: 1, translate: "0 0" }], { duration: 320, easing: ease });
    } else {
      el.animate([{ opacity: 0, translate: "0 12px" }, { opacity: 1, translate: "0 0" }], { duration: 300, easing: ease });
    }
  }, [flow, flowStep]);
  // 재생 중에 새로고침하면 재생은 이어지지 않는다. 말없이 비교 조건 정하기로 돌아가지 않게, 다음에 열릴 때 알린다.
  const runChecked = useRef(false);
  useEffect(() => {
    try {
      if (!runChecked.current) { runChecked.current = true; if (sessionStorage.getItem(RUN_FLAG)) { sessionStorage.removeItem(RUN_FLAG); setToast("새로고침해서 예시 재생이 멈췄습니다. 설정은 그대로입니다. 다시 시작해 주십시오."); } return; }
      if (running) sessionStorage.setItem(RUN_FLAG, "1"); else sessionStorage.removeItem(RUN_FLAG);
    } catch { /* 저장할 수 없으면 안내만 건너뛴다 */ }
  }, [running]);
  useEffect(() => {
    if (!running || leaveTo) return; // 이동을 묻는 동안에는 재생을 멈춰 둔다
    const timer = window.setInterval(() => setProgress((p) => Math.min(100, p + 4)), 220);
    return () => window.clearInterval(timer);
  }, [running, leaveTo]);
  useEffect(() => {
    if (!running || progress < 100 || !pendingRun.current) return;
    const completed = pendingRun.current;
    pendingRun.current = null;
    setRunning(false); setComparison(completed); setHistory((prev) => [completed, ...prev].slice(0, 50)); setStep(4); setReached(4); setAnnounce("비교가 끝났습니다. 예시 결과를 확인해 주십시오.");
  }, [progress, running]);

  function screenUrl() {
    if (registering && regPlace.method === "local") return `?view=register&method=local${regPlace.agent ? `&id=${regPlace.agent}` : ""}`;
    if (registering) return `?view=register${regPlace.method ? `&method=${regPlace.method}&rstep=${regPlace.step + 1}` : ""}`;
    if (view === "home") return "";
    if (view !== "test") return `?view=${view}`;
    if (setup && step === 1) return compareHref(setup.version, setup.slot).slice(1);
    if (liveId) return `?experiment=${liveId}${step === 3 ? "" : `&step=${step + 1}`}`;
    if (step === 4 && comparison) return `${comparison.id === "example" ? "?view=result&example=1" : `?view=result&id=${comparison.id}`}`;
    const shown = Math.min(step, 2); // 예시 비교 재생은 따로 주소를 두지 않는다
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
      setRegistering(false); setLiveId(experiment); setView("test"); setStep(next); setReached((prev) => Math.max(prev, next, 3)); // 숨겨 둔 비교 만들기(setup)는 그대로 둔다: 뒤로 갔다가 앞으로 와도 값이 남는다
      return;
    }
    setLiveId(null); setSetup(null); setRegistering(wanted === "register");
    if (wanted === "register") {
      const method = query.get("method"), regStep = Number(query.get("rstep"));
      if (method === "local") {
        const id = Number(query.get("id"));
        setRegPlace({ method, step: 0, agent: Number.isSafeInteger(id) && id > 0 ? id : null }); setView("agents"); return;
      }
      const known = method === "file" || method === "runner" || method === "api";
      setRegPlace({ method: known ? method : null, step: known && Number.isInteger(regStep) && regStep >= 1 && regStep <= 3 ? regStep - 1 : 0 });
      setView("agents"); return;
    }
    if (wanted === "result") {
      const found = query.get("example") ? exampleComparison(calls) : knownHistory.find((item) => item.id === query.get("id"));
      if (found) { showComparison(found); return; }
      setView("history"); setToast("이 결과는 비교를 실행한 브라우저에서만 볼 수 있습니다.");
      return;
    }
    const version = Number(query.get("version")), slot = Number(query.get("slot"));
    if (wanted === "test" && Number.isSafeInteger(version) && version > 0 && Number.isSafeInteger(slot) && slot > 0) {
      setSetup({ version, slot }); setComparison(null); setView("test"); setStep(1); setReached(1); // 에이전트는 이미 골랐다
      return;
    }
    if (wanted === "test") {
      const agent = knownAgents.find((item) => item.id === query.get("agent"));
      const known = agent || !query.get("agent");
      const picks = (["C", "A"] as CandidateId[]).filter((id) => query.get("pick")?.includes(id));
      const target = agent ?? sampleAgent;
      const comparable = target.method !== "api" && !target.serverVersionId && target.tools.includes("GitHub");
      const next = known ? Math.min(asked ?? 0, 1) : 0;
      setSelected(target.id); if (query.has("pick")) setSelectedCandidates(picks);
      if (next === 1 && comparable) { openExampleSetup(target.id); return; } // 예전 예시 주소도 실제와 같은 비교 만들기로 연다
      setView("test"); setStep(next); setReached((prev) => Math.max(prev, next));
      return;
    }
    setView(wanted === "agents" || wanted === "history" || wanted === "account" ? wanted : "home");
  }
  function navigate(next: View, only = testAgents.length === 1 && testAgents[0].id !== "sample" && !registered.length ? testAgents[0].id : "") {
    if (running) { setLeaveTo(next); return; } // 재생 중 메뉴 이동은 중단할지 먼저 묻는다
    setRegistering(false); setLiveId(null); setSetup(null); setView(next);
    // 고를 에이전트가 하나뿐이면 1단계를 건너뛴다. 2단계 위쪽에서 다른 에이전트로 바꿀 수 있다.
    // 예시 에이전트만 있으면(등록한 에이전트 없음) 건너뛰지 않고 1단계의 등록 안내를 보여 준다. 예시로 바로 가는 버튼은 only 를 직접 넘긴다.
    if (next === "test") { setComparison(null); if (only && canCompare(agents.find((a) => a.id === only) ?? sampleAgent)) openExampleSetup(only); else if (only) { setSelected(only); setStep(1); setReached(1); } else { setStep(0); setReached(0); } }
  }
  // 예시 에이전트(와 이 브라우저에만 둔 에이전트)는 실제 비교와 같은 '비교 만들기' 화면을 예시 기록으로 연다 (example-backend)
  const canCompare = (agent: DemoAgent) => agent.method !== "api" && !agent.serverVersionId && agent.tools.includes("GitHub");
  function openExampleSetup(id = "sample") {
    setSelected(id); setLiveId(null); setComparison(null); setSetup({ version: EXAMPLE_VERSION, slot: EXAMPLE_SLOT }); setSetupRound((n) => n + 1);
    setView("test"); setStep(1); setReached(1);
  }
  function leaveRun() {
    const next = leaveTo; if (!next) return;
    pendingRun.current = null; setRunning(false); setProgress(0); setLeaveTo(null); setStep(1); setReached(1);
    setRegistering(false); setLiveId(null); setSetup(null); setView(next);
    if (next === "test") { setStep(0); setReached(0); setComparison(null); }
    setToast("예시 재생을 중단하고 이동했습니다.");
  }
  // 실행 화면의 '이전으로': 앱 안에서 온 길이 있으면 그대로 뒤로 간다. 주소로 바로 들어왔으면 비교 기록으로 보낸다(실제 비교는 저장 뒤 설정을 못 바꾼다)
  function goBack() { if (pushed.current > 0) window.history.back(); else navigate("history"); }
  // 비교 기록의 실제 비교 줄(?experiment=번호)을 페이지를 새로 불러오지 않고 앱 안에서 연다. 못 열면(예시 재생 중) 보통 링크처럼 간다
  function openSearch(search: string) { if (!onCompareLink.current(search)) window.location.assign("/" + search); }
  function go(next: number) {
    if (running) return;
    if (next === 2 && !liveId) next = 1;
    if (next === 1 && (isExampleExperiment(liveId) || (!setup && !liveId && canCompare(current)))) { openExampleSetup(selected); return; } // 예시 결과에서 비교 만들기로 가면 새 비교다
    if (setup && next === 0) { setSetup(null); setReached(0); } // 비교 만들기 중에 1단계로 가면 에이전트를 다시 고른다
    setStep(next); setReached((prev) => Math.max(prev, next));
  }
  // 저장하면 앱 안에서 그대로 실행 단계로 넘어간다(주소는 ?experiment=번호)
  // 비교 만들기 화면(setup)은 내리지 않고 숨겨 둔다. '이전으로'로 돌아오면 고른 값이 그대로 보인다
  const savedSetup = useCallback((experimentId: number) => { setLiveId(experimentId); setStep(3); setReached(3); }, []);
  // 새 비교 1단계에 보이는 에이전트. 예시 에이전트는 '예시 에이전트' 버튼으로 불러왔을 때만 목록에 있다.
  const testAgents = agents.filter((a) => !a.serverVersionId);
  // 예시 에이전트는 카드로 보여 주지 않는다. 실제로 등록한 에이전트가 아니라 위의 '예시 에이전트' 버튼으로만 쓴다.
  const noAgents = !agentsLoading && !agentsFailed && !testAgents.some((a) => a.id !== "sample") && !registered.length;
  const shownTestAgents = testAgents.filter((a) => a.id !== "sample" && matchesQuery(a.name)), shownRegistered = registered.filter((a) => matchesQuery(a.name));
  // 홈의 '예시로 비교해 보기'·'예시 체험'은 예시 에이전트를 불러온 채로 새 비교를 연다
  function openExample() { ensureSample(); navigate("test", testAgents.every((a) => a.id === "sample") ? "sample" : ""); }
  function ensureSample() { setAgents((prev) => prev.some((a) => a.id === "sample") ? prev : [sampleAgent, ...prev]); setSelected("sample"); }
  function makeComparison(agent = current): DemoComparison { return { id: crypto.randomUUID(), agent: { ...agent }, candidates: [...selectedCandidates], preference, targets: [...targets], doneAt: new Date().toISOString(), date: new Date().toLocaleString("ko-KR", { timeZone: "Asia/Seoul", month: "long", day: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }), dailyCalls, design: { ...design } }; }
  function startComparison() {
    if (liveId) { setStep(3); setReached(3); return; }
    if (!selectedCandidates.length || !capable) return;
    reviewSlot.current = new URLSearchParams(window.location.search).has("review");
    pendingRun.current = makeComparison(); setComparison(null); setProgress(0); setRunning(true); setStep(3); setReached(3);
  }
  // 예시는 내가 고친 비교 설정과 섞지 않고 기본 계획을 쓴다.
  function exampleComparison(calls = dailyCalls): DemoComparison { return { ...makeComparison(sampleAgent), id: "example", candidates: ["C", "A"], preference: "cost", targets: ["run"], design: { ...defaultDesign }, dailyCalls: calls }; }
  function openLocalAgent(id: number) { setView("agents"); setRegPlace({ method: "local", step: 0, agent: id }); setRegistering(true); }
  function startRegistration() { if (atAgentLimit) setLimitOpen(true); else setRegistering(true); }
  function openRegistration() { if (account.status === "out") { window.location.assign("/login?need=1"); return; } setView("agents"); if (atAgentLimit) { setLimitOpen(true); return; } setRegPlace({ method: null, step: 0 }); setRegistering(true); }
  const wasRegistering = useRef(false);
  useEffect(() => { if (wasRegistering.current && !registering) { setRegPlace({ method: null, step: 0 }); setRegDone(false); } wasRegistering.current = registering; }, [registering]); // 등록을 닫으면 다음에는 방식 고르기부터 연다
  function stopRun() { pendingRun.current = null; setRunning(false); setProgress(0); setStep(3); setReached(3); setToast("예시 비교를 멈췄습니다. 비용을 확인하고 다시 시작할 수 있습니다."); }
  /** 비교 설정을 바꾸면 이전 결과 단계가 닫힌다. 말없이 잠그지 않고 알린다. */
  function changeSetting(apply: () => void) {
    apply();
    if (reached > 1 && !liveId) setToast("설정을 바꿔서 이전 결과 단계는 닫혔습니다. 다시 시험하면 새 결과가 나옵니다.");
    setReached(1);
  }
  // 비교를 시작하면 후보·설계·판정 기준을 잠근다 (서버도 시작할 때 잠그고 바꾸는 API 가 없다).
  // 결과를 본 뒤 설정만 바꿔 다른 판정을 고르지 못하게 한다. 재생을 중단하면 비교가 만들어지지 않아 다시 고칠 수 있다.
  const settingsLocked = (!!comparison || !!liveId) && !running;
  function startOver() { setLiveId(null); setComparison(null); setReached((prev) => Math.min(prev, 1)); setToast("새 비교로 시작합니다. 설정을 바꾼 뒤 다시 시험해 주십시오."); }
  function toggleCandidate(id: CandidateId) { setSelectedCandidates((prev) => prev.includes(id) ? prev.filter((c) => c !== id) : [...prev, id]); setReached(1); }
  // 비교 기록은 이 브라우저에만 있다. 지우면 결과 다시 보기 주소도 '찾을 수 없음'으로 열린다.
  function removeHistory(id: string) {
    setHistory((prev) => prev.filter((h) => h.id !== id));
    setToast("비교 기록을 삭제했습니다.");
    requestAnimationFrame(() => { const h = document.querySelector<HTMLElement>("main h1"); if (h) { h.tabIndex = -1; h.focus(); } });
  }
  // 이 브라우저 목록에서만 지운다. 비교 기록은 에이전트 정보를 따로 담고 있어 그대로 남는다.
  function removeAgent(id: string, name: string, archived = false) {
    setAgents((prev) => prev.filter((a) => a.id !== id));
    if (selected === id) chooseAgent("sample");
    setToast(archived ? `‘${name}’ 에이전트를 보관했습니다. ‘내 계정 보기’에서 되돌릴 수 있습니다.` : `‘${name}’ 에이전트를 삭제했습니다.`);
    requestAnimationFrame(() => { const h = document.querySelector<HTMLElement>("main h1"); if (h) { h.tabIndex = -1; h.focus(); } }); // 지운 카드에 있던 초점을 제목으로
  }
  function deletedAgent(id: string, name: string, serverAgentId: number) {
    setServerAgents((prev) => prev && prev.filter((a) => a.agent_id !== serverAgentId));
    removeAgent(id, name);
  }
  function archivedAgent(id: string, name: string, serverAgentId?: number) {
    setServerAgents((prev) => prev && prev.filter((a) => a.agent_id !== serverAgentId));
    removeAgent(id, name, true);
  }
  function chooseAgent(id: string) { setSelected(id); setReached(0); setComparison(null); }
  const allCandidates: CandidateId[] = ["B", ...selectedCandidates];
  // 단계 줄에서 끝난 단계 아래에 고른 값을 짧게 보여 준다.
  const setupAgent = setup ? setup.version === EXAMPLE_VERSION ? exampleAgentName : registered.find((a) => a.versionId === setup.version)?.name ?? `버전 #${setup.version}` : "";
  setExampleScope(setup?.version === EXAMPLE_VERSION, dailyCalls); // 예시 비교 만들기를 보는 동안만 평가팩 목록을 예시로 답한다
  const stepValues = setup ? [setupAgent, "", "", "", ""] : [current.name, `${selectedCandidates.map((id) => candidates[id].name).join(" · ")} · ${({ cost: "비용", speed: "속도" } as Record<string, string>)[preference] ?? "성능"}`, "", "", ""];
  const showSteps = view === "test" && !registering && !(publicExample && account.status === "out"); // 로그인 전 예시 결과는 다른 단계로 갈 수 없다
  const onHome = view === "home" && !registering;
  const localDemoResult = view === "test" && step === 4 && !liveId && !!comparison && !registering;

  return <>
    <a className="skip-link" href="#main-content" onClick={(e) => { e.preventDefault(); main.current?.querySelector<HTMLElement>("h1")?.focus(); }}>본문으로 건너뛰기</a>
    {!onHome && <button type="button" className={`side-toggle ${sideClosed ? "closed" : ""}`} aria-label={sideClosed ? "메뉴 열기" : "메뉴 닫기"} aria-expanded={!sideClosed} aria-controls="side-menu" onClick={toggleSide}><PanelLeft size={20} strokeWidth={1.7} aria-hidden="true" /></button>}
    <nav id="side-menu" className={`menu ${onHome ? "on-home" : ""} ${showsMenu(account) ? "" : "guest"} ${sideClosed && !onHome ? "closed" : ""}`} aria-label="주 메뉴">
      <a className="side-brand" href="#" onClick={(e) => { e.preventDefault(); navigate("home"); }}><span className="slot-logo" />SlotAgent</a>
      {navigation.filter((item) => item.id === "home" || (item.id === "account" ? account.status === "in" : showsMenu(account))).map((item) => <button key={item.id} data-v={item.id} className={view === item.id ? "on" : ""} aria-current={view === item.id ? "page" : undefined} onClick={() => navigate(item.id)}><item.icon size={20} strokeWidth={1.7} />{item.label}</button>)}
      <div className="side-safe"><strong><ShieldCheck size={17} /> 실제 설정은 그대로</strong><p>내 에이전트는 건드리지 않고,<br />따로 마련한 곳에서 시험합니다.</p></div>
      {account.status === "in" && <ProfileMenu me={account.me} onSettings={() => navigate("account")} theme={theme} onTheme={setTheme} />}
    </nav>
    {/* 위쪽 흰 머리글은 없앴다. 비교 단계만 화면 바탕색 위에 둔다. 테마·로그아웃은 왼쪽 아래 프로필 메뉴와 설정에 있다 */}
    {/* 실제 비교(?experiment=)는 저장한 뒤 설정을 못 바꾸므로 1·2단계 버튼은 보기만 하고 누르지 못한다 */}
    {!onHome && showSteps && <header className="top">
      {showSteps && <Stepper className="steps" label="비교 단계" value={step} onValueChange={go}>{steps.map((label, index) => index === 2 ? null : <StepperItem key={label} step={index}><StepperTrigger disabled={running || index > reached || (!!liveId && !isExampleExperiment(liveId) && index < 3) || (index === 4 && !liveId && !comparison) || (index === 3 && !liveId && step !== 3)}><StepperIndicator>{index > 2 ? index : index + 1}</StepperIndicator><StepperTitle>{label}{index < step && stepValues[index] && <small className="step-value">{stepValues[index]}</small>}</StepperTitle></StepperTrigger>{index < steps.length - 1 && <StepperSeparator />}</StepperItem>)}</Stepper>}
    </header>}
    <div className={onHome ? "home-wrap" : "wrap"}><main ref={main} id="main-content">
      {storageWarning && <div className="banner" role="status">브라우저 저장 공간을 사용할 수 없어 새로고침하면 변경 내용이 사라질 수 있습니다.</div>}
      {needsLogin && (account.status === "out" || account.status === "checking") ? null : registering ? <Registration signedIn={signedIn} key={regPlace.method === "local" ? "local" : "file"} localAgentId={regPlace.agent} onLocalAgent={(id) => setRegPlace({ method: "local", step: 0, agent: id })} method={regPlace.method} step={regPlace.step} runnerLocked={free} onPlace={(method, nextStep, replace) => { if (replace) replaceNext.current = true; setRegDone(false); setRegPlace({ method, step: nextStep }); }} onRegistered={(agent) => { setRegDone(true); setAgents((prev) => [...prev.filter((a) => a.id !== agent.id), agent]); }} onCancel={() => setRegistering(false)} onSave={(agent) => { setAgents((prev) => [...prev.filter((a) => a.id !== agent.id), agent]); setSelected(agent.id); setRegistering(false); setView(agent.serverVersionId ? "agents" : "test"); if (agent.serverVersionId) setSelected("sample"); setStep(0); setReached(0); setToast(agent.serverVersionId ? "에이전트를 서버에 등록했습니다." : "등록 정보를 저장했습니다. 비교할 에이전트를 확인해 주십시오."); }} /> : <>
        {view === "home" && <HomePage account={account} dailyCalls={dailyCalls} onNavigate={navigate} onStart={() => navigate("test")} onExample={openExample} onRegister={openRegistration} />}

        {view === "agents" && <><div className="heading-row"><ScreenTitle title="내 에이전트">우리 팀 에이전트와 연결 정보를 한곳에서 확인합니다.</ScreenTitle><Button onClick={startRegistration}><Plus size={16} /> 에이전트 등록</Button></div>
          {agentsFailed && <div role="alert" className="banner my-2">서버에 등록된 에이전트를 불러오지 못했습니다.<Button variant="outline" size="sm" onClick={() => { setAgentsFailed(false); setAgentsRound((n) => n + 1); }}>다시 불러오기</Button></div>}
          {agentsLoading && <p role="status" className="muted">불러오고 있습니다.</p>}
          {!agents.some((a) => a.method !== "example") && !serverOnly.length ? !agentsLoading && !agentsFailed && <div className="card empty"><Bot size={44} /><h2>첫 에이전트를 등록해 보시겠습니까?</h2><p>API, 설정 파일, Runner 중 편한 방식으로 시작합니다.</p><Button onClick={startRegistration}>에이전트 등록하기</Button><Button variant="outline" className="ml-3" onClick={() => { ensureSample(); navigate("test", "sample"); }}>예시로 비교해 보기</Button></div> : <div className="agent-grid">{knownAgents.filter((a) => a.method !== "example").map((a) => { const state = a.method === "example" ? "ex" : a.serverVersionId ? "srv" : "local"; const how = agentMethod[a.method] ?? agentMethod.file; return <article className="select-card agent-card" key={a.id}><div className="agent-card-top"><span className={`agent-method ${a.method}`} title={how.label} aria-hidden="true"><how.icon size={18} /></span><span className={`pill agent-state ${state}`}>{agentState[state]}</span>{a.serverVersionId ? <>{a.serverAgentId && <AgentServerDelete name={a.name} serverAgentId={a.serverAgentId} onDeleted={() => deletedAgent(a.id, a.name, a.serverAgentId!)} />}</> : <AgentDelete name={a.name} onDelete={() => removeAgent(a.id, a.name)} />}</div><h2 className="card-name">{a.name}</h2><p className="agent-job">{a.job}</p><div className="agent-card-foot"><p className="agent-meta">{how.label} · {a.model}</p><AgentTools tools={a.tools} pending={a.discovery === "pending"} /></div></article>; })}{serverOnly.map((a) => <article className="select-card agent-card" key={`server-${a.agent_id}`}><div className="agent-card-top"><span className={`agent-method ${a.runner ? "runner" : "file"}`} aria-hidden="true">{a.runner ? <Laptop size={18} /> : <FileText size={18} />}</span><span className="pill agent-state srv">{agentState.srv}</span><AgentServerDelete name={a.name} serverAgentId={a.agent_id} onDeleted={() => deletedAgent(`server-${a.agent_id}`, a.name, a.agent_id)} /></div><h2 className="card-name">{a.name}</h2><p className="agent-job">{a.cli ? a.agent_version_id ? "내 PC와 연결했던 에이전트입니다." : "아직 내 PC와 연결하지 않았습니다." : "다른 곳에서 등록한 에이전트입니다."}</p><div className="agent-card-foot"><p className="agent-meta">{a.cli ? "러너로 내 에이전트 그대로 실행" : a.runner ? "Runner 연결" : "서버 등록"} · 에이전트 #{a.agent_id}</p>{a.cli ? !free && <Button size="sm" variant="outline" aria-label={`${a.name} ${a.agent_version_id ? "연습 문항 풀기" : "이어서 연결하기"}`} onClick={() => openLocalAgent(a.agent_id)}>{a.agent_version_id ? "연습 문항 풀기" : "이어서 연결하기"}</Button> : <AgentTools slots={a.slots} />}</div></article>)}<button className="agent-add" onClick={startRegistration}><Plus size={24} /> 새 에이전트 등록</button></div>}</>}

        {view === "test" && <>
          {step === 0 && <div className="flow-main"><div className="heading-row"><ScreenTitle title="에이전트 선택">시험할 에이전트를 골라 주십시오. 실제 설정은 바뀌지 않습니다. 처음이라면 예시 에이전트로 결과까지 먼저 볼 수 있습니다.</ScreenTitle><Button variant="outline" onClick={() => { ensureSample(); openExampleSetup("sample"); setToast("예시 에이전트로 비교 만들기를 시작합니다."); }}><Bot size={16} /> 예시 에이전트 체험</Button></div>{noAgents && <section className="card agent-none"><div className="empty"><Bot size={40} aria-hidden="true" /><h2>아직 등록한 에이전트가 없습니다</h2><p>비교하려면 먼저 에이전트를 등록해 주십시오. 설정 파일이나 API 주소로 등록할 수 있습니다.<br />등록 전에 둘러보고 싶다면 위의 ‘예시 에이전트 체험’으로 시작해 보십시오.</p><div className="agent-none-actions"><Button onClick={openRegistration}><Plus size={16} /> 에이전트 등록하러 가기</Button></div></div></section>}{(testAgents.filter((a) => a.id !== "sample").length + registered.length > 1) && <div className="agent-search"><Search size={18} aria-hidden="true" /><input type="search" value={agentQuery} onChange={(e) => setAgentQuery(e.target.value)} placeholder="에이전트 이름 검색" aria-label="에이전트 이름 검색" /></div>}{agentQuery.trim() && <p className="sr-only" role="status">{shownTestAgents.length + shownRegistered.length ? `에이전트 ${shownTestAgents.length + shownRegistered.length}개를 찾았습니다.` : "찾는 에이전트가 없습니다."}</p>}<div className="agent-grid">{agentQuery.trim() && !shownTestAgents.length && !shownRegistered.length && <p className="agent-empty muted">‘{agentQuery.trim()}’ 이름의 에이전트가 없습니다. 다른 이름으로 찾아보십시오.</p>}{shownTestAgents.map((a) => <button key={a.id} className={`select-card ${selected === a.id ? "selected" : ""}`} onClick={() => { chooseAgent(a.id); if (canCompare(a)) openExampleSetup(a.id); else go(1); }}><div className="row"><span className="service-icon"><Bot size={22} /></span><span className={`pill ${a.method === "example" ? "b" : ""}`}>{a.method === "example" ? "예시 에이전트" : "등록한 에이전트"}</span></div><h2 className="card-name">{a.name}</h2><p>{a.job}</p><p className="small muted mt-4">쓰는 도구</p><div className="service-tags mt-2">{a.tools.slice(0, 8).map((tool, i) => <span className="pill" key={`${tool}-${i}`}>{tool}</span>)}{a.tools.length > 8 && <span className="pill tool-rest">외 {a.tools.length - 8}개</span>}{!a.tools.length && <span className="pill">아직 도구를 확인하지 못했습니다</span>}</div><span className="agent-go">비교 만들기로 <ArrowRight size={14} aria-hidden="true" /></span></button>)}{shownRegistered.map((a) => <article className="select-card reg-pick" key={a.key}><div className="reg-pick-head"><span className="service-icon"><Bot size={18} /></span><div className="reg-pick-text"><h2 className="card-name">{a.name}</h2><p className="small muted">{a.agentId ? `에이전트 #${a.agentId}` : `버전 #${a.versionId}`}{a.cli ? " · 내 PC에서 실행" : a.runner && " · 러너 연결"}</p></div></div><dl className="reg-pick-facts"><div><dt>모델</dt><dd>{a.model ?? "–"}</dd></div><div><dt>전체 도구</dt><dd>{a.toolCount != null ? `${a.toolCount}개` : "–"}</dd></div><div><dt>등록 방식</dt><dd>{a.how}</dd></div></dl><div className="agent-actions">{a.cli ? free ? <CompareLinks agent={a.name} locked /> : <Button aria-label={`${a.name} 연습 문항 풀기`} onClick={() => openLocalAgent(a.agentId!)}>{a.versionId ? "연습 문항 풀기" : "이어서 연결하기"}</Button> : <CompareLinks agent={a.name} versionId={a.versionId} slots={a.slots} locked={free && a.runner} plusOnly={free} />}</div></article>)}</div>{agentsLoading && <p role="status" className="muted mt-4">등록한 에이전트를 불러오고 있습니다.</p>}{agentsFailed && <div role="alert" className="banner mt-4">서버에 등록된 에이전트를 불러오지 못했습니다.<Button variant="outline" size="sm" onClick={() => { setAgentsFailed(false); setAgentsRound((n) => n + 1); }}>다시 불러오기</Button></div>}{registered.length > 0 && <p className="small muted mt-4">서버에 등록한 에이전트는 ‘새 비교’를 누르면 실제 비교 화면으로 갑니다. 이 브라우저에만 둔 에이전트는 카드를 누르면 예시 흐름으로 이어집니다.</p>}</div>}

          {step === 1 && !setup && !liveId && <><ScreenTitle title="비교 만들기">이 에이전트는 아직 도구 교체 비교를 만들 수 없습니다.</ScreenTitle><div className="banner">{current.method === "api" ? "입력한 API 주소는 기본 정보만 저장합니다. 서버 지정 API의 A/B 참고 비교는 가능하지만, 도구 교체 평가·판정은 제공하지 않습니다." : "이 에이전트가 GitHub를 읽는 도구를 쓰는지 아직 확인하지 못해 비교할 수 없습니다."} {current.method === "api" && <Link className="underline" href="/api-diagnostics/compare">외부 API 비교 진단 시작하기</Link>} <button type="button" className="underline" onClick={() => { ensureSample(); openExampleSetup("sample"); }}>예시 에이전트로 전환하기</button></div><div className="page-actions"><Button variant="outline" onClick={() => go(0)}>이전</Button></div></>}

          {step === 2 && <TrialSettings agentName={current.name} ids={allCandidates} preference={preference} targets={targets} design={design} locked={settingsLocked} onResult={() => go(4)} onStartOver={startOver} onPreference={(v) => changeSetting(() => setPreference(v))} onTargets={(v) => changeSetting(() => setTargets(v))} onDesign={(v) => changeSetting(() => setDesign(v))} onBack={() => go(1)} onStart={startComparison} />}

          {step === 3 && liveId && <LiveRun experimentId={liveId} onBack={goBack} onComplete={reached < 4 ? showLiveResult : undefined} onHistory={() => navigate("history")} onNewComparison={() => navigate("test")} />}

          {step === 4 && liveId && <LiveResult key={liveId} experimentId={liveId} />}
          {step === 4 && !liveId && comparison && <Results comparison={comparison} />}

          {/* 비교 만들기는 저장한 뒤에도 내리지 않고 숨겨 둔다. 뒤로 가기로 돌아오면 고른 값과 저장 상태가 그대로 보인다 */}
          {setup && <div className="lv-keep" hidden={step !== 1}><LiveSetup key={`${setup.version}-${setup.slot}-${setupRound}`} target={setup} embedded onCreated={savedSetup} /></div>}
        </>}

        {view === "history" && <><ScreenTitle title="비교 기록">어떤 선택을 했는지, 그 이유까지 남깁니다.</ScreenTitle><HistoryView history={history} plus={plus} signedIn={signedIn} onNew={() => navigate("test")} onShow={showComparison} onOpen={openSearch} onRemove={removeHistory} /><p className="note mt-5 history-note">실제 비교는 서버에서 불러오며 다른 브라우저에서 돌린 것도 보입니다. 예시 비교는 이 브라우저에만 최근 50건을 남깁니다. 실제 비교 결과와 리포트는 Free 최초 최종 분석 완료일부터 7일, Plus 구독 활성 기간에는 조회 기한 제한 없이 볼 수 있습니다. ‘예시 결과 바로 보기’로 연 화면은 기록에 남지 않습니다.</p></>}

        {view === "account" && account.status === "in" && <div className="settings-page"><ScreenTitle title="설정">계정 정보와 연결된 로그인을 관리합니다.</ScreenTitle><AccountSettings me={account.me} /></div>}
      </>}
    </main></div>
    {!onHome && <ScrollTopButton guest={!showsMenu(account)} />}{/* 메인은 home-page 에 따로 있다 */}
    {account.status !== "checking" && (localDemoResult || (!signedIn && !liveId)) && <DemoChat key={onHome ? "home" : localDemoResult ? `result:${comparison?.id}:${comparison?.candidates.join(",")}:${comparison?.preference}` : "guide"} home={onHome} roomy={onHome || localDemoResult} getComparison={() => onHome ? exampleComparison() : localDemoResult ? comparison : null} />}
    <AgentLimitDialog open={limitOpen} onClose={() => setLimitOpen(false)} />
    {toast && <div className="toast" role="status">{toast}</div>}
    <p className="sr-only" role="status">{announce}</p>
  </>;
}

/** 비교한 도구들의 정답 수와 1회 비용을 막대로 나란히 보여 준다. 숫자는 막대 옆에 글자로도 있다. */
function CandidateBars({ ids, best }: { ids: CandidateId[]; best: CandidateId }) {
  const maxCost = Math.max(...ids.map((id) => candidates[id].perRun));
  const row = (id: CandidateId, width: number, value: string) => <div className={`cbar${id === best ? " best" : ""}`} key={id}><span>{candidates[id].name}</span><span className="cbar-track" aria-hidden="true"><i style={{ width: `${width}%` }} /></span><b>{value}</b></div>;
  return <section className="card cbars" aria-label="도구별 정답 수와 비용">
    <div><h3>정답 <small>{candidates.B.total}번 중</small></h3>{ids.map((id) => row(id, (candidates[id].correct / candidates[id].total) * 100, `${candidates[id].correct}번`))}</div>
    <div><h3>한 번 답할 때 비용 <small>짧을수록 쌉니다</small></h3>{ids.map((id) => row(id, (candidates[id].perRun / maxCost) * 100, `${candidates[id].perRun.toFixed(2)}원`))}</div>
  </section>;
}

function Results({ comparison }: { comparison: DemoComparison }) {
  const { best, after, gap, range, held, verdict, criterion, checks, reason, need, caution } = explainVerdict(comparison);
  const demoPdfHref = `/api/demo-report/pdf?selection=${comparison.candidates.join("")}&preference=${comparison.preference}&daily_calls=${comparison.dailyCalls}`;
  const monthly = (id: CandidateId) => candidates[id].perRun * comparison.dailyCalls * 30;
  const kpis = [
    { name: "정답률", value: `${percent("B")} → ${percent(best)}`, hint: gap > 0 ? `예시에서 ${gap}번 더 맞혔습니다 · 아직 확실하지 않습니다` : `예시에서 ${-gap}번 덜 맞혔습니다 · 더 나빠질 수도 있습니다` },
    { name: "월 예상 비용", value: `${won(monthly("B"))} → ${won(monthly(best))}`, hint: `월 −${won(monthly("B") - monthly(best))} (−${Math.round((1 - monthly(best) / monthly("B")) * 100)}%) · ${gap >= 0 ? "예시 기록의 1회 비용으로 계산했습니다" : `대신 정답은 ${-gap}번 덜 맞혔습니다`}` },
    { name: "답변까지 걸리는 시간", value: `${candidates.B.seconds}초 → ${after.seconds}초`, hint: `보통 걸리는 시간(중앙값) 기준 · ${slowAnswers(best)}` },
  ];
  // 처음 보는 사람이 위에서부터 읽게: 무엇을 비교했나 → 결론 한 줄 → 왜 그런가 → 조심할 점 → 숫자 → 후보 → 근거
  const agentName = comparison.agent.id === "sample" ? comparison.agent.name : "예시 에이전트";
  const summary = held
    ? "아직은 바꾸지 말고, 문제를 더 풀어 본 뒤에 정하는 게 좋습니다."
    : `${after.name} ${after.size}개로 바꿔도 괜찮습니다. 다만 아래 조심할 점은 꼭 확인해 주십시오.`;
  return <><div className="demo-result-screen">
    <header className="result-page-header"><p className="result-intro"><span className="pill a">예시 결과</span><span>{agentName}가 쓰는 GitHub 도구 {candidates.B.size}개를 후보 {comparison.candidates.length}개와 같은 문제로 비교했습니다.</span></p><div className="result-header-download"><PdfDownload href={demoPdfHref} filename="slotagent-demo-report.pdf" label="PDF 리포트 다운로드" /></div></header>
    <section className="result-verdict single-result-summary">
      <div className="result-answer">
        <h1 tabIndex={-1} className={held ? "verdict-hold" : "verdict-cond"}>{held ? <CirclePause aria-hidden="true" /> : <CircleCheck aria-hidden="true" />}{verdict}</h1>
        <p className="result-target">{after.name} {after.size}개로 바꾸는 경우 · 고른 기준: <b>{criterion}</b></p>
        <p className="result-summary">{summary}</p>
        <p className="result-reason">{VERDICT_DESCRIPTION[held ? "hold" : "conditional"]}</p>
      </div>
    </section>
    <div className="section-row"><h2>숫자로 보면</h2><small>지금 쓰는 도구 → {after.name}</small></div>
    <div className="grid g3 result-kpis">{kpis.map((kpi, i) => <article className={`card result-kpi ${i === 1 ? "money" : ""}`} key={kpi.name}><p>{kpi.name}</p><strong>{kpi.value}</strong><small>{kpi.hint}</small></article>)}</div>
    <section className="card single-result-action"><h2>권장 조치</h2><p>{held ? need || summary : caution.body}</p></section>
    <div className="section-row"><h2>비교한 도구 묶음</h2><small>같은 46문제를 2번씩 · 도구마다 92번 답함</small></div>
    <CandidateBars ids={["B", ...comparison.candidates] as CandidateId[]} best={best} />
    <div className="grid g3">{(["B", ...comparison.candidates] as CandidateId[]).map((id) => <article key={id} className={`result-candidate ${id === best ? "best" : ""}`}><h3>{candidates[id].name} {candidates[id].size}개</h3><span className={`result-label ${id === "B" ? "" : (id === best ? verdict : candidates[id].label) === "판단 보류" ? "hold" : "cond"}`}>{id === best ? verdict : candidates[id].label}</span><dl className="result-stats"><div><dt>정답률</dt><dd>{percent(id)}</dd></div><div><dt>월 비용</dt><dd>{won(monthly(id))}</dd></div></dl>{id !== "B" && <p className="small muted">지금보다 정답률 {rangeText(exampleRange(id === "C" ? comparison.candidates : ["A"]))} 사이로 달라질 수 있습니다</p>}<small>{id === "B" ? "지금 쓰는 그대로입니다" : id === best ? "아래 실패 사례와 유의사항도 확인해 주십시오" : "아래 실패 분석에서 확인할 수 있습니다"}</small></article>)}</div>
    <section className="card single-result-analysis" aria-labelledby="demo-stat-title">
      <h2 id="demo-stat-title">통계적 판정 근거</h2><div className="result-reason-paragraphs">{reason.split(/ (?=대신 가장|성능을 가장|속도를 가장|바꿔도 된다고|이 차이가 얼마나)/).map((paragraph) => <p key={paragraph}>{paragraph}</p>)}{need && <p>{need}</p>}</div>
      <RangeFigure range={range} />
      <h2 className="result-checks-title">판정에 쓴 세 가지 조건</h2>
      <dl className="result-checks" aria-label="판정에 쓴 조건">{checks.map((check) => <div key={check.question}><dt>{check.question}</dt><dd><b className={check.pass ? "yes" : "no"}>{"unknown" in check && check.unknown ? "확인 못 함" : check.pass ? "네" : "아니요"}</b><span>{check.value}</span></dd></div>)}</dl>
    </section>
    <div id="result-evidence"><ResultDetails comparison={comparison} /></div>
    <section className="result-warning"><strong>조심할 점 · {caution.title}</strong><p>{caution.body}</p></section>
    <ExampleLimits comparison={comparison} />
  </div><DemoPrintReport comparison={comparison} /></>;
}

function DemoPrintReport({ comparison }: { comparison: DemoComparison }) {
  const { best, after, verdict, criterion, reason, need, caution } = explainVerdict(comparison);
  return <article className="summary-paper demo-print-report"><p className="small">SlotAgent / 교체 판단 요약 · <b>예시 데이터</b></p><h1 tabIndex={-1}>{comparison.agent.id === "sample" ? comparison.agent.name : "예시 에이전트"}</h1>{comparison.agent.id !== "sample" && <p className="small"><b>‘{comparison.agent.name}’의 실제 결과가 아닙니다.</b> 예시 에이전트의 이전 기록으로 만든 요약입니다.</p>}<p className="lead">GitHub 조회 도구 · 26개에서 {after.size}개로</p><section className="summary-callout"><small>예시 판정 · 고른 기준: {criterion}</small><h2>{verdict}</h2><p>{reason}{need && ` ${need}`}</p></section><h3>성능과 비용을 함께 살펴봅니다</h3><dl>{[["정답률", `${percent("B")} → ${percent(best)}`], ["한 달 예상 비용", `${won(candidates.B.perRun * comparison.dailyCalls * 30)} → ${won(after.perRun * comparison.dailyCalls * 30)}`], ["보통 답변 시간(중앙값)", `${candidates.B.seconds}초 → ${after.seconds}초`]].map(([k, v]) => <div key={k} className="contents"><dt>{k}</dt><dd>{v}</dd></div>)}</dl><p className="note">{slowAnswers(best)}.</p><h3>비교한 후보</h3><ul className="summary-limits">{(["B", ...comparison.candidates] as CandidateId[]).map((id) => <li key={id}><b>{candidates[id].name} {candidates[id].size}개</b> · {id === "B" ? "비교 기준" : id === best ? verdict : candidates[id].label} · 정답률 {percent(id)} · 월 {won(candidates[id].perRun * comparison.dailyCalls * 30)}{id !== "B" && ` · 범위 ${rangeText(exampleRange(id === "C" ? comparison.candidates : ["A"]))}`}</li>)}</ul><SummaryEvidence comparison={comparison} /><hr /><h3>바꾸기 전에 확인해 주십시오</h3><p><b>{caution.title}.</b> {caution.body}</p><h3>이 예시를 볼 때 알아 두십시오</h3><ul className="summary-limits">{exampleLimits.map(([title, text]) => <li key={title}><b>{title}</b> {text}</li>)}</ul><p className="prototype-note">46문제 × 2번 · 도구마다 92번 · 하루 {comparison.dailyCalls.toLocaleString("ko-KR")}번 쓴다고 가정</p><p className="prototype-note">채점 확인 전 · 예시 데이터 · 실제 설정은 바꾸지 않았습니다</p><p className="prototype-note">{comparison.date}</p></article>;
}

