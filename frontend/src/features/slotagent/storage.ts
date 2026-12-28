import type { DemoAgent, DemoComparison } from "@/features/slotagent/mocks/demo";
/** preference: 설정 화면에서 고른 '가장 중요한 기준' 기본값. 예전 저장본에는 없다. */
export type SavedDemo = { agents: DemoAgent[]; history: DemoComparison[]; dailyCalls: number; theme: "light" | "dark"; preference?: "cost" | "speed" | "none" };
const key = "slotagent-ui-v1";
export function readDemo(): SavedDemo | null {
  try { return parseDemo(JSON.parse(localStorage.getItem(key) || "null")); } catch { return null; }
}
// eslint-disable-next-line @typescript-eslint/no-explicit-any
function parseDemo(value: any): SavedDemo | null {
  try {
    if (!value || !Array.isArray(value.agents) || !Array.isArray(value.history)) return null;
    const validOptions = (a: DemoAgent) => (a.prompt === undefined || typeof a.prompt === "string") && (a.provider === undefined || typeof a.provider === "string") && (a.temperature === undefined || (typeof a.temperature === "number" && Number.isFinite(a.temperature) && a.temperature >= 0 && a.temperature <= 2)) && (a.toolAccess === undefined || (Array.isArray(a.toolAccess) && a.toolAccess.every((t) => t && typeof t.name === "string" && ["read", "write", "unknown"].includes(t.access)))) && (a.writeMode === undefined || ["mock", "exclude", "runner"].includes(a.writeMode));
    const validAgent = (a: DemoAgent) => a && typeof a.id === "string" && typeof a.name === "string" && typeof a.job === "string" && typeof a.model === "string" && Array.isArray(a.tools) && a.tools.every((t) => typeof t === "string") && ["example", "api", "file", "runner"].includes(a.method) && ["example", "configured", "pending"].includes(a.discovery) && validOptions(a);
    if (!value.agents.every(validAgent) || !value.history.every((h: DemoComparison) => h && typeof h.id === "string" && validAgent(h.agent) && Array.isArray(h.candidates) && h.candidates.length > 0 && h.candidates.every((c) => c === "C" || c === "A") && Array.isArray(h.targets) && typeof h.preference === "string" && typeof h.date === "string" && Number.isInteger(h.dailyCalls) && h.dailyCalls > 0 && (h.design === undefined || (h.design && Number.isInteger(h.design.tasks) && h.design.tasks >= 1 && h.design.tasks <= 200 && Number.isInteger(h.design.repeats) && h.design.repeats >= 1 && h.design.repeats <= 5 && Number.isFinite(h.design.budget) && h.design.budget >= 1 && h.design.budget <= 1000000)))) return null;
    return { agents: value.agents, history: value.history, dailyCalls: Number.isInteger(value.dailyCalls) && value.dailyCalls > 0 && value.dailyCalls <= 100000 ? value.dailyCalls : 300, theme: value.theme === "dark" ? "dark" : "light", ...(["cost", "speed", "none"].includes(value.preference) ? { preference: value.preference } : {}) };
  } catch { return null; }
}
export function saveDemo(value: SavedDemo): boolean {
  try { localStorage.setItem(key, JSON.stringify(value)); return true; } catch { return false; }
}

/** 로그인한 계정의 비교 기록과 브라우저에 둔 에이전트 목록은 계정마다 따로 둔다. 같은 브라우저에서 다른 계정으로 로그인해도 서로의 것이 보이지 않는다.
 *  로그인 전·로그인을 켜지 않은 서버에서는 예전처럼 공용 저장본(slotagent-ui-v1)의 agents·history 를 쓴다. */
type Owned = "agents" | "history";
const ownedKey = (kind: Owned, userId: number) => `slotagent-${kind}-v1:${userId}`;
function readOwned(kind: "agents", userId: number): DemoAgent[];
function readOwned(kind: "history", userId: number): DemoComparison[];
function readOwned(kind: Owned, userId: number): DemoAgent[] | DemoComparison[] {
  try {
    const raw = localStorage.getItem(ownedKey(kind, userId));
    if (raw !== null) {
      // 공용 저장본과 같은 검사를 거친다. 모양이 틀리면 비어 있는 것으로 본다.
      const parsed = JSON.parse(raw);
      if (!Array.isArray(parsed)) return [];
      const checked = parseDemo(kind === "agents" ? { agents: parsed, history: [] } : { agents: [], history: parsed });
      return checked ? checked[kind] : [];
    }
    // 계정별 칸이 생기기 전 공용 저장본에 남은 것은 이 브라우저에서 처음 로그인한 계정이 가져가고, 공용 저장본에서는 지운다.
    const shared = readDemo();
    if (!shared?.[kind].length) return [];
    localStorage.setItem(ownedKey(kind, userId), JSON.stringify(shared[kind]));
    saveDemo({ ...shared, [kind]: [] });
    return shared[kind];
  } catch { return []; }
}
function saveOwned(kind: Owned, userId: number, value: DemoAgent[] | DemoComparison[]): boolean {
  try { localStorage.setItem(ownedKey(kind, userId), JSON.stringify(value)); return true; } catch { return false; }
}
export const readHistory = (userId: number) => readOwned("history", userId);
export const saveHistory = (userId: number, history: DemoComparison[]) => saveOwned("history", userId, history);
export const readAgents = (userId: number) => readOwned("agents", userId);
export const saveAgents = (userId: number, agents: DemoAgent[]) => saveOwned("agents", userId, agents);
