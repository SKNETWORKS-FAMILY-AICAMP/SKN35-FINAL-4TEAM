import { expect, type Page, test } from "@playwright/test";

const me = { user_id: 1, name: "홍길동", email: "hong@example.com", plan: "free", providers: ["google"], comparisons_left: 1, plan_expires_at: null, subscription_krw: 9900 };
const plus = { ...me, plan: "subscription", comparisons_left: null, plan_expires_at: "2027-01-16T03:00:00+00:00" };

async function api(page: Page, account: object | null) {
  await page.route("**/api/auth/options", (route) => route.fulfill({ json: { providers: ["google"], consent_version: "draft-2" } }));
  await page.route("**/api/auth/me", (route) => account
    ? route.fulfill({ json: account }) : route.fulfill({ status: 401, json: { code: "invalid_spec", message: "로그인이 필요합니다." } }));
}

test("shows the order and opens the test payment window only after agreeing", async ({ page }) => {
  await api(page, me);
  const order = { client_key: "test_ck_x", order_id: "order-123456", order_name: "SlotAgent 구독 30일", amount_krw: 9900,
    success_url: "http://localhost:3000/api/payments/success", fail_url: "http://localhost:3000/api/payments/fail" };
  await page.route("**/api/payments", (route) => route.fulfill({ json: order }));
  await page.route("https://js.tosspayments.com/**", (route) => route.fulfill({ contentType: "text/javascript", body: `
    window.TossPayments = (key) => ({ payment: (c) => ({ requestPayment: async (r) => { window.sent = { key, ...c, ...r }; throw new Error("결제창을 닫았어요."); } }) });
    window.TossPayments.ANONYMOUS = "ANONYMOUS";` }));
  await page.goto("/checkout");
  await expect(page).toHaveTitle("Plus 결제 · SlotAgent");
  const card = page.getByRole("region", { name: "Plus 30일 이용권" });
  await expect(card).toContainText("결제 금액9,900원");
  await expect(card).toContainText("자동으로 다시 결제되지 않습니다");
  const pay = page.getByRole("button", { name: "9,900원 결제하기" });
  await expect(pay).toBeDisabled();
  await page.getByRole("checkbox", { name: "주문 내용을 확인했고 결제에 동의합니다." }).check();
  await pay.click();
  await expect(page.getByText("결제창을 닫았어요.")).toBeVisible();
  await expect(pay).toBeEnabled();
  expect(await page.evaluate(() => (window as unknown as { sent: object }).sent)).toEqual({
    key: "test_ck_x", customerKey: "ANONYMOUS", method: "CARD", amount: { currency: "KRW", value: 9900 }, orderId: order.order_id,
    orderName: order.order_name, successUrl: order.success_url, failUrl: order.fail_url });
});

test("brings the payment result from the login address back to checkout", async ({ page }) => {
  await api(page, plus);
  await page.goto("/login?payment=done");
  await expect(page).toHaveURL(/\/checkout\?payment=done$/);
  await expect(page.getByRole("heading", { name: "Plus 구독이 시작되었습니다" })).toBeVisible();
  await expect(page.getByText("2027. 1. 16.까지 이용할 수 있습니다.", { exact: false })).toBeVisible();
  await expect(page.getByRole("button", { name: /결제하기/ })).toHaveCount(0);
});

test("explains a cancelled payment and keeps the order open", async ({ page }) => {
  await api(page, me);
  await page.goto("/login?payment=cancelled");
  await expect(page).toHaveURL(/\/checkout\?payment=cancelled$/);
  await expect(page.getByRole("status").filter({ hasText: "결제를 취소했습니다." })).toBeVisible();
  await expect(page.getByRole("button", { name: "9,900원 결제하기" })).toBeVisible();
});

test("asks signed-out visitors to log in and tells subscribers they already have Plus", async ({ page }) => {
  await api(page, null);
  await page.goto("/checkout");
  await expect(page.getByRole("heading", { name: "로그인하고 결제해 주십시오" })).toBeVisible();
  await expect(page.getByRole("main").getByRole("link", { name: "로그인하기" })).toHaveAttribute("href", "/login");

  await page.unroute("**/api/auth/me");
  await page.route("**/api/auth/me", (route) => route.fulfill({ json: plus }));
  await page.goto("/checkout");
  await expect(page.getByRole("heading", { name: "이미 Plus를 쓰고 있습니다" })).toBeVisible();
  await expect(page.getByRole("button", { name: /결제하기/ })).toHaveCount(0);
});

test("waits for a price before taking payment", async ({ page }) => {
  await api(page, { ...me, subscription_krw: null });
  await page.goto("/checkout");
  await expect(page.getByRole("heading", { name: "아직 결제를 받지 않습니다" })).toBeVisible();
});
