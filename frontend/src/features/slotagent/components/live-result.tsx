"use client";

import { ReportDownload } from "./report-download";
import { useEffect, useId, useState } from "react";
import { Button } from "@/components/ui/button";
import { ApiError, getAttemptCosts, getComparisonSummary, getFinalReport, getStatus, type AttemptCosts } from "../api";
import { openSlotBot } from "./global-slotbot";
import { ImproveDrafts } from "./improve-drafts";
import { TrialEvidence } from "./trial-evidence";
import { VERDICT_DESCRIPTION, failureLabel, metricInterpretation } from "../result-presentation";
import { MARGIN } from "../mocks/example-verdict"; // 허용 성능 저하 (%p). 판정 규칙 안내(method-page)와 같은 값
import { FOCUS_OPTIONS, readFocus, type FocusMetric } from "../focus-metrics";

const VERDICT = { adopt: "채택", conditional: "조건부 채택", hold: "판단 보류", reject: "기각" } as const;
const RESTRICTED_SUCCESS = "표시 제한";
const UNAVAILABLE = "산출 불가";
// 카드에 나란히 보이는 지표. 값은 저장된 비교표 문자열을 그대로 쓰고, 다시 계산하지 않는다.
const CARD_METRICS = [["성공률", "성공률"], ["예상 월 비용", "한 달 예상 비용"], ["풀이 시간 중앙값", "답하는 시간(중앙값)"]] as const;
const MONTHLY_PROMPT = "월 호출 수 입력 필요";

// Match the PDF comparison-evidence display policy without changing stored measurements.
function comparisonEvidenceText(text: string, restricted: boolean) {
  if (!restricted || !(/%p|성공률|정답률/.test(text))) return text;
  const parts = text.split(" · ").filter((part) => !/%|성공률|정답률/.test(part));
  return "성공률 비교 수치 표시 제한" + (parts.length ? ` · ${parts.join(" · ")}` : "");
}

/** 저장된 차이 문자열("+16.3%p", "-960.00원")의 부호로 좋아졌는지만 본다. 성공률은 클수록, 비용·시간은 작을수록 좋다. */
function changeTone(metric: string, change?: string) {
  const match = change ? /^([+-]?\d[\d,]*(?:\.\d+)?)/.exec(change.replace("−", "-")) : null;
  const value = match ? Number(match[1].replaceAll(",", "")) : 0;
  if (!value) return "same";
  return (metric === "성공률" ? value > 0 : value < 0) ? "good" : "bad";
}

const percentOf = (k: number, n: number) => `${(k / n * 100).toFixed(1)}%`;

/** 0을 지나는 가로축 위에 성공률 차이와 신뢰구간을 그린다. 축 범위는 모든 쌍이 함께 쓴다. 왼쪽의 허용 저하 기준(−margin%p)보다 왼쪽은 빗금 구역이다. */
function RangeFigure({ diff, low, high, level, min, max, margin, tone }: { diff: number; low: number; high: number; level: number; min: number; max: number; margin: number; tone: string }) {
  const x = (value: number) => `${(value - min) / (max - min) * 100}%`;
  const signed = (value: number) => `${value > 0 ? "+" : value < 0 ? "−" : ""}${Math.abs(value).toFixed(1)}`;
  return <figure className="lr-range" data-tone={tone}>
    <div className="lr-axis" aria-hidden="true">
      <span className="lr-axis-limit-zone" style={{ width: x(-margin) }} />
      <span className="lr-axis-line" />
      <span className="lr-axis-limit" style={{ left: x(-margin) }} /><span className="lr-axis-limit-label" style={{ left: x(-margin) }}><b>−{margin}%p</b>허용 저하 기준</span>
      <span className="lr-axis-zero" style={{ left: x(0) }} /><span className="lr-axis-zero-label" style={{ left: x(0) }}><b>0%p</b>차이 없음</span>
      <span className="lr-axis-bar" style={{ left: x(low), width: `calc(${x(high)} - ${x(low)})` }} />
      <span className="lr-axis-end" style={{ left: x(low) }}>{signed(low)}</span>
      <span className="lr-axis-end" style={{ left: x(high) }}>{signed(high)}</span>
      <span className="lr-axis-point" style={{ left: x(diff) }} />
      <span className="lr-axis-value" style={{ left: x(diff) }}>{signed(diff)}%p</span>
    </div>
    <figcaption className="sr-only">성공률 차이 {signed(diff)}%p · {(level * 100).toFixed(0)}% 신뢰구간 {signed(low)} ~ {signed(high)}%p · 허용 저하 기준 −{margin}%p</figcaption>
  </figure>;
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
  const [tab, setTab] = useState("templates");
  // 비교를 만들 때 중요하게 보겠다고 고른 지표를 카드 맨 위로 올리고 표시한다
  const [focus, setFocus] = useState<FocusMetric[]>([]);
  useEffect(() => { setFocus(readFocus(experimentId)); }, [experimentId]);
  const focusMetrics = FOCUS_OPTIONS.filter((o) => focus.includes(o.id)).map((o) => o.resultMetric);
  const cardMetrics = [...CARD_METRICS].sort((a, b) => Number(focusMetrics.includes(b[0])) - Number(focusMetrics.includes(a[0])));
  const tabsId = useId();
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
  const candidates = [...(content?.candidates ?? [])].sort((a, b) => Number(b.role === "baseline") - Number(a.role === "baseline"));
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
  // The saved report may describe a different (e.g. 3,000-call) assumption.
  // Replace only its monthly-cost premise for a live simulation; preserve other evaluation caveats.
  const storedPremises = content?.premises ?? [];
  const hasMonthlyCost = monthlyCandidates.some((candidate) => monthlyCost(candidate.label) !== undefined);
  const premises = !simulated && hasMonthlyCost ? storedPremises : [
    ...storedPremises.filter((premise) => !premise.startsWith("예상 월 비용") && !premise.startsWith("월 호출 수 미입력") && !premise.endsWith("월 비용 산출 불가")),
    ...(monthlyCalls !== null
      ? [hasMonthlyCost
        ? `예상 월 비용 = 풀이 1회 평균 기록 비용 × 월 ${monthlyCalls.toLocaleString("ko-KR")}회 (입력한 가정, 비용 기록이 있는 구성 기준). 실제 청구액은 아닙니다.`
        : `월 ${monthlyCalls.toLocaleString("ko-KR")}회 기준 예상 월 비용은 비용 기록을 확인할 수 있을 때 산출합니다. 실제 청구액은 아닙니다.`]
      : simulated
        ? ["월 호출 수가 올바르지 않아 예상 월 비용을 산출할 수 없습니다."]
        : ["월 호출 수 미입력: 예상 월 비용을 계산하려면 월 호출 수를 입력하십시오."]),
  ];
  // Use the same stored comparison rows as the PDF; never rank candidates or infer missing metrics.
  const pairs = content?.comparison_table ?? [];
  const nextAction = restrictRawScope || (content?.candidates ?? []).some((candidate) => /^V\d+$/.test(candidate.label))
    ? "저장된 비교 근거와 위험 요인을 확인하십시오. 표시가 제한된 결과를 근거로 교체를 결정하지 마십시오."
    : content?.verdict === "hold" ? "추가 검증 근거를 확인한 후 교체 여부를 판단하십시오."
    : content?.verdict === "reject" ? "기각 사유를 확인하고 후보의 실패 원인을 검토하십시오."
    : content?.verdict === "conditional" ? "저장된 판정 조건과 위험 요인을 먼저 확인하십시오."
    : "판정 근거와 실제 사용 환경의 조건을 함께 확인하십시오.";
  const current = comparison?.experimentId === experimentId ? comparison : null;
  const e3 = current?.data.kind === "e3" ? current : null;
  const summary = e3?.data.summary;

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
      </dl> : <p>최종 비교 결과가 아직 없습니다.</p>}
      <h2>모의 비교</h2>
      <p>결과 미등록</p>
    </section>;
  }

  // ── 후보 카드 ──
  // 월 비용은 월 호출 수를 넣으면 풀이 1회 평균 비용으로 다시 계산한 값을 쓴다
  const monthlyMax = Math.max(0, ...candidates.map((c) => monthlyCost(c.label) ?? 0));
  const latencyMax = Math.max(0, ...candidates.map((c) => c.latency_p50_sec ?? 0));
  const cardMetric = (candidate: (typeof candidates)[number], metric: string) => {
    const baseline = candidate.role === "baseline";
    const pair = pairs.find((p) => (baseline ? p.baseline_label : p.candidate_label) === candidate.label);
    const row = pair?.rows.find((item) => item.metric === metric);
    if (restrictRawScope && metric === "성공률") return { value: RESTRICTED_SUCCESS };
    if (metric === "예상 월 비용") {
      const cost = monthlyCost(candidate.label);
      const change = !baseline && pair ? monthlyChange(pair.baseline_label, candidate.label) : undefined;
      return { value: monthlyDisplay(candidate.label), change: change === UNAVAILABLE || change === MONTHLY_PROMPT ? undefined : change,
        ratio: monthlyMax && cost !== undefined ? cost / monthlyMax : null };
    }
    const value = row ? (baseline ? row.baseline : row.candidate) : UNAVAILABLE;
    const change = row && !baseline ? row.change : undefined;
    const ratio = value === UNAVAILABLE || value === RESTRICTED_SUCCESS ? null
      : metric === "성공률" ? (candidate.success?.n ? (candidate.success.k ?? 0) / candidate.success.n : null)
      : (latencyMax && candidate.latency_p50_sec !== undefined ? candidate.latency_p50_sec / latencyMax : null);
    return { value, change: change === UNAVAILABLE ? undefined : change, ratio };
  };
  const pairOf = (label: string) => pairs.find((p) => p.candidate_label === label);

  // ── 판정 근거: 쌍마다 저장된 성공률 비교(차이·신뢰구간)를 그림으로 ──
  const successComparison = (pair: (typeof pairs)[number]) => result?.comparisons.find((c) =>
    c.label === pair.candidate_label && c.baseline_label === pair.baseline_label && c.metric === "success_rate"
    && [c.diff, c.ci_low, c.ci_high, c.ci_level].every((v) => typeof v === "number" && Number.isFinite(v)));
  const ranged = restrictRawScope ? [] : pairs.flatMap((pair) => { const c = successComparison(pair); return c ? [c] : []; });
  const axisMin = Math.min(-MARGIN, ...ranged.map((c) => c.ci_low * 100)) - 5;
  const axisMax = Math.max(0, ...ranged.map((c) => c.ci_high * 100)) + 5;
  const evidence = (content?.evidence ?? []).filter((entry) => typeof entry.trial_id !== "number" && !String(entry.text).startsWith("판단 보류 · 추가 필요 유형/비용"));

  // ── 어디에서 차이가 났나: 탭 ──
  const labels = candidates.length ? candidates.map((c) => c.label) : [...new Set(detail?.by_template.map((row) => row.label) ?? [])];
  const templates = [...new Set(detail?.by_template.map((row) => row.template_code) ?? [])];
  const pilots = !restrictRawScope ? (detail?.pilot_comparisons ?? []).filter((item) => item.groups.length > 0) : [];
  const hasTrials = (content?.evidence ?? []).some((entry) => typeof entry.trial_id === "number");
  const tabs = [
    ["templates", "문항 유형별"],
    ["failures", "최초 실패 원인"],
    ["tools", "도구 사용 분석"],
    ...(pilots.length ? [["pilot", "보조 보고 단위"]] : []),
    ...(hasTrials ? [["trials", "문제별 기록"]] : []),
  ] as [string, string][];
  const baselineLabel = candidates.find((c) => c.role === "baseline")?.label;
  const roleOf = (label: string) => label === baselineLabel ? "기준" : candidates.find((c) => c.label === label)?.role === "variant" ? "변형 후보" : "후보";
  const diffLabels = baselineLabel ? labels.filter((label) => label !== baselineLabel) : [];
  const heat = (k: number, n: number) => { const r = n ? k / n : 0; return r >= 0.99 ? 4 : r >= 0.8 ? 3 : r >= 0.5 ? 2 : r > 0 ? 1 : 0; };

  return (
    <section className="live-result-screen lr mt-4" aria-labelledby="live-report-title">
      <header className="result-page-header lr-head">
        <div>
          <h1 id="live-report-title" tabIndex={-1}>{current?.data.kind === "prompt" ? "프롬프트 비교 · A/P"
            : current?.data.kind === "tool" ? "도구 비교 결과" : "비교 결과"}</h1>
          {content && <p className="lr-meta">
            <span data-tone={content.caveats.grader_validated ? undefined : "warn"}>{content.caveats.grader_validated ? "채점 검증 완료" : "채점 검증 전"}</span>
            {content.caveats.exploratory && <span data-tone="warn">탐색적 결과</span>}
            {content.caveats.cause_identifiable === false && <span data-tone="warn">원인 특정 불가</span>}
            {restrictRawScope && <span data-tone="warn">성공률 표시 제한</span>}
            {candidates.length > 0 && <span>후보 {candidates.filter((c) => c.role !== "baseline").length}개 · 기준 1개</span>}
          </p>}
        </div>
        {content && report && <div className="result-header-download"><ReportDownload reportId={report.report_id} experimentId={experimentId} monthlyCalls={monthlyCalls} label="PDF 리포트 다운로드" /></div>}
      </header>
      {content ? <>
        <section className="result-verdict live-verdict lr-verdict" data-verdict={content.verdict} aria-label="종합 판정">
          <h2 className="live-verdict-label">{VERDICT[content.verdict]}</h2>
          <p className="result-verdict-meaning">{VERDICT_DESCRIPTION[content.verdict]}</p>
          <p className="result-summary">{content.headline}</p>
          <p className="lr-todo"><b>권장 조치</b><span>{nextAction}</span></p>
        </section>

        <section className="lr-cards-section" aria-label="핵심 비교 지표">
          <h2 className="sr-only">핵심 비교 지표</h2>
          <div className="lr-monthly">
            <label htmlFor="monthly-calls">월 예상 호출 수 (회)</label>
            <input id="monthly-calls" className="mt-2 w-full max-w-xs rounded-md border bg-transparent px-3 py-2" type="number" min={1} step={1} placeholder="예: 10000" value={monthlyValue} onChange={(event) => setMonthlyInput({ experimentId, value: event.target.value })} aria-invalid={simulated && monthlyCalls === null} aria-describedby="monthly-calls-help" />
            <p id="monthly-calls-help" className="small muted">한 달 사용 횟수를 입력하면 후보별 예상 비용을 다시 계산하며 PDF 다운로드에도 반영합니다. 실제 청구액은 아닙니다.</p>
            {simulated && monthlyCalls === null && <p role="alert">1 이상의 정수 호출 수를 입력해 주십시오.</p>}
            {!costState && <p role="status" className="small muted">풀이 1회 평균 비용을 불러오고 있습니다.</p>}
            {costState?.error && <p role="status">평균 비용을 불러오지 못했습니다. 저장된 결과는 계속 확인할 수 있습니다. <Button variant="outline" size="sm" onClick={() => { setCostResult(null); setCostRetry((value) => value + 1); }}>비용 다시 불러오기</Button></p>}
          </div>
          {focusMetrics.length > 0 && <p className="lr-focus-note">중요하게 보기로 한 지표: <b>{FOCUS_OPTIONS.filter((o) => focus.includes(o.id)).map((o) => o.title).join(", ")}</b> · 채택 판정 방식은 그대로입니다.</p>}
          {candidates.length ? <div className="lr-cards">{candidates.map((candidate) => {
            const baseline = candidate.role === "baseline";
            const pair = baseline ? undefined : pairOf(candidate.label);
            const scope = detail?.in_scope.by_candidate[candidate.label];
            const fails = Object.entries(detail?.fail_types[candidate.label] ?? {}).filter(([, n]) => n > 0).sort((a, b) => b[1] - a[1]).slice(0, 2);
            return <article key={candidate.label} className="lr-card" data-verdict={pair?.verdict} aria-label={named(candidate.label)}>
              <p className="lr-role">{baseline ? "기준" : candidate.role === "variant" ? "변형 후보" : "후보"} {candidate.label}</p>
              <h3>{shown(candidate.label) === candidate.label ? candidate.name : shown(candidate.label)}</h3>
              <span className="lr-badge" data-verdict={baseline ? "baseline" : pair?.verdict}>{baseline ? "기준" : pair ? VERDICT[pair.verdict] : "판정 없음"}</span>
              {cardMetrics.map(([metric, title]) => {
                const m = cardMetric(candidate, metric);
                const focused = focusMetrics.includes(metric);
                return <div className={`lr-metric${focused ? " is-focus" : ""}`} key={metric}>
                  <p>{title}{focused && <span className="lr-focus-tag">중점</span>}</p>
                  <div className="lr-val"><strong>{m.value}</strong>{m.change && <small data-tone={changeTone(metric, m.change)}>{m.change}</small>}</div>
                  {m.ratio !== null && m.ratio !== undefined && <div className="lr-track" aria-hidden="true"><span style={{ width: `${Math.max(2, Math.min(100, m.ratio * 100))}%` }} /></div>}
                </div>;
              })}
              <dl className="lr-facts">
                {!restrictRawScope && candidate.success?.n ? <div><dt>성공 횟수</dt><dd>{candidate.success.k ?? 0} / {candidate.success.n}</dd></div> : null}
                {scope?.n_all ? <div><dt>가진 도구로 못 푸는 문제</dt><dd data-tone={scope.out_of_scope ? "bad" : undefined}>{scope.out_of_scope}/{scope.n_all} ({percentOf(scope.out_of_scope, scope.n_all)})</dd></div> : null}
                {scope?.n_common && !restrictRawScope ? <div><dt>공통 범위 성공률</dt><dd>{scope.k_common}/{scope.n_common} ({percentOf(scope.k_common, scope.n_common)})</dd></div> : null}
              </dl>
              {detail && <p className="lr-note"><b>주요 실패 원인</b>{fails.length ? fails.map(([type, count]) => `${failureLabel(type)[0]} ${count}건`).join(", ") : "기록된 첫 실패가 없습니다."}</p>}
            </article>;
          })}</div> : <p>저장된 후보 정보가 없습니다.</p>}
          {candidates.length > 0 && <p className="lr-legend">막대는 성공률은 100%, 비용·시간은 후보 중 가장 큰 값을 기준으로 한 길이입니다. 월 비용은 실제 청구액이 아닌 추정값입니다.</p>}
        </section>

        <section className="card lr-section" aria-label="통계적 판정 근거">
          <h2>통계적 판정 근거</h2>
          <p className="lr-sub">기준과 후보를 1:1로 비교했습니다. 순위표가 아닙니다. 기준 대비 차이 = 후보 − 기준이고, 각 쌍의 비교 가능 문항에 한합니다.</p>
          {pairs.length ? pairs.map((pair) => {
            const range = successComparison(pair);
            const successRow = pair.rows.find((row) => row.metric === "성공률");
            const tone = pair.verdict === "adopt" || pair.verdict === "conditional" ? "good" : pair.verdict === "reject" ? "bad" : "warn";
            const sign = (value: number) => `${value > 0 ? "+" : value < 0 ? "−" : ""}${Math.abs(value).toFixed(1)}`;
            return <article key={`${pair.baseline_label}-${pair.candidate_label}`} className="lr-pair">
              <h3><span>기준 {pair.baseline_label} 대비 후보 {pair.candidate_label}</span><span className="lr-badge" data-verdict={pair.verdict}>{VERDICT[pair.verdict]}</span></h3>
              {range && !restrictRawScope && <>
                <dl className="lr-pair-stats">
                  <div><dt>성공률 차이</dt><dd data-tone={tone}>{sign(range.diff * 100)}%p</dd></div>
                  <div><dt>{(range.ci_level * 100).toFixed(0)}% 신뢰구간</dt><dd>{sign(range.ci_low * 100)} ~ {sign(range.ci_high * 100)}%p</dd></div>
                </dl>
                <RangeFigure diff={range.diff * 100} low={range.ci_low * 100} high={range.ci_high * 100} level={range.ci_level} min={axisMin} max={axisMax} margin={MARGIN} tone={tone} />
                <dl className="lr-pair-facts">
                  <div><dt>기준 {pair.baseline_label} 성공률</dt><dd>{successRow?.baseline ?? "—"}</dd></div>
                  <div><dt>후보 {pair.candidate_label} 성공률</dt><dd>{successRow?.candidate ?? "—"}</dd></div>
                  <div><dt>예상 월 비용 차이</dt><dd>{monthlyChange(pair.baseline_label, pair.candidate_label)}</dd></div>
                </dl>
              </>}
              {successRow && <p className="lr-sub">{metricInterpretation(successRow, restrictRawScope)}</p>}
              <div className="overflow-x-auto">
                <table className="lr-table">
                  <caption>{named(pair.baseline_label)} → {named(pair.candidate_label)} · {VERDICT[pair.verdict]}<span className="block small muted font-normal">{VERDICT_DESCRIPTION[pair.verdict]}</span></caption>
                  <thead><tr>
                    {["지표", `기준 ${named(pair.baseline_label)}`, `후보 ${named(pair.candidate_label)}`, "차이", "신뢰구간", "근거 / 조건"].map((title) =>
                      <th key={title} scope="col">{title}</th>)}
                  </tr></thead>
                  <tbody>{pair.rows.map((row) => <tr key={row.metric}>
                    <th scope="row">{row.metric}</th>
                    {(row.metric === "예상 월 비용" ? [monthlyDisplay(pair.baseline_label), monthlyDisplay(pair.candidate_label), monthlyChange(pair.baseline_label, pair.candidate_label), "해당 없음"] : [row.baseline, row.candidate, row.change, row.interval]).map((value, index) =>
                      <td key={index}>{restrictRawScope && row.metric === "성공률" ? RESTRICTED_SUCCESS : value}</td>)}
                    <td>{row.metric === "예상 월 비용" && simulated ? "입력한 월 호출 수 기준 추정값 · 실제 청구액 아님" : row.note}</td>
                  </tr>)}</tbody>
                </table>
              </div>
            </article>;
          }) : <p>저장된 비교표 데이터가 없습니다.</p>}
          {evidence.length > 0 && <div className="lr-evidence">
            <h3>판정 결과 해석</h3>
            <ul>{evidence.map((entry, index) => {
              const label = typeof entry.comparison_id === "number" ? comparisonLabels.get(entry.comparison_id) : undefined;
              const text = comparisonEvidenceText(String(entry.text), restrictRawScope && typeof entry.comparison_id === "number");
              return <li key={index}>{label && <strong>{label} · </strong>}{text}</li>;
            })}</ul>
          </div>}
          {followups.length > 0 && <div className="lr-followup" aria-labelledby="report-followup-title">
            <h3 id="report-followup-title">‘판단 보류’일 때 더 필요한 유형 수/비용</h3>
            <ul>{followups.map((entry, index) => <li key={index}>{String(entry.text).replace(/^판단 보류 · 추가 필요 유형\/비용\s*[·:]?\s*/, "")}</li>)}</ul>
          </div>}
        </section>

        <section className="card lr-section" aria-labelledby={`${tabsId}-title`}>
          <h2 id={`${tabsId}-title`}>상세 비교 분석</h2>
          <p className="lr-sub">채점이 완료된 풀이를 기준으로 집계한 결과입니다. 정식 쌍 비교 판정과는 따로 봐 주십시오.</p>
          <div className="lr-tabs" role="tablist" aria-label="차이 살펴보기" onKeyDown={(event) => {
            const step = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
            if (!step) return;
            event.preventDefault();
            const next = tabs[(tabs.findIndex(([key]) => key === tab) + step + tabs.length) % tabs.length][0];
            setTab(next);
            document.getElementById(`${tabsId}-${next}-tab`)?.focus();
          }}>
            {tabs.map(([key, title]) => <button key={key} type="button" role="tab" id={`${tabsId}-${key}-tab`} aria-controls={`${tabsId}-${key}`}
              aria-selected={tab === key} tabIndex={tab === key ? 0 : -1} onClick={() => setTab(key)}>{title}</button>)}
          </div>

          <div role="tabpanel" id={`${tabsId}-templates`} aria-labelledby={`${tabsId}-templates-tab`} hidden={tab !== "templates"}>
            {templates.length ? <div className="overflow-x-auto"><table className="lr-heat">
              <caption className="sr-only">문항 유형별 성공 횟수</caption>
              <thead><tr><th scope="col">문항 유형{detail?.in_scope.common_templates ? ` (공통 범위 ${detail.in_scope.common_templates}개)` : ""}</th>
                {labels.map((label) => <th scope="col" key={label}>{roleOf(label)} {label}</th>)}
                {!restrictRawScope && diffLabels.map((label) => <th scope="col" key={`d-${label}`} className="lr-heat-diff">{diffLabels.length > 1 ? `차이 ${label}` : "차이"}</th>)}</tr></thead>
              <tbody>{templates.map((code) => {
                const cell = (label: string) => detail?.by_template.find((item) => item.template_code === code && item.label === label);
                const base = baselineLabel ? cell(baselineLabel) : undefined;
                return <tr key={code}>
                  <th scope="row">{code}</th>
                  {labels.map((label) => {
                    const row = cell(label);
                    if (!row) return <td key={label} data-heat="none"><span>—</span></td>;
                    return <td key={label} data-heat={restrictRawScope ? "none" : heat(row.k, row.n)}><span>
                      {restrictRawScope ? "표시 제한" : `${row.k}/${row.n}`}
                      {row.out_of_scope ? <small>범위 밖 {row.out_of_scope}</small> : null}
                    </span></td>;
                  })}
                  {!restrictRawScope && diffLabels.map((label) => {
                    const row = cell(label);
                    const gap = row && base && row.n && base.n ? (row.k / row.n - base.k / base.n) * 100 : null;
                    return <td key={`d-${label}`} className="lr-heat-diff" data-sign={gap === null ? undefined : gap > 0.05 ? "up" : gap < -0.05 ? "down" : "flat"}>{gap === null ? "—" : `${gap > 0 ? "+" : gap < 0 ? "−" : ""}${Math.abs(gap).toFixed(1)}%p`}</td>;
                  })}
                </tr>;
              })}</tbody>
            </table>
            <p className="lr-heat-legend" aria-hidden="true">낮은 성공률 <i data-heat="0" /><i data-heat="1" /><i data-heat="2" /><i data-heat="3" /><i data-heat="4" /> 높은 성공률</p></div> : <p>문항 유형별 집계가 없습니다.</p>}
          </div>

          <div role="tabpanel" id={`${tabsId}-failures`} aria-labelledby={`${tabsId}-failures-tab`} hidden={tab !== "failures"}>
            {labels.length && detail ? <div className="lr-fails">{labels.map((label) => {
              const rows = Object.entries(detail.fail_types[label] ?? {}).filter(([, n]) => n > 0);
              return <div key={label}><h3>{named(label)}</h3>
                {rows.length ? <ul>{rows.map(([type, count]) => <li key={type}><span>{failureLabel(type)[0]}<small>{failureLabel(type)[1]}</small></span><b>{count}건</b></li>)}</ul>
                  : <p className="lr-sub">기록된 첫 실패가 없습니다.</p>}
              </div>;
            })}</div> : <p>첫 실패 유형 집계가 없습니다.</p>}
          </div>

          <div role="tabpanel" id={`${tabsId}-tools`} aria-labelledby={`${tabsId}-tools-tab`} hidden={tab !== "tools"}>
            {detail?.tool_time_top.length ? <div className="overflow-x-auto"><table className="lr-table">
              <caption className="sr-only">도구 사용 차이</caption>
              <thead><tr>{["도구", "후보", "호출", "중앙값", "합계"].map((title) => <th key={title} scope="col">{title}</th>)}</tr></thead>
              <tbody>{[...detail.tool_time_top].sort((a, b) => a.tool.localeCompare(b.tool) || a.label.localeCompare(b.label)).map((row) =>
                <tr key={`${row.tool}-${row.label}`}><th scope="row">{row.tool}</th><td>{named(row.label)}</td><td>{row.calls}회</td><td>{row.median_sec.toFixed(3)}초</td><td>{row.total_sec !== undefined ? `${row.total_sec.toFixed(3)}초` : "—"}</td></tr>)}</tbody>
            </table></div> : <p>도구 실행 기록이 없습니다.</p>}
          </div>

          {pilots.length > 0 && <div role="tabpanel" id={`${tabsId}-pilot`} aria-labelledby={`${tabsId}-pilot-tab`} hidden={tab !== "pilot"}>
            {pilots.map(({ comparison_id, groups }) => <div key={comparison_id} className="lr-pilot">
              <h3>{comparisonLabels.get(comparison_id) ?? "비교"} #{comparison_id}</h3>
              <ul>{groups.map((group) => <li key={`${group.dimension}:${group.label}`}>
                {group.dimension} · {group.label} · {group.tasks}문항 · 기준 {(group.baseline_rate * 100).toFixed(1)}% · 후보 {(group.candidate_rate * 100).toFixed(1)}%
              </li>)}</ul>
            </div>)}
          </div>}

          {hasTrials && <div role="tabpanel" id={`${tabsId}-trials`} aria-labelledby={`${tabsId}-trials-tab`} hidden={tab !== "trials"}>
            <TrialEvidence experimentId={experimentId} analysisId={result?.analysisId} evidence={content.evidence} />
          </div>}
        </section>

        <div className="lr-two">
          <section className="card lr-section" aria-labelledby="report-risks-title">
            <h2 id="report-risks-title">위험 요인</h2>
            <p className="lr-sub">숫자가 좋아도 바꾸기 전에 꼭 확인할 것</p>
            {content.risks?.length ? <ul>{content.risks.map((risk, index) => <li key={index}>{risk}</li>)}</ul>
              : <p>저장된 위험 요인이 없습니다. 안전성을 보증하지 않습니다.</p>}
          </section>
          {premises.length ? <section className="card lr-section" aria-labelledby="report-premises-title">
            <h2 id="report-premises-title">평가 전제 및 해석 한계</h2>
            <p className="lr-sub">이 결과가 말해 주지 않는 것</p>
            <ul>{premises.map((premise) => <li key={premise}>{premise}</li>)}</ul>
          </section> : null}
        </div>

        <div className="lr-next">
          <ImproveDrafts key={`drafts-${experimentId}`} experimentId={experimentId} />
        </div>
      </> : reportError ? <>
        <p role="alert">{reportError}</p>
        {subscriptionRequired
          ? <Button asChild><a href="/pricing">Plus 구독 안내</a></Button>
          : <Button variant="outline" onClick={() => { setReportError(""); setRetry(retry + 1); }}>리포트 다시 불러오기</Button>}
        {subscriptionRequired && <Button variant="outline" onClick={openSlotBot}>SlotBot에게 비교 결과 묻기</Button>}
      </> : <p role="status">리포트를 불러오는 중입니다.</p>}
    </section>
  );
}
