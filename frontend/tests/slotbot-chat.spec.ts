import { expect, test } from "@playwright/test";
import example from "../../contracts/examples/grading_analysis_report.json";

test("SlotBot keeps the same thread for follow-ups and hands off to approved preparation", async ({ page }) => {
  const { kind: _kind, ...report } = example.report_content[0];
  const thread = "0123456789abcdef0123456789abcdef";
  const questions: { text: string; thread_id: string | null; experiment_id: number; request_id: string }[] = [];
  const prepThread = "fedcba9876543210fedcba9876543210";
  const handoffId = "11111111111111111111111111111111";
  const approvals: string[] = [];
  const history: { chat_message_id: number; role: "user" | "assistant"; content: string }[] = [];
  let historyRequests = 0;
  let summaryRequests = 0;
  await page.route("**/api/chat/experiments/7/summary", (route) => {
    expect(route.request().method()).toBe("GET");
    summaryRequests++;
    return route.fulfill({ json: { status: "ready", analysis_id: 11, message: "저장된 최종 분석 결과를 요약했어요.",
      lines: ["종합 판정: 판단 보류", "후보 B · 성공률 차이 -2%p"], notes: ["통계적 확정 근거 부족"] } });
  });
  await page.route("**/api/auth/options", (route) => route.fulfill({ json: { providers: [], consent_version: null } }));
  await page.route("**/api/experiments/7/status", (route) => route.fulfill({ json: {
    status: "done", trials: { pending: 0, running: 0, finished: 3, error: 0, cancelled: 0 },
    trials_total: 3, cost_krw: 0,
  } }));
  await page.route("**/api/experiments/7/comparison-summary", (route) =>
    route.fulfill({ json: { kind: "standard", summary: null } }));
  await page.route("**/api/experiments/7/results?final=true", (route) =>
    route.fulfill({ json: { reports: [{ report_id: 20 }, { report_id: 21 }], primary_report_id: 21, comparisons: [] } }));
  await page.route("**/api/reports/21/pdf", (route) => route.fulfill({
    contentType: "application/pdf", body: "%PDF-1.4\n%%EOF",
  }));
  await page.route("**/api/reports/21", (route) => route.fulfill({ json: {
    experiment_id: 7, report_id: 21, content: report,
  } }));
  await page.route(`**/api/chat/history/${thread}?limit=200`, (route) => {
    expect(route.request().method()).toBe("GET");
    historyRequests++;
    return route.fulfill({ json: { conversation_id: thread, messages: history } });
  });
  await page.route("**/api/chat/ask", async (route) => {
    const question = route.request().postDataJSON();
    questions.push(question);
    if (question.text.includes("최근 실험 목록")) {
      return route.fulfill({ json: { thread_id: thread, message: "", next_action: null, sections: [{
        kind: "experiments", available: true, data: { limit: 10, experiments: [
          { experiment_id: 7, status: "done", created_at: "2026-12-24T00:00:00Z" },
        ] },
      }] } });
    }
    if (question.text.includes("다음 실험")) {
      return route.fulfill({ json: { thread_id: thread, message: "", next_action: null, sections: [{
        kind: "prep", handed_off: true, handoff: { id: handoffId, experiment_id: 7,
          request: question.text, goal: "비용을 줄이고 성공률 유지", priority: "success_rate", candidates: ["B"], aspects: ["success_rate"] },
      }] } });
    }
    if (question.text.includes("PDF")) {
      const answer = { thread_id: thread, message: "", next_action: null, sections: [{
        kind: "result", available: true, data: { experiment_id: 7, analysis_id: 11,
          report_ids: [21], report_only: true, verdict: "판단 보류", metrics: [], notes: [], trials: [] },
      }] };
      history.push(
        { chat_message_id: history.length + 1, role: "user", content: question.text },
        { chat_message_id: history.length + 2, role: "assistant", content: JSON.stringify(answer) },
      );
      return route.fulfill({ json: answer });
    }
    const metrics = question.thread_id ? ["후보 B · 판단 보류"] :
      ["후보 B · 성공 1건당 풀이 비용 4원", "후보 B · 신뢰구간에 0 포함", "실패 시행 #44"];
    const answer = {
      thread_id: thread, message: "", next_action: null,
      sections: [{
        kind: "result", available: true, data: {
          experiment_id: 7, analysis_id: 11, report_ids: [21], verdict: "판단 보류",
          metrics, notes: [], trials: [],
        },
      }],
    };
    history.push(
      { chat_message_id: history.length + 1, role: "user", content: question.text },
      { chat_message_id: history.length + 2, role: "assistant", content: JSON.stringify(answer) },
    );
    await route.fulfill({ json: answer });
  });
  await page.route("**/api/chat/threads/from-result", (route) => {
    expect(route.request().postDataJSON()).toEqual({ thread_id: thread, handoff_id: handoffId });
    return route.fulfill({ json: { thread_id: prepThread, pending: { kind: "goal", goal: {
      text: "비용을 줄이고 성공률 유지", focus: ["accuracy", "cost"], priority: "accuracy",
    } } } });
  });
  await page.route(`**/api/chat/threads/${prepThread}/answers`, (route) => {
    const body = route.request().postDataJSON();
    approvals.push(body.kind);
    if (body.kind === "goal") return route.fulfill({ json: { thread_id: prepThread, pending: { kind: "plan", hash: "plan-hash",
      summary: { candidates: [1, 2], n_tasks: 4, reps: 3, trials: 24, reason: "성공률 우선" } } } });
    expect(body.approval_hash).toBe("plan-hash");
    return route.fulfill({ json: { thread_id: prepThread, pending: { kind: "draft", experiment_id: 99 } } });
  });
  await page.goto("/?experiment=7");
  const openChat = page.getByRole("button", { name: "SlotBot에게 실험 결과 묻기" });
  expect(summaryRequests).toBe(0);
  await openChat.click();
  const chat = page.getByRole("region", { name: "SlotBot" });
  const autoSummary = chat.getByRole("article", { name: "실험 결과 자동 요약" });
  await expect(autoSummary.getByText("종합 판정: 판단 보류")).toBeVisible();
  expect(summaryRequests).toBeGreaterThanOrEqual(1);
  expect(questions).toHaveLength(0);
  const input = chat.getByRole("textbox");
  const send = chat.getByRole("button", { name: "질문 보내기" });
  const first = "후보 B가 C보다 싼데 왜 보류야? 실패한 문항도 보여줘";
  await input.fill(first);
  await send.click();
  await expect(chat.locator(".slotbot-result-list li").filter({hasText: "후보 B"}).filter({hasText: "성공 1건당 풀이 비용 4원"})).toBeVisible();
  await expect(chat.getByText("실패 시행 #44")).toBeVisible();
  await expect(chat.getByText("출처 · 실험 #7 · 분석 #11 · 리포트 #21")).toHaveCount(0);

  await page.reload();
  await openChat.click();
  await expect(chat.getByText(first, { exact: true })).toBeVisible();
  expect(historyRequests).toBeGreaterThan(0);
  await expect(input).toBeEnabled();
  const followUp = "아까 그 후보는?";
  await input.fill(followUp);
  await send.click();
  await expect(chat.locator(".slotbot-result-list li").filter({hasText: "후보 B"}).filter({hasText: "판단 보류"})).toBeVisible();
  expect(questions).toEqual([
    { text: first, thread_id: null, experiment_id: 7, request_id: expect.stringMatching(/^[a-f0-9]{32}$/) },
    { text: followUp, thread_id: thread, experiment_id: 7, request_id: expect.stringMatching(/^[a-f0-9]{32}$/) },
  ]);
  expect(questions[0].request_id).not.toBe(questions[1].request_id);
  await input.fill("이 실험의 PDF 리포트를 내려받고 싶어");
  await send.click();
  const reportTurn = chat.getByRole("article").filter({ hasText: "기존 PDF 리포트가 준비됐어요" });
  await expect(reportTurn).toBeVisible();
  const downloaded = page.waitForEvent("download");
  await reportTurn.getByRole("link", { name: "리포트 PDF 다운로드" }).click();
  const file = await downloaded;
  expect(file.suggestedFilename()).toBe("slotagent-report-7.pdf");
  expect(await file.failure()).toBeNull();
  await expect(page).toHaveURL(/experiment=7/);
  await expect(reportTurn).toBeVisible();
  await input.fill("그 기준으로 다음 실험을 설계해 줘");
  await send.click();
  await expect(chat.getByText("우선 기준: 성공률")).toBeVisible();
  await expect(chat.getByText("참고 후보: B")).toBeVisible();
  await chat.getByRole("button", { name: "이 기준으로 목표 확인" }).click();
  await expect(chat.getByRole("button", { name: "목표 확인", exact: true })).toBeVisible();
  expect(approvals).toEqual([]);
  await chat.getByRole("button", { name: "목표 확인", exact: true }).click();
  await expect(chat.getByRole("button", { name: "계획 승인 및 초안 저장" })).toBeVisible();
  expect(approvals).toEqual(["goal"]);
  await chat.getByRole("button", { name: "계획 승인 및 초안 저장" }).click();
  await expect(chat.getByText("실험 #99 초안을 저장했어요.")).toBeVisible();
  await expect(chat.getByRole("link", { name: "실험 실행 화면 열기" })).toHaveAttribute("href", "/?experiment=99");
  expect(approvals).toEqual(["goal", "plan"]);
  await input.fill("내가 진행한 최근 실험 목록을 보여줘.");
  await send.click();
  await expect(chat.getByText("내 최근 실험 (최대 10개)")).toBeVisible();
  await expect(chat.getByRole("link", { name: "실험 #7", exact: true })).toHaveAttribute("href", "/?experiment=7");
});
