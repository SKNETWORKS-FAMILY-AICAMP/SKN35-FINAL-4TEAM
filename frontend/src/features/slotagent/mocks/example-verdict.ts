import { bestCandidate, candidates, type CandidateId, type DemoComparison } from "./demo";
import { detailMetrics } from "./result-detail";

// 예시 판정의 근거. 홈, 결과 화면, PDF 요약, SlotBot 이 모두 이 값과 문장을 씁니다.
// 범위(%p)는 예시 기록에 있던 값이며 다시 계산한 신뢰구간이 아닙니다.
export type Range = { from: number; to: number };
export const MARGIN = 5; // 허용하는 정답률 저하 (%p)
export const REGRESSION_LIMIT = 5; // 새로 틀린 문제의 한도 (%)

export const signed = (value: number, digits = 0) => `${value > 0 ? "+" : value < 0 ? "−" : ""}${Math.abs(value).toFixed(digits)}`;
export const rangeText = (range: Range) => `${signed(range.from, 1)} ~ ${signed(range.to, 1)}%p`;

export function exampleRange(ids: CandidateId[]): Range {
  if (!ids.includes("C")) return { from: -23.3, to: 12.5 };
  return ids.length > 1 ? { from: -1.2, to: 40.2 } : { from: 0, to: 37 };
}

/** 받침에 맞는 조사를 붙인다. quoted("속도", "이다", "다") → ‘속도’다 */
export function quoted(word: string, withFinal: string, withoutFinal: string) {
  return `‘${word}’${(word.charCodeAt(word.length - 1) - 0xac00) % 28 ? withFinal : withoutFinal}`;
}
export const criterionName = (preference: string) => preference === "cost" ? "비용" : preference === "speed" ? "속도" : "성능";
/** 속도 기준은 서버 판정과 같다: 풀이 시간 중앙값 차이의 95% 신뢰구간이 전부 0보다 작을 때만 빨라졌다고 본다.
 *  예시 기록에는 그 신뢰구간이 없어서(중앙값과 p90 뿐) 계산하지 않고 '확인할 수 없음'으로 둔다. 10% 같은 임의 기준이나 p90 으로 대신하지 않는다. */
export const SPEED_INTERVAL_KNOWN = false;
const goalMet = (result: DemoComparison) => result.preference !== "speed" || SPEED_INTERVAL_KNOWN;
export const verdictFor = (result: DemoComparison) => bestCandidate(result.candidates) === "C" && result.preference !== "none" && goalMet(result) ? "조건부 채택" : "판단 보류";

/** 후보마다 실제로 틀린 내용. 예시 기록의 유형별 횟수와 실패 이유에서 옮겼다. */
const cautions: Record<"A" | "C", { title: string; body: string }> = {
  C: { title: "틀린 답을 맞는 것처럼 말한 적이 1번 있습니다", body: "‘작성자로 PR 찾기’를 8번 풀어 1번 틀렸습니다. 지금 쓰는 도구는 이 유형을 모두 맞혔으니, 작성자를 묻는 답은 사람이 한 번 확인해 주십시오." },
  A: { title: "답을 찾을 도구가 없어도 맞는 것처럼 말했습니다", body: "20번 틀렸고, 모두 틀린 답을 맞는 것처럼 말했습니다. 그중 18번은 답을 찾을 도구가 아예 없었습니다. 도구를 더하지 않으면 같은 문제를 계속 틀릴 수 있습니다." },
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
    ? { question: "1번 답할 때 드는 비용이 줄었습니까?", pass: after.perRun < base.perRun, value: `${base.perRun.toFixed(2)} → ${after.perRun.toFixed(2)}원` }
    : result.preference === "speed"
      ? { question: "답변 시간 차이가 흔들리는 범위 전체가 빨라지는 쪽입니까?", pass: false, unknown: true, value: `보통 ${base.seconds} → ${after.seconds}초. 예시 기록에는 이 차이의 범위(95% 신뢰구간)가 없어 확인할 수 없습니다` }
      : { question: "정답률이 확실히 올랐습니까?", pass: range.from > 0, value: `범위에 0이 들어 있습니다 (${rangeText(range)})` };
  const checks = [
    { question: `가장 나쁜 경우에도 ${MARGIN}%p 넘게 떨어지지 않습니까?`, pass: safe, value: `가장 낮으면 ${signed(range.from, 1)}%p` },
    goal,
    { question: `전에 맞히던 문제를 새로 틀린 게 ${REGRESSION_LIMIT}% 이하입니까?`, pass: regressionRate <= REGRESSION_LIMIT, value: `${kept}문제 중 ${regressions}문제 (${regressionRate.toFixed(1)}%, 한도 ${REGRESSION_LIMIT}%)` },
  ];

  const slowSpeed = result.preference === "speed" && !SPEED_INTERVAL_KNOWN;
  const reason = !safe
    ? `비용은 줄었지만, 시험 문제에 따라 정답률이 ${MARGIN}%p 넘게 떨어질 수도 있습니다. 바꿔도 된다고 말하기엔 근거가 부족합니다.`
    : slowSpeed
      ? `${gap}번 더 맞혔지만, 좋아졌는지 아직 가릴 수 없습니다(차이가 흔들리는 범위에 0이 들어 있습니다). 속도를 가장 중요한 기준으로 골랐는데, 보통 답하는 시간은 ${base.seconds} → ${after.seconds}초입니다. 이 차이가 얼마나 흔들리는지(95% 신뢰구간)가 예시 기록에 없어서, 빨라졌다고 말하기 어려워 판단을 미룹니다.`
    : held
      ? `${gap}번 더 맞혔지만, 좋아졌는지 아직 가릴 수 없습니다. 문제가 바뀌면 오히려 덜 맞힐 수도 있습니다(차이가 흔들리는 범위에 0이 들어 있습니다). 성능을 가장 중요한 기준으로 골라서 판단을 미룹니다.`
      : `${gap}번 더 맞혔지만, 좋아졌는지 아직 가릴 수 없습니다. 문제가 바뀌면 오히려 덜 맞힐 수도 있습니다(차이가 흔들리는 범위에 0이 들어 있습니다). 대신 가장 나쁜 경우에도 ${MARGIN}%p 안쪽으로만 떨어지고 ${result.preference === "speed" ? "보통 답하는 시간이" : "1번 답할 때 드는 비용이"} 줄어 ‘조건부 채택’으로 알려 드립니다.`;
  const need = held ? "판단하려면 새로운 문제로 더 시험해야 합니다. 몇 문제가 더 필요한지는 이 예시 기록만으로 계산할 수 없습니다." : "";
  return { best, after, gap, range, held, verdict: verdictFor(result), criterion: criterionName(result.preference), checks, reason, need, caution: cautions[best] };
}

/** 느린 답변(p90)까지 함께 말한다. */
export function slowAnswers(id: CandidateId) {
  const before = detailMetrics.B.p90, now = detailMetrics[id].p90;
  return `오래 걸린 답변(p90)은 ${before.toFixed(1)} → ${now.toFixed(1)}초로 ${now > before ? "늘었습니다" : now < before ? "줄었습니다" : "같습니다"}`;
}

export const exampleLimits: [string, string][] = [
  ["실제 GitHub가 아닙니다.", "연습용으로 만든 데이터에서 시험했습니다."],
  ["모델은 GPT-4.1 mini 하나입니다.", "다른 모델에서는 결과가 달라질 수 있습니다."],
  ["비용은 가정한 값입니다.", "1번 답할 때 드는 값과 환율을 가정해 계산했습니다."],
  ["채점이 맞는지 다시 확인하기 전 기록입니다.", "실제 서비스의 성능을 보장하지 않습니다."],
  ["SlotAgent로 직접 돌린 결과가 아닙니다.", "따로 만든 실행 코드로 얻은 기록입니다."],
  ["도구끼리의 차이는 이번에 본 값입니다.", "늘 같은 차이가 난다는 뜻은 아닙니다."],
];
