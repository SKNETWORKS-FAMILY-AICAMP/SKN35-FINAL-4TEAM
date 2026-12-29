"use client";

import { useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { Button } from "@/components/ui/button";
import type { StatusResponse } from "@/types/contracts";
import { ApiError, continueGrading, getRunnerState, getStatus, getRunQuote, resumeJob, runExperiment, stopExperiment, type RunnerState, type RunQuote } from "../api";
import { RunnerConnect } from "./runner-connect";

const LABELS = { pending: "대기", running: "실행 중", finished: "끝남", error: "오류", cancelled: "취소" } as const;
const ACTIVE = new Set(["locked", "running"]);
const GRID_MAX = 400; // 시행이 이보다 많으면 칸 대신 막대 하나로 보여 준다

// 칸 위치를 섞어 채워지는 모습을 자연스럽게. 같은 실험은 늘 같은 순서라 다시 열어도 칸이 뛰지 않는다.
function tileOrder(total: number, seed: number) {
  const order = Array.from({ length: total }, (_, i) => i);
  let x = seed * 2654435761 % 4294967296 || 1;
  for (let i = total - 1; i > 0; i--) {
    x = (x * 1664525 + 1013904223) % 4294967296;
    const j = x % (i + 1);
    [order[i], order[j]] = [order[j], order[i]];
  }
  const rank = new Array<number>(total);
  order.forEach((tile, r) => { rank[tile] = r; });
  return rank;
}

type Stage = 0 | 1 | 2 | 3 | 4; // 준비, 풀이, 채점, 분석, 끝
const STAGES = [["실행 준비", "작업 줄 세우는 중"], ["풀이", "두 에이전트가 문제 풀기"], ["채점", "답이 맞는지 확인"], ["분석", "바꿔도 될지 판정"]] as const;
const STAGE_SHARE = [5, 60, 30, 5]; // 전체 진행률에서 각 단계가 차지하는 몫(%): 준비, 풀이, 채점, 분석
const NOW: Record<Stage, string> = {
  0: "실행할 작업을 줄 세우고 있습니다. 곧 풀이가 시작됩니다.",
  1: "두 에이전트가 같은 문제를 각각 풀고 있습니다. 한 번에 몇 개씩 동시에 돌아갑니다.",
  2: "풀이가 모두 끝났습니다. 이제 답이 맞는지 채점하고 있습니다. 채점 비용도 이 예산에서 나갑니다.",
  3: "채점이 끝났습니다. 두 에이전트를 비교해 바꿔도 될지 판정하고 있습니다.",
  4: "모두 끝났습니다. 결과 화면에서 판정을 확인해 보십시오.",
};

function stageOf(status: StatusResponse, done: number): Stage {
  if (status.status === "done") return 4;
  if (status.latest_analysis_id != null) return 3;
  if (status.latest_grading_run_id != null) return 2;
  // 멈춘 실험은 채점이 실제로 시작된 기록이 있을 때만 채점 단계로 본다
  if (status.status === "stopped" || status.status === "failed") return 1;
  if (status.trials_total > 0 && done >= status.trials_total) return 2;
  if (status.status === "locked" && done === 0 && status.trials.running === 0) return 0;
  return 1;
}

const STOP_REASON: Record<string, string> = {
  budget: "기록된 비용이 예산에 닿아 멈췄습니다.",
  interim: "중간 분석 결과로 일찍 멈췄습니다.",
  user: "직접 멈춘 비교입니다.",
  job_failed: "작업이 여러 번 실패해서 멈췄습니다.",
};
const JOB_KIND: Record<string, string> = { run_trial: "풀이", runner_trial: "러너 풀이", gateway_trial: "내 PC 풀이", grade: "채점", analyze: "분석", report: "리포트" };

function minutes(m: number) {
  if (m < 1) return "1분 미만";
  if (m < 60) return `${Math.round(m)}분`;
  return `${Math.floor(m / 60)}시간 ${Math.round(m % 60)}분`;
}

type Progress = NonNullable<StatusResponse["progress"]>;
type Trial = Progress["recent_trials"][number];

const clock = (sec: number) => {
  const h = Math.floor(sec / 3600), rest = [Math.floor(sec / 60) % 60, sec % 60].map((n) => String(n).padStart(2, "0")).join(":");
  return h ? `${h}:${rest}` : rest;
};

// 서버가 준 초에, 받은 뒤로 흐른 시간을 더한다. PC 시계가 틀려도 맞고, 멈춘 실험이면 서버 값 그대로다.
function useTick(running: boolean, receivedAt: number) {
  const [now, setNow] = useState(receivedAt);
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => setNow(performance.now()), 1000);
    return () => window.clearInterval(timer);
  }, [running]);
  return running ? Math.max(0, Math.floor((now - receivedAt) / 1000)) : 0;
}

// 끝난 풀이를 한 줄씩 쌓는다. 맞고 틀림은 서버가 주지 않는다(도중에 결과를 보고 멈추지 않게).
function RunLog({ lines, progress, analyzed, extra }: { lines: Trial[]; progress: Progress; analyzed: boolean; extra: number }) {
  const box = useRef<HTMLDivElement>(null);
  const follow = useRef(true);
  const running = progress.recent_trials.filter((t) => t.status === "running");
  const graded = progress.grading?.graded;
  useEffect(() => {
    if (follow.current && box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [lines.length, running.length, graded, analyzed]);
  const where = (t: Trial) => <><span className="cand">{t.label}</span> {t.task_no}번 문항{t.rep > 1 ? ` · ${t.rep}번째 반복` : ""}{t.run_no > 1 ? " · 재시도" : ""}</>;
  return <section className="card run-records" aria-label="진행 기록">
    <h2>진행 기록</h2>
    <div className="runlog" ref={box} tabIndex={0} role="log" aria-live="off" aria-label="풀이 기록"
      onScroll={(e) => { const el = e.currentTarget; follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40; }}>
      {lines.map((t) => <p key={t.trial_id}>{where(t)} 풀이 끝{t.sec != null && <span className="t"> · {t.sec}초</span>}</p>)}
      {running.map((t) => <p key={t.trial_id} className="now">{where(t)} 푸는 중{t.sec != null && <span className="t"> · {t.sec + extra}초</span>}</p>)}
      {progress.grading && <p><span className="st">채점</span> {progress.grading.graded} / {progress.grading.total}</p>}
      {analyzed && <p><span className="st">분석</span> 끝</p>}
      {!lines.length && !running.length && <p className="t">첫 풀이를 기다리고 있어요.</p>}
    </div>
    <p className="small muted">맞고 틀림은 비교가 모두 끝난 뒤 결과에서 보여 드려요. 중간 결과를 보고 멈추면 비교를 믿기 어려워지기 때문이에요.</p>
  </section>;
}

// 채점 중 예산이 모자라 멈췄을 때. 요청 번호는 한 번만 만들어 다시 눌러도 금액이 두 번 더해지지 않습니다.
function ContinueGrading({ experimentId, state, onContinued }: {
  experimentId: number;
  state: NonNullable<StatusResponse["grading_continue"]>;
  onContinued: () => void;
}) {
  const [amount, setAmount] = useState(String(state.min_add_krw));
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [requestId, setRequestId] = useState(() => crypto.randomUUID());
  const add = Number(amount);
  const valid = Number.isSafeInteger(add) && add >= state.min_add_krw && add <= 1_000_000_000;
  async function send() {
    if (!valid || !confirmed || busy) return;
    setBusy(true); setError("");
    try { await continueGrading(experimentId, requestId, add); onContinued(); }
    catch (e) { setError((e as Error).message); setConfirmed(false); }
    finally { setBusy(false); }
  }
  return <section className="card mb-4" aria-label="채점 이어하기">
    <h2>예산을 더해 채점 이어하기</h2>
    <p>풀이는 모두 끝났고 채점은 {state.total}개 중 {state.graded}개까지 했습니다. 남은 채점만 이어서 합니다.</p>
    <div className="field"><label htmlFor="add-budget">추가 예산 (원)</label>
      <input id="add-budget" type="number" min={state.min_add_krw} step={1} value={amount} disabled={busy}
        onChange={(e) => { setAmount(e.target.value); setConfirmed(false); setRequestId(crypto.randomUUID()); }} />
      <small className="muted">{state.min_add_krw.toLocaleString("ko-KR")}원 이상이어야 합니다. 예상 금액이라 드물게 다시 모자랄 수 있습니다.</small>
    </div>
    <label className="opt"><input type="checkbox" checked={confirmed} disabled={!valid || busy}
      onChange={(e) => setConfirmed(e.target.checked)} /> 추가 예산을 확인했으며 이어서 채점하는 데 동의합니다.</label>
    {error && <p className="result-warning" role="alert">{error}</p>}
    <Button onClick={send} disabled={!valid || !confirmed || busy}>{busy ? "요청 중" : "예산 더하고 이어하기"}</Button>
  </section>;
}

// 실제 실험 진행 화면. 시작(run)은 같은 요청을 두 번 보내도 한 번만 잠기므로 화면을 다시 열어도 안전합니다.
export function LiveRun({ experimentId, onBack, onComplete, onHistory, onNewComparison }: {
  experimentId: number;
  onBack: () => void;
  onComplete?: () => void;
  onHistory?: () => void;
  onNewComparison?: () => void;
}) {
  const [status, setStatus] = useState<StatusResponse | null>(null);
  const [error, setError] = useState("");
  const [subscriptionRequired, setSubscriptionRequired] = useState(false);
  const [quote, setQuote] = useState<RunQuote | null>(null);
  const [budget, setBudget] = useState("");
  const [starting, setStarting] = useState(false);
  const [revision, setRevision] = useState(0);
  const [receivedAt, setReceivedAt] = useState(0);
  const [log, setLog] = useState<{ id: number; lines: Trial[] }>({ id: experimentId, lines: [] });
  // 남은 시간: 이 화면을 연 뒤 처음 본 풀이 수·시각과 마지막으로 본 것 사이의 속도로 어림한다
  const [pace, setPace] = useState<{ id: number; first: { at: number; done: number }; last: { at: number; done: number } } | null>(null);
  useEffect(() => {
    let alive = true;
    let timer: number | undefined;
    const poll = async () => {
      try {
        const next = await getStatus(experimentId);
        if (!alive) return;
        setStatus(next); setError(""); setSubscriptionRequired(false); setReceivedAt(performance.now());
        // 서버는 최근 풀이만 주므로 새로 끝난 것만 뒤에 붙인다. 응답은 최근 순서라 뒤집는다.
        setLog((old) => {
          const kept = old.id === experimentId ? old.lines : [];
          const seen = new Set(kept.map((t) => t.trial_id));
          const added = (next.progress?.recent_trials ?? []).filter((t) => t.status !== "running" && !seen.has(t.trial_id)).reverse();
          return old.id === experimentId && !added.length ? old : { id: experimentId, lines: [...kept, ...added] };
        });
        const seen = { at: Date.now(), done: next.trials.finished + next.trials.error + next.trials.cancelled };
        if (next.status === "running" && seen.done < next.trials_total) setPace((p) => p?.id === experimentId ? { ...p, last: seen } : { id: experimentId, first: seen, last: seen });
        if (next.status === "draft") {
          const preview = await getRunQuote(experimentId);
          if (!alive) return;
          setQuote(preview);
          setBudget(preview.budget_krw != null ? String(Math.ceil(preview.budget_krw)) : "");
        } else {
          setQuote(null);
        }
        if (next.status === "done") onComplete?.();
        if (ACTIVE.has(next.status)) timer = window.setTimeout(poll, 2000);
      } catch (e) {
        if (alive) {
          setError((e as Error).message);
          if (e instanceof ApiError && e.code === "subscription_required") {
            setStatus(null); setSubscriptionRequired(true);
          } else timer = window.setTimeout(poll, 5000);
        }
      }
    };
    void poll();
    return () => { alive = false; window.clearTimeout(timer); };
  }, [experimentId, onComplete, revision]);

  // 내 PC 에서 푸는 실험인지와 러너를 기다리는지. 서버가 푸는 실험이면 한 번만 묻는다
  const [runner, setRunner] = useState<{ id: number; state: RunnerState } | null>(null);
  const phase = status?.status;
  useEffect(() => {
    if (phase !== "draft" && !ACTIVE.has(phase ?? "")) return;
    let alive = true;
    let timer: number | undefined;
    const ask = async () => {
      let again = true;
      try {
        const state = await getRunnerState(experimentId);
        if (!alive) return;
        setRunner({ id: experimentId, state }); again = !!state.connection;
      } catch { /* 안내만 못 보여 줄 뿐이라 다음에 다시 묻는다 */ }
      if (alive && again) timer = window.setTimeout(ask, 5000);
    };
    void ask();
    return () => { alive = false; window.clearTimeout(timer); };
  }, [experimentId, phase]);

  const amount = Number(budget);
  const validBudget = Number.isSafeInteger(amount) && amount > 0 && amount <= 1_000_000_000
    && (!quote?.estimated_krw || amount >= quote.estimated_krw[1]);
  async function start() {
    if (!quote || !validBudget || starting || status?.status !== "draft") return;
    setStarting(true); setError("");
    try {
      await runExperiment(experimentId, quote.quote_id, amount);
      setQuote(null); setRevision((n) => n + 1);
    } catch (e) {
      setError((e as Error).message);
    } finally { setStarting(false); }
  }

  // 끝내 실패한 작업 다시 시도. 결과 문구를 남기고 상태를 바로 다시 불러온다.
  const [retrying, setRetrying] = useState<number | null>(null);
  const [retryNote, setRetryNote] = useState("");
  async function retry(jobId: number) {
    if (retrying != null) return;
    setRetrying(jobId); setError(""); setRetryNote("");
    try {
      const result = await resumeJob(experimentId, jobId);
      setRetryNote(result.closed ? "이 풀이는 이미 3번 시도해서 더 돌리지 않고 오류로 닫았습니다."
        : result.resumed ? "다시 시도하도록 넣었습니다. 곧 진행 상황에 반영됩니다." : "이미 다시 돌고 있는 작업입니다.");
      setRevision((n) => n + 1);
    } catch (e) { setError((e as Error).message); }
    finally { setRetrying(null); }
  }

  // 멈춘 비교는 이어서 돌릴 수 없어서 한 번 더 묻는다. 처음 초점은 '계속 돌리기'라 실수로 멈추지 않는다.
  const stopDialog = useRef<HTMLDialogElement>(null);
  const [stopping, setStopping] = useState(false);
  const [stopError, setStopError] = useState("");
  function askStop() { setStopError(""); stopDialog.current?.showModal(); }
  function closeStop() { if (!stopping) stopDialog.current?.close(); }
  async function stop() {
    setStopping(true); setStopError("");
    try { await stopExperiment(experimentId); stopDialog.current?.close(); setRevision((n) => n + 1); }
    catch (e) { setStopError((e as Error).message || "멈추지 못했습니다. 잠시 뒤 다시 눌러 주십시오."); }
    finally { setStopping(false); }
  }

  const done = status ? status.trials.finished + status.trials.error + status.trials.cancelled : 0;
  const total = status?.trials_total ?? 0;
  const percent = total ? Math.round((done / total) * 100) : 0;
  const budgetStop = status?.status === "stopped" && status.stop_reason === "budget";
  const gradingStop = budgetStop && status.latest_grading_run_id != null && status.latest_analysis_id == null;
  const active = !!status && ACTIVE.has(status.status);
  const started = !!status && status.status !== "draft";
  const local = runner?.id === experimentId && runner.state.connection ? runner.state : null;
  const waiting = active && !!local?.waiting;
  const stage = status ? stageOf(status, done) : 0;
  const rank = useMemo(() => tileOrder(Math.min(total, GRID_MAX), experimentId), [total, experimentId]);

  let eta = "";
  if (stage === 1 && pace?.id === experimentId && pace.last.done - pace.first.done >= 3) {
    const perMinute = (pace.last.done - pace.first.done) / ((pace.last.at - pace.first.at) / 60000);
    if (perMinute > 0) eta = `약 ${minutes((total - done) / perMinute)} 남음`;
  }
  const progress = status?.progress;
  const extra = useTick(active && !!progress, receivedAt);
  const grading = progress?.grading ?? status?.grading_continue;
  const gradingFill = grading ? Math.round(grading.graded / Math.max(1, grading.total) * 100) : null;
  const fills = [100, percent, gradingFill, null]; // null 은 진행률을 알 수 없어 흐르는 막대로
  // 전체 진행률: 단계마다 몫을 나눠 앞 단계 몫 + 지금 단계 몫 × 그 단계 진행률. 분석은 진행률을 몰라 시작 지점에 둔다
  const overall = stage === 4 ? 100 : Math.min(99, Math.round(
    STAGE_SHARE.slice(0, stage).reduce((a, b) => a + b, 0) + STAGE_SHARE[stage] * (stage === 0 ? 0 : (fills[stage] ?? 0)) / 100));
  const budgetUse = status?.budget_krw ? Math.min(100, Math.round(status.cost_krw / status.budget_krw * 100)) : null;
  const halted = !!status && (status.status === "stopped" || status.status === "failed");
  const allFailed = !!status && done > 0 && status.trials.finished === 0 && status.trials.error > 0;
  const failedJobs = active ? status?.failed_jobs ?? [] : []; // 서버는 진행 중일 때만 이 목록을 준다
  const tone = stage === 4 ? "done" : halted ? (status?.stop_reason === "job_failed" || status?.status === "failed" ? "bad" : "warn") : failedJobs.length ? "warn" : "info";
  const tile = total <= 40 ? 30 : total <= 150 ? 20 : 14;
  const caption = stage === 4 ? "모두 끝났습니다" : halted ? "여기서 멈췄습니다" : waiting ? "러너를 기다리고 있습니다" : stage === 1 ? (eta || "남은 시간 계산 중") : stage === 0 ? "곧 시작합니다" : stage === 2 ? (grading ? `채점 ${grading.graded} / ${grading.total}` : "채점을 시작합니다") : "결과를 분석하고 있습니다";

  return <>
    <div className="screen-title live-run-head">
      <div><h1 tabIndex={-1}>비교 #{experimentId} 진행 상황</h1><p className="muted">2초마다 진행 상황을 새로 불러옵니다.</p></div>
      {started && <span className={`run-chip${stage === 4 ? " done" : halted ? " halted" : ""}`}>{stage === 4 ? "✓ 끝남" : halted ? "멈춤" : <><span className="run-live-dot" aria-hidden="true" />실시간</>}</span>}
    </div>
    {error && <p className="result-warning" role="alert">{error}</p>}
    {budgetStop && <p className="result-warning" role="status">{gradingStop
      ? `풀이는 끝났지만 채점 중에 예산을 다 써서 멈췄습니다. ${status.grading_continue ? "예산을 더하면 남은 채점을 이어서 할 수 있습니다." : "결과를 보려면 예산을 늘려 새 실험을 만들어 주십시오."}`
      : "예산을 다 써서 실험이 멈췄습니다. 이어서 하려면 예산을 늘려 새 실험을 만들어 주십시오."}</p>}
    {status?.grading_continue && <ContinueGrading experimentId={experimentId} state={status.grading_continue}
      onContinued={() => setRevision((n) => n + 1)} />}
    {subscriptionRequired && <Button asChild><a href="/pricing">Plus 구독 안내</a></Button>}
    {local && (waiting || status?.status === "draft") && <RunnerConnect key={local.agent_id} state={local} started={waiting} />}
    {status?.status === "draft" && <section className="card mb-4 cost-approve" aria-label="비교 실행 승인">
      <h2>비교 실행 전 비용 확인</h2>
      {quote ? (() => {
        const won = (n: number) => n.toLocaleString("ko-KR");
        const range = (r: [number, number]) => `${won(r[0])}~${won(r[1])}원`;
        const est = quote.estimated_krw;
        const judge = quote.judge_krw;
        const need = est?.[1] ?? 0;
        // 모델 비용은 전체에서 채점 비용을 뺀 값. 서버는 전체와 채점만 준다
        const model: [number, number] | null = est && judge ? [Math.max(0, est[0] - judge[0]), Math.max(0, est[1] - judge[1])] : null;
        const nice = (n: number) => Math.ceil(n / (n >= 1000 ? 1000 : 10)) * (n >= 1000 ? 1000 : 10);
        const presets = est ? [...new Map([["딱 맞게", need], ["여유 있게", nice(need * 1.2)], ["넉넉하게", nice(need * 1.6)]].map(([label, value]) => [value, label])).entries()] as [number, string][] : [];
        const entered = budget.trim() !== "" && amount > 0;
        const hint = !est ? "" : !entered ? `${won(need)}원 이상이어야 시작할 수 있습니다.` : validBudget ? `최대 예상 비용보다 ${won(amount - need)}원 여유가 있습니다.` : `${won(Math.max(0, need - amount))}원 더 넣어야 시작할 수 있습니다.`;
        // 띠 전체 = 내 예산. 아직 없거나 모자라면 최대 예상 비용. 꽉 찬 색은 최소, 빗금은 최대까지 더 들 수 있는 폭
        const scale = Math.max(entered ? amount : 0, need, 1);
        const pct = (n: number) => `${(Math.min(Math.max(n, 0), scale) / scale) * 100}%`;
        const seg = (from: number, to: number) => ({ left: pct(from), width: `calc(${pct(to)} - ${pct(from)})` });
        const room = entered && amount > need ? amount - need : 0;
        const short = entered && amount < need ? need - amount : 0;
        const wide = (n: number) => n / scale >= 0.12;
        const pieces = (est ? model && judge
          ? [["m", 0, model[0]], ["mh", model[0], model[1]], ["j", model[1], model[1] + judge[0]], ["jh", model[1] + judge[0], est[1]]]
          : [["m", 0, est[0]], ["mh", est[0], est[1]]] : []) as [string, number, number][];
        const closeToEnd = entered && amount >= need && (scale - need) / scale < 0.14; // 최대 눈금이 "내 예산" 눈금과 겹치면 표의 합계에 맡긴다
        const narrow = !!est && (est[1] - est[0]) / scale < 0.3; // 최소·최대 글자가 겹치면 하나로 합친다
        return <>
          <div className="cost-grid">
            <div>
              <table className="cost-receipt"><tbody>
                <tr><th>풀이</th><td>{won(quote.trials)}번</td></tr>
                {model && <tr><th><i className="cost-dot" aria-hidden="true" />모델 비용<small>등록된 모델 단가 기준</small></th><td>{range(model)}</td></tr>}
                {judge && <tr><th><i className="cost-dot is-judge" aria-hidden="true" />채점 비용<small>지난 채점 기록 기준</small></th><td>{range(judge)}</td></tr>}
                <tr className="is-sum"><th>예상 비용<small>{est ? `최대 ${won(need)}원 이상 넣어야 시작합니다` : "모델 가격 정보가 없어 계산하지 못했습니다"}</small></th><td>{est ? range(est) : "산정 불가"}</td></tr>
              </tbody></table>
              {est && <div className="cost-strip" role="img" aria-label={`${entered ? `예산 ${won(amount)}원 중 ` : ""}예상 비용 ${range(est)}${room ? `, 여유 ${won(room)}원` : short ? `, ${won(short)}원 모자람` : ""}`}>
                <div className="cost-bar">
                  {pieces.map(([cls, a, b]) => <i key={cls} className={cls} style={seg(a, b)} />)}
                  {room > 0 && <i className="r" style={seg(need, amount)}>{wide(room) && <b>여유 {won(room)}원</b>}</i>}
                  {short > 0 && <i className="s" style={seg(amount, need)}>{wide(short) && <b>모자람 {won(short)}원</b>}</i>}
                </div>
                <div className="cost-ticks" aria-hidden="true">
                  {est[0] / scale >= 0.16 && <span className="at-start">0원</span>}
                  {narrow
                    ? !closeToEnd && <span className={est[0] / scale < 0.16 ? "at-start" : short > 0 ? "at-end" : ""} style={{ left: pct(est[0]) }}>최소 ~ 최대<b>{range(est)}</b></span>
                    : <>
                      <span className={est[0] / scale < 0.16 ? "at-start" : ""} style={{ left: pct(est[0]) }}>최소<b>{won(est[0])}원</b></span>
                      {!closeToEnd && <span className={est[1] / scale > 0.86 ? "at-end" : ""} style={{ left: pct(est[1]) }}>최대<b>{won(est[1])}원</b></span>}
                    </>}
                  {entered && (short > 0
                    ? amount / scale >= 0.16 && amount / scale <= 0.84 && <span className="is-short" style={{ left: pct(amount) }}>내 예산<b>{won(amount)}원</b></span>
                    : <span className="at-end">{amount === need ? "최대 = 내 예산" : "내 예산"}<b>{won(amount)}원</b></span>)}
                </div>
                <p className="cost-legend"><span><i className="cost-dot is-hatch" aria-hidden="true" />여기까지 더 들 수 있음</span><span><i className="cost-dot is-room" aria-hidden="true" />남는 여유</span></p>
              </div>}
              <p className="cost-fine">예산을 다 쓰면 멈추고, 더 넣어 이어서 할 수 있습니다. 재시도와 외부 도구 비용은 이 예산에 들어가지 않습니다.</p>
              <details className="cost-why"><summary>비용은 어떻게 계산했습니까?</summary><p>등록된 모델 단가로 시행당 전체 입력 1만~3만·출력 2천~5천 토큰을 가정하고, 지난 채점 기록으로 잡은 채점 비용을 더한 참고 비용입니다. 재시도, 외부 도구 비용은 별도이며 실제 비용의 상한은 아닙니다. 예산 중단은 기록된 비용 기준이라 초과할 수 있습니다.</p></details>
            </div>
            <div className="cost-pay">
              <label htmlFor="run-budget" className="cost-label">이번 실행에 쓸 예산 (원)</label>
              <div className="cost-money"><input id="run-budget" type="number" inputMode="numeric" min={need || 1} step={1} value={budget} aria-describedby="run-budget-hint"
                onChange={(e) => setBudget(e.target.value)} disabled={starting} /><span aria-hidden="true">원</span></div>
              {presets.length > 0 && <div className="cost-quick" role="group" aria-label="예산 빠르게 넣기">{presets.map(([value, label]) =>
                <button key={value} type="button" aria-pressed={amount === value} disabled={starting} onClick={() => setBudget(String(value))}>{label} {won(value)}원</button>)}</div>}
              {hint && <p id="run-budget-hint" className={`cost-hint${entered ? (validBudget ? " is-ok" : " is-bad") : ""}`} aria-live="polite">{hint}</p>}
              <Button onClick={start} disabled={!validBudget || starting}>{starting ? "실행 요청 중" : validBudget ? `${won(amount)}원 승인하고 비교 시작` : "승인하고 비교 시작"}</Button>
              <button type="button" className="cost-recalc" onClick={() => { setQuote(null); setRevision((n) => n + 1); }} disabled={starting}>예상 비용 다시 계산</button>
            </div>
          </div>
        </>;
      })() : <p>{error ? "아직 시작하지 않았습니다. 비용도 들지 않았습니다." : "실행 비용을 확인하고 있습니다. 아직 시작하지 않았습니다."}</p>}
    </section>}
    {active && !waiting && <div className="run-bg-note" role="note">
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><rect x="3" y="4" width="18" height="13" rx="2" /><path d="M8 21h8M12 17v4M8 10.5l2.5 2.5L16 8" /></svg>
      <div><b>창을 닫아도 비교는 서버에서 계속 됩니다.</b><br />다른 일을 하다가 <b>비교 기록</b>에서 언제든 다시 열어 보십시오. 내 PC 러너로 등록했다면 러너는 켜 두십시오.</div>
      {onHistory && <Button variant="outline" onClick={onHistory}>비교 기록 보기</Button>}
    </div>}
    {started && status && <section className="card run-board" aria-label="진행 단계">
      <ol className="run-stages">{STAGES.map(([label, detail], i) => {
        const state = i < stage ? "done" : i === stage ? (halted ? "halted" : "now") : "";
        const fill = i < stage ? 100 : i === stage ? fills[i] : 0;
        return <li key={label} className={`run-stage ${state}`} aria-current={state === "now" ? "step" : undefined}>
          <div className={`bar${fill == null ? " unknown" : ""}`}><span style={{ width: `${fill ?? 100}%` }} /></div>
          <div className="lbl"><i aria-hidden="true">{i < stage ? "✓" : state === "halted" ? "!" : i + 1}</i><div>{label}<small>{i === 2 && i === stage && grading ? `${grading.graded} / ${grading.total} 채점` : detail}</small></div></div>
        </li>;
      })}</ol>
      <div className="run-board-body">
        <div className="run-trials">
          <h2>풀이 {done} / {total || "-"}</h2>
          {total > 0 && total <= GRID_MAX
            ? <div className="run-tiles" style={{ "--tile": `${tile}px` } as CSSProperties} role="progressbar" aria-label="풀이 진행률" aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100}>
                {rank.map((r, i) => <i key={i} className={r < status.trials.finished ? "t-fin" : r < status.trials.finished + status.trials.error ? "t-err" : r < done ? "t-can" : r < done + status.trials.running ? "t-run" : undefined} />)}
              </div>
            : <div className="meter" role="progressbar" aria-label="풀이 진행률" aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100}><span style={{ width: `${percent}%` }} /></div>}
          <ul className="run-legend">
            <li style={{ "--c": "var(--green)" } as CSSProperties}>{LABELS.finished} {status.trials.finished}</li>
            <li style={{ "--c": "var(--brand)" } as CSSProperties}>{LABELS.running} {status.trials.running}</li>
            <li style={{ "--c": "var(--red)" } as CSSProperties}>{LABELS.error} {status.trials.error}</li>
            {status.trials.cancelled > 0 && <li style={{ "--c": "var(--muted)" } as CSSProperties}>{LABELS.cancelled} {status.trials.cancelled}</li>}
            <li style={{ "--c": "var(--bar)" } as CSSProperties}>{LABELS.pending} {status.trials.pending}</li>
          </ul>
        </div>
        <div className={`run-percent ${tone}`}>
          {halted
            ? <><strong>{status.trials.finished}<span>/{done}</span></strong><p>성공한 풀이</p></>
            : <><strong role="progressbar" aria-label="전체 진행률" aria-valuenow={overall} aria-valuemin={0} aria-valuemax={100}>{overall}<span>%</span></strong><p>전체 진행률</p></>}
          <small>{caption}</small>
        </div>
      </div>
      <div className={`run-status ${tone}`} role="status">
        <span className="run-status-icon" aria-hidden="true">{tone === "done" ? "✓" : tone === "info" ? <span className="run-spinner" /> : "!"}</span>
        <div>
          <b>{tone === "done" ? "모두 끝났습니다" : halted ? "비교가 멈췄습니다" : failedJobs.length ? "끝내 실패한 작업이 있습니다" : "지금 하는 일"}</b>
          <p>{halted ? (status.stop_reason ? STOP_REASON[status.stop_reason] : "비교가 끝나지 못하고 멈췄습니다.")
            : failedJobs.length ? "자동으로 다시 해 봤지만 실패한 작업입니다. 다시 시도하거나, 그만하려면 아래 '비교 멈추기'를 눌러 주십시오." : waiting ? "위의 안내대로 내 PC에서 러너를 켜면 풀이가 시작됩니다." : NOW[stage]}
            {halted && allFailed && " 풀이가 모두 오류로 끝났습니다. 에이전트 연결이나 설정에 문제가 있을 수 있으니 먼저 확인해 보십시오."}</p>
          {failedJobs.length > 0 && <ul className="run-failed">{failedJobs.map((job) =>
            <li key={job.job_id}><span>{JOB_KIND[job.kind] ?? job.kind} 작업 #{job.ref_id} · {job.attempts}번 시도{job.last_error ? <> · <code>{job.last_error}</code></> : null}</span>
              {job.resumable
                ? <Button size="sm" variant="outline" onClick={() => retry(job.job_id)} disabled={retrying != null}>{retrying === job.job_id ? "요청 중" : "다시 시도"}</Button>
                : <small>다시 시도할 수 없는 작업입니다</small>}</li>)}</ul>}
          {retryNote && <p className="run-retry-note">{retryNote}</p>}
          {halted && status.stop_reason !== "budget" && onNewComparison && <div className="run-status-actions">
            <Button size="sm" onClick={onNewComparison}>새 비교로 다시 시도</Button>
            <small>멈춘 비교는 이어서 돌릴 수 없습니다. 에이전트를 확인한 뒤 새 비교를 만들어 주십시오. 지금 기록은 비교 기록에 남습니다.</small>
          </div>}
        </div>
      </div>
    </section>}
    {started && status && <div className="run-kpis">
      {progress && <div className="card run-kpi"><p>경과시간</p><strong className="run-clock" role="timer">{clock(progress.elapsed_sec + extra)}</strong><small>{active ? "비교를 시작한 때부터" : "마지막 기록까지"}</small></div>}
      <div className="card run-kpi"><p>기록된 비용</p><strong>{status.cost_krw.toLocaleString("ko-KR")}원</strong>
        <small>{status.budget_krw != null ? `예산 ${status.budget_krw.toLocaleString("ko-KR")}원 중 ${budgetUse}% 사용` : "예산 없음"}</small>
        {budgetUse != null && <div className="run-gauge"><span style={{ width: `${budgetUse}%` }} /></div>}</div>
      <div className="card run-kpi"><p>채점 · 분석</p><strong>{gradingStop ? "채점 중단" : status.latest_analysis_id ? "분석" : status.latest_grading_run_id ? "채점 시작" : "대기"}</strong><small>{status.latest_analysis_id ? `분석 #${status.latest_analysis_id}` : "분석 결과 없음"}</small></div>
      <div className="card run-kpi"><p>다시 돌린 풀이</p><strong>{(status.env_reruns ?? 0).toLocaleString("ko-KR")}회</strong><small>환경 오류로 다시 돌린 횟수</small></div>
    </div>}
    {progress && <RunLog lines={log.id === experimentId ? log.lines : []} progress={progress} analyzed={status?.latest_analysis_id != null} extra={extra} />}
    <div className="page-actions"><Button variant="outline" onClick={onBack}>설정으로</Button><Button variant="outline" className="stop-button" onClick={askStop} disabled={!active}>비교 멈추기</Button></div>
    <dialog ref={stopDialog} className="confirm-dialog" aria-labelledby="stop-title" aria-describedby="stop-body"
      onCancel={(e) => { if (stopping) e.preventDefault(); }}
      onClick={(e) => { if (e.target === e.currentTarget) closeStop(); }}>
      <h2 id="stop-title">비교를 멈추시겠습니까?</h2>
      <p id="stop-body"><b>멈춘 비교는 이어서 돌릴 수 없습니다.</b> 다시 하려면 새 비교를 만들어야 합니다.</p>
      <ul className="withdraw-list">
        <li>지금까지 기록된 비용: {(status?.cost_krw ?? 0).toLocaleString("ko-KR")}원</li>
        <li>지금까지의 기록은 비교 기록에 남습니다.</li>
      </ul>
      {stopError && <p role="alert" className="confirm-error">{stopError}</p>}
      <div className="confirm-actions">
        <Button variant="outline" autoFocus disabled={stopping} onClick={closeStop}>계속 돌리기</Button>
        <Button className="danger-button" disabled={stopping} onClick={stop}>{stopping ? "멈추는 중…" : "멈추기"}</Button>
      </div>
    </dialog>
  </>;
}
