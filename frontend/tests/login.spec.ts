import { expect, type Page, test } from "@playwright/test";

const me = { user_id: 1, name: "홍길동", email: null, plan: "free", providers: ["google"], comparisons_left: 1, plan_expires_at: null, subscription_krw: null };

async function api(page: Page, account: object | null, providers = ["google", "naver", "github"]) {
  await page.route("**/api/auth/options", (route) => route.fulfill({ json: { providers, consent_version: "draft-1" } }));
  await page.route("**/api/auth/me", (route) => account
    ? route.fulfill({ json: account }) : route.fulfill({ status: 401, json: { code: "invalid_spec", message: "로그인이 필요합니다." } }));
  await page.route("**/api/agents", (route) => route.fulfill({ json: { agents: [] } }));
}

async function captureLogin(page: Page, provider: string) {
  const bodies: unknown[] = [];
  await page.route(`**/api/auth/${provider}/login`, async (route) => {
    bodies.push(route.request().postDataJSON());
    await route.fulfill({ json: { authorize_url: "/login?error=cancelled" } });
  });
  return bodies;
}

test("sends consent only when checked and explains failures", async ({ page }) => {
  await api(page, null);
  const bodies = await captureLogin(page, "naver");
  await page.goto("/login?error=consent_required");
  await expect(page.getByRole("alert").filter({ hasText: "처음 오셨네요" })).toBeVisible();
  await page.getByRole("button", { name: "네이버로 계속하기" }).click();
  await expect(page.getByText("로그인을 취소했어요.")).toBeVisible();
  await page.getByLabel("개인정보 수집·이용에 동의해요").check();
  await page.getByRole("button", { name: "네이버로 계속하기" }).click();
  await expect.poll(() => bodies).toEqual([{}, { consent_version: "draft-1" }]);
});

test("shows account, links another provider and logs out", async ({ page }) => {
  await api(page, me);
  const bodies = await captureLogin(page, "github");
  await page.goto("/");
  await page.getByRole("link", { name: "홍길동" }).click();
  await expect(page.getByRole("heading", { name: "내 계정" })).toBeVisible();
  await expect(page.getByText("1회", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Google 연결하기" })).toHaveCount(0);
  await page.getByRole("button", { name: "GitHub 연결하기" }).click();
  await expect.poll(() => bodies).toEqual([{ link: true }]);
  await expect(page.getByText("로그인을 취소했어요.")).toBeVisible();
  await page.route("**/api/auth/logout", async (route) => { await api(page, null); await route.fulfill({ status: 204 }); });
  await page.getByRole("button", { name: "로그아웃" }).click();
  await expect(page.getByRole("heading", { name: "로그인", exact: true })).toBeVisible();
});

test("hides login when the server has it turned off", async ({ page }) => {
  await api(page, null, []);
  await page.goto("/login");
  await expect(page.getByText("이 서버는 로그인을 켜지 않았어요.")).toBeVisible();
  const options = page.waitForResponse("**/api/auth/options");
  await page.goto("/");
  await options;
  await expect(page.getByRole("link", { name: "로그인" })).toHaveCount(0);
});

test("archives an agent and explains why it cannot be restored", async ({ page }) => {
  await api(page, me);
  let archived = false;
  await page.route("**/api/agents", (route) => route.fulfill({ json: { agents: [{ agent_id: 7, name: "운영 도우미", archived }] } }));
  await page.route("**/api/agents/7/archive", (route) => { archived = true; return route.fulfill({ json: { agent_id: 7, archived } }); });
  await page.route("**/api/agents/7/restore", (route) =>
    route.fulfill({ status: 422, json: { code: "limit_exceeded", message: "무료 요금제는 3개까지예요." } }));
  await page.goto("/login");
  await page.getByRole("button", { name: "운영 도우미 #7 보관하기" }).click();
  await expect(page.getByText("보관됨")).toBeVisible();
  await page.getByRole("button", { name: "운영 도우미 #7 되돌리기" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "3개까지" })).toBeVisible();
  await expect(page.getByRole("button", { name: "운영 도우미 #7 되돌리기" })).toBeEnabled();
});

test("opens the test payment window with the server's order", async ({ page }) => {
  await api(page, { ...me, subscription_krw: 9900 });
  const order = { client_key: "test_ck_x", order_id: "order-123456", order_name: "SlotAgent 구독 30일", amount_krw: 9900,
    success_url: "http://localhost:3000/api/payments/success", fail_url: "http://localhost:3000/api/payments/fail" };
  await page.route("**/api/payments", (route) => route.fulfill({ json: order }));
  await page.route("https://js.tosspayments.com/**", (route) => route.fulfill({ contentType: "text/javascript", body: `
    window.TossPayments = (key) => ({ payment: (c) => ({ requestPayment: async (r) => { window.sent = { key, ...c, ...r }; throw new Error("결제창을 닫았어요."); } }) });
    window.TossPayments.ANONYMOUS = "ANONYMOUS";` }));
  await page.goto("/login");
  const pay = page.getByRole("button", { name: "9,900원으로 30일 구독하기" });
  await pay.click();
  await expect(page.getByText("결제창을 닫았어요.")).toBeVisible();
  await expect(pay).toBeEnabled();
  expect(await page.evaluate(() => (window as unknown as { sent: object }).sent)).toEqual({
    key: "test_ck_x", customerKey: "ANONYMOUS", method: "CARD", amount: { currency: "KRW", value: 9900 }, orderId: order.order_id,
    orderName: order.order_name, successUrl: order.success_url, failUrl: order.fail_url });
});

test("shows the subscription after payment", async ({ page }) => {
  await api(page, { ...me, plan: "subscription", comparisons_left: null, plan_expires_at: "2027-01-16T03:00:00+00:00", subscription_krw: 9900 });
  await page.goto("/login?payment=done");
  await expect(page.getByText("구독이 시작됐어요.")).toBeVisible();
  await expect(page.getByText("구독 (2027. 1. 16.까지)")).toBeVisible();
  await expect(page.getByText("제한 없음")).toBeVisible();
  await expect(page.getByRole("button", { name: /구독하기/ })).toHaveCount(0);
});
