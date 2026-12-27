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

test("signed-in SlotBot uses the same API on every page and preserves general thread", async ({ page }) => {
  const requests: Record<string, unknown>[] = [];
  await mockApi(page, () => 10, requests);
  for (const [index, path] of ["/", "/?view=agents", "/?view=history", "/?view=test", "/pricing", "/method", "/faq", "/contact", "/live", "/api-diagnostics", "/api-diagnostics/compare"].entries()) {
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
    expect(requests[index]).toMatchObject({ thread_id: index ? thread : null, text: "무료 결과는 며칠 볼 수 있어?" });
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
    expect(requests[index]).toMatchObject({ experiment_id: entry.id, thread_id: index === 2 ? thread : null });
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

test("SlotBot is absent from login, signup and account management and restores its thread afterward", async ({ page }) => {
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
  expect(requests[1].thread_id).toBe(thread);
});


test("initial suggestions disappear immediately on send; pending question and spinner appear once", async ({ page }) => {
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
  await suggestions.getByRole("button", { name: "최근 실험 결과를 보여줘" }).click();
  try {
    await expect(suggestions).toHaveCount(0);
    await expect(widget.getByText("최근 실험 결과를 보여줘", { exact: true })).toHaveCount(1);
    await expect(widget.getByRole("status")).toHaveText("답변을 준비하고 있어요…");
    await expect(widget.locator(".global-slotbot-loading svg")).toBeVisible();
    await expect(widget.getByRole("textbox")).toBeDisabled();
    await expect(widget.getByRole("button", { name: "조회 중" })).toBeDisabled();
    await expect.poll(() => requests.length).toBe(1);
  } finally { release(); }
  await expect(widget.getByText("테스트 답변", { exact: true })).toBeVisible();
  await expect(widget.getByText("최근 실험 결과를 보여줘", { exact: true })).toHaveCount(1);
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

test("reload restores authorized history, honors redactions and hides suggestions", async ({ page }) => {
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
  await expect(widget.getByRole("alert")).toContainText("이전 대화를 불러오지 못했어요");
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
  await expect(hint).toContainText("안녕하세요! SlotBot입니다.");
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
    await expect(hint).toContainText("궁금한 점을 물어보세요.");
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
  await expect(widget.getByText("ChatBot 사용법", { exact: true })).toBeVisible();
  await expect(widget.locator(".global-slotbot-answer strong")).toHaveText("SlotBot");
  await expect(widget.locator(".global-slotbot-answer")).toContainText("SlotBot과 SlotBot 안내:");
  await expect(widget.locator(".global-slotbot-answer code")).toHaveText("ChatBot");
});


test("statistical diagnostic does not imply missing verdict or trial history", async ({ page }) => {
  await mockApi(page, () => 10, []);
  await page.route("**/api/chat/ask", route => route.fulfill({ json: {
    thread_id: thread, message: "", next_action: null, sections: [{
      kind: "result", available: true, data: {
        experiment_id: 7, analysis_id: 11, report_ids: [21], verdict: null, diagnostic_only: true,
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
  await expect(widget).toContainText("평가 유형이 1개뿐");
  await expect(widget).not.toContainText("리포트에 종합 판정이 없어요");
  await expect(widget).not.toContainText("확인할 수 있는 채점 기록이 없어요");
});

test("structured membership table and focused result avoid unrelated cards", async ({ page }) => {
  await mockApi(page, () => 10, []);
  let turn = 0;
  await page.route("**/api/chat/ask", async route => {
    turn++;
    const sections = turn === 1 ? [{ kind: "guide", available: true, data: {
      found: true, answer: "항목 | 무료 | 유료", lines: [], citations: [],
      table: { headers: ["항목", "무료", "유료"], rows: [["조회 기간", "7일", "제한 없음"]], note: "최초 최종 분석 기준" },
    }}] : [{ kind: "result", available: true, data: turn === 2 ? {
      experiment_id: 7, analysis_id: 11, report_ids: [21], verdict: null, focused: true, diagnostic_only: true,
      metrics: ["성공률 차이 +0.0%p"], notes: ["실험 전제"], trials: [],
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
  await ask("성공률 차이");
  const metric = widget.getByRole("article").last();
  await expect(metric).toContainText("성공률 차이 +0.0%p");
  await expect(metric).not.toContainText("실행 기록");
  await expect(metric).not.toContainText("리포트 PDF 다운로드");
  await expect(metric.getByText("실험 전제")).not.toBeVisible();
  await metric.getByText("결과 해석 시 유의사항").click();
  await expect(metric.getByText("실험 전제")).toBeVisible();
  await ask("리포트 다운로드");
  const report = widget.getByRole("article").last();
  await expect(report).toContainText("기존 PDF 리포트가 준비됐어요");
  await expect(report).not.toContainText("판단 보류");
  await expect(report).not.toContainText("성공률 차이");
  await expect(report).toContainText("리포트 PDF 다운로드");
});
