import { expect, test } from "@playwright/test";
import example from "../../contracts/examples/grading_analysis_report.json";

test("SlotBot keeps the same thread for a compound question and its follow-up", async ({ page }) => {
  const thread = "0123456789abcdef0123456789abcdef";
  const questions: { text: string; thread_id: string | null; experiment_id: number }[] = [];
  await page.route("**/api/experiments/7/status", (route) => route.fulfill({ json: {
    status: "done", trials: { pending: 0, running: 0, finished: 3, error: 0, cancelled: 0 },
    trials_total: 3, cost_krw: 0,
  } }));
  await page.route("**/api/experiments/7/comparison-summary", (route) =>
    route.fulfill({ json: { kind: "standard", summary: null } }));
  await page.route("**/api/experiments/7/results?final=true", (route) =>
    route.fulfill({ json: { reports: [{ kind: "unified", report_id: 21 }], comparisons: [] } }));
  await page.route("**/api/reports/21", (route) => route.fulfill({ json: {
    experiment_id: 7, report_id: 21, content: example.report_content[0],
  } }));
  await page.route("**/api/chat/ask", async (route) => {
    const question = route.request().postDataJSON();
    questions.push(question);
    const metrics = question.thread_id ? ["후보 B · 판단 보류"] :
      ["후보 B · 성공 1건당 풀이 비용 4원", "후보 B · 신뢰구간에 0 포함", "실패 시행 #44"];
    await route.fulfill({ json: {
      thread_id: thread, message: "", next_action: null,
      sections: [{
        kind: "result", available: true, data: {
          experiment_id: 7, analysis_id: 11, report_ids: [21], verdict: "판단 보류",
          metrics, notes: [], trials: [],
        },
      }],
    } });
  });
  await page.goto("/?experiment=7");
  const openChat = page.getByRole("button", { name: "SlotBot에게 실험 결과 묻기" });
  await openChat.click();
  const chat = page.getByRole("region", { name: "SlotBot" });
  const input = chat.getByRole("textbox");
  const send = chat.getByRole("button", { name: "질문 보내기" });
  const first = "후보 B가 C보다 싼데 왜 보류야? 실패한 문항도 보여줘";
  await input.fill(first);
  await send.click();
  await expect(chat.getByText("후보 B · 성공 1건당 풀이 비용 4원")).toBeVisible();
  await expect(chat.getByText("실패 시행 #44")).toBeVisible();
  await expect(chat.getByText("출처 · 실험 #7 · 분석 #11 · 리포트 #21")).toBeVisible();

  await page.reload();
  await openChat.click();
  const followUp = "아까 그 후보는?";
  await input.fill(followUp);
  await send.click();
  await expect(chat.getByText("후보 B · 판단 보류")).toBeVisible();
  expect(questions).toEqual([
    { text: first, thread_id: null, experiment_id: 7 },
    { text: followUp, thread_id: thread, experiment_id: 7 },
  ]);
});
