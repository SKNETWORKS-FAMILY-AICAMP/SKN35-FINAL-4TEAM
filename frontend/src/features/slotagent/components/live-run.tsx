"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import type { StatusResponse } from "@/types/contracts";
import { ApiError, getStatus, getRunQuote, runExperiment, stopExperiment, type RunQuote } from "../api";

const LABELS = { pending: "대기", running: "실행 중", finished: "끝남", error: "오류", cancelled: "취소" } as const;
const ACTIVE = new Set(["locked", "running"]);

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
  useEffect(() => {
    let alive = true;
    let timer: number | undefined;
    const poll = async () => {
      try {
        const next = await getStatus(experimentId);
        if (!alive) return;
        setStatus(next); setError(""); setSubscriptionRequired(false);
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
    try { setStatus(await stopExperiment(experimentId)); } catch (e) { setError((e as Error).message); }
  }

  const done = status ? status.trials.finished + status.trials.error + status.trials.cancelled : 0;
  const percent = status?.trials_total ? Math.round((done / status.trials_total) * 100) : 0;
  return <>
    <div className="screen-title"><h1 tabIndex={-1}>실험 #{experimentId} 진행 상황</h1><p className="muted">실제 API 에서 2초마다 상태를 읽어요.</p></div>
    {error && <p className="result-warning" role="alert">{error}</p>}
    {subscriptionRequired && <Button asChild><a href="/pricing">Plus 구독 안내</a></Button>}
    {status?.status === "draft" && <section className="card mb-4" aria-label="실험 실행 승인">
      <h2>실험 실행 전 비용 확인</h2>
      {quote ? <>
        <dl className="friendly-facts">
          <dt>예정 시행</dt><dd>{quote.trials.toLocaleString("ko-KR")}회</dd>
          <dt>예상 모델 비용</dt><dd>{quote.estimated_krw
            ? `${quote.estimated_krw[0].toLocaleString("ko-KR")}~${quote.estimated_krw[1].toLocaleString("ko-KR")}원`
            : "산정 불가 (모델 가격 정보 없음)"}</dd>
        </dl>
        <p className="small muted">등록된 모델 단가로 시행당 전체 입력 1만~3만·출력 2천~5천 토큰을 가정한 참고 비용이에요.
          채점, 재시도, 외부 도구 비용은 별도이며 실제 비용의 상한은 아니에요. 예산 중단은 기록된 비용 기준이라 초과할 수 있어요.</p>
        <div className="field"><label htmlFor="run-budget">실행 예산 (원)</label>
          <input id="run-budget" type="number" min={quote.estimated_krw?.[1] ?? 1} step={1} value={budget}
            onChange={(e) => { setBudget(e.target.value); setConfirmed(false); }} disabled={starting} />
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
          <div className="row"><b>풀이 {done} / {status?.trials_total ?? "-"}</b><small>상태: {status?.status ?? "불러오는 중"}{status?.stop_reason ? ` (${status.stop_reason})` : ""}</small></div>
          <div className="meter" role="progressbar" aria-label="풀이 진행률" aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100}><span style={{ width: `${percent}%` }} /></div>
        </div>
        {status && <dl className="friendly-facts">{Object.entries(LABELS).map(([key, label]) => <div key={key} style={{ display: "contents" }}><dt>{label}</dt><dd>{status.trials[key as keyof typeof LABELS]}</dd></div>)}</dl>}
      </section>
      <aside className="run-side">
        <div className="run-stat"><p>기록된 비용</p><strong>{status ? `${status.cost_krw.toLocaleString("ko-KR")}원` : "-"}</strong><small>{status?.budget_krw != null ? `예산 ${status.budget_krw.toLocaleString("ko-KR")}원` : "예산 없음"}</small></div>
        <div className="run-stat"><p>채점 · 분석</p><strong>{status?.latest_grading_run_id ? "채점 시작" : "대기"}</strong><small>{status?.latest_analysis_id ? `분석 #${status.latest_analysis_id}` : "분석 결과 없음"}</small></div>
      </aside>
    </div>
    <div className="page-actions"><Button variant="outline" onClick={onBack}>설정으로</Button><Button variant="outline" onClick={stop} disabled={!status || !ACTIVE.has(status.status)}>실험 멈추기</Button></div>
  </>;
}
