import { expect, type Page, test } from "@playwright/test";

const me = { user_id: 1, name: "홍길동", email: null, plan: "free", providers: ["google"] };

async function api(page: Page, account: object | null, providers = ["google", "naver", "github"]) {
  await page.route("**/api/auth/options", (route) => route.fulfill({ json: { providers, consent_version: "draft-1" } }));
  await page.route("**/api/auth/me", (route) => account
    ? route.fulfill({ json: account }) : route.fulfill({ status: 401, json: { code: "invalid_spec", message: "로그인이 필요합니다." } }));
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
