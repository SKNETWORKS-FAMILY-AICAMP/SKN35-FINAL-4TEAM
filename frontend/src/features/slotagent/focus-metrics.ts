import { draftMetricLabels } from "./slotbot-draft";

// 비교를 만들 때 사용자가 중요하게 보겠다고 고른 지표. 판정 방식은 바꾸지 않고, 결과 화면에서 강조만 한다.
export type FocusMetric = keyof typeof draftMetricLabels;

export const FOCUS_OPTIONS: { id: FocusMetric; title: string; note: string; resultMetric: string }[] = [
  { id: "success_rate", title: "성공률", note: "문항을 얼마나 성공적으로 수행하는지 봅니다.", resultMetric: "성공률" },
  { id: "cost_per_success", title: "비용", note: "한 달에 드는 예상 비용을 봅니다.", resultMetric: "예상 월 비용" },
  { id: "latency_p50", title: "응답 시간", note: "답하는 데 걸리는 시간을 봅니다.", resultMetric: "풀이 시간 중앙값" },
];

// SlotBot 에 넘기는 이름
export const FOCUS_AXES = { success_rate: "accuracy", cost_per_success: "cost", latency_p50: "latency" } as const;

const key = (experimentId: number) => `slotagent.focus.${experimentId}`;

// 서버 계약에 중점 지표 칸이 없어서, 이 브라우저에만 비교 번호별로 적어 둔다.
export function saveFocus(experimentId: number, focus: FocusMetric[]) {
  try { localStorage.setItem(key(experimentId), JSON.stringify(focus)); } catch { /* 저장소를 못 써도 비교는 그대로 진행한다 */ }
}

export function readFocus(experimentId: number): FocusMetric[] {
  try {
    const raw = JSON.parse(localStorage.getItem(key(experimentId)) ?? "[]");
    return Array.isArray(raw) ? FOCUS_OPTIONS.map((o) => o.id).filter((id) => raw.includes(id)) : [];
  } catch { return []; }
}
