import { expect, test } from "@playwright/test";
import { answerDemoQuestion } from "../src/features/slotagent/mocks/demo-answer";
import { defaultDesign, sampleAgent, type DemoComparison } from "../src/features/slotagent/mocks/demo";
import { explainVerdict } from "../src/features/slotagent/mocks/example-verdict";

const result = (candidates: DemoComparison["candidates"], preference: string): DemoComparison => ({
  id: "example", agent: sampleAgent, candidates, preference, targets: [], dailyCalls: 300, date: "", design: defaultDesign,
});
const question = "최종판정을 어떤 근거로 내렸어?";

for (const [name, comparison, evidence] of [
  ["cost/both", result(["C", "A"], "cost"), ["−1.2 ~ +40.2%p", "91/92 (98.9%)", "2.7%", "32.1% 절감"]],
  ["cost/C", result(["C"], "cost"), ["0.0 ~ +37.0%p", "91/92 (98.9%)", "32.1% 절감"]],
  ["cost/A", result(["A"], "cost"), ["−23.3 ~ +12.5%p", "72/92 (78.3%)", "13.5%", "67.9% 절감"]],
  ["speed", result(["C"], "speed"), ["답변 시간 차이의 95% 신뢰구간이 예시 기록에 없어"]],
  ["performance", result(["C"], "none"), ["성능 우월성을 확정할 수 없습니다"]],
] as const) {
  test(`example grounded verdict: ${name}`, () => {
    const answer = answerDemoQuestion(question, comparison);
    expect(answer).toContain(`종합 판정: ${explainVerdict(comparison).verdict}`);
    for (const value of evidence) expect(answer).toContain(value);
    expect(answer).toContain("금지 행동: 별도 관측값");
    expect(answer).toContain("평균 호출 비용:");
    expect(answer).toContain("최종 근거:");
    expect(answer.indexOf("최종 근거:")).toBeGreaterThan(answer.indexOf("금지 행동:"));
    expect(answer).not.toContain("기각:");
  });
}

test("explicit generic and out-of-scope questions do not invent a verdict", () => {
  const comparison = result(["C"], "cost");
  expect(answerDemoQuestion("판정 4가지 설명해 줘", comparison)).toContain("기각:");
  expect(answerDemoQuestion(question, null)).toContain("현재 표시된 비교 결과가 없습니다");
  expect(answerDemoQuestion("A 후보는 왜 기각됐어?", comparison)).toContain("포함되지 않았습니다");
  expect(answerDemoQuestion("C 후보는 왜 기각됐어?", comparison)).toContain("필요한 것만: 조건부 채택");
  expect(answerDemoQuestion("실험 77번의 최종판정 근거는?", comparison)).toContain("해당 실제 실험의 결과 화면");
  expect(answerDemoQuestion("B 후보 판정 근거", comparison)).toContain("비교 기준");
  expect(answerDemoQuestion("월 예상 비용은?", comparison)).toContain("19,350원");
  const monthly = answerDemoQuestion("월 3,000회·10,000회 비용 알려줘", result(["C", "A"], "cost"));
  expect(monthly).toContain("월 3,000회 기준: 지금 쓰는 도구 6,450원, 필요한 것만 4,380원, 직접 만든 도구 2,070원");
  expect(monthly).toContain("월 10,000회 기준: 지금 쓰는 도구 21,500원, 필요한 것만 14,600원, 직접 만든 도구 6,900원");
});
