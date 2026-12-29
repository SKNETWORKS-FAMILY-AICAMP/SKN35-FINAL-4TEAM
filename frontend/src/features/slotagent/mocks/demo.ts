// View-only fixtures. These are not API payloads or production measurements.
export type ToolAccess = { name: string; access: "read" | "write" | "unknown" };
export type DemoAgent = { id: string; name: string; job: string; model: string; method: "example" | "api" | "file" | "runner"; tools: string[]; discovery: "example" | "configured" | "pending"; prompt?: string; provider?: string; temperature?: number; toolAccess?: ToolAccess[]; writeMode?: "mock" | "exclude" | "runner"; connectionUrl?: string; dryRun?: boolean; serverVersionId?: number; serverAgentId?: number; serverSlots?: { id: number; name: string }[] };
export type TrialDesign = { tasks: number; repeats: number; budget: number };
export const defaultDesign: TrialDesign = { tasks: 46, repeats: 2, budget: 1000 };
export type CandidateId = "B" | "C" | "A";
export type DemoComparison = { id: string; agent: DemoAgent; candidates: CandidateId[]; preference: string; targets: string[]; date: string; /** 완료 시각(ISO). 보관 기한 계산용. 예전 기록에는 없다 */ doneAt?: string; dailyCalls: number; design?: TrialDesign };
export const sampleAgent: DemoAgent = { id: "sample", name: "우리 팀 GitHub 도우미", job: "배포 상태와 이슈, PR을 찾아 팀에 알려 줍니다.", model: "GPT-4.1 mini", method: "example", tools: ["GitHub", "Slack"], discovery: "example", prompt: "도구로 확인한 사실만 답해 주십시오. 메시지를 보내기 전에는 사용자에게 확인해 주십시오.", provider: "GPT", temperature: 0, toolAccess: [{ name: "GitHub", access: "read" }, { name: "Slack", access: "write" }], writeMode: "mock" };
export const candidates = {
  B: { name: "지금 쓰는 도구", size: 26, description: "지금 설정 그대로입니다. 다른 후보가 이것보다 나은지 봅니다.", correct: 76, total: 92, perRun: 2.15, seconds: 1.9, assertions: 16, label: "비교 기준" },
  C: { name: "필요한 것만", size: 8, description: "자주 쓰는 8개만 남겨, 에이전트가 도구를 고를 때 덜 헷갈립니다.", correct: 91, total: 92, perRun: 1.46, seconds: 1.8, assertions: 1, label: "조건부 채택" },
  A: { name: "직접 만든 도구", size: 1, description: "팀이 자주 하는 조회를 도구 하나로 묶었습니다.", correct: 72, total: 92, perRun: 0.69, seconds: 1.7, assertions: 20, label: "판단 보류" },
} satisfies Record<CandidateId, { name: string; size: number; description: string; correct: number; total: number; perRun: number; seconds: number; assertions: number; label: string }>;
export const steps = ["에이전트 고르기", "비교 만들기", "기준·예산 정하기", "시험하기", "결과 보기"];
export const percent = (id: CandidateId) => `${(candidates[id].correct / candidates[id].total * 100).toFixed(1)}%`;
export const won = (n: number) => `${Math.round(n).toLocaleString("ko-KR")}원`;
export function bestCandidate(ids: CandidateId[]): CandidateId { return ids.includes("C") ? "C" : "A"; }
