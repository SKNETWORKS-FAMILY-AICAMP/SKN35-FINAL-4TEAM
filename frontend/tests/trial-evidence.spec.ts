import { expect, test } from "@playwright/test";
import reports from "../../contracts/examples/grading_analysis_report.json";
import api from "../../contracts/examples/api_and_jobs.json";

// 서버가 주는 세 모양: 정답 포함(내부 dev) · 개수만(로그인 dev) · 조건 없음(held)
const [full, counts, held] = api["api.trial_explain_response"];
const undecided = { ...held, grade: { ...held.grade, result_class: "ask_or_giveup", judge_status: "undecidable" } };
const notSubmitted = { ...held, grade: { ...held.grade, result_class: "ask_or_giveup", fail_tags: ["submission_missing"] } };
const cancelled = { ...held, grade: null, ending: { ...held.ending, status: "cancelled", run_outcome: null } };
const cut = { ...full, tools: full.tools!.map((tool) => ({ ...tool, result: "😀가", result_chars: 3 })),
  suspects: { source: "llm", model: "gpt-6.2-sol", items: [{ span_seq: 2, reason: "조회 결과가 비어 있어요.", certain: false },
    { span_seq: 3, reason: "정한 횟수를 넘겼어요.", certain: true }] } };

test("shows only what the server allows for each failed trial", async ({ page }) => {
  const { kind: _kind, ...report } = reports.report_content[0];
  const asked: string[] = [];
  await page.route("**/api/auth/options", (route) => route.fulfill({ json: { providers: [], consent_version: null } })); // 로그인 없이 쓰는 환경으로
  await page.route("**/api/experiments/91/**", (route) => {
    const url = new URL(route.request().url());
    const trial = url.pathname.match(/trials\/(\d+)\/explain$/)?.[1];
    if (trial) {
      asked.push(url.pathname + url.search);
      if (trial === "4") return route.fulfill({ status: 404, json: { code: "not_found", message: "시행이 없습니다." } });
      return route.fulfill({ json: { 1: full, 2: counts, 3: held, 5: undecided, 6: notSubmitted, 7: cancelled, 8: cut }[trial] });
    }
    if (url.pathname.endsWith("/comparison-summary")) return route.fulfill({ json: { kind: "standard", summary: null } });
    if (url.pathname.endsWith("/status")) return route.fulfill({ json: {
      status: "done", trials: { pending: 0, running: 0, finished: 8, error: 0, cancelled: 0 }, trials_total: 8, cost_krw: 0 } });
    return route.fulfill({ json: { analysis_id: 7, reports: [{ report_id: 80 }, { report_id: 81 }], primary_report_id: 81, comparisons: [] } });
  });
  await page.route("**/api/reports/81", (route) => route.fulfill({ json: {
    experiment_id: 91, report_id: 81,
    content: { ...report, evidence: [{ comparison_id: 41, text: "비교 근거" },
      ...[1, 2, 3, 4, 5, 6, 7, 8].map((trial_id) => ({ trial_id, text: `B · 유형${trial_id} · 첫 실패 유형: final_answer` }))] },
  } }));

  await page.goto("/?experiment=91");
  await page.getByRole("tab", { name: "문제별 기록" }).click(); // 시행 근거는 결과 화면의 '문제별 기록' 탭에 있다
  const open = async (id: number) => {
    const button = page.getByRole("button", { name: new RegExp(`^시행 ${id} 근거`) });
    await button.click();
    return page.getByRole("listitem").filter({ has: button });
  };

  const first = await open(1);
  await expect(first).toContainText("마지막 답이 기준을 통과하지 못했습니다");
  await expect(first).toContainText("찾은 값 2");
  await expect(first).not.toContainText("먼저 확인해 볼 곳");   // 아직 만들지 않은 풀이
  await first.getByText("제출한 답과 도구 기록 보기").click();
  await expect(first).toContainText("list_issues");

  const second = await open(2);
  await expect(second).toContainText("답에 담을 정보 (필수) · 통과 0 · 실패 1 · 판정 보류 0");
  await expect(second).not.toContainText("찾은 값");
  await expect(second).not.toContainText("제출한 답과 도구 기록");

  const third = await open(3);
  await expect(third).toContainText("확인용 문항이라 조건별 결과는 보여 주지 않습니다");
  await expect(third).toContainText("마지막 답이 기준을 통과하지 못했습니다");

  await expect((await open(4)).getByRole("alert")).toHaveText("시행이 없습니다.");
  expect(asked[0]).toBe("/api/experiments/91/trials/1/explain?analysis_id=7");   // 리포트와 같은 채점 결과

  // 판정 보류와 미제출은 first_fail_type 이 final_answer 여도 오답이라고 하지 않음
  const fifth = await open(5);
  await expect(fifth).toContainText("통과했는지 확정하지 못했습니다");
  await expect(fifth).not.toContainText("기준을 통과하지 못했습니다");
  const sixth = await open(6);
  await expect(sixth.getByText("답을 제출하지 않았습니다")).toHaveCount(1);
  await expect(sixth).not.toContainText("기준을 통과하지 못했습니다");

  const seventh = await open(7);
  await expect(seventh).toContainText("보여 줄 채점 결과가 없습니다");
  await expect(seventh).toContainText("취소되었습니다");

  const eighth = await open(8);
  await eighth.getByText("제출한 답과 도구 기록 보기").click();
  await expect(eighth).toContainText("전체 3자 중 일부");
  // 확인된 위반과 AI 가 고른 추정을 나눠 보여 줌
  await expect(eighth.locator("h4", { hasText: "규칙을 어긴 곳" }).locator("+ ul")).toHaveText("최종 답 (기록 3): 정한 횟수를 넘겼어요.");
  await expect(eighth).toContainText("AI가 기록을 보고 고른 곳입니다. 실제 원인과 다를 수 있습니다.");
  await expect(eighth).toContainText("list_issues (기록 2): 조회 결과가 비어 있어요.");
  expect(asked).toHaveLength(8);
});
