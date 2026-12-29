import { expect, test } from "@playwright/test";
import example from "../../contracts/examples/grading_analysis_report.json";

test("no automatic summary, practice analysis and two separate improvement approvals", async ({ page }) => {
  const { kind: _kind, ...report } = example.report_content[0];
  const thread = "0123456789abcdef0123456789abcdef";
  const questions: { text: string; thread_id: string | null; experiment_id: number }[] = [];
  let draftCalls = 0;
  let registrations = 0;
  let executions = 0;
  const register = { label: "B-describe", name: "B 개선", component_spec: { schema_version: 1 }, idempotency_key: "k" };
  await page.route("**/api/auth/options", route => route.fulfill({ json: { providers: [], consent_version: null } }));
  await page.route("**/api/experiments/7/status", route => route.fulfill({ json: {
    status: "done", trials: { pending: 0, running: 0, finished: 3, error: 0, cancelled: 0 }, trials_total: 3, cost_krw: 0,
  } }));
  await page.route("**/api/experiments/7/comparison-summary", route => route.fulfill({ json: { kind: "standard", summary: null } }));
  await page.route("**/api/experiments/7/results?final=true", route => route.fulfill({ json: { reports: [{ report_id: 21 }], primary_report_id: 21, comparisons: [] } }));
  await page.route("**/api/reports/21", route => route.fulfill({ json: { experiment_id: 7, report_id: 21, content: report } }));
  await page.route("**/api/chat/experiments/7/summary", route => route.fulfill({ json: { status: "ready", analysis_id: 11,
    message: "저장된 최종 분석 결과를 요약했어요.", lines: ["종합 판정: 판단 보류"], notes: [] } }));
  await page.route("**/api/chat/ask", route => {
    const q = route.request().postDataJSON(); questions.push(q);
    const offer = q.text.includes("개선");
    return route.fulfill({ json: { thread_id: thread, message: "", next_action: null, sections: [{ kind: "result", available: true,
      data: { experiment_id: 7, analysis_id: 11, report_ids: [], verdict: null, diagnostic_only: true, focused: true,
        practice_insight: true, improvement_offer: offer, metrics: ["연습 문항 28개 중 7개에서 결과가 엇갈렸어요."],
        notes: ["관찰이며 판정에 쓰이지 않습니다."], trials: [] } }] } });
  });
  await page.route("**/api/experiments/7/drafts", route => {
    expect(route.request().method()).toBe("POST"); draftCalls++;
    return route.fulfill({ json: { status: draftCalls === 1 ? "running" : "done", slot_id: 31, agent_version_id: 130,
      drafts: draftCalls === 1 ? [] : [{ label: "B", method: "describe", status: "draft", changes: [{ tool: "get_logs", before: "로그", after: "오류 로그 찾기" }], shown: [], check: [], register }] } });
  });
  await page.route("**/api/slots/31/candidates", route => {
    expect(route.request().method()).toBe("POST"); expect(route.request().postDataJSON()).toEqual(register); registrations++;
    return route.fulfill({ json: { candidate_id: 9 } });
  });
  await page.route("**/api/experiments/*/run-approved", route => { executions++; return route.fulfill({ status: 500 }); });

  await page.goto("/?experiment=7");
  await page.getByRole("button", { name: "SlotBot에게 묻기", exact: true }).click();
  const chat = page.getByRole("region", { name: "SlotBot" });
  await expect(chat.getByLabel("추천 질문")).toBeVisible();
  await expect(chat.getByRole("article", { name: "실험 결과 자동 요약" })).toHaveCount(0);
  expect(questions).toHaveLength(0);
  const input = chat.getByRole("textbox");
  const send = chat.getByRole("button", { name: "질문 보내기" });
  await input.fill("후보 B의 문제점은 뭐야?"); await send.click();
  await expect(chat.getByText("관찰이며 판정에 쓰이지 않습니다.")).toBeVisible();
  expect(draftCalls).toBe(0);
  await input.fill("그럼 개선해 줘"); await send.click();
  const approval = chat.getByRole("button", { name: "비용에 동의하고 개선 초안 생성" });
  await expect(approval).toBeVisible();
  expect(questions[1].thread_id).toBe(thread);
  expect(draftCalls).toBe(0); expect(registrations).toBe(0);
  await approval.click();
  await expect(chat.getByText("오류 로그 찾기")).toBeVisible();
  expect(draftCalls).toBe(2); expect(registrations).toBe(0);
  await chat.getByRole("button", { name: "확인했고 후보로 등록" }).click();
  await expect(chat.getByText("후보로 등록했습니다.")).toBeVisible();
  expect(registrations).toBe(1); expect(executions).toBe(0);
  await expect(chat.getByRole("link", { name: "고친 후보로 다시 비교하기" })).toHaveAttribute("href", "/?view=test&version=130&slot=31");
});
