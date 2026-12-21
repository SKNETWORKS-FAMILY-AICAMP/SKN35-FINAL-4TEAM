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

test("asks for consent before leaving for the provider and sends it", async ({ page }) => {
  await api(page, null);
  const bodies = await captureLogin(page, "naver");
  const box = page.getByLabel("개인정보 수집·이용 동의 (필수)");
  await page.goto("/login?error=consent_required");
  await expect(page.getByRole("alert").filter({ hasText: "가입하려면" })).toBeVisible();
  await expect(box).toBeFocused();
  await expect(box).toHaveAttribute("aria-invalid", "true");
  await page.goto("/login");
  // 동의하지 않고 누르면 소셜 로그인으로 가지 않고 그 자리에서 동의를 묻는다
  await page.getByRole("button", { name: "네이버로 계속하기" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "먼저 동의해 주세요" })).toBeVisible();
  await expect(box).toBeFocused();
  expect(bodies).toEqual([]);
  const terms = page.getByRole("dialog", { name: "개인정보 수집·이용 동의" });
  await page.getByRole("button", { name: "동의 내용 보기" }).click();
  await expect(terms.getByText("수집 항목")).toBeVisible();
  await expect(terms).toContainText("문서 버전 draft-1");
  await terms.getByRole("button", { name: "닫기" }).click();
  await expect(terms).toBeHidden();
  await expect(box).not.toBeChecked();
  await page.getByRole("button", { name: "동의 내용 보기" }).click();
  await terms.getByRole("button", { name: "동의하기" }).click();
  await expect(box).toBeChecked();
  await expect(page.getByText("먼저 동의해 주세요")).toHaveCount(0);
  await page.getByRole("button", { name: "네이버로 계속하기" }).click();
  await expect.poll(() => bodies).toEqual([{ consent_version: "draft-1" }]);
  await expect(page.getByText("로그인을 취소했어요.")).toBeVisible();
});

test("lets existing accounts sign in when the server's consent document changed", async ({ page }) => {
  await api(page, null);
  await page.route("**/api/auth/options", (route) => route.fulfill({ json: { providers: ["google", "github"], consent_version: "draft-2" } }));
  const bodies = await captureLogin(page, "google");
  await page.goto("/login");
  await expect(page.getByText("이미 가입한 계정으로만 로그인할 수 있어요")).toBeVisible();
  await expect(page.getByRole("checkbox")).toHaveCount(0);
  await page.getByRole("button", { name: "Google로 계속하기" }).click();
  await expect.poll(() => bodies).toEqual([{}]);
});

test("drops consent when the document changes between loading and signing in", async ({ page }) => {
  await api(page, null);
  let version = "draft-1";
  await page.unroute("**/api/auth/options");
  await page.route("**/api/auth/options", (route) => route.fulfill({ json: { providers: ["google"], consent_version: version } }));
  await page.route("**/api/auth/google/login", (route) => route.fulfill({ status: 422, json: { code: "invalid_spec", message: "동의 문서가 바뀌었습니다. 다시 읽고 동의해 주세요." } }));
  await page.goto("/login");
  await page.getByLabel("개인정보 수집·이용 동의 (필수)").check();
  version = "draft-2";
  await page.getByRole("button", { name: "Google로 계속하기" }).click();
  await expect(page.locator("#login-error")).toContainText("동의 문서가 새로 바뀌었어요");
  await expect(page.getByRole("checkbox")).toHaveCount(0);
  await expect(page.getByText("이미 가입한 계정으로만 로그인할 수 있어요")).toBeVisible();
});

test("keeps provider logos beside their labels and the consent box beside its text at 320px", async ({ page }) => {
  await api(page, null);
  await page.setViewportSize({ width: 320, height: 720 });
  await page.goto("/login?error=consent_required");
  for (const name of ["Google", "네이버", "GitHub"]) {
    const button = page.getByRole("button", { name: `${name}로 계속하기` });
    const gap = await button.evaluate((el) => el.querySelector("span:not(.provider-logo)")!.getBoundingClientRect().left - el.querySelector(".provider-logo")!.getBoundingClientRect().right);
    expect(gap).toBeGreaterThanOrEqual(10);
  }
  const box = await page.getByRole("checkbox").boundingBox();
  const text = await page.getByText("개인정보 수집·이용 동의 (필수)").boundingBox();
  expect(Math.abs((box!.y + box!.height / 2) - (text!.y + Math.min(text!.height, 26) / 2))).toBeLessThan(14);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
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
  await page.getByRole("main").getByRole("button", { name: "로그아웃", exact: true }).click();
  await page.getByRole("dialog", { name: "로그아웃할까요?" }).getByRole("button", { name: "로그아웃하기" }).click();
  await expect(page.getByRole("heading", { name: "로그인", exact: true })).toBeVisible();
});

test("shows a login button before login and my page after login", async ({ page }) => {
  const menu = page.getByRole("navigation", { name: "주 메뉴" });
  const login = page.getByRole("link", { name: "로그인", exact: true });
  const myPage = menu.getByRole("button", { name: "설정", exact: true });
  await api(page, null);
  await page.goto("/");
  await expect(login).toBeVisible();
  await expect(menu).toHaveCount(0); // 로그인 전 홈에는 작업 메뉴도, 첫 비교 시작 버튼도 없음
  await expect(page.getByRole("button", { name: "첫 비교 시작하기" })).toHaveCount(0);
  await page.getByRole("button", { name: "결과 예시 먼저 보기", exact: true }).first().click();
  await expect(login).toBeVisible();
  await expect(myPage).toHaveCount(0);
  await expect(page.locator(".side-team")).toHaveCount(0);
  for (const name of ["새 비교", "내 에이전트", "비교 기록"]) await expect(menu.getByRole("button", { name, exact: true })).toHaveCount(0);
  const home = menu.getByRole("button", { name: "홈", exact: true }).or(page.getByRole("button", { name: "SlotAgent 홈으로" }));
  await home.click();
  await expect(page.getByRole("heading", { name: "끼워 보고 결정하세요" })).toBeVisible();
  await api(page, me);
  await page.goto("/");
  await expect(myPage).toBeVisible();
  await expect(page.getByRole("button", { name: "첫 비교 시작하기" })).toBeVisible();
  await expect(login).toHaveCount(0);
  for (const name of ["새 비교", "내 에이전트", "비교 기록"]) await expect(menu.getByRole("button", { name, exact: true })).toBeVisible();
  await myPage.click();
  await expect(page.getByRole("heading", { name: "설정", exact: true })).toBeVisible();
  await expect(page.getByText("무료 요금제 · 남은 비교 1회")).toBeVisible();
  await expect(page.locator(".side-team")).toContainText("홍길동무료 요금제");
  await page.getByRole("link", { name: "내 계정 보기" }).click();
  await expect(page.getByRole("heading", { name: "내 계정" })).toBeVisible();
});

test("logs out from the header and reports a failure", async ({ page }) => {
  await api(page, me);
  let calls = 0;
  await page.route("**/api/auth/logout", (route) => { calls += 1; return route.fulfill({ status: 503, json: { message: "x" } }); });
  await page.goto("/");
  const leave = page.getByRole("button", { name: "로그아웃", exact: true });
  const confirm = page.getByRole("dialog", { name: "로그아웃할까요?" });
  await leave.click();
  await page.keyboard.press("Escape"); // 취소하면 아무 요청도 보내지 않음
  await expect(confirm).toBeHidden();
  expect(calls).toBe(0);
  await leave.click();
  await expect(confirm.getByRole("button", { name: "취소" })).toBeFocused();
  await confirm.getByRole("button", { name: "로그아웃하기" }).click();
  await expect(confirm.getByText("로그아웃하지 못했어요.")).toBeVisible();
  await confirm.getByRole("button", { name: "취소" }).click();
  await page.getByRole("navigation", { name: "주 메뉴" }).getByRole("button", { name: "새 비교", exact: true }).click();
  await expect(leave).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
  await page.route("**/api/auth/logout", async (route) => { await api(page, null); await route.fulfill({ status: 204 }); });
  await leave.click();
  await confirm.getByRole("button", { name: "로그아웃하기" }).click();
  await expect(page.getByRole("link", { name: "로그인", exact: true })).toBeVisible();
  await expect(leave).toHaveCount(0);
});

test("hides login when the server has it turned off", async ({ page }) => {
  await api(page, null, []);
  await page.goto("/login");
  await expect(page.getByText("지금은 로그인을 쓰지 않는 환경이에요.", { exact: false })).toBeVisible();
  const options = page.waitForResponse("**/api/auth/options");
  await page.goto("/");
  await options;
  await expect(page.getByRole("link", { name: "로그인" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "설정" })).toHaveCount(0);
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

test("shows a one-time runner link code only for runner agents", async ({ page }) => {
  await api(page, me);
  await page.route("**/api/agents", (route) => route.fulfill({ json: { agents: [
    { agent_id: 8, name: "러너 도우미", archived: false, runner: true },
    { agent_id: 7, name: "운영 도우미", archived: false, runner: false },
  ] } }));
  await page.route("**/api/agents/8/runner/link-code", (route) =>
    route.fulfill({ json: { connection_code: "code-abc", expires_at: "2026-12-21T06:10:00+00:00" } }));
  await page.goto("/login");
  await expect(page.getByRole("button", { name: "운영 도우미 #7 러너 연결 코드 받기" })).toHaveCount(0);
  await page.getByRole("button", { name: "러너 도우미 #8 러너 연결 코드 받기" }).click();
  const panel = page.getByRole("status").filter({ hasText: "한 번만" });
  await expect(panel).toContainText("code-abc");
  await expect(panel).toContainText("slotagent.runner login --base-url http://localhost:3000 --profile agent-8");
  await expect(panel).toContainText("ANTHROPIC_API_KEY");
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

test("shows which provider is working and keeps a way forward when login is unavailable", async ({ page }) => {
  await api(page, null);
  let release = () => {};
  await page.route("**/api/auth/google/login", async (route) => { await new Promise<void>((done) => { release = done; }); await route.fulfill({ status: 500, json: { message: "서버 오류입니다." } }); });
  await page.goto("/login");
  await expect(page).toHaveTitle("로그인 · SlotAgent");
  await page.getByLabel("개인정보 수집·이용 동의 (필수)").check();
  await page.getByRole("button", { name: "Google로 계속하기" }).click();
  const going = page.getByRole("button", { name: "Google로 이동하는 중…" });
  await expect(going).toHaveAttribute("aria-busy", "true");
  await expect(page.getByRole("button", { name: "GitHub로 계속하기" })).toBeDisabled();
  release();
  const alert = page.locator("#login-error");
  await expect(alert).toHaveText("요청을 처리하지 못했어요. 잠시 뒤 다시 시도해 주세요.");
  await expect(alert).toBeFocused();
  await expect(page.getByRole("button", { name: "Google로 계속하기" })).toBeEnabled();

  await page.unroute("**/api/auth/options");
  await page.route("**/api/auth/options", (route) => route.fulfill({ json: { providers: [], consent_version: null } }));
  await page.goto("/login");
  await expect(page.getByText("지금은 로그인을 쓰지 않는 환경이에요.", { exact: false })).toBeVisible();
  await expect(page.getByRole("link", { name: "로그인 없이 예시로 비교해 보기" })).toBeVisible();

  await page.unroute("**/api/auth/options");
  await page.route("**/api/auth/options", (route) => route.abort());
  await page.goto("/login");
  await expect(page.getByRole("button", { name: "다시 시도하기" })).toBeVisible();
  await expect(page.getByRole("link", { name: "로그인 없이 예시로 비교해 보기" })).toBeVisible();
});

test("marks a finished payment as good news and names the account page", async ({ page }) => {
  await api(page, { ...me, plan: "subscription", comparisons_left: null, plan_expires_at: "2027-01-20T00:00:00Z" });
  await page.goto("/login?payment=done");
  await expect(page.locator(".banner.ok")).toContainText("구독이 시작됐어요");
  await expect(page).toHaveTitle("내 계정 · SlotAgent");
  const logout = page.getByRole("main").getByRole("button", { name: "로그아웃", exact: true });
  expect((await logout.boundingBox())!.height).toBeGreaterThanOrEqual(44);
  await page.goto("/login?error=login_required");
  await expect(page.locator("#login-error")).toHaveText("연결 요청 시간이 지났어요. 아래에서 다시 연결해 주세요.");
});
