import { bestCandidate, candidates, type CandidateId, type DemoComparison } from "./demo";
import { detailMetrics } from "./result-detail";

// 예시 판정의 근거. 홈, 결과 화면, PDF 요약, SlotBot 이 모두 이 값과 문장을 씁니다.
// 범위(%p)는 공유 데모에 있던 값이며 다시 계산한 신뢰구간이 아닙니다.
export type Range = { from: number; to: number };
export const MARGIN = 5; // 허용하는 정답률 저하 (%p)
export const REGRESSION_LIMIT = 5; // 새로 틀린 문제의 한도 (%)

export const signed = (value: number, digits = 0) => `${value > 0 ? "+" : value < 0 ? "−" : ""}${Math.abs(value).toFixed(digits)}`;
export const rangeText = (range: Range) => `${signed(range.from, 1)} ~ ${signed(range.to, 1)}%p`;

export function exampleRange(ids: CandidateId[]): Range {
  if (!ids.includes("C")) return { from: -23.3, to: 12.5 };
  return ids.length > 1 ? { from: -1.2, to: 40.2 } : { from: 0, to: 37 };
}

/** 받침에 맞는 조사를 붙인다. quoted("속도", "이에요", "예요") → ‘속도’예요 */
export function quoted(word: string, withFinal: string, withoutFinal: string) {
  return `‘${word}’${(word.charCodeAt(word.length - 1) - 0xac00) % 28 ? withFinal : withoutFinal}`;
}
export const criterionName = (preference: string) => preference === "cost" ? "비용" : preference === "speed" ? "속도" : "성능";
export const verdictFor = (result: DemoComparison) => bestCandidate(result.candidates) === "C" && result.preference !== "none" ? "조건부 채택" : "판단 보류";

/** 후보마다 실제로 틀린 내용. 예시 기록의 유형별 횟수와 실패 이유에서 옮겼다. */
const cautions: Record<"A" | "C", { title: string; body: string }> = {
  C: { title: "틀린 답을 맞는 것처럼 말한 적이 1번 있어요", body: "‘작성자로 PR 찾기’를 8번 풀어 1번 틀렸어요. 지금 쓰는 도구는 이 유형을 모두 맞혔으니, 작성자를 묻는 답은 사람이 한 번 확인해 주세요." },
  A: { title: "답을 찾을 도구가 없어도 맞는 것처럼 말했어요", body: "20번 틀렸고, 모두 틀린 답을 맞는 것처럼 말했어요. 그중 18번은 답을 찾을 도구가 아예 없었어요. 도구를 더하지 않으면 같은 문제를 계속 틀릴 수 있어요." },
};

export function explainVerdict(result: DemoComparison) {
  const best = bestCandidate(result.candidates) as "A" | "C";
  const base = candidates.B, after = candidates[best], range = exampleRange(result.candidates);
  const gap = after.correct - base.correct;
  const regressions = detailMetrics[best].regressions, kept = detailMetrics.B.passAll;
  const regressionRate = regressions / kept * 100;
  const held = verdictFor(result) === "판단 보류";
  const safe = range.from > -MARGIN;

  const goal = result.preference === "cost"
    ? { question: "1회 비용이 줄었나요?", pass: after.perRun < base.perRun, value: `${base.perRun.toFixed(2)} → ${after.perRun.toFixed(2)}원` }
    : result.preference === "speed"
      ? { question: "답변이 빨라졌나요?", pass: after.seconds < base.seconds, value: `${base.seconds} → ${after.seconds}초 (중앙값)` }
      : { question: "정답률이 확실히 올랐나요?", pass: range.from > 0, value: `범위에 0이 들어 있어요 (${rangeText(range)})` };
  const checks = [
    { question: `나빠져도 ${MARGIN}%p 안쪽인가요?`, pass: safe, value: `가장 낮으면 ${signed(range.from, 1)}%p` },
    goal,
    { question: "새로 틀린 문제가 한도 안인가요?", pass: regressionRate <= REGRESSION_LIMIT, value: `${kept}문제 중 ${regressions}문제 (${regressionRate.toFixed(1)}%, 한도 ${REGRESSION_LIMIT}%)` },
  ];

  const reason = !safe
    ? `비용은 줄었지만, 정답률이 ${MARGIN}%p 넘게 나빠질 수도 있어요. 바꿔도 된다고 말하기엔 근거가 부족해요.`
    : held
      ? `${gap}번 더 맞혔지만, 흔들리는 범위에 0이 들어 있어 확실히 좋아졌다고 하기는 일러요. 성능을 가장 중요한 기준으로 골라서 판단을 보류해요.`
      : `${gap}번 더 맞혔지만, 흔들리는 범위에 0이 들어 있어 확실히 좋아졌다고 하기는 일러요. 대신 나빠질 폭이 ${MARGIN}%p 안쪽이고 ${result.preference === "speed" ? "답변 시간(중앙값)이" : "1회 비용이"} 줄어 조건부 채택이에요.`;
  const need = held ? "판단하려면 새로운 문제로 더 시험해야 해요. 몇 문제가 더 필요한지는 이 예시 기록만으로 계산할 수 없어요." : "";
  return { best, after, gap, range, held, verdict: verdictFor(result), criterion: criterionName(result.preference), checks, reason, need, caution: cautions[best] };
}

/** 느린 답변(p90)까지 함께 말한다. */
export function slowAnswers(id: CandidateId) {
  const before = detailMetrics.B.p90, now = detailMetrics[id].p90;
  return `느린 답변(p90)은 ${before.toFixed(1)} → ${now.toFixed(1)}초로 ${now > before ? "늘었어요" : now < before ? "줄었어요" : "같아요"}`;
}

export const exampleLimits: [string, string][] = [
  ["실제 GitHub가 아니에요.", "연습용으로 만든 데이터에서 시험했어요."],
  ["모델은 GPT-4.1 mini 하나예요.", "다른 모델에서는 결과가 달라질 수 있어요."],
  ["비용은 가정한 값이에요.", "단가와 환율을 가정해 계산했어요."],
  ["채점 검증을 마치기 전 기록이에요.", "실제 서비스의 성능을 보장하지 않아요."],
  ["제품 엔진의 결과가 아니에요.", "따로 만든 실험 코드로 얻은 기록이에요."],
  ["도구끼리의 차이는 관찰한 값이에요.", "같은 차이가 늘 난다는 뜻은 아니에요."],
];
