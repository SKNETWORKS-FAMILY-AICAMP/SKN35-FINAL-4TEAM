"use client";

import { Download } from "lucide-react";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import type { ReportResponse } from "@/types/contracts";
import { getFinalReport } from "../api";

const VERDICT = { adopt: "채택", conditional: "조건부 채택", hold: "판단 보류", reject: "기각" } as const;

export function LiveResult({ experimentId }: { experimentId: number }) {
  const [report, setReport] = useState<ReportResponse | null>(null);
  const [reportError, setReportError] = useState("");
  const [retry, setRetry] = useState(0);
  const [botOpen, setBotOpen] = useState(false);
  const [showFailures, setShowFailures] = useState(false);
  const content = report?.experiment_id === experimentId ? report.content : null;
  const detail = content?.detail;
  const failures = content?.evidence.filter((entry) => typeof entry.trial_id === "number") ?? [];
  const failureCounts = Object.entries(detail?.fail_types ?? {}).flatMap(([label, counts]) =>
    Object.entries(counts).map(([type, count]) => ({ label, type, count })),
  );

  useEffect(() => {
    let alive = true;
    getFinalReport(experimentId)
      .then((result) => { if (alive) setReport(result); })
      .catch((err: Error) => { if (alive) setReportError(err.message); });
    return () => { alive = false; };
  }, [experimentId, retry]);

  return (
    <section className="card mt-4" aria-labelledby="live-report-title">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 id="live-report-title" tabIndex={-1}>실험 결과</h1>
        {content && report && <Button asChild>
          <a href={`/api/reports/${report.report_id}/pdf`}><Download size={16} /> 리포트 PDF 다운로드</a>
        </Button>}
      </div>
      {content ? <>
        <h2>상단 요약</h2>
        <p>{VERDICT[content.verdict]} · {content.caveats.grader_validated ? "채점 검증 완료" : "채점 검증 전"}</p>
        <p>{content.headline}</p>
        <ul>{content.evidence.filter((entry) => typeof entry.trial_id !== "number")
          .map((entry, index) => <li key={index}>{String(entry.text)}</li>)}</ul>
          <section className="mt-4">
            <h2>문제 유형별 결과</h2>
            {detail?.by_template.length ? <>
            <p>공통 범위 문항 유형 {detail.in_scope.common_templates}개</p>
            <ul>{detail.by_template.map((row) => <li key={`${row.template_code}-${row.label}`}>
              {row.template_code} · 후보 {row.label} · 정답 {row.k}/{row.n} · 범위 밖 {row.out_of_scope ?? 0}건
            </li>)}</ul>
            </> : <p>문제 유형별 집계가 없습니다.</p>}
          </section>
          <section className="mt-4">
            <h2>도구 사용 차이</h2>
            {detail?.tool_time_top.length ? <ul>{[...detail.tool_time_top]
              .sort((a, b) => a.tool.localeCompare(b.tool) || a.label.localeCompare(b.label))
              .map((row) => <li key={`${row.tool}-${row.label}`}>
              {row.tool} · 후보 {row.label} · {row.calls}회 · 중앙값 {row.median_sec.toFixed(3)}초
              {row.total_sec !== undefined && ` · 합계 ${row.total_sec.toFixed(3)}초`}
            </li>)}</ul> : <p>도구 실행 기록이 없습니다.</p>}
          </section>
          <section className="mt-4">
            <h2>첫 실패 유형</h2>
            {failureCounts.length ? <ul>{failureCounts.map(({ label, type, count }) => (
              <li key={`${label}-${type}`}>후보 {label} · {type} · {count}건</li>
            ))}</ul> : <p>{detail ? "기록된 첫 실패가 없습니다." : "첫 실패 유형 집계가 없습니다."}</p>}
          </section>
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
    </section>
  );
}
