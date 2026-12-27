import type { SlotBotDraftPreferences } from "./api";

const KEY = "slotbot.setup.draft";
const MAX_AGE = 30 * 60 * 1000;
export const draftMetricLabels = { success_rate: "성공률", cost_per_success: "비용", latency_p50: "지연시간" } as const;

// Validate even browser-local data. It carries preferences only, never IDs,
// credentials, permissions, policy choices, budgets or approval state.
export function validateSlotBotDraft(value: unknown): SlotBotDraftPreferences | null {
  if (!value || typeof value !== "object") return null;
  const raw = value as Record<string, unknown>;
  const draft: SlotBotDraftPreferences = {};
  if (typeof raw.goal === "string" && raw.goal.trim() && raw.goal.length <= 200) draft.goal = raw.goal;
  if (raw.candidate_count === 1 || raw.candidate_count === 2) draft.candidate_count = raw.candidate_count;
  if (Array.isArray(raw.metrics)) draft.metrics = [...new Set(raw.metrics.filter((m): m is keyof typeof draftMetricLabels =>
    typeof m === "string" && Object.prototype.hasOwnProperty.call(draftMetricLabels, m)))];
  return draft.goal || draft.candidate_count || draft.metrics?.length ? draft : null;
}

export function saveSlotBotDraft(owner: string, value: unknown): boolean {
  const draft = validateSlotBotDraft(value);
  if (!draft) return false;
  try { sessionStorage.setItem(KEY, JSON.stringify({ owner, draft, created: Date.now() })); return true; }
  catch { return false; }
}

export function readSlotBotDraft(owner: string): SlotBotDraftPreferences | null {
  try {
    const raw = JSON.parse(sessionStorage.getItem(KEY) ?? "null");
    if (!raw || raw.owner !== owner || typeof raw.created !== "number" ||
      Date.now() - raw.created > MAX_AGE || raw.created > Date.now()) return null;
    return validateSlotBotDraft(raw.draft);
  } catch { return null; }
}

export function clearSlotBotDraft(owner: string) {
  try {
    if (JSON.parse(sessionStorage.getItem(KEY) ?? "null")?.owner === owner) sessionStorage.removeItem(KEY);
  } catch { /* Storage is optional. */ }
}
