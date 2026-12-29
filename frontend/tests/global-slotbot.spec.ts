import { expect, test, type Page } from "@playwright/test";

const thread = "0123456789abcdef0123456789abcdef";
const me = (user_id: number) => ({ user_id, name: "Test", email: null, plan: "free", providers: ["google"], comparisons_left: 2, plan_expires_at: null, subscription_krw: null });

async function mockApi(page: Page, getUser: () => number | null, requests: Record<string, unknown>[]) {
  await page.route("**/api/**", async route => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/auth/options") return route.fulfill({ json: { providers: ["google"], consent_version: "draft-2" } });
    if (path === "/api/auth/me") {
      const user = getUser();
      return user == null ? route.fulfill({ status: 401, json: { message: "로그인 필요" } }) : route.fulfill({ json: me(user) });
    }
    if (path === "/api/chat/ask") {
      requests.push(route.request().postDataJSON());
      return route.fulfill({ json: { thread_id: thread, message: "실제 API 응답", next_action: null, sections: [{
        kind: "guide", available: true, data: { found: true, generation_status: "generated",
          answer: "최초 최종 분석 완료 시점부터 **7일 동안 조회**할 수 있어요. `doctor` 예시.", lines: [], citations: [],
          answer_citations: [{ heading: "조회 기간", document_version: "0.2", quote: "7일", path: "manual.md", content_sha256: "test" }]
        }
      }] } });
    }
    if (path.startsWith("/api/chat/history/")) return route.fulfill({ json: { conversation_id: thread, messages: [] } });
    if (path === "/api/agents") return route.fulfill({ json: { agents: [] } });
    return route.fulfill({ status: 404, json: { message: "테스트용 미지원 요청" } });
  });
}


async function selectSavedConversation(page: Page) {
  await page.route("**/api/chat/history?slotbot_only=true&limit=20", route => route.fulfill({ json: {
    conversations: [{ conversation_id: thread, title: "저장된 대화", last_message_at: "2026-12-28T00:00:00Z", message_count: 2, cursor: 1 }], next_before: null,
  } }));
  const widget = page.locator("#global-slotbot");
  await widget.getByRole("button", {name: "대화 기록", exact: true}).click();
  await widget.getByRole("button", {name: /^저장된 대화(?! 대화 관리)/}).click();
}

test("signed-in SlotBot uses the same API on every page and starts a new thread on each open", async ({ page }) => {
  const requests: Record<string, unknown>[] = [];
  await mockApi(page, () => 10, requests);
  for (const [index, path] of ["/", "/?view=agents", "/?view=history", "/?view=test", "/pricing", "/method", "/faq", "/contact", "/live", "/api-diagnostics/compare"].entries()) {
    await page.goto(path);
    const opener = page.getByRole("button", { name: "SlotBot에게 묻기", exact: true });
    await expect(opener).toHaveCount(1);
    await opener.click();
    const widget = page.getByRole("complementary", { name: "SlotBot 채팅" });
    await expect(widget.locator("header b")).toHaveText("SlotBot");
    await expect(widget.locator("header")).not.toContainText("실제 답변");
    await expect(widget.locator("header")).not.toContainText("이용 안내");
    await widget.getByRole("textbox", { name: "SlotBot에게 질문" }).fill("무료 결과는 며칠 볼 수 있어?");
    await widget.getByRole("button", { name: "질문 보내기" }).click();
    await expect(widget).toContainText("7일 동안 조회");
    await expect(widget.locator("strong").filter({hasText: "7일 동안 조회"})).toBeVisible();
    await expect(widget.locator("code").filter({hasText: "doctor"})).toBeVisible();
    await expect(widget).not.toContainText("**7일");
    await expect(widget.getByText("출처 · 조회 기간 · 매뉴얼 v0.2")).toHaveCount(0);
    await expect(widget.getByText("SlotAgent 사용자 매뉴얼 참고 답변 (검토용)")).toHaveCount(0);
    await expect(widget.getByRole("textbox")).toBeFocused();
    expect(requests[index]).toMatchObject({ thread_id: null, text: "무료 결과는 며칠 볼 수 있어?" });
    expect(requests[index]).not.toHaveProperty("experiment_id");
    expect(requests[index].request_id).toMatch(/^[a-f0-9]{32}$/);
    await widget.getByRole("button", { name: "SlotBot 닫기" }).click();
    await expect(widget).toBeHidden();
  }
});

test("experiment threads and account identities are isolated", async ({ page }) => {
  const requests: Record<string, unknown>[] = [];
  let user = 10;
  await mockApi(page, () => user, requests);
  for (const [index, entry] of [{ id: 7, user: 10 }, { id: 8, user: 10 }, { id: 7, user: 10 }, { id: 7, user: 11 }].entries()) {
    user = entry.user;
    await page.goto(`/?experiment=${entry.id}`);
    await page.getByRole("button", { name: "SlotBot에게 묻기", exact: true }).click();
    const widget = page.getByRole("complementary", { name: "SlotBot 채팅" });
    await expect(widget).toContainText(`실험 #${entry.id}`);
    await widget.getByRole("textbox").fill("결과를 설명해 줘");
    await widget.getByRole("button", { name: "질문 보내기" }).click();
    await expect(widget).toContainText("실제 API 응답");
    expect(requests[index]).toMatchObject({ experiment_id: entry.id, thread_id: null });
  }
});

test("guest does not send an authenticated chatbot request", async ({ page }) => {
  const requests: Record<string, unknown>[] = [];
  await mockApi(page, () => null, requests);
  await page.goto("/live");
  await page.getByRole("button", { name: "SlotBot에게 묻기", exact: true }).click();
  const widget = page.getByRole("complementary", { name: "SlotBot 채팅" });
  await expect(widget.getByRole("link", { name: "로그인하기" })).toBeVisible();
  await expect(widget.getByRole("textbox")).toHaveCount(0);
  expect(requests).toHaveLength(0);
});

test("SlotBot is absent from login, signup and account management and opens a fresh thread afterward", async ({ page }) => {
  const requests: Record<string, unknown>[] = [];
  let user: number | null = null;
  await mockApi(page, () => user, requests);
  await page.route("**/api/auth/signup", route => route.fulfill({ json: { provider: "google", name: "Test", email: "test@example.com" } }));
  await page.goto("/login");
  await expect(page.getByRole("button", { name: /Google/ })).toBeVisible();
  await expect(page.locator(".global-slotbot-fab, #global-slotbot")).toHaveCount(0);
  await page.goto("/login?error=consent_required");
  await expect(page.getByRole("heading", { name: "회원가입", exact: true })).toBeVisible();
  await expect(page.locator(".global-slotbot-fab, #global-slotbot")).toHaveCount(0);
  await page.goto("/login?signup=1");
  await expect(page.getByText(/test@example.com/)).toBeVisible();
  await expect(page.locator(".global-slotbot-fab, #global-slotbot")).toHaveCount(0);
  user = 10;
  await page.goto("/pricing");
  await page.locator(".global-slotbot-fab").click();
  const widget = page.locator("#global-slotbot");
  await widget.getByRole("textbox").fill("무료 결과 조회 기간은?");
  await widget.getByRole("button", { name: "질문 보내기" }).click();
  await expect(widget).toContainText("7일 동안 조회");
  await page.goto("/login");
  await expect(page.getByText("Test", { exact: true }).first()).toBeVisible();
  await expect(page.locator(".global-slotbot-fab, #global-slotbot")).toHaveCount(0);
  await page.goto("/?view=account");
  await expect(page.locator(".global-slotbot-fab, #global-slotbot")).toHaveCount(0);
  await page.goto("/method");
  await page.locator(".global-slotbot-fab").click();
  await widget.getByRole("textbox").fill("그 기간은 언제부터야?");
  await widget.getByRole("button", { name: "질문 보내기" }).click();
  await expect(widget).toContainText("7일 동안 조회");
  expect(requests).toHaveLength(2);
  expect(requests[1].thread_id).toBeNull();
});


test("initial suggestions disappear immediately on send; pending question and spinner appear once", async ({ page }, testInfo) => {
  const requests: Record<string, unknown>[] = [];
  await mockApi(page, () => 10, requests);
  let release!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  await page.route("**/api/chat/ask", async route => {
    requests.push(route.request().postDataJSON());
    await gate;
    await route.fulfill({ json: { thread_id: thread, message: "테스트 답변", sections: [], next_action: null } });
  });
  await page.goto("/pricing");
  await page.getByRole("button", { name: "SlotBot에게 묻기", exact: true }).click();
  const widget = page.locator("#global-slotbot");
  const suggestions = widget.getByLabel("추천 질문");
  await expect(suggestions).toBeVisible();
  const greeting = widget.locator(".global-slotbot-greeting");
  await expect(greeting.locator("br")).toHaveCount(1);
  await expect(greeting).toHaveCSS("word-break", "keep-all");
  const suggestionButtons = suggestions.getByRole("button");
  await expect(suggestionButtons).toHaveCount(3);
  await expect(suggestionButtons.first()).toHaveCSS("background-color", "rgb(255, 255, 255)");
  await expect(suggestionButtons.first()).toHaveCSS("font-size", "13px");
  await expect(suggestionButtons.first()).toHaveCSS("word-break", "keep-all");
  expect(await suggestions.evaluate(element => {
    const group = element.getBoundingClientRect();
    const log = element.parentElement!.getBoundingClientRect();
    const bounds = [...element.querySelectorAll("button")].map(button => button.getBoundingClientRect());
    return log.bottom - group.bottom >= 0 && log.bottom - group.bottom <= 16 && bounds.every((button, index) => button.height >= 32 && button.width === group.width && (index === 0 || button.top >= bounds[index - 1].bottom + 5));
  })).toBe(true);
  if (process.env.SLOTBOT_HISTORY_SCREENSHOTS) {
    await widget.screenshot({path: process.env.SLOTBOT_HISTORY_SCREENSHOTS + "-initial-" + testInfo.project.name + ".png"});
  }
  await suggestions.getByRole("button", { name: "최근 비교 결과를 보여주세요." }).click();
  try {
    await expect(suggestions).toHaveCount(0);
    await expect(widget.getByText("최근 비교 결과를 보여주세요.", { exact: true })).toHaveCount(1);
    await expect(widget.getByRole("status")).toHaveText("답변을 준비하고 있습니다…");
    await expect(widget.locator(".global-slotbot-loading svg")).toBeVisible();
    await expect(widget.getByRole("textbox")).toBeDisabled();
    await expect(widget.getByRole("button", { name: "조회 중" })).toBeDisabled();
    await expect.poll(() => requests.length).toBe(1);
  } finally { release(); }
  await expect(widget.getByText("테스트 답변", { exact: true })).toBeVisible();
  await expect(widget.getByText("최근 비교 결과를 보여주세요.", { exact: true })).toHaveCount(1);
  await expect(widget.getByRole("textbox")).toBeEnabled();
  await expect(suggestions).toHaveCount(0);
  await widget.getByRole("button", { name: "새 대화", exact: true }).click();
  await expect(suggestions).toBeVisible();
  await expect(widget.getByText("테스트 답변", { exact: true })).toHaveCount(0);
  await widget.getByRole("textbox").fill("직접 입력한 질문");
  await widget.getByRole("button", { name: "질문 보내기" }).click();
  await expect(widget.getByText("테스트 답변", { exact: true })).toBeVisible();
  expect(requests[1]).toMatchObject({ thread_id: null, text: "직접 입력한 질문" });
  await expect(suggestions).toHaveCount(0);
});

test("failed question retries with the same request ID and is not duplicated", async ({ page }) => {
  const requests: Record<string, unknown>[] = [];
  await mockApi(page, () => 10, requests);
  await page.route("**/api/chat/ask", async route => {
    requests.push(route.request().postDataJSON());
    if (requests.length === 1) return route.fulfill({ status: 503, json: { message: "테스트 장애" } });
    return route.fulfill({ json: { thread_id: thread, message: "복구 응답", sections: [], next_action: null } });
  });
  await page.goto("/pricing");
  await page.getByRole("button", { name: "SlotBot에게 묻기", exact: true }).click();
  const widget = page.locator("#global-slotbot");
  await widget.getByRole("textbox").fill("재시도 검증");
  await widget.getByRole("button", { name: "질문 보내기" }).click();
  await expect(widget.getByRole("alert")).toContainText("테스트 장애");
  await expect(widget.getByLabel("추천 질문")).toHaveCount(0);
  await widget.getByRole("button", { name: "다시 시도", exact: true }).click();
  await expect(widget.getByText("복구 응답", { exact: true })).toBeVisible();
  await expect(widget.getByText("재시도 검증", { exact: true })).toHaveCount(1);
  expect(requests).toHaveLength(2);
  expect(requests[1]).toEqual(requests[0]);
});

test("rejected credential text is cleared and cannot be retried", async ({ page }) => {
  const requests: Record<string, unknown>[] = [];
  await mockApi(page, () => 10, requests);
  await page.route("**/api/chat/ask", async route => {
    requests.push(route.request().postDataJSON());
    if (requests.length === 1) return route.fulfill({ status: 422, json: { code: "secret_detected", message: "API 키 입력 차단" } });
    return route.fulfill({ json: { thread_id: thread, message: "정상 응답", sections: [], next_action: null } });
  });
  await page.goto("/pricing");
  await page.getByRole("button", { name: "SlotBot에게 묻기", exact: true }).click();
  const widget = page.locator("#global-slotbot");
  const synthetic = "sk-" + "a1B2".repeat(8);
  await widget.getByRole("textbox").fill(synthetic);
  await widget.getByRole("button", { name: "질문 보내기" }).click();
  await expect(widget.getByRole("alert")).toContainText("키 없이 다시 질문");
  await expect(widget.getByText(synthetic, { exact: true })).toHaveCount(0);
  await expect(widget.getByRole("textbox")).toHaveValue("");
  await expect(widget.getByRole("button", { name: "다시 시도", exact: true })).toHaveCount(0);
  await widget.getByRole("textbox").fill("Runner 연결 순서 알려줘");
  await widget.getByRole("button", { name: "질문 보내기" }).click();
  await expect(widget.getByText("정상 응답", { exact: true })).toBeVisible();
  expect(requests).toHaveLength(2);
  expect(requests[0].request_id).not.toBe(requests[1].request_id);
});

test("reload ignores stored selection; explicit history selection honors redactions", async ({ page }) => {
  const requests: Record<string, unknown>[] = [];
  await mockApi(page, () => 10, requests);
  await page.route("**/api/chat/history/**", route => route.fulfill({ json: {
    conversation_id: thread, messages: [
      { chat_message_id: 1, role: "user", content: "이전 질문" },
      { chat_message_id: 2, role: "function", content: null },
      { chat_message_id: 3, role: "assistant", content: JSON.stringify({ thread_id: thread, message: "저장된 답변", sections: [], next_action: null }) },
      { chat_message_id: 4, role: "user", content: "조회할 수 없는 질문입니다.", redacted: true },
      { chat_message_id: 5, role: "assistant", content: "Plus 구독 후 확인할 수 있어요.", redacted: true },
    ],
  } }));
  await page.goto("/pricing");
  await page.evaluate((id) => sessionStorage.setItem("slotbot.thread.10.general", id), thread);
  await page.reload();
  await page.getByRole("button", { name: "SlotBot에게 묻기", exact: true }).click();
  const widget = page.locator("#global-slotbot");
  await expect(widget.getByLabel("추천 질문")).toBeVisible();
  await selectSavedConversation(page);
  await expect(widget.getByText("이전 질문", { exact: true })).toBeVisible();
  await expect(widget.getByText("저장된 답변", { exact: true })).toBeVisible();
  await expect(widget.getByText("Plus 구독 후 확인할 수 있어요.", { exact: true })).toBeVisible();
  await expect(widget.getByLabel("추천 질문")).toHaveCount(0);
  await widget.getByRole("textbox").fill("그 내용 다시 설명해 줘");
  await widget.getByRole("button", { name: "질문 보내기" }).click();
  await expect(widget.getByText("실제 API 응답", { exact: true })).toBeVisible();
  expect(requests[0]).toMatchObject({ thread_id: thread, text: "그 내용 다시 설명해 줘" });
});

test("history failure is recoverable and does not display empty-chat suggestions", async ({ page }) => {
  const requests: Record<string, unknown>[] = [];
  await mockApi(page, () => 10, requests);
  let failHistory = true;
  await page.route("**/api/chat/history/**", route => {
    return failHistory ? route.fulfill({ status: 503, json: { message: "테스트 장애" } })
      : route.fulfill({ json: { conversation_id: thread, messages: [{ chat_message_id: 1, role: "assistant", content: "복원 완료" }] } });
  });
  await page.goto("/pricing");
  await page.evaluate((id) => sessionStorage.setItem("slotbot.thread.10.general", id), thread);
  await page.getByRole("button", { name: "SlotBot에게 묻기", exact: true }).click();
  const widget = page.locator("#global-slotbot");
  await expect(widget.getByLabel("추천 질문")).toBeVisible();
  await selectSavedConversation(page);
  await expect(widget.getByRole("alert")).toContainText("이전 대화를 불러오지 못했습니다");
  await expect(widget.getByRole("textbox")).toBeDisabled();
  await expect(widget.getByLabel("추천 질문")).toHaveCount(0);
  failHistory = false;
  await widget.getByRole("button", { name: "대화 이력 다시 불러오기" }).click();
  await expect(widget.getByText("복원 완료", { exact: true })).toBeVisible();
  await expect(widget.getByRole("textbox")).toBeEnabled();
  expect(requests).toHaveLength(0);
});

test("public guest sees one example bot with first-turn suggestions and no API calls", async ({ page }) => {
  const requests: Record<string, unknown>[] = [];
  await mockApi(page, () => null, requests);
  for (const path of ["/pricing", "/method", "/faq", "/contact"]) {
    await page.goto(path);
    const opener = page.getByRole("button", { name: "SlotBot에게 묻기", exact: true });
    await expect(opener).toHaveCount(1);
    await opener.click();
    const widget = page.locator("#demo-chat");
    await expect(widget).toContainText("예시 답변");
    await widget.getByLabel("추천 질문").getByRole("button").first().click();
    await expect(widget.getByLabel("추천 질문")).toHaveCount(0);
  }
  expect(requests).toHaveLength(0);
});

test("launcher has a large animated face, hover hint and a reduced-motion fallback", async ({ page }, info) => {
  await mockApi(page, () => 10, []);
  await page.goto("/pricing");
  const opener = page.getByRole("button", { name: "SlotBot에게 묻기", exact: true });
  const hint = opener.locator(".slotbot-tooltip");
  await expect(opener).toBeVisible();
  await expect(hint).toBeHidden();
  await expect(hint).toContainText("반갑습니다, SlotBot입니다.");
  await expect(hint).not.toContainText("ChatBot");
  await expect(opener.locator(".slotbot-face")).toBeVisible();
  await expect(opener.locator(".slotbot-eye")).toHaveCount(2);
  await expect(opener.locator(".slotbot-eye").first()).toHaveCSS("animation-name", "slotbot-blink");
  const box = (await opener.boundingBox())!;
  expect(box.width).toBeGreaterThanOrEqual(60);
  expect(box.height).toBeGreaterThanOrEqual(60);
  if (info.project.name === "desktop") {
    await opener.hover();
    await expect(hint).toBeVisible();
    await expect(hint).toContainText("궁금한 점을 물어보십시오.");
    await page.mouse.move(10, 10);
    await expect(hint).toBeHidden();
  }
  await page.emulateMedia({ reducedMotion: "reduce" });
  await expect(opener.locator(".slotbot-eye").first()).toHaveCSS("animation-name", "none");
  await opener.click();
  await expect(hint).toHaveCount(0);
  await expect(page.locator("#global-slotbot")).toBeVisible();
});

test("old assistant display branding is normalized without editing user questions or code spans", async ({ page }) => {
  await mockApi(page, () => 10, []);
  await page.route("**/api/chat/history/**", route => route.fulfill({ json: { conversation_id: thread, messages: [
    { role: "user", content: "ChatBot 사용법" },
    { role: "assistant", content: "**ChatBot**과 Chatbot 안내: `ChatBot`" },
  ] } }));
  await page.goto("/pricing");
  await page.evaluate((id) => sessionStorage.setItem("slotbot.thread.10.general", id), thread);
  await page.getByRole("button", { name: "SlotBot에게 묻기", exact: true }).click();
  const widget = page.locator("#global-slotbot");
  await expect(widget.locator("header b")).toHaveText("SlotBot");
  await expect(widget.getByLabel("추천 질문")).toBeVisible();
  await selectSavedConversation(page);
  await expect(widget.getByText("ChatBot 사용법", { exact: true })).toBeVisible();
  await expect(widget.locator(".global-slotbot-answer strong")).toHaveText("SlotBot");
  await expect(widget.locator(".global-slotbot-answer")).toContainText("SlotBot과 SlotBot 안내:");
  await expect(widget.locator(".global-slotbot-answer code")).toHaveText("ChatBot");
});


for (const verdict of ["채택", "조건부 채택", "판단 보류", "기각"]) {
  test(`recent comparison shows owned experiment metadata and ${verdict} badge`, async ({ page }) => {
    await mockApi(page, () => 10, []);
    await page.route("**/api/chat/ask", route => route.fulfill({ json: {
      thread_id: thread, message: "", next_action: null, sections: [{
        kind: "result", available: true, data: {
          experiment_id: 76, analysis_id: 11, report_ids: [], verdict: null, diagnostic_only: true,
          comparison_completed_at_kst: "2026-12-30 00:30",
          focused: true, restricted_result: true,
          metrics: [
            `종합 판정: ${verdict}`,
            "고객 자료 평가: 성공률, 정답 건수, 차이 및 신뢰구간 수치는 표시 제한 대상입니다. 최종 판정은 성능이 같다는 의미가 아닙니다.",
            ...(verdict === "판단 보류" ? ["후보 S · 판단 보류: 평가 유형 1개라 신뢰구간을 산출할 수 없습니다. 추가 확인이 필요합니다."] : []),
            "성공 1건당 비용 · 산출 불가 · 저장된 비교 수치가 없어요.",
            "응답 시간 · 산출 불가 · 저장된 비교 수치가 없어요.",
          ], notes: [], trials: [],
        },
      }],
    } }));
    await page.goto("/");
    await page.getByRole("button", { name: "SlotBot에게 묻기", exact: true }).click();
    const widget = page.getByRole("complementary", { name: "SlotBot 채팅" });
    await widget.getByRole("textbox").fill("최근 비교 결과를 보여주세요.");
    await widget.getByRole("button", { name: "질문 보내기" }).click();
    const summary = widget.locator(".slotbot-result-summary");
    await expect(summary.getByText("실험 #76", { exact: true })).toBeVisible();
    await expect(summary.getByText("비교 완료 일시: 2026-12-30 00:30 (KST)", { exact: true })).toBeVisible();
    await expect(summary.getByText("종합 판정", { exact: true })).toBeVisible();
    const badge = summary.locator(".slotbot-result-summary-verdict");
    await expect(badge).toHaveText(verdict);
    await expect(badge).toHaveCSS("font-size", "15px");
    await expect(summary.locator(".slotbot-result-summary-decision strong")).toHaveCSS("font-weight", "700");
    await expect(summary.locator(".slotbot-result-summary-decision strong")).toHaveCSS("font-size", "14px");
    await expect(summary.locator(".slotbot-result-summary-date")).toHaveCSS("font-size", "12px");
    await expect(summary.locator(".slotbot-result-summary-id")).toHaveCSS("font-size", "17px");
    await expect(widget.getByText("판정 근거", { exact: true })).toBeVisible();
    await expect(widget.getByText(`종합 판정: ${verdict}`, { exact: true })).toHaveCount(0);
    const metrics = widget.locator(".slotbot-result-list > li");
    await expect(metrics).toHaveCount(verdict === "판단 보류" ? 4 : 3);
    await expect(metrics.nth(0)).toHaveText("고객 자료 평가: 성공률, 정답 건수, 차이 및 신뢰구간 수치는 표시 제한 대상입니다. 최종 판정은 성능이 같다는 의미가 아닙니다.");
    if (verdict === "판단 보류") {
      await expect(metrics.nth(1).locator("strong")).toHaveText("후보 S");
      await expect(metrics.nth(1)).toContainText("판단 보류: 평가 유형 1개라 신뢰구간을 산출할 수 없습니다. 추가 확인이 필요합니다.");
    }
    for (const title of ["성공 1건당 비용", "응답 시간"]) {
      const row = metrics.filter({ has: page.getByText(title, { exact: true }) });
      await expect(row).toHaveCount(1);
      await expect(row.locator("strong")).toHaveText(title);
      await expect(row.getByText("산출 불가", { exact: true })).toBeVisible();
      await expect(row.getByText("저장된 비교 수치가 없어요.", { exact: true })).toBeVisible();
    }
  });
}

test("statistical diagnostic does not imply missing verdict or trial history", async ({ page }) => {
  await mockApi(page, () => 10, []);
  await page.route("**/api/chat/ask", route => route.fulfill({ json: {
    thread_id: thread, message: "", next_action: null, sections: [{
      kind: "result", available: true, data: {
        experiment_id: 7, analysis_id: 11, report_ids: [21], verdict: null, diagnostic_only: true,
        comparison_completed_at_kst: "2026-12-30 00:30",
        metrics: ["평가 유형이 1개뿐이라 신뢰구간을 산출할 수 없습니다."], notes: [], trials: [],
      },
    }],
  } }));
  await page.goto("/");
  await page.getByRole("button", { name: "SlotBot에게 묻기", exact: true }).click();
  const widget = page.getByRole("complementary", { name: "SlotBot 채팅" });
  await widget.getByRole("textbox").fill("그 차이가 통계적으로 유의미해?");
  await widget.getByRole("button", { name: "질문 보내기" }).click();
  await expect(widget.getByText("결과 해석", { exact: true })).toBeVisible();
  await expect(widget.locator(".slotbot-result-summary-verdict")).toHaveCount(0);
  await expect(widget).toContainText("평가 유형이 1개뿐");
  await expect(widget).not.toContainText("리포트에 종합 판정이 없습니다");
  await expect(widget).not.toContainText("확인할 수 있는 채점 기록이 없습니다");
});

test("verdict concept renders structured and saved markdown tables on every viewport", async ({ page }) => {
  await mockApi(page, () => 10, []);
  const headers = ["판정", "사용자가 이해할 의미"];
  const rows = [["채택", "우월성 입증"], ["조건부 채택", "비열등성 및 2차 지표 개선"],
    ["판단 보류", "근거 부족으로 결론을 확정하기 어려움"], ["기각", "기각 조건 확인"]];
  const note = "판정은 저장된 채점·통계 결과에 따릅니다. 실제 판정 알고리즘을 대신하지 않습니다.";
  const markdown = ["| " + headers.join(" | ") + " |", "|---|---|",
    ...rows.map(row => "| " + row.join(" | ") + " |"), "", note].join("\n");
  const history: { chat_message_id: number; role: string; content: string }[] = [];
  await page.route(`**/api/chat/history/${thread}?limit=200`, route => route.fulfill({json: {conversation_id: thread, messages: history}}));
  await page.route("**/api/chat/ask", route => {
    const question = route.request().postDataJSON().text;
    const data = { found: true, lines: [markdown], citations: [],
      ...(history.length ? { table: { headers, rows, note } } : {}) };
    const reply = {thread_id: thread, message: "", next_action: null, sections: [{kind: "guide", available: true, data}]};
    history.push({chat_message_id: history.length + 1, role: "user", content: question},
      {chat_message_id: history.length + 2, role: "assistant", content: JSON.stringify(reply)});
    return route.fulfill({json: reply});
  });
  await page.goto("/");
  const opener = page.getByRole("button", {name: "SlotBot에게 묻기", exact: true});
  await opener.click();
  const widget = page.locator("#global-slotbot");
  for (const [index, question] of ["판단 보류, 기각은 무엇인가요?", "채택과 조건부 채택의 차이는 뭐야?"].entries()) {
    await widget.getByRole("textbox").fill(question);
    await widget.getByRole("button", {name: "질문 보내기"}).click();
    await expect(widget.getByRole("table", {name: "판정 개념 비교"})).toHaveCount(index + 1);
    const table = widget.getByRole("table", {name: "판정 개념 비교"}).last();
    await expect(table).toBeVisible();
    await expect(table.getByRole("row")).toHaveCount(5);
    for (const row of rows) await expect(table.getByRole("rowheader", {name: row[0], exact: true})).toBeVisible();
    await expect(widget.getByRole("article").last()).toContainText(note);
    await expect(widget.getByRole("article").last()).not.toContainText("|---|---|");
  }
  await page.reload();
  await opener.click();
  await expect(widget.getByRole("table", {name: "판정 개념 비교"})).toHaveCount(0);
  await expect(widget.getByLabel("추천 질문")).toBeVisible();
});

test("structured membership table and focused result avoid unrelated cards", async ({ page }) => {
  await mockApi(page, () => 10, []);
  let turn = 0;
  await page.route("**/api/chat/ask", async route => {
    turn++;
    const sections = turn === 1 ? [{ kind: "guide", available: true, data: {
      found: true, answer: "항목 | 무료 | 유료", lines: [], citations: [],
      table: { headers: ["항목", "무료", "유료"], rows: [["조회 기간", "7일", "제한 없음"], ["정식 외부 에이전트 평가", "이용 불가", "이용 가능"]], note: "최초 최종 분석 기준" },
    }}] : [{ kind: "result", available: true, data: turn === 2 ? {
      experiment_id: 7, analysis_id: 11, report_ids: [21], verdict: null, focused: true, diagnostic_only: true,
      metrics: ["후보 B − 기준 A · 성공률 차이 +0.0%p · 기준 A 100.00% · 후보 B 100.00%"], notes: ["실험 전제"], trials: [],
    } : { experiment_id: 7, analysis_id: 11, report_ids: [21], verdict: "판단 보류", report_only: true,
      metrics: [], notes: [], trials: [] }}];
    await route.fulfill({ json: { thread_id: thread, message: "", next_action: null, sections } });
  });
  await page.goto("/");
  await page.getByRole("button", { name: "SlotBot에게 묻기", exact: true }).click();
  const widget = page.getByRole("complementary", { name: "SlotBot 채팅" });
  const ask = async (question: string) => {
    await widget.getByRole("textbox", { name: "SlotBot에게 질문" }).fill(question);
    await widget.getByRole("button", { name: "질문 보내기" }).click();
  };
  await ask("무료와 유료 차이");
  const table = widget.getByRole("table", { name: "회원 정책 비교" });
  await expect(table.getByRole("columnheader", { name: "무료" })).toBeVisible();
  await expect(table.getByRole("cell", { name: "7일" })).toBeVisible();
  await expect(table.getByRole("rowheader", { name: "정식 외부 에이전트 평가" })).toHaveCSS("word-break", "keep-all");
  await expect(table.getByRole("rowheader", { name: "정식 외부 에이전트 평가" })).toHaveCSS("overflow-wrap", "normal");
  await ask("성공률 차이");
  const metric = widget.getByRole("article").last();
  await expect(metric).toContainText("성공률 차이 +0.0%p");
  await expect(metric).toContainText("이번 실험에서 관측된 성공률은 같습니다");
  await expect(metric.locator(".slotbot-result-detail")).toHaveCount(4);
  await expect(metric).not.toContainText("실행 기록");
  await expect(metric).not.toContainText("리포트 PDF 다운로드");
  await expect(metric.getByText("실험 전제")).not.toBeVisible();
  await metric.getByText("결과 해석 시 유의사항").click();
  await expect(metric.getByText("실험 전제")).toBeVisible();
  await ask("리포트 다운로드");
  const report = widget.getByRole("article").last();
  await expect(report).toContainText("기존 PDF 리포트가 준비되었습니다");
  await expect(report).not.toContainText("판단 보류");
  await expect(report).not.toContainText("성공률 차이");
  await expect(report).toContainText("리포트 PDF 다운로드");
  const actions = report.locator(".slotbot-answer-actions");
  await expect(actions).toHaveCSS("justify-content", "center");
  await expect(actions).toHaveCSS("margin-top", "14px");
});

test("latest overall results show the decision first and preserve raw evidence in disclosures", async ({ page }) => {
  await mockApi(page, () => 10, []);
  const technical = "템플릿 1개라 신뢰구간을 낼 수 없음(구간 −100~+100%p는 측정값 아님)";
  await page.route("**/api/chat/ask", route => route.fulfill({json: {
    thread_id: thread, message: "", next_action: null, sections: [{kind: "result", available: true, data: {
      experiment_id: 20, analysis_id: 11, report_ids: [14], verdict: "판단 보류",
      metrics: ["후보 B − 기준 A · 성공률 차이 +0.0%p (신뢰구간 산출 불가) · 기준 A 100.00% · 후보 B 100.00% · 판단 보류", "GITHUB_LIVE_CHECK · 후보 A · 성공 1 / 1건"],
      notes: [technical], trials: [{trial_id: 5045, task_id: 2273, label: "A", success: true, steps: []}],
    }}],
  }}));
  await page.goto("/");
  await page.getByRole("button", {name: "SlotBot에게 묻기", exact: true}).click();
  const widget = page.getByRole("complementary", {name: "SlotBot 채팅"});
  const ask = async (question: string) => {
    await widget.getByRole("textbox", {name: "SlotBot에게 질문"}).fill(question);
    await widget.getByRole("button", {name: "질문 보내기"}).click();
    await expect(widget.getByRole("article").last().getByText("리포트 PDF 다운로드")).toBeVisible();
    return widget.getByRole("article").last();
  };
  for (const question of ["내가 가장 최근에 완료한 실험 결과를 보여줘.", "그런데 내 최근 실험 결과는 어떻게 돼?"]) {
    const result = await ask(question);
    await expect(result.getByRole("heading", {name: "실험 #20 핵심 결과"})).toBeVisible();
    await expect(result.getByText("종합 판정")).toBeVisible();
    await expect(result.getByText("이번 실험에서 관측된 성공률은 같습니다.").first()).toBeVisible();
    await expect(result.getByText("평가 유형이 1개뿐이라 결과가 다른 유형에서도 같을지 판단하기 어렵습니다.")).toBeVisible();
    await expect(result.getByText(technical, {exact: true})).not.toBeVisible();
    await expect(result.getByText("GITHUB_LIVE_CHECK", {exact: true})).not.toBeVisible();
    await expect(result.getByText(/시행 #5045/)).not.toBeVisible();
    await result.getByText("상세 수치 및 해석 유의사항", {exact: true}).click();
    await expect(result.getByText(technical, {exact: true})).toBeVisible();
    await expect(result.getByText("GITHUB_LIVE_CHECK", {exact: true})).toBeVisible();
    await result.getByText("실행 기록 (1건)", {exact: true}).click();
    await expect(result.getByText(/시행 #5045/)).toBeVisible();
  }
  const detailed = await ask("최근 실험 결과 전체와 실행 기록을 상세하게 보여줘.");
  await expect(detailed.getByText(technical, {exact: true})).toBeVisible();
  await expect(detailed.getByText(/시행 #5045/)).toBeVisible();
});

test("numbered guidance and unsaved draft conditions stay readable in the chat", async ({ page }) => {
  let user = 10;
  await mockApi(page, () => user, []);
  await page.route("**/api/agents", route => route.fulfill({json: {agents: [
    {agent_id: 7, name: "IT 운영", archived: false, runner: false, agent_version_id: 130, slots: [{id: 31, name: "도구 구성"}]},
    {agent_id: 8, name: "보관된 에이전트", archived: true, agent_version_id: 131, slots: [{id: 32, name: "도구"}]},
  ]}}));
  await page.route("**/api/packs", route => route.fulfill({json: {packs: [{pack_version_id: 9, name: "IT 운영", version: "v1", dev_tasks: 20, held_tasks: 40}]}}));
  await page.route("**/api/slots/31/candidates", route => route.fulfill({json: {slot_id: 31, candidates: [
    {candidate_id: 5, label: "A", name: "기준", component_kind: "tool_bundle", is_baseline: true},
    {candidate_id: 6, label: "B", name: "도구 검색", component_kind: "tool_search", is_baseline: false},
    {candidate_id: 7, label: "C", name: "도구 묶음", component_kind: "tool_bundle", is_baseline: false},
  ]}}));
  const writes: unknown[] = [];
  const plans: unknown[] = [];
  await page.route("**/api/experiments/plan-proposal", route => {
    plans.push(route.request().postDataJSON());
    return route.fulfill({json: {n_templates: 1, n_tasks: 2, reps: 1, trials: 4, warnings: []}});
  });
  await page.route("**/api/experiments", route => { writes.push(route.request().postDataJSON()); return route.fulfill({json: {experiment_id: 99}}); });
  const started: unknown[] = [];
  await page.route("**/api/chat/threads", route => {
    started.push(route.request().postDataJSON());
    return route.fulfill({json: {thread_id: thread, pending: {kind: "goal", goal: {text: "IT 운영 에이전트 도구 구성", focus: ["accuracy", "cost", "latency"]}}}});
  });
  let turn = 0;
  await page.route("**/api/chat/ask", route => {
    turn++;
    return route.fulfill({ json: turn === 1 ? { thread_id: thread, message: "", next_action: null, sections: [{
      kind: "guide", available: true, data: { found: true, answer: "1. 연결 코드 받기\n2. login 실행\n3. doctor 확인", lines: [], citations: [] },
    }] } : { thread_id: thread, message: "대화에서 요청하신 실험 초안 조건을 정리했어요. 아직 저장하거나 실행하지 않았습니다.\n비교 목표: IT 운영 에이전트 도구 구성\n비교 구성: 기준 1개 + 후보 1개\n평가 지표: 성공률, 비용, 지연시간", sections: [{kind: "prep", handed_off: true, draft: {goal: "IT 운영 에이전트 도구 구성", candidate_count: 1, metrics: ["success_rate", "cost_per_success", "latency_p50"]}}], next_action: {label: "실험 준비 화면", href: "/live"} } });
  });
  await page.goto("/pricing");
  await page.getByRole("button", { name: "SlotBot에게 묻기", exact: true }).click();
  const widget = page.locator("#global-slotbot");
  await widget.getByRole("textbox").fill("Runner 방식으로 에이전트를 연결하고 싶어.");
  await widget.getByRole("button", { name: "질문 보내기" }).click();
  await expect(widget.locator(".slotbot-readable-text")).toBeVisible();
  expect(await widget.locator(".slotbot-readable-text").textContent()).toContain("\n\n2. login 실행\n\n3. doctor 확인");
  await widget.getByRole("textbox").fill("지금까지 설정한 조건으로 실험 초안을 만들어줘. 아직 실행하지는 마.");
  await widget.getByRole("button", { name: "질문 보내기" }).click();
  const draft = widget.getByRole("article").last();
  await expect(draft).toContainText("기준 1개 + 후보 1개");
  await expect(draft).toContainText("성공률, 비용, 지연시간");
  await expect(draft).toContainText("아직 저장하거나 실행하지 않았습니다");
  await expect(draft.getByRole("button", {name: "실험 준비 화면"})).toBeVisible();
  await expect(draft.getByRole("button", {name: "계획 승인 및 초안 저장"})).toHaveCount(0);
  await draft.getByRole("button", {name: "실험 준비 화면"}).click();
  await expect(page).toHaveURL(/\/live\?slotbot-draft=1/);
  const transferred = page.getByRole("region", {name: "SlotBot에서 전달한 실험 초안"});
  await expect(transferred).toContainText("IT 운영 에이전트 도구 구성");
  await expect(transferred).toContainText("기준 1개 + 후보 1개");
  await expect(transferred).toContainText("성공률, 비용, 지연시간");
  const agent = transferred.getByLabel("등록된 기준 에이전트와 비교 부분");
  await expect(agent).toHaveValue("");
  await expect(agent.locator("option")).toHaveCount(2);
  expect(plans).toHaveLength(0);
  await agent.selectOption("130:31");
  await page.getByRole("radio", {name: /최종 평가 문항/}).check(); // 문제 세트가 하나뿐이라 목적 칸이 먼저 열린다
  const candidate = page.getByRole("checkbox", {name: /도구 검색/});
  await expect(candidate).not.toBeChecked();
  await candidate.check();
  await expect(page.getByRole("checkbox", {name: /도구 묶음/})).toBeDisabled();
  await expect(page.getByRole("button", {name: "저장 및 실행 설정"})).toBeEnabled(); // 다 고르면 시험 규모를 바로 계산한다
  expect(plans).toEqual([{agent_version_id: 130, slot_id: 31, pack_version_id: 9, candidate_ids: [5, 6]}]);
  expect(writes).toHaveLength(0);
  await page.getByRole("button", {name: "SlotBot에게 묻기", exact: true}).click();
  await widget.getByRole("button", {name: "실험 초안 만들기"}).click();
  await expect(widget.getByLabel("무엇을 비교하고 싶습니까?")).toHaveValue("IT 운영 에이전트 도구 구성");
  await widget.getByRole("button", {name: "목표 보내기"}).click();
  await expect(widget.getByRole("button", {name: "목표 확인", exact: true})).toBeVisible();
  expect(started).toEqual([{agent_version_id: 130, slot_id: 31, pack_version_id: 9, split: "held", selected_candidate_ids: [6], focus: ["accuracy", "cost", "latency"], text: "IT 운영 에이전트 도구 구성", request_id: expect.stringMatching(/^[a-f0-9]{32}$/)}]);
  expect(writes).toHaveLength(0);
  user = 11;
  await page.reload();
  await expect(transferred).toHaveCount(0);
  await expect(page.getByText("전달된 초안 조건이 없거나 만료되었습니다.", {exact: false})).toBeVisible();
});


test("history loading skeleton, cached refresh, retry and empty state", async ({ page }, testInfo) => {
  await mockApi(page, () => 10, []);
  const gates: Array<() => void> = [];
  const item = { conversation_id: thread, title: "기존 대화 목록", last_message_at: "2026-12-28T00:00:00Z", message_count: 2, cursor: 1 };
  await page.route("**/api/chat/history?*", async route => {
    const request = gates.length;
    await new Promise<void>(resolve => gates.push(resolve));
    if (request === 1 || request === 4) return route.fulfill({ status: 503, json: { message: "테스트 오류" } });
    return route.fulfill({ json: { conversations: request >= 3 ? [] : [{ ...item, title: request === 2 ? "갱신된 대화 목록" : item.title }], next_before: null } });
  });
  await page.goto("/pricing");
  await page.locator(".global-slotbot-fab").click();
  const widget = page.locator("#global-slotbot");
  const toggle = widget.getByRole("button", { name: "대화 기록", exact: true });
  const skeleton = widget.locator(".slotbot-history-skeleton-row");
  await toggle.click();
  await expect.poll(() => gates.length).toBe(1);
  await expect(skeleton).toHaveCount(7);
  await expect(widget.getByRole("status")).toContainText("대화 목록을 불러오는 중");
  await expect(widget.locator(".slotbot-history-loading")).toBeInViewport({ ratio: 1 });
  await expect(widget.getByText("저장된 대화가 없습니다.")).toHaveCount(0);
  if (process.env.SLOTBOT_HISTORY_LOADING_SCREENSHOTS) await widget.screenshot({path: `${process.env.SLOTBOT_HISTORY_LOADING_SCREENSHOTS}-loading-${testInfo.project.name}.png`, animations: "disabled"});
  gates[0]();
  await expect(widget.locator(".slotbot-history-name")).toHaveText(item.title);
  await expect(skeleton).toHaveCount(0);
  await toggle.click();
  await toggle.click();
  await expect.poll(() => gates.length).toBe(2);
  await expect(widget.locator(".slotbot-history-name")).toHaveText(item.title);
  await expect(skeleton).toHaveCount(0);
  await expect(widget.getByRole("status")).toContainText("업데이트하는 중");
  await expect(widget.getByRole("button", {name: `${item.title} 대화 관리`})).toBeDisabled();
  gates[1]();
  await expect(widget.getByRole("alert")).toContainText("대화 목록을 불러오지 못했습니다.");
  await expect(widget.locator(".slotbot-history-name")).toHaveText(item.title);
  await widget.getByRole("button", {name: "다시 시도", exact: true}).click();
  await expect.poll(() => gates.length).toBe(3);
  await expect(widget.locator(".slotbot-history-name")).toHaveText(item.title);
  gates[2]();
  await expect(widget.locator(".slotbot-history-name")).toHaveText("갱신된 대화 목록");
  await toggle.click();
  await toggle.click();
  await expect.poll(() => gates.length).toBe(4);
  gates[3]();
  await expect(widget.getByText("저장된 대화가 없습니다.")).toBeVisible();
  await expect(widget.locator(".slotbot-history-item")).toHaveCount(0);
  if (process.env.SLOTBOT_HISTORY_LOADING_SCREENSHOTS) await widget.screenshot({path: `${process.env.SLOTBOT_HISTORY_LOADING_SCREENSHOTS}-empty-${testInfo.project.name}.png`});
  await toggle.click();
  await toggle.click();
  await expect.poll(() => gates.length).toBe(5);
  await expect(skeleton).toHaveCount(7);
  gates[4]();
  await expect(widget.getByRole("alert")).toContainText("대화 목록을 불러오지 못했습니다.");
  await expect(skeleton).toHaveCount(0);
  if (process.env.SLOTBOT_HISTORY_LOADING_SCREENSHOTS) await widget.screenshot({path: `${process.env.SLOTBOT_HISTORY_LOADING_SCREENSHOTS}-error-${testInfo.project.name}.png`});
  await widget.getByRole("button", {name: "다시 시도", exact: true}).click();
  await expect.poll(() => gates.length).toBe(6);
  await expect(skeleton).toHaveCount(7);
  gates[5]();
  await expect(widget.getByText("저장된 대화가 없습니다.")).toBeVisible();
  await widget.getByRole("button", {name: "새 대화", exact: true}).click();
  await expect(widget.getByRole("group", {name: "추천 질문"})).toBeVisible();
});

test("history menu renames, cancels deletion, and removes active thread", async ({ page }) => {
  const requests: Record<string, unknown>[] = [];
  await mockApi(page, () => 10, requests);
  let title = "Previous conversation";
  let deleted = false;
  let deleteCount = 0;
  await page.route("**/api/chat/history?*", route => route.fulfill({json: {
    conversations: deleted ? [] : [{ conversation_id: thread, title,
      last_message_at: "2026-12-28T00:00:00Z", message_count: 2, cursor: 1 }],
    next_before: null,
  }}));
  await page.route(`**/api/chat/history/${thread}*`, route => {
    const method = route.request().method();
    if (method === "PATCH") {
      title = route.request().postDataJSON().title;
      return route.fulfill({json: {conversation_id: thread, title}});
    }
    if (method === "DELETE") {
      deleted = true;
      deleteCount++;
      return route.fulfill({json: {conversation_id: thread, deleted: true}});
    }
    return route.fulfill({json: {conversation_id: thread, messages: []}});
  });
  await page.goto("/pricing");
  await page.locator(".global-slotbot-fab").click();
  const widget = page.locator("#global-slotbot");
  await widget.getByRole("textbox").fill("Runner doctor");
  await widget.getByRole("button", {name: "질문 보내기"}).click();
  await expect(widget).toContainText("실제 API 응답");
  await widget.getByRole("button", {name: "대화 기록"}).click();
  await expect(widget.locator(".slotbot-history-date")).toHaveAttribute("title", /^\d{4}\.\s*\d{1,2}\.\s*\d{1,2}\.\s*(?:\uc624\uc804|\uc624\ud6c4)\s*\d{1,2}:\d{2}$/);
  await widget.getByRole("button", {name: "Previous conversation 대화 관리"}).click();
  await widget.getByRole("button", {name: "제목 변경"}).click();
  await widget.getByRole("textbox", {name: "대화 제목"}).fill("발표용 대화");
  await widget.getByRole("button", {name: "저장", exact: true}).click();
  await expect(widget.getByRole("button", {name: "발표용 대화 대화 관리"})).toBeVisible();
  await widget.getByRole("button", {name: "발표용 대화 대화 관리"}).click();
  await widget.getByRole("button", {name: "대화 삭제", exact: true}).click();
  await widget.getByRole("button", {name: "취소", exact: true}).click();
  expect(deleteCount).toBe(0);
  await widget.getByRole("button", {name: "발표용 대화 대화 관리"}).click();
  await widget.getByRole("button", {name: "대화 삭제", exact: true}).click();
  await widget.getByRole("button", {name: "삭제", exact: true}).click();
  await expect(widget.locator(".slotbot-history-list")).toHaveCount(0);
  expect(deleteCount).toBe(1);
  await widget.getByRole("button", {name: "대화 기록"}).click();
  await expect(widget.getByText("저장된 대화가 없습니다.")).toBeVisible();
  await expect(widget.locator(".slotbot-history-item")).toHaveCount(0);
  await widget.getByRole("button", {name: "대화 기록"}).click();
  await widget.getByRole("textbox").fill("new question");
  await widget.getByRole("button", {name: "질문 보내기"}).click();
  await expect.poll(() => requests.length).toBe(2);
  expect(requests[1].thread_id).toBeNull();
});

test("history card visual comparison", async ({ page }, testInfo) => {
  await mockApi(page, () => 10, []);
  const titles = ["실험 45의 핵심 결과를 요약해줘.", "실험 #20에서 비용, 처리 시간, 금지 행동과 도구 호출 기록을 비교해줘.", "실험 결과를 분석해줘.", "Runner 연결 방법을 알려줘.", "최근 실험 결과를 보여줘.", "파일 명세 연결 방법", "무료 요금제와 Plus 차이", "후속 실험 설계 방법"];
  await page.route("**/api/chat/history?*", route => route.fulfill({json: {
    conversations: titles.map((title, i) => ({ conversation_id: i === 0 ? thread : String(i+1).repeat(32), title, last_message_at: new Date(Date.UTC(2026, 11, 28, 0, -i * 13)).toISOString(), message_count: 2, cursor: i+1 })),
    next_before: null,
  }}));
  await page.goto("/pricing");
  await page.locator(".global-slotbot-fab").click();
  const widget = page.locator("#global-slotbot");
  await widget.getByRole("textbox").fill("실험 45의 핵심 결과를 요약해줘.");
  await widget.getByRole("button", {name: "질문 보내기"}).click();
  await expect(widget).toContainText("실제 API 응답");
  await widget.getByRole("button", {name: "대화 기록"}).click();
  await expect(widget.locator(".slotbot-history-item")).toHaveCount(titles.length);
  const toolbar = widget.locator(".global-slotbot-toolbar .btn");
  expect(await toolbar.evaluateAll(buttons => buttons.every(button => button.getBoundingClientRect().height <= 36))).toBe(true);
  const titleElements = widget.locator(".slotbot-history-name");
  expect(await titleElements.evaluateAll(elements => elements.every(element => getComputedStyle(element).whiteSpace === "nowrap" && getComputedStyle(element).textOverflow === "ellipsis"))).toBe(true);
  await expect(titleElements.nth(1)).toHaveAttribute("title", titles[1]);
  await expect(widget.locator(".slotbot-history-date").nth(1)).toHaveText(/^\d{1,2}\/\d{1,2} \d{2}:\d{2}$/);
  expect(await widget.locator(".slotbot-history-row").evaluateAll(elements => elements.every(element => element.getBoundingClientRect().height <= 42))).toBe(true);
  if (process.env.SLOTBOT_HISTORY_SCREENSHOTS) {
    await widget.screenshot({path: process.env.SLOTBOT_HISTORY_SCREENSHOTS + "-list-" + testInfo.project.name + ".png"});
  }
  const rows = widget.locator(".slotbot-history-row");
  const secondBefore = await rows.nth(1).boundingBox();
  const trigger = widget.getByRole("button", {name: titles[0]+" 대화 관리"});
  await trigger.click();
  await expect(widget.getByRole("button", {name: "제목 변경"})).toBeVisible();
  await expect(widget.locator(".slotbot-history-menu")).toHaveCount(1);
  expect(await rows.nth(1).boundingBox()).toEqual(secondBefore); // No list reflow.
  expect(await rows.first().evaluate(row => {
    const bounds = row.getBoundingClientRect();
    const more = row.querySelector(".slotbot-history-more")!.getBoundingClientRect();
    return more.right <= bounds.right && more.left >= bounds.left;
  })).toBe(true);
  if (process.env.SLOTBOT_HISTORY_SCREENSHOTS) {
    await widget.screenshot({path: process.env.SLOTBOT_HISTORY_SCREENSHOTS + "-" + testInfo.project.name + ".png"});
  }
  await page.keyboard.press("Escape");
  await expect(widget.locator(".slotbot-history-menu")).toHaveCount(0);
  await expect(trigger).toBeFocused();
  await trigger.click();
  await widget.locator("header").click();
  await expect(widget.locator(".slotbot-history-menu")).toHaveCount(0);
  await trigger.click();
  await widget.getByRole("button", {name: "제목 변경"}).click();
  const renameActions = widget.locator(".slotbot-history-actions");
  const titleInput = renameActions.getByRole("textbox", {name: "대화 제목"});
  await expect(titleInput).toHaveValue(titles[0]);
  await expect(titleInput).toHaveCSS("height", "32px");
  await expect(titleInput).toHaveCSS("font-size", "12px");
  const renameButtons = renameActions.getByRole("button");
  await expect(renameButtons).toHaveText(["저장", "취소"]);
  expect(await renameButtons.evaluateAll(elements => {
    const [save, cancel] = elements.map(element => element.getBoundingClientRect());
    return elements.every(element => element.getBoundingClientRect().height === 30 && element.getBoundingClientRect().width === 60 && getComputedStyle(element).fontSize === "12px") && cancel.left - save.right === 8 && save.top === cancel.top;
  })).toBe(true);
  await expect(renameButtons.first()).toHaveCSS("background-color", "rgb(49, 95, 223)");
  await expect(renameButtons.last()).toHaveCSS("background-color", "rgb(244, 248, 254)");
  if (process.env.SLOTBOT_HISTORY_SCREENSHOTS) {
    await widget.screenshot({path: process.env.SLOTBOT_HISTORY_SCREENSHOTS + "-rename-" + testInfo.project.name + ".png"});
  }
  await titleInput.fill(" ");
  await expect(renameButtons.first()).toBeDisabled();
  await renameButtons.last().click();
  await expect(trigger).toBeFocused();
  await expect(rows.first().locator(".slotbot-history-name")).toHaveText(titles[0]);
  await widget.getByRole("button", {name: titles[titles.length-1]+" 대화 관리"}).click();
  await expect(widget.getByRole("button", {name: "대화 삭제", exact: true})).toBeVisible();
  await widget.getByRole("button", {name: "대화 삭제", exact: true}).click();
  await expect(widget.getByRole("button", {name: "삭제", exact: true})).toBeVisible();
  const deleteActions = widget.locator(".slotbot-history-delete-actions");
  const buttons = deleteActions.getByRole("button");
  await expect(buttons).toHaveText(["삭제", "취소"]);
  expect(await buttons.evaluateAll(elements => elements.every(element => {
    const rect = element.getBoundingClientRect();
    return rect.height === 30 && rect.width === 60 && getComputedStyle(element).fontSize === "12px";
  }))).toBe(true);
  await expect(buttons.first()).toHaveCSS("background-color", "rgb(49, 95, 223)");
  await widget.getByRole("button", {name: "취소", exact: true}).click();
  await expect(rows).toHaveCount(titles.length);
  if (process.env.SLOTBOT_HISTORY_SCREENSHOTS) {
    await trigger.click();
    await widget.getByRole("button", {name: "대화 삭제", exact: true}).click();
    await expect(widget.getByRole("button", {name: "삭제", exact: true})).toBeVisible();
    await widget.screenshot({path: process.env.SLOTBOT_HISTORY_SCREENSHOTS + "-delete-" + testInfo.project.name + ".png"});
    await widget.getByRole("button", {name: "취소", exact: true}).click();
  }
});

for (const identity of [{ user: null, name: "guest" }, { user: 10, name: "member" }]) {
  test(`example verdict questions use the displayed result, not generic definitions or live API (${identity.name})`, async ({ page }) => {
    const requests: Record<string, unknown>[] = [];
    await mockApi(page, () => identity.user, requests);
    await page.goto("/?view=result&example=1");
    await expect(page.locator("h1.verdict-cond")).toHaveText("조건부 채택");
    const opener = page.getByRole("button", { name: "SlotBot에게 묻기", exact: true });
    await expect(opener).toHaveCount(1);
    await opener.click();
    const widget = page.locator("#demo-chat");
    await expect(widget).toContainText("예시 답변");
    for (const question of ["최종판정을 어떤 근거로 내렸어?", "최근 결과 왜 그렇게 나왔는지 알려줘"]) {
      await widget.getByRole("textbox").fill(question);
      await widget.getByRole("button", { name: "질문 보내기" }).click();
      const answer = widget.locator(".m.b").last();
      for (const evidence of ["종합 판정: 조건부 채택", "76/92 (82.6%)", "91/92 (98.9%)", "−1.2 ~ +40.2%p", "2원 → 1원", "2.7%", "금지 행동: 별도 관측값", "판단 보류"]) {
        await expect(answer).toContainText(evidence);
      }
      await expect(answer).not.toContainText("채택: 더 나은 성능");
      await expect(widget.locator(".slotbot-current-turn .m.u")).toBeInViewport();
      const down = widget.getByRole("button", { name: "맨 아래로 이동" });
      await expect(down).toBeVisible();
      await down.click();
      await expect.poll(() => widget.getByRole("log").evaluate(el => el.scrollHeight - el.scrollTop - el.clientHeight)).toBeLessThan(3);
      await expect(down).toBeHidden();
    }
    await widget.getByRole("textbox").fill("직접 만든 도구의 최종판정 근거는?");
    await widget.getByRole("button", { name: "질문 보내기" }).click();
    const candidate = widget.locator(".m.b").last();
    for (const evidence of ["직접 만든 도구: 판단 보류", "72/92 (78.3%)", "−23.3 ~ +12.5%p", "1원", "13.5%", "한도 초과"]) {
      await expect(candidate).toContainText(evidence);
    }
    await expect(candidate).not.toContainText("조건부 채택");
    await widget.getByRole("textbox").fill("월 3,000회·10,000회 비용 알려줘");
    await widget.getByRole("button", { name: "질문 보내기" }).click();
    const monthly = widget.locator(".m.b").last();
    await expect(monthly).toContainText("월 3,000회 기준: 지금 쓰는 도구 6,450원, 필요한 것만 4,380원, 직접 만든 도구 2,070원");
    await expect(monthly).toContainText("월 10,000회 기준: 지금 쓰는 도구 21,500원, 필요한 것만 14,600원, 직접 만든 도구 6,900원");
    await widget.getByRole("textbox").fill("판정 4가지가 뭐야?");
    await widget.getByRole("button", { name: "질문 보내기" }).click();
    await expect(widget.locator(".m.b").last()).toContainText("채택: 더 나은 성능");
    await widget.getByRole("textbox").fill("실험 77번 최종판정 근거는?");
    await widget.getByRole("button", { name: "질문 보내기" }).click();
    await expect(widget.locator(".m.b").last()).toContainText("해당 실제 실험의 결과 화면");
    expect(requests).toHaveLength(0);
  });
}

test("long answers retain their beginning and user scroll; jump to bottom is optional", async ({ page }) => {
  await mockApi(page, () => 10, []);
  const longAnswer = Array.from({ length: 40 }, (_, i) => `분석 문단 ${i + 1}: 후보 B의 안전성 및 성공률 관련 근거를 확인합니다.`).join("\n\n");
  let release!: () => void;
  let gate = new Promise<void>(resolve => { release = resolve; });
  await page.route("**/api/chat/ask", async route => {
    await gate;
    return route.fulfill({ json: { thread_id: thread, message: longAnswer, sections: [], next_action: null } });
  });
  await page.goto("/pricing");
  await page.getByRole("button", { name: "SlotBot에게 묻기", exact: true }).click();
  const widget = page.locator("#global-slotbot");
  const log = widget.getByRole("log");
  const down = widget.getByRole("button", { name: "맨 아래로 이동" });
  const send = async (question: string) => {
    await widget.getByRole("textbox").fill(question);
    await widget.getByRole("button", { name: "질문 보내기" }).click();
    await expect(widget.getByRole("status")).toHaveText("답변을 준비하고 있습니다…");
    await expect.poll(() => log.locator(".slotbot-current-turn").evaluate(el => {
      const box = el.parentElement!;
      return Math.abs(el.getBoundingClientRect().top - box.getBoundingClientRect().top - parseFloat(getComputedStyle(box).paddingTop));
    })).toBeLessThan(3);
  };
  await send("첫 번째 긴 답변 질문");
  const before = await log.evaluate(el => el.scrollTop);
  release();
  await expect(widget.getByText(/분석 문단 40:/)).toHaveCount(1);
  await expect.poll(() => log.evaluate((el, previous) => Math.abs(el.scrollTop - previous), before)).toBeLessThan(3);
  await expect(log.locator(".slotbot-current-turn .m.u")).toBeInViewport();
  await expect(down).toBeVisible();
  await down.click();
  await expect.poll(() => log.evaluate(el => el.scrollHeight - el.scrollTop - el.clientHeight)).toBeLessThan(3);
  await expect(down).toBeHidden();
  gate = new Promise<void>(resolve => { release = resolve; });
  await send("두 번째 긴 답변 질문");
  await log.evaluate(el => { el.scrollTop = 70; });
  await expect(down).toBeVisible();
  release();
  await expect(widget.getByText(/분석 문단 40:/)).toHaveCount(2);
  await expect.poll(() => log.evaluate(el => el.scrollTop)).toBe(70);
  await down.click();
  await expect.poll(() => log.evaluate(el => el.scrollHeight - el.scrollTop - el.clientHeight)).toBeLessThan(3);
});

test("short answer has no unnecessary bottom button and KRW display is integer-only", async ({ page }) => {
  await mockApi(page, () => 10, []);
  await page.route("**/api/chat/ask", route => route.fulfill({ json: { thread_id: thread,
    message: "비용 1,234.56원, 차이 -16.25원, 증가 +2.70원, 범위 -5.49~+6.52원. 성공률 98.75%, 응답 시간 2.43초.", sections: [], next_action: null } }));
  await page.goto("/pricing");
  await page.getByRole("button", { name: "SlotBot에게 묻기", exact: true }).click();
  const widget = page.locator("#global-slotbot");
  await widget.getByRole("textbox").fill("비용은 얼마야?");
  await widget.getByRole("button", { name: "질문 보내기" }).click();
  await expect(widget).toContainText("비용 1,235원, 차이 -16원, 증가 +3원, 범위 -5~+7원. 성공률 98.75%, 응답 시간 2.43초.");
  await expect(widget.getByRole("button", { name: "맨 아래로 이동" })).toBeHidden();
  await expect(widget.getByText("비용은 얼마야?", { exact: true })).toBeInViewport();
});
