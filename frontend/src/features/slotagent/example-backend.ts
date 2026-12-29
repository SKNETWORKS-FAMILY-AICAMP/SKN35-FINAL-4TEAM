// 예시 에이전트 비교를 실제 비교와 똑같은 화면(LiveSetup → LiveRun → LiveResult)으로 보여 주려고,
// 예시 전용 번호로 오는 API 요청에만 브라우저 안에서 답한다. 서버에는 보내지 않고, 돈도 나가지 않는다.
// 숫자는 모두 이미 있는 예시 기록(46문제 × 2번, mocks/demo · result-detail · example-verdict)에서 옮긴다.
import type { ListCandidatesResponse, PlanProposalRequest, PlanProposalResponse, ReportResponse, ResultsResponse, StatusResponse } from "@/types/contracts";
import { candidates as demo, sampleAgent, type CandidateId, type DemoComparison } from "./mocks/demo";
import { exampleLimits, exampleRange, explainVerdict, rangeText, signed } from "./mocks/example-verdict";
import { detailMetrics, taskTypes } from "./mocks/result-detail";
// 예시 기록의 실패 이름 → 실제 결과와 같은 실패 종류 코드 (result-presentation 의 표기를 그대로 쓴다)
const FAIL_KIND: Record<string, string> = { "도구가 실행 중 실패함": "tool_error", "도구에 잘못된 값을 넘김": "argument", "마지막 답을 잘못 씀": "final_answer", "필요한 도구가 없음": "tool_choice" };

const BASE = 2_100_000_000; // 서버 번호와 겹치지 않게 아주 큰 번호를 쓴다
export const EXAMPLE_VERSION = BASE + 1;
export const EXAMPLE_SLOT = BASE + 1;
const PACK = BASE + 1;
const EXP_FIRST = BASE + 1000;
const CANDIDATE_IDS: Record<CandidateId, number> = { B: BASE + 10, C: BASE + 11, A: BASE + 12 };
const LABEL: Record<CandidateId, string> = { B: "A", C: "B", A: "C" }; // 화면 표시: 기준 A, 후보 B·C
const TASKS = 46, REPS = 2;
const STORE = "slotagent-example-experiments-v1";
// 승인 뒤 재생 순서(초): 준비 → 풀이 → 채점 → 분석 → 끝
const T_SOLVE = 1.5, T_GRADE = 7, T_ANALYZE = 9, T_DONE = 11;

export const exampleAgentName = sampleAgent.name;
export const isExampleExperiment = (id: number | null | undefined) => !!id && id >= EXP_FIRST && id < EXP_FIRST + 1_000_000;

// 평가팩 목록은 자리 번호 없이 불리므로, 예시 비교 만들기 화면을 보는 동안만 예시 팩으로 답한다
let scope = false;
let dailyCalls = 300;
export function setExampleScope(on: boolean, calls?: number) { scope = on; if (calls) dailyCalls = calls; }

type Stored = { picks: CandidateId[]; createdAt: number; approvedAt?: number; budget?: number; stoppedAt?: number; dailyCalls: number };
function load(): Record<string, Stored> {
  try { return JSON.parse(localStorage.getItem(STORE) ?? "{}") as Record<string, Stored>; } catch { return {}; }
}
function save(all: Record<string, Stored>) { try { localStorage.setItem(STORE, JSON.stringify(all)); } catch { /* 저장할 수 없으면 이번 화면에서만 쓴다 */ } }
const idOf = (candidate: number) => (Object.entries(CANDIDATE_IDS).find(([, value]) => value === candidate)?.[0] ?? null) as CandidateId | null;
const perTrial = (picks: CandidateId[]) => (["B", ...picks] as CandidateId[]).reduce((sum, id) => sum + demo[id].perRun, 0);

class ExampleError extends Error { constructor(message: string, readonly code = "invalid_spec") { super(message); } }

function experiment(id: number) {
  const found = load()[String(id)];
  if (!found) throw new ExampleError("이 예시 비교는 만든 브라우저에서만 볼 수 있습니다.", "not_found");
  return found;
}

function status(id: number): StatusResponse {
  const e = experiment(id);
  const total = TASKS * REPS * (e.picks.length + 1);
  const base = { experiment_id: id, trials_total: total, env_reruns: 0, budget_krw: e.budget ?? null, grading_continue: null, failed_jobs: [] };
  const empty = { pending: total, running: 0, finished: 0, error: 0, cancelled: 0 };
  if (!e.approvedAt) return { ...base, status: "draft", trials: empty, cost_krw: 0 };
  const at = ((e.stoppedAt ?? Date.now()) - e.approvedAt) / 1000;
  const done = at < T_SOLVE ? 0 : Math.min(total, Math.round(total * (at - T_SOLVE) / (T_GRADE - T_SOLVE)));
  const running = at >= T_SOLVE && done < total ? Math.min(6, total - done) : 0;
  const cost = Math.round(perTrial(e.picks) * TASKS * REPS * done / total);
  const grading = at >= T_GRADE ? id : null, analysis = at >= T_ANALYZE ? id : null;
  if (e.stoppedAt) return { ...base, status: "stopped", stop_reason: "user", cost_krw: cost, latest_grading_run_id: grading, latest_analysis_id: analysis,
    trials: { pending: 0, running: 0, finished: done, error: 0, cancelled: total - done } };
  return { ...base, status: at >= T_DONE ? "done" : at < T_SOLVE ? "locked" : "running", cost_krw: cost, latest_grading_run_id: grading, latest_analysis_id: analysis,
    trials: { pending: total - done - running, running, finished: done, error: 0, cancelled: 0 } };
}

const pct = (id: CandidateId) => `${(demo[id].correct / demo[id].total * 100).toFixed(1)}%`;
const won = (n: number) => `${Math.round(n).toLocaleString("ko-KR")}원`;
const monthly = (id: CandidateId, calls: number) => demo[id].perRun * calls * 30;
const asComparison = (picks: CandidateId[], calls: number): DemoComparison => ({ id: "example", agent: sampleAgent, candidates: picks, preference: "cost", targets: [], date: "", dailyCalls: calls });
// 후보마다의 판정. 기준은 예시 기록과 같은 '비용' 규칙이다 (example-verdict)
function pairOf(id: "C" | "A", picks: CandidateId[], calls: number) {
  const explained = explainVerdict(asComparison(id === "C" ? picks : ["A"], calls));
  const range = exampleRange(id === "C" ? picks : ["A"]);
  return { ...explained, range, verdict: explained.held ? "hold" as const : "conditional" as const };
}

function report(id: number): ReportResponse {
  const e = experiment(id);
  const picks = e.picks.filter((p): p is "C" | "A" => p !== "B");
  const pairs = picks.map((p) => ({ id: p, ...pairOf(p, e.picks, e.dailyCalls) }));
  const best = pairs.find((p) => p.verdict === "conditional");
  const all: CandidateId[] = ["B", ...picks];
  const detail = {
    by_template: all.flatMap((c) => taskTypes.map((t) => ({ template_code: t.name, label: LABEL[c], k: t[c], n: t.total }))),
    in_scope: { common_templates: 0, by_candidate: {} },
    fail_types: Object.fromEntries(all.map((c) => [LABEL[c], Object.fromEntries(detailMetrics[c].failures.map(([name, n]) => [FAIL_KIND[name] ?? name, n]))])),
    tool_time_top: [],
  };
  return { report_id: id, experiment_id: id, content: {
    schema_version: 1,
    verdict: best ? "conditional" : "hold",
    headline: best ? `${demo[best.id].name} ${demo[best.id].size}개로 바꿔도 괜찮습니다. 다만 위험 요인은 꼭 확인해 주십시오.` : "아직은 바꾸지 말고, 문제를 더 풀어 본 뒤에 정하는 게 좋습니다.",
    candidates: all.map((c) => ({ label: LABEL[c], name: demo[c].name, role: c === "B" ? "baseline" as const : "candidate" as const,
      success: { k: demo[c].correct, n: demo[c].total }, monthly_cost_krw: Math.round(monthly(c, e.dailyCalls)), latency_p50_sec: demo[c].seconds })),
    comparison_table: pairs.map((p, i) => ({ baseline_label: LABEL.B, candidate_label: LABEL[p.id], verdict: p.verdict, rows: [
      { metric: "성공률", baseline: pct("B"), candidate: pct(p.id), change: `${signed((demo[p.id].correct - demo.B.correct) / demo.B.total * 100, 1).replace("−", "-")}%p`, interval: rangeText(p.range), note: "예시 기록의 범위입니다", comparison_id: id * 10 + i },
      { metric: "예상 월 비용", baseline: won(monthly("B", e.dailyCalls)), candidate: won(monthly(p.id, e.dailyCalls)), change: `${Math.round(monthly(p.id, e.dailyCalls) - monthly("B", e.dailyCalls)).toLocaleString("ko-KR")}원`, interval: "산출 불가", note: `하루 ${e.dailyCalls.toLocaleString("ko-KR")}번 쓴다고 가정했습니다` },
      { metric: "풀이 시간 중앙값", baseline: `${demo.B.seconds}초`, candidate: `${demo[p.id].seconds}초`, change: `${(demo[p.id].seconds - demo.B.seconds).toFixed(1)}초`, interval: "산출 불가", note: "예시 기록에는 신뢰구간이 없습니다" },
    ] })),
    evidence: [
      ...pairs.map((p, i) => ({ comparison_id: id * 10 + i, text: p.reason })),
      ...pairs.filter((p) => p.need).map((p) => ({ text: `판단 보류 · 추가 필요 유형/비용 · ${demo[p.id].name}: ${p.need}` })),
    ] as unknown as ReportResponse["content"]["evidence"],
    risks: pairs.map((p) => `${demo[p.id].name} · ${p.caution.title}. ${p.caution.body}`),
    premises: ["예시 기록을 다시 보여 준 결과입니다. 이번에 새로 돌린 비교가 아니고, 비용도 들지 않았습니다.", ...exampleLimits.map(([title, text]) => `${title} ${text}`)],
    caveats: { exploratory: false, grader_validated: false, cause_identifiable: true },
    detail: detail as ReportResponse["content"]["detail"],
  } };
}

function results(id: number): ResultsResponse {
  const e = experiment(id);
  const picks = e.picks.filter((p): p is "C" | "A" => p !== "B");
  return { experiment_id: id, analysis_id: id, is_interim: false, reports: [{ report_id: id }], primary_report_id: id,
    comparisons: picks.map((p, i) => { const pair = pairOf(p, e.picks, e.dailyCalls); return { comparison_id: id * 10 + i, label: LABEL[p], baseline_label: LABEL.B,
      metric: "success_rate" as const, diff: (demo[p].correct - demo.B.correct) / demo.B.total, ci_low: pair.range.from / 100, ci_high: pair.range.to / 100, ci_level: 0.95, verdict: pair.verdict, reason: pair.reason }; }) };
}

const candidateList = (): ListCandidatesResponse => ({ slot_id: EXAMPLE_SLOT, candidates: (["B", "C", "A"] as CandidateId[]).map((c) => ({
  candidate_id: CANDIDATE_IDS[c], label: LABEL[c], name: `${demo[c].name} ${demo[c].size}개`, component_kind: "tool_bundle", is_baseline: c === "B", spec_hash: `example-${c}` })) });

function propose(req: PlanProposalRequest): PlanProposalResponse {
  if (req.split === "dev") throw new ExampleError("예시 기록은 최종 평가 문항으로만 볼 수 있습니다. ‘최종 평가 문항’을 골라 주십시오.");
  return { prereg: {} as PlanProposalResponse["prereg"], reps: REPS, n_templates: taskTypes.length, n_tasks: TASKS, trials: TASKS * REPS * req.candidate_ids.length,
    plan: { schema_version: 1, tasks: Array.from({ length: TASKS }, (_, i) => ({ task_id: BASE + 100 + i, batch_no: 1 })) as PlanProposalResponse["plan"]["tasks"] },
    warnings: ["예시 기록을 다시 보여 주는 비교입니다. 외부 도구는 부르지 않고, 비용도 들지 않습니다."], as_of: new Date().toISOString() };
}

/** 예시 번호로 오는 요청이면 답을 돌려주고, 아니면 undefined. 오류는 실제 API 처럼 ApiError 로 바꿔 던지게 code 를 단다. */
export function exampleAnswer(path: string, method: string, body: unknown): { data: unknown } | { error: string; code: string } | undefined {
  const req = (body ?? {}) as Record<string, unknown>;
  const answer = (make: () => unknown) => {
    try { return { data: structuredClone(make()) }; } catch (e) { return { error: (e as Error).message, code: e instanceof ExampleError ? e.code : "invalid_spec" }; }
  };
  const [clean] = path.split("?");
  if (clean === "/api/packs" && scope) return answer(() => ({ packs: [{ pack_version_id: PACK, name: "GitHub 조회 예시 평가팩", version: "", held_tasks: TASKS, dev_tasks: 0,
    task_types: taskTypes.length, services: ["github"], examples: taskTypes.slice(0, 3).map((t) => t.name) }] }));
  const slot = clean.match(/^\/api\/slots\/(\d+)\/(.+)$/);
  if (slot && Number(slot[1]) === EXAMPLE_SLOT) return answer(() => {
    if (slot[2] === "pack-fit") return { fits: [{ pack_version_id: PACK, fit: { read_tools: demo.B.size, matched: demo.B.size, mismatched: [] } }], own_tasks: false };
    if (slot[2] === "candidates" && method === "GET") return candidateList();
    if (slot[2] === "candidates/auto") return { candidates: (["C", "A"] as CandidateId[]).map((c) => ({ candidate_id: CANDIDATE_IDS[c], label: LABEL[c], name: `${demo[c].name} ${demo[c].size}개` })), skipped: [] };
    if (slot[2] === "opponents") return { opponents: [] };
    throw new ExampleError("예시 비교에서는 이 기능을 쓸 수 없습니다. 내 에이전트를 등록하면 쓸 수 있습니다.");
  });
  if (clean === "/api/experiments/plan-proposal" && req.agent_version_id === EXAMPLE_VERSION) return answer(() => propose(req as unknown as PlanProposalRequest));
  if (clean === "/api/experiments" && method === "POST" && req.agent_version_id === EXAMPLE_VERSION) return answer(() => {
    const picks = (req.candidates as number[]).map(idOf).filter((c): c is CandidateId => !!c && c !== "B");
    const all = load();
    const id = Math.max(EXP_FIRST - 1, ...Object.keys(all).map(Number)) + 1;
    all[String(id)] = { picks, createdAt: Date.now(), dailyCalls };
    save(all);
    return { experiment_id: id, status: "draft" };
  });
  const exp = clean.match(/^\/api\/(?:chat\/)?experiments\/(\d+)(?:\/(.*))?$/);
  if (exp && isExampleExperiment(Number(exp[1]))) return answer(() => {
    const id = Number(exp[1]), rest = exp[2] ?? "";
    if (clean.startsWith("/api/chat/")) throw new ExampleError("예시 비교는 SlotBot이 결과를 읽지 않습니다. 결과 화면의 근거를 확인해 주십시오.");
    if (rest === "status") return status(id);
    if (rest === "run-quote") { const cost = perTrial(experiment(id).picks) * TASKS * REPS;
      return { trials: TASKS * REPS * (experiment(id).picks.length + 1), estimated_krw: [Math.floor(cost), Math.ceil(cost * 1.2)], judge_krw: null, budget_krw: null, quote_id: `example-${id}` }; }
    if (rest === "run-approved") { const all = load(); const e = experiment(id);
      all[String(id)] = { ...e, approvedAt: e.approvedAt ?? Date.now(), budget: Number(req.budget_krw) }; save(all);
      return { experiment_id: id, status: "locked", trials_total: TASKS * REPS * (e.picks.length + 1) }; }
    if (rest === "stop") { const all = load(); const e = experiment(id); if (e.approvedAt && !e.stoppedAt && status(id).status !== "done") { all[String(id)] = { ...e, stoppedAt: Date.now() }; save(all); } return status(id); }
    if (rest === "comparison-summary") return { kind: "tool", summary: null };
    if (rest === "results") return results(id);
    throw new ExampleError("예시 비교에서는 이 기능을 쓸 수 없습니다. 내 에이전트를 등록하면 쓸 수 있습니다.");
  });
  const rep = clean.match(/^\/api\/reports\/(\d+)$/);
  if (rep && isExampleExperiment(Number(rep[1]))) return answer(() => report(Number(rep[1])));
  if (clean === "/api/chat/ask" && isExampleExperiment(Number(req.experiment_id)))
    return { error: "예시 비교는 SlotBot이 결과를 읽지 않습니다. 결과 화면의 근거를 확인해 주십시오.", code: "invalid_spec" };
  return undefined;
}

/** 예시 리포트 PDF 는 기존 예시 리포트 주소로 받는다 */
export function examplePdfHref(reportId: number) {
  if (!isExampleExperiment(reportId)) return null;
  const e = load()[String(reportId)];
  if (!e) return null;
  return `/api/demo-report/pdf?selection=${e.picks.join("")}&preference=cost&daily_calls=${e.dailyCalls}`;
}
