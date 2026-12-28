"use client";

import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import type { StatusResponse } from "@/types/contracts";
import { ApiError, continueGrading, getStatus, getRunQuote, runExperiment, stopExperiment, type RunQuote } from "../api";

const LABELS = { pending: "대기", running: "실행 중", finished: "끝남", error: "오류", cancelled: "취소" } as const;
const ACTIVE = new Set(["locked", "running"]);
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
  return <section className="run-records" aria-label="진행 기록">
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
    <p>풀이는 모두 끝났고 채점은 {state.total}개 중 {state.graded}개까지 했어요. 남은 채점만 이어서 해요.</p>
    <div className="field"><label htmlFor="add-budget">추가 예산 (원)</label>
      <input id="add-budget" type="number" min={state.min_add_krw} step={1} value={amount} disabled={busy}
        onChange={(e) => { setAmount(e.target.value); setConfirmed(false); setRequestId(crypto.randomUUID()); }} />
      <small className="muted">{state.min_add_krw.toLocaleString("ko-KR")}원 이상이어야 해요. 예상 금액이라 드물게 다시 모자랄 수 있어요.</small>
    </div>
    <label className="opt"><input type="checkbox" checked={confirmed} disabled={!valid || busy}
      onChange={(e) => setConfirmed(e.target.checked)} /> 추가 예산을 확인했으며 이어서 채점하는 데 동의해요.</label>
    {error && <p className="result-warning" role="alert">{error}</p>}
    <Button onClick={send} disabled={!valid || !confirmed || busy}>{busy ? "요청 중" : "예산 더하고 이어하기"}</Button>
  </section>;
}

// 실제 실험 진행 화면. 시작(run)은 같은 요청을 두 번 보내도 한 번만 잠기므로 화면을 다시 열어도 안전합니다.
export function LiveRun({ experimentId, onBack, onComplete }: {
  experimentId: number;
  onBack: () => void;
  onComplete?: () => void;
}) {
  const [status, setStatus] = useState<StatusResponse | null>(null);
  const [error, setError] = useState("");
  const [subscriptionRequired, setSubscriptionRequired] = useState(false);
  const [quote, setQuote] = useState<RunQuote | null>(null);
  const [budget, setBudget] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [starting, setStarting] = useState(false);
  const [revision, setRevision] = useState(0);
  const [receivedAt, setReceivedAt] = useState(0);
  const [log, setLog] = useState<{ id: number; lines: Trial[] }>({ id: experimentId, lines: [] });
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
        if (next.status === "draft") {
          const preview = await getRunQuote(experimentId);
          if (!alive) return;
          setQuote(preview);
          setBudget(preview.budget_krw != null ? String(Math.ceil(preview.budget_krw)) : "");
          setConfirmed(false);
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

  const amount = Number(budget);
  const validBudget = Number.isSafeInteger(amount) && amount > 0 && amount <= 1_000_000_000
    && (!quote?.estimated_krw || amount >= quote.estimated_krw[1]);
  async function start() {
    if (!quote || !confirmed || !validBudget || starting || status?.status !== "draft") return;
    setStarting(true); setError("");
    try {
      await runExperiment(experimentId, quote.quote_id, amount);
      setQuote(null); setConfirmed(false); setRevision((n) => n + 1);
    } catch (e) {
      setError((e as Error).message);
      setConfirmed(false);
    } finally { setStarting(false); }
  }

  async function stop() {
    try { await stopExperiment(experimentId); setRevision((n) => n + 1); } catch (e) { setError((e as Error).message); }
  }

  const done = status ? status.trials.finished + status.trials.error + status.trials.cancelled : 0;
  const active = !!status && ACTIVE.has(status.status);
  const progress = status?.progress;
  const extra = useTick(active && !!progress, receivedAt);
  // 풀이가 끝나면 막대가 채점 수로 바뀐다. 전에는 채점 내내 100%에 멈춰 있었다.
  const analyzed = status?.latest_analysis_id != null;
  const stage = analyzed || status?.status === "done" ? 2 : progress?.grading || status?.latest_grading_run_id ? 1 : 0;
  const [count, total] = stage && progress?.grading ? [progress.grading.graded, progress.grading.total] : [done, status?.trials_total ?? 0];
  const percent = total ? Math.round((count / total) * 100) : 0;
  const elapsed = progress ? progress.elapsed_sec + extra : null;
  const left = status && stage === 0 && active && elapsed != null && done >= 5 && done < status.trials_total
    ? Math.max(1, Math.round((elapsed / done) * (status.trials_total - done) / 60)) : null;
  const budgetStop = status?.status === "stopped" && status.stop_reason === "budget";
  const gradingStop = budgetStop && status.latest_grading_run_id != null && status.latest_analysis_id == null;
  return <>
    <div className="screen-title"><h1 tabIndex={-1}>실험 #{experimentId} 진행 상황</h1><p className="muted">실제 API 에서 2초마다 상태를 읽어요.</p></div>
    {error && <p className="result-warning" role="alert">{error}</p>}
    {budgetStop && <p className="result-warning" role="status">{gradingStop
      ? `풀이는 끝났지만 채점 중에 예산을 다 써서 멈췄어요. ${status.grading_continue ? "예산을 더하면 남은 채점을 이어서 할 수 있어요." : "결과를 보려면 예산을 늘려 새 실험을 만들어 주세요."}`
      : "예산을 다 써서 실험이 멈췄어요. 이어서 하려면 예산을 늘려 새 실험을 만들어 주세요."}</p>}
    {status?.grading_continue && <ContinueGrading experimentId={experimentId} state={status.grading_continue}
      onContinued={() => setRevision((n) => n + 1)} />}
    {subscriptionRequired && <Button asChild><a href="/pricing">Plus 구독 안내</a></Button>}
    {status?.status === "draft" && <section className="card mb-4" aria-label="실험 실행 승인">
      <h2>실험 실행 전 비용 확인</h2>
      {quote ? <>
        <dl className="friendly-facts">
          <dt>예정 시행</dt><dd>{quote.trials.toLocaleString("ko-KR")}회</dd>
          <dt>예상 모델 비용</dt><dd>{quote.estimated_krw
            ? `${quote.estimated_krw[0].toLocaleString("ko-KR")}~${quote.estimated_krw[1].toLocaleString("ko-KR")}원`
            : "산정 불가 (모델 가격 정보 없음)"}</dd>
          {quote.judge_krw && <><dt>그중 채점 비용</dt><dd>{`${quote.judge_krw[0].toLocaleString("ko-KR")}~${quote.judge_krw[1].toLocaleString("ko-KR")}원`}</dd></>}
        </dl>
        <p className="small muted">등록된 모델 단가로 시행당 전체 입력 1만~3만·출력 2천~5천 토큰을 가정하고, 지난 채점 기록으로 잡은 채점 비용을 더한 참고 비용이에요.
          채점 비용도 이 예산에서 나가요. 채점 중에 예산을 다 쓰면 멈추고, 그때 예산을 더해 이어서 할 수 있어요.
          재시도, 외부 도구 비용은 별도이며 실제 비용의 상한은 아니에요. 예산 중단은 기록된 비용 기준이라 초과할 수 있어요.</p>
        <div className="field"><label htmlFor="run-budget">실행 예산 (원)</label>
          <input id="run-budget" type="number" min={quote.estimated_krw?.[1] ?? 1} step={1} value={budget}
            onChange={(e) => { setBudget(e.target.value); setConfirmed(false); }} disabled={starting} />
          {quote.estimated_krw && <small className="muted">{quote.estimated_krw[1].toLocaleString("ko-KR")}원 이상이어야 시작할 수 있어요.</small>}
        </div>
        <label className="opt"><input type="checkbox" checked={confirmed} disabled={!validBudget || starting}
          onChange={(e) => setConfirmed(e.target.checked)} /> 예상 비용과 예산을 확인했으며 실제 실행에 동의해요.</label>
        <Button onClick={start} disabled={!validBudget || !confirmed || starting}>{starting ? "실행 요청 중" : "승인하고 실험 시작"}</Button>
        <Button variant="outline" onClick={() => { setQuote(null); setConfirmed(false); setRevision((n) => n + 1); }} disabled={starting}>비용 다시 확인</Button>
      </> : <p>{error ? "아직 시작하지 않았어요. 비용도 들지 않았어요." : "실행 비용을 확인하고 있어요. 아직 시작하지 않았습니다."}</p>}
    </section>}
    <div className="run-layout">
      <section className="card">
        <div className="run-candidate">
          <div className="row"><b>{stage ? "채점" : "풀이"} {count} / {total || "-"}</b><small>상태: {status?.status ?? "불러오는 중"}{status?.stop_reason ? ` (${status.stop_reason})` : ""}</small></div>
          <div className={`replay-meter ${active ? "" : "end"}`} role="progressbar" aria-label={stage ? "채점 진행률" : "풀이 진행률"} aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100}><span style={{ width: `${percent}%` }} /></div>
          <ol className="replay-marks run-marks">{["풀이", "채점", "분석"].map((name, i) =>
            <li key={name} className={status && status.status !== "draft" && i <= stage ? "on" : ""} aria-current={active && i === stage ? "step" : undefined}>{name}</li>)}</ol>
        </div>
        {status && <dl className="friendly-facts">{Object.entries(LABELS).map(([key, label]) => <div key={key} style={{ display: "contents" }}><dt>{label}</dt><dd>{status.trials[key as keyof typeof LABELS]}</dd></div>)}</dl>}
        {progress && <RunLog lines={log.id === experimentId ? log.lines : []} progress={progress} analyzed={analyzed} extra={extra} />}
      </section>
      <aside className="run-side">
        {elapsed != null && <div className="run-stat"><p>경과시간</p><strong className="run-clock" role="timer">{clock(elapsed)}</strong><small>{left != null ? `풀이는 약 ${left}분 남았어요` : active ? "비교를 시작한 때부터" : "마지막 기록까지"}</small></div>}
        <div className="run-stat"><p>기록된 비용</p><strong>{status ? `${status.cost_krw.toLocaleString("ko-KR")}원` : "-"}</strong><small>{status?.budget_krw != null ? `예산 ${status.budget_krw.toLocaleString("ko-KR")}원` : "예산 없음"}</small></div>
        <div className="run-stat"><p>채점 · 분석</p><strong>{gradingStop ? "채점 중단" : status?.latest_grading_run_id ? "채점 시작" : "대기"}</strong><small>{status?.latest_analysis_id ? `분석 #${status.latest_analysis_id}` : "분석 결과 없음"}</small></div>
      </aside>
    </div>
    <div className="page-actions"><Button variant="outline" onClick={onBack}>설정으로</Button><Button variant="outline" onClick={stop} disabled={!status || !ACTIVE.has(status.status)}>실험 멈추기</Button></div>
  </>;
}
