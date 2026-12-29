// ① 실제 API 호출. 주소는 next.config 의 /api 프록시가 FastAPI(기본 127.0.0.1:8000)로 넘깁니다.
import type {
  ListCandidatesResponse, CreateExperimentRequest, CreateExperimentResponse, PlanProposalRequest, PlanProposalResponse,
  RegisterAgentRequest, RegisterAgentResponse, RegisterCliAgentRequest, RegisterCliAgentResponse, RegisterCandidateRequest, ReportResponse, ResultsResponse, ResumeJobResponse, RunResponse, StatusResponse,
  TrialExplainResponse, GithubSpecRequest, GithubSpecResponse,
} from "@/types/contracts";
import { exampleAnswer } from "./example-backend";

// 서버의 한도 문구는 합니다체라, 화면에서는 같은 뜻의 쉬운 문구로 바꿔 보여 준다. 모르는 문구는 그대로 둔다.
const LIMIT_MESSAGES: [RegExp, (found: RegExpMatchArray) => string][] = [
  [/무료 요금제는 에이전트를 (\d+)개까지/, (found) => `Free 요금제는 에이전트를 ${found[1]}개까지 쓸 수 있습니다. 쓰지 않는 에이전트를 삭제하면 새로 등록할 수 있습니다.`],
  [/러너 연결은 구독에서/, () => "러너 연결은 구독 요금제에서 쓸 수 있습니다."],
  [/무료 비교 횟수를 모두 썼습니다/, () => "무료 비교 횟수를 모두 썼습니다. 무료 비교는 로그인 서비스를 연결할 때마다 1회씩 늘어납니다(최대 3회)."],
];
export function friendlyServerMessage(code: unknown, message: string) {
  if (code !== "limit_exceeded") return message;
  return message.split("; ").map((part) => {
    for (const [pattern, say] of LIMIT_MESSAGES) { const found = part.match(pattern); if (found) return say(found); }
    return part;
  }).join(" ");
}

export class ApiError extends Error {
  constructor(message: string, readonly code?: string) { super(message); }
}

async function call<T>(path: string, method = "GET", body?: unknown, cache?: RequestCache): Promise<T> {
  // 예시 에이전트 비교는 실제와 같은 화면을 쓰되, 예시 번호로 오는 요청에는 브라우저 안의 예시 기록으로 답한다
  const example = exampleAnswer(path, method, body);
  if (example) { if ("error" in example) throw new ApiError(example.error, example.code); return example.data as T; }
  const res = await fetch(path, body === undefined ? { method, cache } : { method, cache, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(data?.message ? friendlyServerMessage(data.code, data.message) : `요청 실패 (${res.status})`, data?.code);
  return data as T;
}

const base = (id: number) => `/api/experiments/${id}`;
export type AttemptCosts = {
  experiment_id: number;
  candidates: { label: string; role: string; trials: number; trials_with_cost: number; avg_cost_krw: number | null }[];
};
export const getAttemptCosts = (id: number) => call<AttemptCosts>(`${base(id)}/attempt-costs`, "GET", undefined, "no-store");
export type SlotBotSummary = { status: "ready" | "not_ready"; analysis_id?: number; message: string; lines: string[]; notes: string[] };
export const getSlotBotSummary = (id: number) => call<SlotBotSummary>(`/api/chat/experiments/${id}/summary`, "GET", undefined, "no-store");
export type RunQuote = { trials: number; estimated_krw: [number, number] | null; judge_krw: [number, number] | null; budget_krw: number | null; quote_id: string };
export const getRunQuote = (id: number) => call<RunQuote>(`${base(id)}/run-quote`, "GET", undefined, "no-store");
export const runExperiment = (id: number, quoteId: string, budget: number) =>
  call<RunResponse>(`${base(id)}/run-approved`, "POST", { quote_id: quoteId, budget_krw: budget, confirmed: true });
// 우리 쪽에서 나가는 비용이 없을 때만 (내 PC 에서 도는 에이전트를 규칙으로만 채점)
export const runWithoutCost = (id: number) => call<RunResponse>(`${base(id)}/run`, "POST");
export const continueGrading = (id: number, requestId: string, addKrw: number) =>
  call<StatusResponse>(`${base(id)}/grading/continue`, "POST", { request_id: requestId, add_krw: addKrw, confirmed: true });
/** 내 PC 에서 푸는 실험이 러너를 기다리는지. connection 이 없으면 서버가 푸는 실험 */
export type RunnerState = { connection: null } | { connection: "runner" | "cli"; agent_id: number; linked: boolean; waiting: boolean; providers: string[]; servers: string[] };
export const getRunnerState = (id: number) => call<RunnerState>(`${base(id)}/runner`);
export const getStatus = (id: number) => call<StatusResponse>(`${base(id)}/status`);
export const getComparisonSummary = (id: number) => call<{
  kind: "standard" | "tool" | "prompt" | "e3";
  summary: {
    diff: number | null; ci_low: number | null; ci_high: number | null;
    ci_level: number | null; n_tasks: number; n_templates: number;
  } | null;
}>(`${base(id)}/comparison-summary`);

// 내 비교 목록(①, 12/29). 새로 만든 비교가 먼저 온다. 다음 쪽은 next_before 를 before 에 넣고, null 이면 끝.
// 판정은 비교 전체가 아니라 후보마다 있다. 기한이 지난 비교(expired)는 판정을 null 로 가리고, 결과를 열면 403 subscription_required 가 난다
export type ExperimentVerdict = "adopt" | "conditional" | "hold" | "reject";
export type ExperimentSummary = {
  experiment_id: number; agent_name: string; agent_version: number; slot_name: string;
  candidates: { label: string; name: string; role: "baseline" | "candidate"; verdict: ExperimentVerdict | null }[];
  status: "locked" | "running" | "done" | "stopped" | "failed"; stop_reason: string | null;
  created_at: string; finished_at: string | null;
  view_expires_at: string | null; // Free 이고 끝난 비교에만 있다
  expired: boolean;
};
// 한 번에 최대 100건(서버 상한). 요약 숫자·검색·필터는 불러온 것 안에서만 세므로 넉넉히 받는다 (①, 12/29)
export const listExperiments = (before: number | null = null, limit = 100) =>
  call<{ experiments: ExperimentSummary[]; next_before: number | null }>(`/api/experiments?limit=${limit}${before === null ? "" : `&before=${before}`}`, "GET", undefined, "no-store");

export async function getFinalReport(experimentId: number) {
  const results = await call<ResultsResponse>(`${base(experimentId)}/results?final=true`);
  const reportId = results.primary_report_id;
  if (reportId == null || !results.reports.some((report) => report.report_id === reportId)) {
    throw new Error("통합 리포트를 찾을 수 없습니다.");
  }
  const report = await call<ReportResponse>(`/api/reports/${reportId}`);
  if (report.experiment_id !== experimentId) throw new Error("비교와 리포트가 일치하지 않습니다.");
  return { report, comparisons: results.comparisons, analysisId: results.analysis_id };
}

export const explainTrial = (experimentId: number, trialId: number, analysisId?: number) =>
  call<TrialExplainResponse>(`${base(experimentId)}/trials/${trialId}/explain${analysisId ? `?analysis_id=${analysisId}` : ""}`);

export const stopExperiment = (id: number) => call<StatusResponse>(`${base(id)}/stop`, "POST");
// 끝내 실패한 작업 하나를 다시 넣는다. 서버는 진행 중(locked·running) 실험만 받는다.
export const resumeJob = (id: number, jobId: number) => call<ResumeJobResponse>(`${base(id)}/jobs/${jobId}/resume`, "POST");

export const importGithubSpec = (req: GithubSpecRequest) => call<GithubSpecResponse>("/api/agent-spec/github", "POST", req);

export const registerAgent = (req: RegisterAgentRequest) => call<RegisterAgentResponse>("/api/agents", "POST", req);
export type Agent = { agent_id: number; name: string; archived: boolean; runner: boolean; cli?: boolean; // cli = 이름만 등록하고 내 PC 에서 그대로 돌리는 에이전트
  model_provider?: string | null; mcp_servers?: string[]; agent_version_id?: number | null; slots?: { id: number; name: string }[]; tools?: string[] }; // 최신 버전과 비교할 수 있는 자리
export const listAgents = () => call<{ agents: Agent[] }>("/api/agents").then((data) => data.agents);
// 이름만 등록해 내 PC 에서 돌리는 에이전트. 서버가 열어 둔 곳에서만 쓴다
export const isLocalAgentOpen = () => call<{ cli_open?: boolean }>("/api/agents").then((data) => data.cli_open === true);
export const registerLocalAgent = (req: RegisterCliAgentRequest) => call<RegisterCliAgentResponse>("/api/agents/cli", "POST", req);
export type LocalAgentState = { agent_id: number; name: string; waiting: boolean; linked: boolean;
  version: { agent_version_id: number; version_no: number; slot_id: number; candidate_id: number; pack_version_id: number;
    agent: { name: string; version: string }; models: string[] } | null;
  versions: { agent_version_id: number; version_no: number; agent: { name: string; version: string }; models: string[] }[];
  tool_slots: { slot_id: number; candidate_id: number; name: string; tools: number }[]; // 최신 버전에서 도구를 바꿔 볼 수 있는 자리
  compare: { experiment_id: number; status: string } | null; // 가장 최근에 시작한 비교
  run: { experiment_id: number; status: string; total: number; ended: number; running: number; passed: number; held: number; failed: number } | null };
export const getLocalAgent = (id: number) => call<LocalAgentState>(`/api/agents/cli/${id}`, "GET", undefined, "no-store");
// 기준 버전에 다른 버전을 비교 후보로 넣는다. 이미 있으면 그대로 돌려준다
export const addVersionCandidate = (agent: number, version: number, other: number) =>
  call<{ slot_id: number; baseline_candidate_id: number; candidate_id: number }>(`/api/agents/cli/${agent}/versions/${version}/against/${other}`, "POST");
// 목록에서 없애는 삭제(①, 12/27). 되돌릴 수 없고, 지난 비교·결과는 남는다. 진행 중인 비교가 있으면 422 로 거절. 성공은 본문 없는 204
export const deleteAgent = (id: number) => call<null>(`/api/agents/${id}`, "DELETE");
export const setAgentArchived = (id: number, archived: boolean) =>
  call<{ agent_id: number; archived: boolean }>(`/api/agents/${id}/${archived ? "archive" : "restore"}`, "POST");
// 러너 login 에 붙여넣는 1회용 연결 코드(10분). 새로 받으면 옛 코드는 무효
/** Plus 만. 10분 동안 쓰는 설치 파일 주소 */
export const getRunnerInstall = () => call<{ path: string; minutes: number }>("/api/runner/install", "POST");
export const getRunnerLinkCode = (id: number) =>
  call<{ connection_code: string; expires_at: string }>(`/api/agents/${id}/runner/link-code`, "POST");
// 계약에 응답 모양이 없어 백엔드가 저장한 ID 만 돌려줍니다.
export const registerCandidate = (slotId: number, req: RegisterCandidateRequest) =>
  call<{ candidate_id: number }>(`/api/slots/${slotId}/candidates`, "POST", req);
export const autoCandidates = (slotId: number, packVersionId: number) =>
  call<{ candidates: { candidate_id: number; label: string; name: string }[]; skipped: string[] }>(
    `/api/slots/${slotId}/candidates/auto`, "POST", { pack_version_id: packVersionId });
export type Draft = {
  label: string; method: "promote" | "describe"; status: string;
  changes: { tool: string; before: string; after: string }[]; shown: string[]; check: string[];
  register: RegisterCandidateRequest | null;
};
// 처음 부르면 만들기 시작, 다시 부르면 상태나 결과
export const makeDrafts = (id: number) =>
  call<{ status: "running" | "done" | "failed"; drafts: Draft[]; slot_id: number; agent_version_id: number }>(`${base(id)}/drafts`, "POST");
export type Pack = { pack_version_id: number; name: string; version: string; dev_tasks: number; held_tasks: number;
  task_types?: number; services?: string[]; examples?: string[] };
// 내 조회 도구가 평가팩 연습 서버와 맞는지. fit 이 null 이면 미리 알 수 없음(러너 등)
export type PackFit = { read_tools: number; matched: number; mismatched: string[]; unlabeled?: number };
export const listPackFits = (slotId: number) =>
  call<{ fits: { pack_version_id: number; fit: PackFit | null }[]; own_tasks?: boolean }>(`/api/slots/${slotId}/pack-fit`, "GET", undefined, "no-store");
// 지시문과 모델은 그대로 두고 도구만 평가팩의 연습 도구로 바꾼 새 버전. 응답은 등록과 같은 모양
export const makePracticeVersion = (slotId: number, packVersionId: number) =>
  call<RegisterAgentResponse>(`/api/slots/${slotId}/practice-version`, "POST", { pack_version_id: packVersionId });
export const listPacks = () => call<{ packs: Pack[] }>("/api/packs", "GET", undefined, "no-store").then((data) => data.packs);
// 내 도구 서버로 문제를 만들고 비교하기. 서버는 저장하지 않으므로 문제를 화면이 갖고 있다가 다시 보낸다
export type OwnTools = { servers: string[]; read_tools: number; purpose: string; public_only: boolean; draft_limit_krw: number; compare_limit_krw: number };
export type OwnTask = { code: string; prompt: string; expected: Record<string, unknown>; evidence: Record<string, unknown> };
export type OwnServers = Record<string, { url: string; token?: string }>;
export type OwnCompare = { tasks_compared: number; tasks_left_out: string[]; data_changed: string[];
  setups: { candidate_id: number; name: string; passed: number; tried: number; avg_cost_krw: number | null; better_than_first: string[]; worse_than_first: string[] }[] };
export type OwnJob<T> = { status: "running" | "done" | "failed"; result?: T; message?: string; spent_krw?: number };
export const getOwnTools = (slotId: number) => call<OwnTools>(`/api/slots/${slotId}/own-tasks`, "GET", undefined, "no-store");
export const draftOwnTasks = (slotId: number, body: { servers: OwnServers; purpose: string; count: number }) =>
  call<{ job_id: string }>(`/api/slots/${slotId}/own-tasks/draft`, "POST", body);
export const compareOwnTasks = (slotId: number, body: { servers: OwnServers; tasks: OwnTask[]; candidate_ids: number[]; reps: number }) =>
  call<{ job_id: string }>(`/api/slots/${slotId}/own-tasks/compare`, "POST", body);
export const getOwnTasksJob = <T>(jobId: string) => call<OwnJob<T>>(`/api/own-tasks/${jobId}`, "GET", undefined, "no-store");
// "에이전트 전체" 자리에서 겨룰 상대. own=false 는 다른 사용자가 공개한 에이전트(지시문은 오지 않음). 역할이 안 맞는 것은 서버가 뺌
export type Opponent = { agent_version_id: number; name: string; own: boolean };
export const listOpponents = (slotId: number) =>
  call<{ opponents: Opponent[] }>(`/api/slots/${slotId}/opponents`, "GET", undefined, "no-store").then((data) => data.opponents);
export const listCandidates = (slotId: number) => call<ListCandidatesResponse>(`/api/slots/${slotId}/candidates`);
export const proposePlan = (req: PlanProposalRequest) => call<PlanProposalResponse>("/api/experiments/plan-proposal", "POST", req);
export const createExperiment = (req: CreateExperimentRequest) => call<CreateExperimentResponse>("/api/experiments", "POST", req);

export type ChatContext = { agent_version_id: number; slot_id: number; pack_version_id: number; split?: "dev" | "held";
  selected_candidate_ids?: number[]; focus?: ("accuracy" | "cost" | "latency")[]; initial_goal?: string };
type ChatPending =
  | { kind: "goal"; goal: { focus?: string[]; text?: string; priority?: string | null; reference_candidates?: string[] } }
  | { kind: "plan"; hash: string; summary: { candidates: number[]; n_tasks: number; reps: number; trials: number; reason: string; split?: "dev" | "held" } }
  | { kind: "draft"; experiment_id: number }
  | { kind: "blocked"; error: { code: string } };
export type ChatTurn = { thread_id: string; pending: ChatPending | null };

export const startChat = ({ initial_goal: _initialGoal, ...context }: ChatContext, text: string, request_id?: string) =>
  call<ChatTurn>("/api/chat/threads", "POST", { ...context, text, request_id });
export const startChatFromResult = (threadId: string, handoffId: string) =>
  call<ChatTurn>("/api/chat/threads/from-result", "POST", { thread_id: threadId, handoff_id: handoffId });
export const answerChat = (threadId: string, kind: "goal" | "plan", action: "approve" | "reject", approvalHash?: string) =>
  call<ChatTurn>(`/api/chat/threads/${threadId}/answers`, "POST", { kind, action, approval_hash: approvalHash });

export type ResultAnswer = { message: string } | {
  experiment_id: number;
  analysis_id: number;
  comparison_completed_at_kst?: string | null;
  report_ids: number[];
  report_only?: boolean;
  diagnostic_only?: boolean;
  restricted_result?: boolean;
  verdict_explanations?: { candidate: string; verdict: string; headline: string; summary: string; facts: string[]; reason: string }[];
  improvement_offer?: boolean;
  practice_insight?: boolean;
  focused?: boolean;
  summary?: boolean;
  verdict: string | null;
  metrics: string[];
  notes: string[];
  trials: {
    trial_id: number; task_id: number; label: string; success: boolean;
    first_fail_type: string | null; outcome_reason?: string | null; cost_krw: string | null; tool_sec: string | null; cited: boolean;
    steps: { seq: number; kind: string; name: string | null; seconds: string; failed: boolean; error_code?: string | null }[];
  }[];
};

export const askResult = (id: number, text: string) =>
  call<ResultAnswer>(`/api/chat/experiments/${id}/questions`, "POST", { text });

export type ResultPrepHandoff = {
  id: string; experiment_id: number; request: string; goal: string | null;
  priority: string | null; candidates: string[]; aspects: string[];
};

export type SlotBotDraftPreferences = {
  goal?: string;
  candidate_count?: 1 | 2;
  metrics?: ("success_rate" | "cost_per_success" | "latency_p50")[];
};

type SlotBotSection =
  | { kind: "experiments"; available: boolean; data?: { experiments: { experiment_id: number; status: string; created_at: string }[]; limit: number; locked_count?: number } }
  | { kind: "result"; available: boolean; data?: ResultAnswer }
  | { kind: "status"; available: boolean; data?: StatusResponse }
  | { kind: "prep"; handed_off: boolean; handoff?: ResultPrepHandoff; draft?: SlotBotDraftPreferences }
  | { kind: "guide"; available: boolean; data?: { found: boolean; answer?: string; table?: { headers: string[]; rows: string[][]; note?: string }; generation_status?: "generated" | "extractive" | "insufficient"; answer_citations?: { heading: string; path: string; document_version: string; content_sha256: string; quote: string }[]; lines: string[]; citations: { heading: string; path: string; document_version: string; content_sha256: string }[] } };

export type SlotBotAnswer = {
  thread_id: string;
  sections: SlotBotSection[];
  message: string;
  next_action: { label: string; href: string } | null;
};

export const askSlotBot = (text: string, thread_id: string | null, experiment_id?: number, request_id?: string) =>
  call<SlotBotAnswer>("/api/chat/ask", "POST", { text, thread_id, experiment_id, request_id });


// The server owns authorization and redacts expired or inaccessible result references.
export type SlotBotHistoryMessage = {
  chat_message_id: number;
  role: "user" | "assistant" | "function";
  content: string | null;
  redacted?: boolean;
};
export type SlotBotConversation = {
  conversation_id: string; last_message_at: string; message_count: number; title: string; cursor: number;
};
export const listSlotBotConversations = (before?: number) =>
  call<{ conversations: SlotBotConversation[]; next_before: number | null }>(
    `/api/chat/history?slotbot_only=true&limit=20${before ? `&before=${before}` : ""}`, "GET", undefined, "no-store"
  );
export const renameSlotBotConversation = (threadId: string, title: string) =>
  call<{ conversation_id: string; title: string }>(`/api/chat/history/${encodeURIComponent(threadId)}`, "PATCH", { title });
export const deleteSlotBotConversation = (threadId: string) =>
  call<{ conversation_id: string; deleted: boolean }>(`/api/chat/history/${encodeURIComponent(threadId)}`, "DELETE");
export const getSlotBotHistory = (threadId: string, before?: number) =>
  call<{ conversation_id: string; messages: SlotBotHistoryMessage[] }>(
    `/api/chat/history/${encodeURIComponent(threadId)}?limit=200${before ? `&before=${before}` : ""}`, "GET", undefined, "no-store"
  );
