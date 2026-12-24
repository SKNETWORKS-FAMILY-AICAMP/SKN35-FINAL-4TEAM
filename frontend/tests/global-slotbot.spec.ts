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
          answer: "최초 최종 분석 완료 시점부터 7일 동안 조회할 수 있어요.", lines: [], citations: [],
          answer_citations: [{ heading: "조회 기간", document_version: "0.2", quote: "7일", path: "manual.md", content_sha256: "test" }]
        }
      }] } });
    }
    if (path === "/api/agents") return route.fulfill({ json: { agents: [] } });
    return route.fulfill({ status: 404, json: { message: "테스트용 미지원 요청" } });
  });
}

test("signed-in SlotBot uses the same API on every page and preserves general thread", async ({ page }) => {
  const requests: Record<string, unknown>[] = [];
  await mockApi(page, () => 10, requests);
  for (const [index, path] of ["/", "/?view=agents", "/?view=history", "/?view=test", "/pricing", "/method", "/live", "/api-diagnostics", "/api-diagnostics/compare"].entries()) {
    await page.goto(path);
    const opener = page.getByRole("button", { name: "SlotBot에게 묻기", exact: true });
    await expect(opener).toHaveCount(1);
    await opener.click();
    const widget = page.getByRole("complementary", { name: "SlotBot 채팅" });
    await expect(widget).toContainText("실제 답변");
    await widget.getByRole("textbox", { name: "SlotBot에게 질문" }).fill("무료 결과는 며칠 볼 수 있어?");
    await widget.getByRole("button", { name: "질문 보내기" }).click();
    await expect(widget).toContainText("7일 동안 조회");
    await expect(widget.getByText("출처 · 조회 기간 · 매뉴얼 v0.2")).toBeVisible();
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
  await page.goto("/pricing");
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
  await page.goto("/method");
  await page.locator(".global-slotbot-fab").click();
  await widget.getByRole("textbox").fill("그 기간은 언제부터야?");
  await widget.getByRole("button", { name: "질문 보내기" }).click();
  await expect(widget).toContainText("7일 동안 조회");
  expect(requests).toHaveLength(2);
  expect(requests[1].thread_id).toBe(thread);
});
