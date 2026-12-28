"use client";

import { ReportDownload } from "./report-download";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { ApiError, getAttemptCosts, getComparisonSummary, getFinalReport, getStatus, type AttemptCosts } from "../api";
import { openSlotBot } from "./global-slotbot";
import { ImproveDrafts } from "./improve-drafts";
import { TrialEvidence } from "./trial-evidence";
import { VERDICT_DESCRIPTION, failureLabel, metricInterpretation } from "../result-presentation";

const VERDICT = { adopt: "채택", conditional: "조건부 채택", hold: "판단 보류", reject: "기각" } as const;
const RESTRICTED_SUCCESS = "표시 제한";
const MONTHLY_PROMPT = "월 호출 수 입력 필요";

// Match the PDF comparison-evidence display policy without changing stored measurements.
function comparisonEvidenceText(text: string, restricted: boolean) {
  if (!restricted || !(/%p|성공률|정답률/.test(text))) return text;
  const parts = text.split(" · ").filter((part) => !/%|성공률|정답률/.test(part));
  return "성공률 비교 수치 표시 제한" + (parts.length ? ` · ${parts.join(" · ")}` : "");
}

export function LiveResult({ experimentId }: { experimentId: number }) {
  const [finalResult, setFinalResult] = useState<Awaited<ReturnType<typeof getFinalReport>> | null>(null);
  const [comparison, setComparison] = useState<{
    experimentId: number;
    data: Awaited<ReturnType<typeof getComparisonSummary>>;
    status?: Awaited<ReturnType<typeof getStatus>>["status"];
  } | null>(null);
  const [reportError, setReportError] = useState("");
  const [subscriptionRequired, setSubscriptionRequired] = useState(false);
  const [retry, setRetry] = useState(0);
  const [monthlyInput, setMonthlyInput] = useState({ experimentId, value: "" });
  const [costResult, setCostResult] = useState<{ experimentId: number; reportId: number; data?: AttemptCosts; error?: boolean } | null>(null);
  const [costRetry, setCostRetry] = useState(0);
  const result = finalResult?.report.experiment_id === experimentId ? finalResult : null;
  const report = result?.report;
  const content = report?.content;
  const followups = content?.evidence.filter((entry) => String(entry.text).startsWith("판단 보류 · 추가 필요 유형/비용")) ?? [];
  // 에이전트끼리 비교한 상대 후보는 label 이 "V<버전 번호>"라서, 화면에는 에이전트 이름으로 보인다.
  const candidateNames = new Map((content?.candidates ?? []).map((candidate) => [candidate.label, candidate.name] as const));
  const shown = (label: string) => /^V\d+$/.test(label) ? candidateNames.get(label) ?? label : label;
  // 비교표는 "A → B" 기호만으로는 어느 에이전트인지 몰라서 이름을 옆에 붙인다
  const named = (label: string) => { const name = candidateNames.get(label); return !name || shown(label) === name ? shown(label) : `${label} · ${name}`; };
  const comparisonLabels = new Map(result?.comparisons.map(({ comparison_id, label, baseline_label }) =>
    [comparison_id, `${shown(label)} − ${shown(baseline_label)}`] as const,
  ));
  const detail = content?.detail;
  const restrictRawScope = (content?.premises ?? []).some((item) => item.includes("HTTP MCP 포함") || item.includes("고객 실행 환경"))
    || (content?.evidence ?? []).some((item) => String(item.text).includes("격리 기록 미확인"))
    || (content?.comparison_table ?? []).some((pair) => pair.rows.some((row) =>
      row.metric === "성공률" && row.change === RESTRICTED_SUCCESS));
  const monthlyCandidates = content?.candidates ?? [];
  const monthlyValue = monthlyInput.experimentId === experimentId ? monthlyInput.value : "";
  const monthlyCalls = /^\d+$/.test(monthlyValue) && Number.isSafeInteger(Number(monthlyValue)) && Number(monthlyValue) > 0 ? Number(monthlyValue) : null;
  const costState = costResult?.experimentId === experimentId && costResult.reportId === report?.report_id ? costResult : null;
  const attempts = new Map(costState?.data?.candidates.map((candidate) => [candidate.label, candidate] as const));
  const simulated = monthlyValue !== "";
  const monthlyCost = (label: string): number | undefined => {
    if (!simulated) return monthlyCandidates.find((candidate) => candidate.label === label)?.monthly_cost_krw;
    const average = attempts.get(label)?.avg_cost_krw;
    if (monthlyCalls === null || average == null || !Number.isFinite(average) || average < 0) return undefined;
    const amount = Math.round(average * monthlyCalls);
    return Number.isSafeInteger(amount) ? amount : undefined;
  };
  const monthlyMissing = (label: string) => {
    const candidate = attempts.get(label);
    if (!simulated && candidate?.avg_cost_krw !== null) return MONTHLY_PROMPT;
    if (candidate?.avg_cost_krw === null) return `산출 불가 (비용 기록 ${candidate.trials_with_cost}/${candidate.trials}건)`;
    if (monthlyCalls === null) return MONTHLY_PROMPT;
    if (!costState) return "비용 불러오는 중";
    return "산출 불가";
  };
  const baselineMonthly = monthlyCost(monthlyCandidates.find((candidate) => candidate.role === "baseline")?.label ?? "");
  const monthlyWon = (value: number) => value.toLocaleString("ko-KR", { maximumFractionDigits: 2 });
  const monthlyDisplay = (label: string) => {
    const value = monthlyCost(label);
    return value === undefined ? monthlyMissing(label) : `${monthlyWon(value)}원`;
  };
  const monthlyChange = (baseline: string, candidate: string) => {
    const a = monthlyCost(baseline), b = monthlyCost(candidate);
    if (a === undefined || b === undefined) return !simulated && monthlyMissing(baseline) === MONTHLY_PROMPT && monthlyMissing(candidate) === MONTHLY_PROMPT ? MONTHLY_PROMPT : "산출 불가";
    const delta = b - a;
    return `${delta > 0 ? "+" : ""}${monthlyWon(delta)}원`;
  };
  // Use the same stored comparison rows as the PDF; never rank candidates or infer missing metrics.
  const summaryPairs = content?.comparison_table ?? [];
  const nextAction = restrictRawScope || (content?.candidates ?? []).some((candidate) => /^V\d+$/.test(candidate.label))
    ? "저장된 비교 근거와 위험 요인을 확인하세요. 표시가 제한된 결과를 근거로 교체를 결정하지 마세요."
    : content?.verdict === "hold" ? "추가 검증 근거를 확인한 후 교체 여부를 판단하세요."
    : content?.verdict === "reject" ? "기각 사유를 확인하고 후보의 실패 원인을 검토하세요."
    : content?.verdict === "conditional" ? "저장된 판정 조건과 위험 요인을 먼저 확인하세요."
    : "판정 근거와 실제 사용 환경의 조건을 함께 확인하세요.";
  const current = comparison?.experimentId === experimentId ? comparison : null;
  const e3 = current?.data.kind === "e3" ? current : null;
  const summary = e3?.data.summary;
  const failureCounts = Object.entries(detail?.fail_types ?? {}).flatMap(([label, counts]) =>
    Object.entries(counts).map(([type, count]) => ({ label, type, count })),
  );

  useEffect(() => {
    let alive = true;
    async function loadResult() {
      const data = await getComparisonSummary(experimentId);
      if (!alive) return;
      if (data.kind === "e3") {
        const status = await getStatus(experimentId);
        if (alive) setComparison({ experimentId, data, status: status.status });
      } else {
        const result = await getFinalReport(experimentId);
        if (alive) {
          setComparison({ experimentId, data });
          setFinalResult(result);
        }
      }
    }
    loadResult()
      .catch((err: Error) => {
        if (alive) {
          setFinalResult(null);
          setComparison(null);
          setReportError(err.message);
          setSubscriptionRequired(err instanceof ApiError && err.code === "subscription_required");
        }
      });
    return () => { alive = false; };
  }, [experimentId, retry]);

  const reportId = report?.report_id;
  useEffect(() => {
    if (reportId === undefined) return;
    let alive = true;
    getAttemptCosts(experimentId).then((data) => {
      if (!alive) return;
      if (data?.experiment_id !== experimentId || !Array.isArray(data.candidates)) throw new Error("비용 응답이 일치하지 않습니다.");
      setCostResult({ experimentId, reportId, data });
    }).catch(() => { if (alive) setCostResult({ experimentId, reportId, error: true }); });
    return () => { alive = false; };
  }, [experimentId, reportId, costRetry]);

  if (e3) {
    const interval = summary && summary.n_templates >= 2 && summary.ci_low !== null
      && summary.ci_high !== null && summary.ci_level !== null
      ? `${(summary.ci_level * 100).toFixed(1)}% · [${(summary.ci_low * 100).toFixed(1)}, ${(summary.ci_high * 100).toFixed(1)}]%p`
      : "산출 불가";
    return <section className="card mt-4" aria-labelledby="live-report-title">
      <h1 id="live-report-title" tabIndex={-1}>E3 동일 구성 검증 · A/A2</h1>
      <h2>실제 반복 결과</h2>
      <p>{e3.status === "done" ? "실행만 함" : `비교 상태 · ${e3.status}`}</p>
      {summary ? <dl className="friendly-facts">
        <dt>성공률 차이 (A2 − A)</dt>
        <dd>{summary.diff === null || summary.n_tasks === 0 ? "산출 불가" : `${(summary.diff * 100).toFixed(1)}%p`}</dd>
        <dt>신뢰구간</dt><dd>{interval}</dd>
        <dt>비교 문항 수</dt><dd>{summary.n_tasks}개</dd>
      </dl> : <p>최종 비교 결과가 아직 없어요.</p>}
      <h2>모의 비교</h2>
      <p>결과 미등록</p>
    </section>;
  }

  return (
    <section className="live-result-screen mt-4" aria-labelledby="live-report-title">
      <header className="result-page-header">
        <h1 id="live-report-title" tabIndex={-1}>{current?.data.kind === "prompt" ? "프롬프트 비교 · A/P"
          : current?.data.kind === "tool" ? "도구 비교 · A/S" : "비교 결과"}</h1>
        {content && report && <div className="result-header-download"><ReportDownload reportId={report.report_id} experimentId={experimentId} label="리포트(PDF) 다운로드" /></div>}
      </header>
      {content ? <>
        <section className="result-verdict single-result-summary live-verdict" data-verdict={content.verdict} aria-label="종합 판정">
          <div className="result-answer"><h2 className="live-verdict-label">{VERDICT[content.verdict]}</h2>
          <p className="result-verdict-meaning">{VERDICT_DESCRIPTION[content.verdict]}</p>
          <p className="result-target">{content.caveats.grader_validated ? "채점 검증 완료" : "채점 검증 전"}</p>
          <p className="result-summary">{content.headline}</p></div>
        </section>
        <section className="card mt-4" aria-labelledby="monthly-input-title">
          <h2 id="monthly-input-title">월 예상 비용 시뮬레이션</h2>
          <label htmlFor="monthly-calls">월 예상 호출 수 (회)</label>
          <input id="monthly-calls" className="mt-2 w-full max-w-xs rounded-md border bg-transparent px-3 py-2" type="number" min={1} step={1} placeholder="예: 10000" value={monthlyValue} onChange={(event) => setMonthlyInput({ experimentId, value: event.target.value })} aria-invalid={simulated && monthlyCalls === null} aria-describedby="monthly-calls-help" />
          <p id="monthly-calls-help" className="small muted">한 달 사용 횟수를 입력하면 후보별 예상 비용을 계산합니다. 실제 청구액이 아니며 PDF에는 반영되지 않습니다.</p>
          {simulated && monthlyCalls === null && <p role="alert">1 이상의 정수 호출 수를 입력해 주세요.</p>}
          {!costState && <p role="status">풀이 1회 평균 비용을 불러오는 중이에요.</p>}
          {costState?.error && <p role="status">평균 비용을 불러오지 못했습니다. 저장된 결과는 계속 확인할 수 있습니다. <Button variant="outline" size="sm" onClick={() => { setCostResult(null); setCostRetry((value) => value + 1); }}>비용 다시 불러오기</Button></p>}
        </section>
        <section className="live-summary-metrics" aria-label="핵심 비교 지표">
          <h2>핵심 비교 지표</h2>
          {summaryPairs.length ? summaryPairs.map((pair) => <div key={`${pair.baseline_label}-${pair.candidate_label}`}>
            <p className="small muted">{named(pair.baseline_label)} → {named(pair.candidate_label)}</p>
            <div className="grid g3 result-kpis">{[["성공률","작업 성공률"],["예상 월 비용","월 예상 비용"],["풀이 시간 중앙값","응답 시간(중앙값)"]].map(([metric, title]) => {
              const row = pair.rows.find((item) => item.metric === metric);
              if (metric === "예상 월 비용") return <article className="card result-kpi" key={metric}><p>{title}</p><strong>{monthlyDisplay(pair.baseline_label)} → {monthlyDisplay(pair.candidate_label)}</strong><small>{monthlyChange(pair.baseline_label, pair.candidate_label)}</small><p className="small muted">{simulated ? "입력한 월 호출 수 기준 추정값입니다." : "월 호출 수 입력 전에는 저장된 값만 표시합니다."}</p></article>;
              const restricted = restrictRawScope && metric === "성공률";
              return <article className="card result-kpi" key={metric}><p>{title}</p><strong>{restricted ? RESTRICTED_SUCCESS : row ? `${row.baseline} → ${row.candidate}` : "산출 불가"}</strong><small>{restricted ? "평가 환경의 표시 제한을 적용합니다." : row ? row.change : "저장된 비교 수치가 없습니다."}</small>{row && <p className="small muted">{metricInterpretation(row, restricted)}</p>}</article>;
            })}</div>
          </div>) : <p>저장된 비교표 데이터가 없습니다.</p>}
        </section>
        <section className="card single-result-action"><h2>다음에 할 일</h2><p>{nextAction}</p></section>
        <section className="card mt-4" aria-labelledby="candidate-comparison-title">
          <h2 id="candidate-comparison-title">후보별 통합 비교표</h2>
          <p>기준 대비 차이 = 후보 − 기준. 각 쌍의 비교 가능 문항에 한하며 순위표가 아닙니다.</p>
          {content.comparison_table?.length ? content.comparison_table.map((pair) => (
            <div key={`${pair.baseline_label}-${pair.candidate_label}`} className="mt-3 overflow-x-auto">
              <table className="w-full min-w-[720px] border-collapse text-sm">
                <caption className="pb-2 text-left font-semibold">{named(pair.baseline_label)} → {named(pair.candidate_label)} · {VERDICT[pair.verdict]}<span className="block small muted font-normal">{VERDICT_DESCRIPTION[pair.verdict]}</span></caption>
                <thead className="bg-slate-100 dark:bg-slate-800"><tr>
                  {["지표", `기준 ${named(pair.baseline_label)}`, `후보 ${named(pair.candidate_label)}`, "차이", "신뢰구간", "근거 / 조건"].map((title) =>
                    <th key={title} scope="col" className="border px-2 py-2 text-left">{title}</th>)}
                </tr></thead>
                <tbody>{pair.rows.map((row) => <tr key={row.metric}>
                  <th scope="row" className="border px-2 py-2 text-left font-medium">{row.metric}</th>
                  {(row.metric === "예상 월 비용" ? [monthlyDisplay(pair.baseline_label), monthlyDisplay(pair.candidate_label), monthlyChange(pair.baseline_label, pair.candidate_label), "해당 없음"] : [row.baseline, row.candidate, row.change, row.interval]).map((value, index) =>
                    <td key={index} className="border px-2 py-2 align-top">{restrictRawScope && row.metric === "성공률" ? RESTRICTED_SUCCESS : value}</td>)}
                  <td className="border px-2 py-2 align-top">{row.metric === "예상 월 비용" && simulated ? "입력한 월 호출 수 기준 추정값 · 실제 청구액 아님" : row.note}</td>
                </tr>)}</tbody>
              </table>
            </div>
          )) : <p>저장된 비교표 데이터가 없습니다.</p>}
        </section>
        <section className="card mt-4" aria-labelledby="report-monthly-title">
          <h2 id="report-monthly-title">월 비용 영향 (예상)</h2>
          {monthlyCandidates.length ? <ul>{monthlyCandidates.map((candidate) => {
            const cost = monthlyCost(candidate.label);
            const delta = cost !== undefined && baselineMonthly !== undefined ? cost - baselineMonthly : undefined;
            return <li key={candidate.label}>{shown(candidate.label) === candidate.label ? `${candidate.label} · ${candidate.name}` : candidate.name} · {monthlyDisplay(candidate.label)}
              {candidate.role !== "baseline" && delta !== undefined && ` (기준 대비 ${delta > 0 ? "+" : ""}${monthlyWon(delta)}원)`}</li>;
          })}</ul> : <p>저장된 후보 비용 정보가 없습니다.</p>}
        </section>
        <section className="card" aria-label="통계적 판정 근거"><h2>통계적 판정 근거</h2><p>비교표의 차이와 신뢰구간, 아래 저장된 근거를 함께 확인하세요.</p><ul>{content.evidence.filter((entry) => typeof entry.trial_id !== "number" && !String(entry.text).startsWith("판단 보류 · 추가 필요 유형/비용"))
          .map((entry, index) => {
            const label = typeof entry.comparison_id === "number" ? comparisonLabels.get(entry.comparison_id) : undefined;
            const text = comparisonEvidenceText(String(entry.text), restrictRawScope && typeof entry.comparison_id === "number");
            return <li key={index}>{label && <strong>{label} · </strong>}{text}</li>;
          })}</ul></section>
          <section className="card mt-4">
            <h2>범위 밖 비율 및 공통 범위 성공률</h2>
            <p>채점 완료 시행 기준 집계이며 정식 쌍 비교 판정과 구분합니다.</p>
            {detail && Object.keys(detail.in_scope.by_candidate).length > 0 ? <ul>
              {Object.entries(detail.in_scope.by_candidate).map(([label, counts]) => <li key={label}>
                {shown(label)} · 범위 밖 {counts.n_all ? `${counts.out_of_scope}/${counts.n_all}건 (${(counts.out_of_scope / counts.n_all * 100).toFixed(1)}%)` : "산출 불가"}
                {" · 공통 범위 성공률 "}{counts.n_common && !restrictRawScope ? `${counts.k_common}/${counts.n_common}건 (${(counts.k_common / counts.n_common * 100).toFixed(1)}%)` : "표시 제한 또는 산출 불가"}
              </li>)}
            </ul> : <p>범위 집계가 없습니다.</p>}
          </section>
          <section className="card mt-4">
            <h2>문제 유형별 결과</h2>
            {detail?.by_template.length ? <>
            <p>공통 범위 문항 유형 {detail.in_scope.common_templates}개</p>
            <ul>{detail.by_template.map((row) => <li key={`${row.template_code}-${row.label}`}>
              {row.template_code} · 후보 {shown(row.label)} · {restrictRawScope ? "정답 집계 표시 제한" : `정답 ${row.k}/${row.n}`} · 범위 밖 {row.out_of_scope ?? 0}건
            </li>)}</ul>
            </> : <p>문제 유형별 집계가 없습니다.</p>}
          </section>
          {!restrictRawScope && detail?.pilot_comparisons?.some((item) => item.groups.length > 0) && <section className="card mt-4">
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
          <section className="card mt-4">
            <h2>도구 사용 차이</h2>
            {detail?.tool_time_top.length ? <ul>{[...detail.tool_time_top]
              .sort((a, b) => a.tool.localeCompare(b.tool) || a.label.localeCompare(b.label))
              .map((row) => <li key={`${row.tool}-${row.label}`}>
              {row.tool} · 후보 {shown(row.label)} · {row.calls}회 · 중앙값 {row.median_sec.toFixed(3)}초
              {row.total_sec !== undefined && ` · 합계 ${row.total_sec.toFixed(3)}초`}
            </li>)}</ul> : <p>도구 실행 기록이 없습니다.</p>}
          </section>
          <section className="card mt-4">
            <h2>첫 실패 유형</h2>
            {failureCounts.length ? <ul>{failureCounts.map(({ label, type, count }) => (
              <li key={`${label}-${type}`}>후보 {shown(label)} · {failureLabel(type)[0]} · {count}건 <span className="small muted">({failureLabel(type)[1]})</span></li>
            ))}</ul> : <p>{detail ? "기록된 첫 실패가 없습니다." : "첫 실패 유형 집계가 없습니다."}</p>}
          </section>
          <TrialEvidence experimentId={experimentId} analysisId={result?.analysisId} evidence={content.evidence} />
        {followups.length > 0 && <section className="card mt-4" aria-labelledby="report-followup-title">
          <h2 id="report-followup-title">‘판단 보류’일 때 더 필요한 유형 수/비용</h2>
          <ul>{followups.map((entry, index) => <li key={index}>{String(entry.text).replace(/^판단 보류 · 추가 필요 유형\/비용\s*[·:]?\s*/, "")}</li>)}</ul>
        </section>}
        <section className="card mt-4" aria-labelledby="report-risks-title">
          <h2 id="report-risks-title">위험 요인</h2>
          {content.risks?.length ? <ul>{content.risks.map((risk, index) => <li key={index}>{risk}</li>)}</ul>
            : <p>저장된 위험 요인이 없습니다. 안전성을 보증하지 않습니다.</p>}
        </section>
        {content.premises?.length ? <section className="card mt-4" aria-labelledby="report-premises-title">
          <h2 id="report-premises-title">평가 전제 및 해석 한계</h2>
          <ul>{content.premises.map((premise) => <li key={premise}>{premise}</li>)}</ul>
        </section> : null}
          <ImproveDrafts key={`drafts-${experimentId}`} experimentId={experimentId} />
        {report && <section className="card result-next"><h2>리포트(PDF) 다운로드</h2><p>저장된 실험 결과의 정식 PDF 리포트입니다.</p><ReportDownload reportId={report.report_id} experimentId={experimentId} label="리포트(PDF) 다운로드" variant="outline" /></section>}
        <Button variant="outline" className="mt-4" onClick={openSlotBot}>
          SlotBot에게 비교 결과 묻기
        </Button>
      </> : reportError ? <>
        <p role="alert">{reportError}</p>
        {subscriptionRequired
          ? <Button asChild><a href="/pricing">Plus 구독 안내</a></Button>
          : <Button variant="outline" onClick={() => { setReportError(""); setRetry(retry + 1); }}>리포트 다시 불러오기</Button>}
        {subscriptionRequired && <Button variant="outline" onClick={openSlotBot}>SlotBot에게 비교 결과 묻기</Button>}
      </> : <p role="status">리포트를 불러오는 중이에요.</p>}
    </section>
  );
}
