"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import type { ReportResponse, StatusResponse } from "@/types/contracts";
import { getFinalReport, getStatus, runExperiment, stopExperiment } from "../api";

const LABELS = { pending: "대기", running: "실행 중", finished: "끝남", error: "오류", cancelled: "취소" } as const;
const VERDICT = { adopt: "채택", conditional: "조건부 채택", hold: "판단 보류", reject: "기각" } as const;
const ACTIVE = new Set(["locked", "running"]);

// 실제 실험 진행 화면. 시작(run)은 같은 요청을 두 번 보내도 한 번만 잠기므로 화면을 다시 열어도 안전합니다.
export function LiveRun({ experimentId, onBack }: { experimentId: number; onBack: () => void }) {
  const [status, setStatus] = useState<StatusResponse | null>(null);
  const [error, setError] = useState("");
  const [report, setReport] = useState<ReportResponse | null>(null);
  const [reportError, setReportError] = useState("");
  const [retry, setRetry] = useState(0);
  const [botOpen, setBotOpen] = useState(false);
  const [showFailures, setShowFailures] = useState(false);
  const completed = status?.experiment_id === experimentId && status.status === "done";
  const content = report?.experiment_id === experimentId ? report.content : null;
  const detail = content?.detail;
  const failures = content?.evidence.filter((entry) => typeof entry.trial_id === "number") ?? [];

  useEffect(() => {
    if (!completed) return;
    let alive = true;
    getFinalReport(experimentId)
      .then((result) => { if (alive) setReport(result); })
      .catch((err: Error) => { if (alive) setReportError(err.message); });
    return () => { alive = false; };
  }, [completed, experimentId, retry]);

  useEffect(() => {
    let alive = true;
    let timer: number | undefined;
    const poll = async () => {
      try {
        const next = await getStatus(experimentId);
        if (!alive) return;
        setStatus(next); setError("");
        if (ACTIVE.has(next.status)) timer = window.setTimeout(poll, 2000);
      } catch (e) {
        if (alive) { setError((e as Error).message); timer = window.setTimeout(poll, 5000); }
      }
    };
    runExperiment(experimentId).catch((e) => alive && setError((e as Error).message)).finally(poll);
    return () => { alive = false; window.clearTimeout(timer); };
  }, [experimentId]);

  async function stop() {
    try { setStatus(await stopExperiment(experimentId)); } catch (e) { setError((e as Error).message); }
  }

  const done = status ? status.trials.finished + status.trials.error + status.trials.cancelled : 0;
  const percent = status?.trials_total ? Math.round((done / status.trials_total) * 100) : 0;
  return <>
    <div className="screen-title"><h1 tabIndex={-1}>실험 #{experimentId} 진행 상황</h1><p className="muted">실제 API 에서 2초마다 상태를 읽어요.</p></div>
    {error && <p className="result-warning" role="alert">{error}</p>}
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
    {completed && <section className="card mt-4" aria-labelledby="live-report-title">
      <h2 id="live-report-title">실험 결과</h2>
      {content ? <>
        <p>{VERDICT[content.verdict]} · {content.caveats.grader_validated ? "채점 검증 완료" : "채점 검증 전"}</p>
        <p>{content.headline}</p>
        <ul>{content.evidence.map((entry, index) => <li key={index}>{String(entry.text)}</li>)}</ul>
        {detail && <>
          {detail.by_template.length > 0 && <details>
            <summary>문항 유형별 결과</summary>
            <p>공통 범위 문항 유형 {detail.in_scope.common_templates}개</p>
            <ul>{detail.by_template.map((row) => <li key={`${row.template_code}-${row.label}`}>
              {row.template_code} · 후보 {row.label} · 정답 {row.k}/{row.n} · 범위 밖 {row.out_of_scope ?? 0}건
            </li>)}</ul>
          </details>}
          {detail.tool_time_top.length > 0 && <details>
            <summary>도구 실행 시간</summary>
            <ul>{detail.tool_time_top.map((row) => <li key={`${row.tool}-${row.label}`}>
              {row.tool} · 후보 {row.label} · {row.calls}회 · 중앙값 {row.median_sec.toFixed(3)}초
              {row.total_sec !== undefined && ` · 합계 ${row.total_sec.toFixed(3)}초`}
            </li>)}</ul>
          </details>}
        </>}
        <Button variant="outline" className="mt-4" aria-expanded={botOpen} onClick={() => setBotOpen(!botOpen)}>
          SlotBot에서 결과 보기
        </Button>
        {botOpen && <section className="mt-4" aria-label="SlotBot 실험 결과" aria-live="polite">
          <h3>SlotBot · 실험 #{experimentId} 결과</h3>
          <p>{VERDICT[content.verdict]} · {content.caveats.grader_validated ? "채점 검증 완료" : "채점 검증 전"}</p>
          <ul>{content.evidence.filter((entry) => typeof entry.comparison_id === "number")
            .map((entry, index) => <li key={index}>{String(entry.text)}</li>)}</ul>
          <Button variant="outline" aria-expanded={showFailures} onClick={() => setShowFailures(!showFailures)}>
            어떤 풀이에서 실패했나요?
          </Button>
          {showFailures && (failures.length > 0
            ? <ul>{failures.map((entry) => <li key={String(entry.trial_id)}>
                풀이 #{String(entry.trial_id)} · {String(entry.text)}
              </li>)}</ul>
            : <p>이 리포트에는 개별 풀이의 실패 근거가 기록되어 있지 않아요.</p>)}
        </section>}
      </> : reportError ? <>
        <p role="alert">{reportError}</p>
        <Button variant="outline" onClick={() => { setReportError(""); setRetry(retry + 1); }}>리포트 다시 불러오기</Button>
      </> : <p role="status">리포트를 불러오는 중이에요.</p>}
    </section>}
    <div className="page-actions"><Button variant="outline" onClick={onBack}>설정으로</Button><Button variant="outline" onClick={stop} disabled={!status || !ACTIVE.has(status.status)}>실험 멈추기</Button></div>
  </>;
}
