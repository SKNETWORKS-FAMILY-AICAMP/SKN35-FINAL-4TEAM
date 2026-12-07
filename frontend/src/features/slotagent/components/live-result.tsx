"use client";

import { Download } from "lucide-react";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { getFinalReport } from "../api";
import { ResultChat } from "./result-chat";

const VERDICT = { adopt: "채택", conditional: "조건부 채택", hold: "판단 보류", reject: "기각" } as const;

export function LiveResult({ experimentId }: { experimentId: number }) {
  const [finalResult, setFinalResult] = useState<Awaited<ReturnType<typeof getFinalReport>> | null>(null);
  const [reportError, setReportError] = useState("");
  const [retry, setRetry] = useState(0);
  const [botOpen, setBotOpen] = useState(false);
  const result = finalResult?.report.experiment_id === experimentId ? finalResult : null;
  const report = result?.report;
  const content = report?.content;
  const comparisonLabels = new Map(result?.comparisons.map(({ comparison_id, label, baseline_label }) =>
    [comparison_id, `${label} − ${baseline_label}`] as const,
  ));
  const detail = content?.detail;
  const failureCounts = Object.entries(detail?.fail_types ?? {}).flatMap(([label, counts]) =>
    Object.entries(counts).map(([type, count]) => ({ label, type, count })),
  );

  useEffect(() => {
    let alive = true;
    getFinalReport(experimentId)
      .then((result) => { if (alive) setFinalResult(result); })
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
        {content.premises?.map((premise) => <p key={premise}>{premise}</p>)}
        <ul>{content.evidence.filter((entry) => typeof entry.trial_id !== "number")
          .map((entry, index) => {
            const label = typeof entry.comparison_id === "number" ? comparisonLabels.get(entry.comparison_id) : undefined;
            return <li key={index}>{label && <strong>{label} · </strong>}{String(entry.text)}</li>;
          })}</ul>
          <section className="mt-4">
            <h2>문제 유형별 결과</h2>
            {detail?.by_template.length ? <>
            <p>공통 범위 문항 유형 {detail.in_scope.common_templates}개</p>
            <ul>{detail.by_template.map((row) => <li key={`${row.template_code}-${row.label}`}>
              {row.template_code} · 후보 {row.label} · 정답 {row.k}/{row.n} · 범위 밖 {row.out_of_scope ?? 0}건
            </li>)}</ul>
            </> : <p>문제 유형별 집계가 없습니다.</p>}
          </section>
          {detail?.pilot_comparisons?.some((item) => item.groups.length > 0) && <section className="mt-4">
            <h2>보조 보고 단위별 성공률</h2>
            {detail.pilot_comparisons.map(({ comparison_id, groups }) => groups.length > 0 && (
              <div key={comparison_id}>
                <h3>{comparisonLabels.get(comparison_id) ?? "비교"} #{comparison_id}</h3>
                <ul>{groups.map((group) => <li key={`${group.dimension}:${group.label}`}>
                  {group.dimension} · {group.label} · {group.tasks}문항 · 기준 {(group.baseline_rate * 100).toFixed(1)}% · 후보 {(group.candidate_rate * 100).toFixed(1)}%
                </li>)}</ul>
              </div>
            ))}
          </section>}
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
          SlotBot에게 실험 결과 묻기
        </Button>
        {botOpen && <ResultChat key={experimentId} experimentId={experimentId} />}
      </> : reportError ? <>
        <p role="alert">{reportError}</p>
        <Button variant="outline" onClick={() => { setReportError(""); setRetry(retry + 1); }}>리포트 다시 불러오기</Button>
      </> : <p role="status">리포트를 불러오는 중이에요.</p>}
    </section>
  );
}
