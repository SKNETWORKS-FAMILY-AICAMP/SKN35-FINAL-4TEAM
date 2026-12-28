import { readFileSync } from "node:fs";
import { expect, type Page, test } from "@playwright/test";
import runnerSpec from "../public/examples/runner-spec.json";

const me = { user_id: 1, name: "홍길동", email: null, plan: "free", providers: ["google"], comparisons_left: 1, plan_expires_at: null, subscription_krw: null };

async function api(page: Page, account: object | null, providers = ["google", "naver", "github"]) {
  await page.route("**/api/auth/options", (route) => route.fulfill({ json: { providers, consent_version: "draft-2" } }));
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

test("signs in without asking first and asks a new user once after the provider", async ({ page }) => {
  await api(page, null);
  const bodies = await captureLogin(page, "naver");
  await page.goto("/login");
  await expect(page.getByRole("checkbox")).toHaveCount(0);
  await expect(page.getByText("처음이면 로그인한 뒤 개인정보 수집·이용 동의를 한 번 받아요.")).toBeVisible();
  await expect(page.getByRole("link", { name: "로그인 없이 예시로 비교해 보기" })).toHaveCount(0); // 로그인을 쓸 수 있으면 로그인만 권한다
  // 동의 없이 바로 소셜 로그인으로 간다. 이미 가입한 사람은 이대로 끝난다
  await page.getByRole("button", { name: "NAVER로 계속하기" }).click();
  await expect.poll(() => bodies).toEqual([{}]);
  // 처음 온 사람은 서버가 저장하지 않고 돌려보낸다. 그때 방금 다녀온 서비스로 동의를 묻는다
  await page.goto("/login?error=consent_required");
  const title = page.getByRole("heading", { name: "회원가입", exact: true });
  await expect(title).toBeFocused();
  await expect(page.getByText("수집 항목")).toBeVisible();
  await expect(page.getByText("탈퇴 뒤 1년")).toBeVisible();
  await expect(page.getByText(/초안이에요|문서 버전/)).toHaveCount(0); // 초안 안내는 지웠다
  await expect(page.getByRole("button", { name: /로 가입하기$/ })).toHaveCount(1);
  await page.getByRole("button", { name: "동의하고 NAVER로 가입하기" }).click();
  await expect.poll(() => bodies).toEqual([{}, { consent_version: "draft-2" }]);
  await expect(page.getByText("로그인을 취소했어요.")).toBeVisible();
});

test("declining consent saves nothing and returns to the login buttons", async ({ page }) => {
  await api(page, null);
  await page.goto("/login?error=consent_required"); // 어느 서비스였는지 모르면 모두 보여 준다
  await expect(page.getByRole("button", { name: /^동의하고 .+로 가입하기$/ })).toHaveCount(3);
  await page.getByRole("button", { name: "동의하지 않기" }).click();
  await expect(page.getByText("동의하지 않아 가입하지 않았어요. 저장한 정보는 없어요.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Google로 계속하기" })).toBeVisible();
  await expect(page).toHaveURL(/\/login$/);
});

// 서버가 처음 다녀온 결과를 서명 쿠키에 보관하는 흐름 (① 12/21 회신의 응답 모양)
async function signupApi(page: Page, waiting: object | null, post: { status: number; json?: object } = { status: 200, json: { signed_up: true } }) {
  const calls: { method: string; body: unknown }[] = [];
  await page.route("**/api/auth/signup", async (route) => {
    const method = route.request().method();
    calls.push({ method, body: method === "POST" ? route.request().postDataJSON() : null });
    if (method === "GET") return waiting ? route.fulfill({ json: waiting }) : route.fulfill({ status: 404, json: { code: "not_found", message: "가입 대기가 없습니다." } });
    if (method === "DELETE") return route.fulfill({ status: 204, body: "" });
    return route.fulfill({ status: post.status, json: post.json ?? { code: "not_found", message: "가입 대기가 없습니다." } });
  });
  return calls;
}

test("finishes a pending sign-up with consent and without another provider trip", async ({ page }) => {
  await api(page, null);
  const calls = await signupApi(page, { provider: "google", name: "홍길동", email: "hong@example.com" });
  const trips = await captureLogin(page, "google");
  await page.goto("/login?signup=1");
  await expect(page.getByRole("heading", { name: "회원가입", exact: true })).toBeFocused();
  await expect(page.getByText("Google 계정 hong@example.com으로 가입해요.")).toBeVisible();
  await expect(page.getByText("수집 항목")).toBeVisible();
  await expect(page.getByText("탈퇴 뒤 1년")).toBeVisible();
  const expectedHome = new URL("/", page.url()).href;
  await page.getByRole("button", { name: "동의하고 가입하기" }).click();
  await expect(page).toHaveURL(expectedHome);
  expect(calls.filter((c) => c.method === "POST")).toEqual([{ method: "POST", body: { consent_version: "draft-2" } }]);
  expect(trips).toEqual([]);
});

test("a pending sign-up can be linked to an existing account instead", async ({ page }) => {
  await api(page, null);
  const calls = await signupApi(page, { provider: "naver", name: "김네이버", email: null });
  const trips = await captureLogin(page, "google");
  await page.goto("/login?error=join_not_found&signup=1"); // 없는 계정을 골랐다 돌아와도 가입 대기는 남는다
  await expect(page.locator("#login-error")).toContainText("그 로그인으로 가입한 계정이 없어요.");
  await expect(page.getByRole("button", { name: "NAVER 계정에 연결하기" })).toHaveCount(0);
  await page.getByRole("button", { name: "Google 계정에 연결하기" }).click();
  await expect.poll(() => trips).toEqual([{ join: true }]);
  expect(calls.filter((c) => c.method !== "GET")).toEqual([]);
});

test("an expired pending sign-up sends the user back to the login buttons", async ({ page }) => {
  await api(page, null);
  await signupApi(page, null);
  await page.goto("/login?signup=1");
  const alert = page.locator("#login-error");
  await expect(alert).toHaveText("가입 시간이 지났어요. 다시 로그인해 주세요.");
  await expect(alert).toBeFocused();
  await expect(page.getByRole("button", { name: "Google로 계속하기" })).toBeVisible();
  await expect(page).toHaveURL(/\/login$/);
});

test("a sign-up that expires while reading and a declined one both save nothing", async ({ page }) => {
  await api(page, null);
  let calls = await signupApi(page, { provider: "naver", name: "김네이버", email: null }, { status: 404 }); // 읽는 사이 만료
  await page.goto("/login?signup=1");
  await expect(page.getByText("NAVER 계정으로 가입해요.")).toBeVisible();
  await page.getByRole("button", { name: "동의하고 가입하기" }).click();
  await expect(page.locator("#login-error")).toHaveText("가입 시간이 지났어요. 다시 로그인해 주세요.");
  await expect(page.getByRole("button", { name: "NAVER로 계속하기" })).toBeVisible();

  await page.unroute("**/api/auth/signup");
  calls = await signupApi(page, { provider: "naver", name: "김네이버", email: null });
  await page.goto("/login?signup=1");
  await page.getByRole("button", { name: "동의하지 않기" }).click();
  await expect(page.getByText("동의하지 않아 가입하지 않았어요. 저장한 정보는 없어요.")).toBeVisible();
  await expect.poll(() => calls.map((c) => c.method)).toEqual(["GET", "DELETE"]);
});

test("lets existing accounts sign in when the server's consent document changed", async ({ page }) => {
  await api(page, null);
  await page.route("**/api/auth/options", (route) => route.fulfill({ json: { providers: ["google", "github"], consent_version: "draft-3" } }));
  const bodies = await captureLogin(page, "google");
  await page.goto("/login");
  await expect(page.getByText("이미 가입한 계정으로만 로그인할 수 있어요")).toBeVisible();
  await page.getByRole("button", { name: "Google로 계속하기" }).click();
  await expect.poll(() => bodies).toEqual([{}]);
  await page.goto("/login?error=consent_required");
  await expect(page.getByRole("heading", { name: "아직 가입할 수 없어요" })).toBeVisible();
  await expect(page.getByRole("button", { name: /가입하기/ })).toHaveCount(0);
});

test("stops the sign-up when the document changes between loading and agreeing", async ({ page }) => {
  await api(page, null);
  let version = "draft-2";
  await page.unroute("**/api/auth/options");
  await page.route("**/api/auth/options", (route) => route.fulfill({ json: { providers: ["google"], consent_version: version } }));
  await page.route("**/api/auth/google/login", (route) => route.fulfill({ status: 422, json: { code: "invalid_spec", message: "동의 문서가 바뀌었습니다. 다시 읽고 동의해 주세요." } }));
  await page.goto("/login?error=consent_required");
  const agree = page.getByRole("button", { name: "동의하고 Google로 가입하기" });
  await expect(agree).toBeVisible(); // 화면이 draft-2 문서를 받은 뒤에 서버 문서가 바뀐다
  version = "draft-3";
  await agree.click();
  await expect(page.locator("#login-error")).toContainText("동의 문서가 새로 바뀌었어요");
  await expect(page.getByRole("heading", { name: "아직 가입할 수 없어요" })).toBeVisible();
});

test("keeps provider logos beside their labels at 320px", async ({ page }) => {
  await api(page, null);
  await page.setViewportSize({ width: 320, height: 720 });
  for (const [url, label] of [["/login", "{}로 계속하기"], ["/login?error=consent_required", "동의하고 {}로 가입하기"]]) {
    await page.goto(url);
    for (const name of ["Google", "NAVER", "GitHub"]) {
      const button = page.getByRole("button", { name: label.replace("{}", name) });
      const gap = await button.evaluate((el) => el.querySelector("span:not(.provider-logo)")!.getBoundingClientRect().left - el.querySelector(".provider-logo")!.getBoundingClientRect().right);
      expect(gap).toBeGreaterThanOrEqual(10);
    }
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
  }
});

test("shows account, links another provider and logs out", async ({ page }) => {
  await api(page, me);
  const bodies = await captureLogin(page, "github");
  await page.goto("/");
  await expect(page.getByRole("link", { name: "홍길동" })).toHaveCount(0); // 위쪽에는 이름 대신 설정 버튼을 둔다
  await page.getByRole("link", { name: "설정", exact: true }).click();
  await expect(page.getByRole("heading", { name: "설정", exact: true })).toBeVisible();
  await expect(page.locator("#settings-account")).toContainText("홍길동");
  await page.goto("/login");
  await expect(page.getByRole("heading", { name: "내 계정" })).toBeVisible();
  await expect(page.getByText("1회", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Google 연결하기" })).toHaveCount(0);
  await page.getByRole("button", { name: "GitHub 연결하기" }).click();
  await expect.poll(() => bodies).toEqual([{ link: true }]);
  await expect(page.getByText("로그인을 취소했어요.")).toBeVisible();
  await page.route("**/api/auth/logout", async (route) => { await api(page, null); await route.fulfill({ status: 204 }); });
  await page.getByRole("main").getByRole("button", { name: "로그아웃", exact: true }).click();
  await page.getByRole("dialog", { name: "로그아웃할까요?" }).getByRole("button", { name: "로그아웃하기" }).click();
  await expect(page.getByRole("heading", { name: "SlotAgent 로그인", exact: true })).toBeVisible();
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
  await expect(page.getByRole("button", { name: "결과 예시 먼저 보기" })).toHaveCount(0);
  const registers = page.getByRole("link", { name: "내 에이전트 등록하기" }); // 첫 화면과 맨 아래. 로그인 전이면 로그인부터
  await expect(registers).toHaveCount(2);
  for (const link of await registers.all()) await expect(link).toHaveAttribute("href", "/login");
  // 예시 비교는 로그인한 뒤에만. 대신 예시 결과는 읽기 전용으로 바로 볼 수 있다(첫 화면·맨 아래·바닥글)
  const examples = page.getByRole("link", { name: /예시 결과 (바로 )?보기/ });
  await expect(examples).toHaveCount(3);
  for (const link of await examples.all()) await expect(link).toHaveAttribute("href", "/?view=result&example=1");
  await expect(page.getByRole("button", { name: /예시로 비교해 보기|예시 체험/ })).toHaveCount(0);
  const footer = page.locator(".hm-footer"); // 바닥글이 main 안에 있어 contentinfo 역할이 없다
  await expect(footer.getByRole("link", { name: /GitHub/ })).toHaveAttribute("target", "_blank");
  for (const name of ["개인정보처리방침", "이용약관", "데이터 처리 안내"]) { // 정책 문서는 팝업으로 열고, 닫으면 누른 버튼으로 돌아온다
    const open = footer.getByRole("button", { name, exact: true });
    await open.click();
    const dialog = page.getByRole("dialog", { name });
    await expect(dialog).toBeVisible();
    await expect(dialog).toContainText("법률 검토 전"); // 초안이라는 표시
    await dialog.getByRole("button", { name: "확인" }).click();
    await expect(dialog).toBeHidden();
    await expect(open).toBeFocused();
  }
  await expect(myPage).toHaveCount(0);
  await expect(page.locator(".side-team")).toHaveCount(0);
  await api(page, me);
  await page.goto("/");
  await expect(page.getByRole("button", { name: "첫 비교 시작하기" })).toBeVisible();
  await expect(page.locator(".hm-bar").getByRole("button", { name: "설정", exact: true })).toHaveCount(0); // 홈 위쪽 메뉴에는 설정이 없다. 설정은 옆 메뉴와 프로필 메뉴에서 연다
  await expect(page.getByRole("button", { name: "내 에이전트 등록하기" })).toHaveCount(2); // 로그인했으면 바로 등록 화면
  await expect(login).toHaveCount(0);
  await expect(page.getByRole("button", { name: "예시로 비교해 보기", exact: true })).toBeVisible(); // 로그인하면 예시 비교가 다시 보인다
  for (const name of ["새 비교", "내 에이전트", "비교 기록"]) await expect(menu.getByRole("button", { name, exact: true })).toBeVisible();
  await menu.getByRole("button", { name: "새 비교", exact: true }).click();
  await myPage.click();
  await expect(page.getByRole("heading", { name: "설정", exact: true })).toBeVisible();
  await expect(page.getByRole("tab", { name: "사용량" })).toHaveCount(0); // 요금제는 계정 탭에서 보여 준다
  await expect(page.locator(".side-team")).toContainText("홍길동Free 요금제");
  await page.getByRole("tab", { name: "계정" }).click(); // 로그인 페이지의 '내 계정' 카드와 같은 모양으로 보여 준다
  const card = page.locator("#settings-account");
  await expect(card.getByRole("heading", { name: "계정 정보" })).toBeVisible();
  await expect(card.locator(".friendly-facts")).toContainText("홍길동");
  await expect(card.locator(".friendly-facts")).toContainText("남은 비교1회");
  await expect(card.getByRole("heading", { name: "연결된 로그인" })).toBeVisible();
  await expect(card.getByText("연결됨")).toBeVisible();
  await expect(card.getByRole("button", { name: "로그아웃" })).toBeVisible();
  await expect(card.getByRole("button", { name: "탈퇴하기" })).toBeEnabled(); // 서버 탈퇴 API(dev 0025)가 생겨 바로 쓸 수 있다
});

test("withdraws from settings after asking, and shows why the server refused", async ({ page }) => {
  await api(page, { ...me, plan: "subscription", comparisons_left: null });
  const methods: string[] = [];
  let status = 422;
  await page.route("**/api/auth/me", async (route) => {
    if (route.request().method() !== "DELETE") return route.fallback();
    methods.push("DELETE");
    if (status === 204) await api(page, null);
    await route.fulfill(status === 204 ? { status } : { status, json: { code: "invalid_spec", message: "진행 중인 실험이 있습니다. 멈추거나 끝난 뒤에 탈퇴해 주세요." } });
  });
  await page.goto("/?view=account");
  await page.getByRole("button", { name: "탈퇴하기" }).click();
  const confirm = page.getByRole("dialog", { name: "SlotAgent에서 탈퇴할까요?" });
  await expect(confirm.getByRole("button", { name: "취소" })).toBeFocused();
  await expect(confirm.getByText("남은 Plus 이용 기간도 바로 끝나요.")).toBeVisible();
  await expect(confirm.getByText("무료 비교 횟수는 돌아오지 않아요", { exact: false })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(confirm).toBeHidden();
  expect(methods).toEqual([]);
  await page.getByRole("button", { name: "탈퇴하기" }).click();
  await confirm.getByRole("button", { name: "탈퇴하기" }).click();
  await expect(confirm.getByRole("alert")).toHaveText("진행 중인 비교가 있어요. 비교를 멈추거나 끝난 뒤에 탈퇴해 주세요."); // 서버 합니다체를 해요체로
  status = 204;
  await confirm.getByRole("button", { name: "탈퇴하기" }).click();
  await expect(page.getByRole("link", { name: "로그인", exact: true })).toBeVisible({ timeout: 15_000 }); // 홈을 새로 불러온다
  expect(methods).toHaveLength(2);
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
  await expect(leave).toHaveCount(0); // 작업 화면에는 머리글이 없다. 로그아웃은 왼쪽 아래 프로필 메뉴와 설정에 있다
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
  await page.goto("/");
  await page.route("**/api/auth/logout", async (route) => { await api(page, null); await route.fulfill({ status: 204 }); });
  await leave.click();
  await confirm.getByRole("button", { name: "로그아웃하기" }).click();
  await expect(page.getByRole("link", { name: "로그인", exact: true })).toBeVisible({ timeout: 15_000 }); // 홈을 새로 불러온다
  await expect(leave).toHaveCount(0);
});

test("asks Free users with three agents to upgrade instead of opening registration", async ({ page }) => {
  const three = [1, 2, 3].map((i) => ({ agent_id: i, name: `운영 도우미 ${i}`, archived: false, runner: false }));
  await api(page, me);
  await page.route("**/api/agents", (route) => route.fulfill({ json: { agents: [...three, { agent_id: 4, name: "보관한 도우미", archived: true, runner: false }] } })); // 보관한 것은 세지 않는다
  await page.goto("/?view=agents");
  await expect(page.getByRole("heading", { name: "운영 도우미 3" })).toBeVisible(); // 목록을 받은 뒤에 개수를 센다
  await page.getByRole("button", { name: "에이전트 등록" }).first().click();
  const ask = page.getByRole("dialog", { name: "에이전트를 더 등록하려면 Plus로 업그레이드해 주세요" });
  await expect(ask).toBeVisible();
  await expect(ask.getByRole("button", { name: "닫기" })).toBeFocused();
  await expect(ask.getByRole("link", { name: "Plus로 업그레이드" })).toHaveAttribute("href", "/pricing");
  await ask.getByRole("button", { name: "닫기" }).click();
  await expect(ask).toBeHidden();
  await expect(page.getByRole("heading", { name: "에이전트를 어떻게 등록할까요?" })).toHaveCount(0);
});

test("lets Plus users register past three agents", async ({ page }) => {
  await api(page, { ...me, plan: "subscription", comparisons_left: null });
  await page.route("**/api/agents", (route) => route.fulfill({ json: { agents: [1, 2, 3].map((i) => ({ agent_id: i, name: `운영 도우미 ${i}`, archived: false, runner: false })) } }));
  await page.goto("/?view=agents");
  await expect(page.getByRole("heading", { name: "운영 도우미 3" })).toBeVisible();
  await page.getByRole("button", { name: "에이전트 등록" }).first().click();
  await expect(page.getByRole("heading", { name: "에이전트를 어떻게 등록할까요?" })).toBeVisible({ timeout: 15_000 });
  await expect(page.getByRole("dialog")).toHaveCount(0);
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

test("hides archiving, keeps restore for old archived agents and explains why it cannot be restored", async ({ page }) => {
  await api(page, me);
  await page.route("**/api/agents", (route) => route.fulfill({ json: { agents: [{ agent_id: 7, name: "운영 도우미", archived: true }, { agent_id: 5, name: "배포 도우미", archived: false }] } }));
  await page.route("**/api/agents/7/restore", (route) =>
    route.fulfill({ status: 422, json: { code: "limit_exceeded", message: "무료 요금제는 에이전트를 3개까지 쓸 수 있습니다. 쓰지 않는 에이전트를 보관하면 자리가 납니다." } }));
  await page.goto("/login");
  await expect(page.getByText("보관됨")).toBeVisible();
  await expect(page.getByRole("button", { name: /보관하기/ })).toHaveCount(0); // 사용자에게는 보관 대신 삭제만 보인다
  await expect(page.getByRole("button", { name: "배포 도우미 삭제" })).toBeVisible();
  await page.getByRole("button", { name: "운영 도우미 #7 되돌리기" }).click();
  // 서버의 합니다체 문구를 해요체로 바꿔 보여 준다
  await expect(page.getByRole("alert").filter({ hasText: "3개까지" })).toHaveText("Free 요금제는 에이전트를 3개까지 쓸 수 있어요. 쓰지 않는 에이전트를 삭제하면 새로 등록할 수 있어요.");
  await expect(page.getByRole("button", { name: "운영 도우미 #7 되돌리기" })).toBeEnabled();
});

test("shows a one-time runner link code only for runner agents of subscribers", async ({ page }) => {
  await api(page, me);
  await page.route("**/api/agents", (route) => route.fulfill({ json: { agents: [
    { agent_id: 8, name: "러너 도우미", archived: false, runner: true, model_provider: "google" },
    { agent_id: 7, name: "운영 도우미", archived: false, runner: false },
  ] } }));
  await page.route("**/api/agents/8/runner/link-code", (route) =>
    route.fulfill({ json: { connection_code: "code-abc", expires_at: "2026-12-21T06:10:00+00:00" } }));
  await page.goto("/login");
  await expect(page.getByRole("button", { name: "러너 도우미 삭제" })).toBeVisible();
  await expect(page.getByRole("button", { name: /러너 연결 코드 받기/ })).toHaveCount(0);   // Free
  await page.route("**/api/auth/me", (route) => route.fulfill({ json: { ...me, plan: "subscription", comparisons_left: null, plan_expires_at: "2027-01-16T03:00:00+00:00" } }));
  await page.reload();
  await expect(page.getByRole("button", { name: "운영 도우미 #7 러너 연결 코드 받기" })).toHaveCount(0);
  await page.getByRole("button", { name: "러너 도우미 #8 러너 연결 코드 받기" }).click();
  const panel = page.getByRole("status").filter({ hasText: "한 번만" });
  await expect(panel).toContainText("code-abc");
  await expect(panel).toContainText(`slotagent-runner login --base-url ${new URL(page.url()).origin} --profile agent-8`);
  await expect(panel.getByLabel("모델 키 넣기 (Google)", { exact: true })).toHaveText('$env:GEMINI_API_KEY = Read-Host "Google key"');
  expect(await panel.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
  await page.evaluate(() => Object.defineProperty(navigator, "clipboard", { value: { writeText: async (text: string) => { (window as unknown as { copied: string }).copied = text; } } }));
  await panel.getByRole("button", { name: "연결 코드 복사" }).click();
  await expect(panel.getByRole("button", { name: "연결 코드 복사됨" })).toBeVisible();
  expect(await page.evaluate(() => (window as unknown as { copied: string }).copied)).toBe("code-abc");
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
  await expect(page.getByText("Plus (2027. 1. 16.까지)")).toBeVisible();
  await expect(page.getByText("제한 없음")).toBeVisible();
  await expect(page.getByRole("button", { name: /구독하기/ })).toHaveCount(0);
});

test("shows which provider is working and keeps a way forward when login is unavailable", async ({ page }) => {
  await api(page, null);
  let release = () => {};
  await page.route("**/api/auth/google/login", async (route) => { await new Promise<void>((done) => { release = done; }); await route.fulfill({ status: 500, json: { message: "서버 오류입니다." } }); });
  await page.goto("/login");
  await expect(page).toHaveTitle("로그인 · SlotAgent");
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

test("keeps the header outside main, switches theme and asks new users on return", async ({ page }) => {
  await api(page, null);
  await page.goto("/login?error=consent_required");
  await expect(page.getByRole("banner").getByRole("link", { name: "SlotAgent" })).toHaveCount(0); // 로그인 전에는 가운데 로고만 둔다
  await expect(page.getByRole("main").getByRole("heading", { level: 1 }).getByRole("link", { name: "SlotAgent" })).toHaveAttribute("href", "/");
  await expect(page.getByRole("main").getByRole("heading", { name: "로그인", level: 1 })).toBeVisible();
  await page.getByRole("button", { name: "어두운 테마로 변경" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(page.getByRole("heading", { name: "회원가입", exact: true })).toBeVisible();
  await expect(page.locator("#login-error")).toHaveCount(0);
  await page.goto("/login?error=expired");
  await expect(page.locator("#login-error")).toBeFocused();
});

test("lets the agent list retry and names the account card", async ({ page }) => {
  await api(page, { ...me, email: null });
  let fail = true;
  await page.route("**/api/agents", (route) => fail ? route.fulfill({ status: 500, json: {} }) : route.fulfill({ json: { agents: [{ agent_id: 7, name: "운영 도우미", archived: false }] } }));
  await page.goto("/login");
  await expect(page.getByRole("heading", { name: "계정 정보" })).toBeVisible();
  await expect(page.getByText("로그인 서비스가 알려 주지 않았어요")).toBeVisible();
  fail = false;
  await page.getByRole("button", { name: "다시 불러오기" }).click();
  await expect(page.getByText("운영 도우미 #7")).toBeVisible();
  await expect(page.getByRole("button", { name: "운영 도우미 삭제" })).toBeVisible(); // 계정 화면 목록에서도 삭제할 수 있다
});

test("sends signed-out visitors from the registration address to the login page", async ({ page }) => {
  await api(page, null);
  await page.goto("/?view=register&method=file&rstep=1");
  await expect(page).toHaveURL(/\/login\?need=1$/);
  await expect(page.getByRole("status").filter({ hasText: "이 화면은 로그인이 필요해요." })).toBeVisible(); // 왜 로그인 화면으로 왔는지 알린다
  await expect(page.getByRole("heading", { name: "SlotAgent 로그인", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "SlotBot에게 묻기" })).toHaveCount(0); // 로그인 페이지에는 SlotBot 을 두지 않는다
  await page.goBack(); // replace 로 보냈으니 등록 주소로 되돌아가지 않는다
  await expect(page.getByRole("heading", { name: "에이전트를 소개해 주세요" })).toHaveCount(0);
});

test("opens the registration address for signed-in users", async ({ page }) => {
  await api(page, me);
  await page.goto("/?view=register");
  await expect(page.getByRole("heading", { name: "에이전트를 어떻게 등록할까요?" })).toBeVisible();
  await expect(page).toHaveURL(/view=register/);
});

test("keeps free users from choosing the runner, which needs Plus", async ({ page }) => {
  await api(page, me);
  await page.route("**/api/agents", (route) => route.fulfill({ json: { agents: [
    { agent_id: 8, name: "러너 도우미", archived: false, runner: true, agent_version_id: 80, slots: [{ id: 20, name: "GitHub 조회" }] },
    { agent_id: 7, name: "파일 도우미", archived: false, runner: false, agent_version_id: 70, slots: [{ id: 21, name: "GitHub 조회" }] },
  ] } }));
  await page.goto("/?view=register&method=runner&rstep=1"); // 주소로 바로 와도 방식 고르기로 돌아간다
  await expect(page.getByRole("heading", { name: "에이전트를 어떻게 등록할까요?" })).toBeVisible();
  await expect(page).not.toHaveURL(/method=runner/);
  await expect(page.getByRole("link", { name: /회사 안에서만 돌아가요/ })).toHaveAttribute("href", "/pricing");
  await expect(page.getByRole("button", { name: /회사 안에서만 돌아가요/ })).toHaveCount(0);
  const runnerCard = page.getByRole("article").filter({ hasText: "러너 도우미" });
  await page.goto("/?view=test&step=1");
  await expect(runnerCard).toContainText("러너 연결은 Plus 요금제에서 쓸 수 있어요.");
  await expect(runnerCard.getByRole("link", { name: /비교 만들기/ })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "파일 도우미 GitHub 조회 비교 만들기" })).toBeVisible();
  await page.goto("/?view=agents"); // 내 에이전트 화면에는 비교 버튼을 두지 않는다
  await expect(page.getByRole("heading", { name: "러너 도우미" })).toBeVisible();
  await expect(page.getByRole("link", { name: /비교 만들기/ })).toHaveCount(0);
});

test("lets Plus users register a runner agent from a spec file", async ({ page }) => {
  await api(page, { ...me, plan: "subscription", comparisons_left: null, plan_expires_at: "2027-01-23T00:00:00Z" });
  const sent: unknown[] = [];
  await page.route("**/api/agents", (route) => {
    if (route.request().method() === "POST") {
      sent.push(route.request().postDataJSON());
      return route.fulfill({ json: { agent_id: 42, agent_version_id: 51, slots: [{ slot_id: 8, name: "GitHub 조회", comparable: true, baseline_candidate_id: 10 }] } });
    }
    return route.fulfill({ json: { agents: [
      { agent_id: 8, name: "러너 도우미", archived: false, runner: true, agent_version_id: 80, slots: [{ id: 20, name: "GitHub 조회" }] },
    ] } });
  });
  await page.goto("/?view=test&step=1");
  await expect(page.getByRole("link", { name: "러너 도우미 GitHub 조회 비교 만들기" })).toBeVisible();
  await page.goto("/?view=register");
  await page.getByRole("button", { name: /회사 안에서만 돌아가요/ }).click();
  const input = page.getByLabel("설정 파일 (JSON·YAML)");
  await input.setInputFiles("public/examples/agent-spec.json"); // 파일 업로드용 명세는 러너로 등록할 수 없다
  await expect(page.getByRole("main").getByRole("alert")).toContainText("설정 파일 형식");
  const downloading = page.waitForEvent("download");
  await page.getByRole("link", { name: "JSON 예시 받기" }).click();
  const example = await downloading;
  expect(example.suggestedFilename()).toBe("runner-spec.json");
  const saved = test.info().outputPath("runner-spec.json");
  await example.saveAs(saved);
  await input.setInputFiles(saved);
  await expect(page.locator(".read-list")).toContainText(runnerSpec.name); // 올린 파일 내용은 "파일에서 이렇게 읽었어요"에서 확인한다
  await page.getByRole("button", { name: "다음", exact: true }).click();
  await page.getByRole("checkbox", { name: "실제로 바꾸는 도구와 시험 방식을 확인했어요." }).check();
  await page.getByRole("button", { name: "다음", exact: true }).click();
  await page.getByRole("button", { name: "서버에 등록", exact: true }).click();
  await expect(page.getByRole("heading", { name: "에이전트를 등록했어요" })).toBeVisible();
  await expect(page.getByRole("link", { name: "연결 코드 받기 (내 계정)" })).toHaveAttribute("href", "/login");
  expect(sent).toHaveLength(1);
  expect(sent[0]).toMatchObject({ name: runnerSpec.name, version: { connection_type: "runner" } });
});

test("shows the plans before signing in and sends both plan buttons to the login page", async ({ page }) => {
  await api(page, null);
  await page.goto("/");
  await page.getByRole("navigation", { name: "서비스 안내" }).getByRole("link", { name: "요금제", exact: true }).click();
  await expect(page).toHaveURL(/\/pricing$/);
  await expect(page.getByRole("heading", { name: "첫 평가는 무료예요" })).toBeVisible();
  await expect(page.getByText("가격 준비 중")).toBeVisible(); // 이 흉내 서버는 가격을 알려 주지 않는다
  await expect(page.getByRole("link", { name: "무료로 시작하기" })).toHaveAttribute("href", "/login");
  await expect(page.getByRole("link", { name: "Plus 시작하기" })).toHaveCount(0); // 가격이 없으면 시작 버튼도 두지 않는다
  await expect(page.getByRole("heading", { name: "자세히 비교" })).toHaveCount(0); // 비교 표 없이 두 요금제 카드만
  await expect(page.getByRole("table")).toHaveCount(0);
  await page.goto("/login");
  await expect(page.getByRole("link", { name: "요금제 보기" })).toHaveAttribute("href", "/pricing");
});

test("marks the current plan and shows the price for signed-in users", async ({ page }) => {
  await api(page, { ...me, subscription_krw: 9900 });
  await page.goto("/pricing");
  await expect(page.getByText("9,900원")).toBeVisible();
  await expect(page.getByRole("region", { name: "Free" }).getByText("현재 사용 중인 요금제")).toBeVisible();
  await expect(page.getByRole("link", { name: "Plus로 업그레이드" })).toHaveAttribute("href", "/login");
});

test("marks Plus as the current plan for subscribers", async ({ page }) => {
  await api(page, { ...me, plan: "subscription", comparisons_left: null, plan_expires_at: "2027-01-16T03:00:00+00:00", subscription_krw: 9900 });
  await page.goto("/pricing");
  await expect(page.getByRole("region", { name: "Plus" }).getByText("현재 사용 중인 요금제")).toBeVisible();
  await expect(page.getByRole("link", { name: /무료로 시작하기|Plus로 업그레이드/ })).toHaveCount(0);
});

test("guides signed-out visitors with the intro menu and the method page", async ({ page }) => {
  await api(page, null);
  await page.goto("/");
  const nav = page.getByRole("navigation", { name: "서비스 안내" });
  await expect(nav.getByRole("link")).toHaveText(["작동 방식", "평가 방법", "자주 묻는 질문", "요금제"]);
  await expect(nav.getByRole("button")).toHaveCount(0); // 예시 체험은 로그인한 뒤에만
  await nav.getByRole("link", { name: "평가 방법" }).click();
  // 개발 서버는 링크를 미리 받아 두지 않아서, 누른 뒤에야 다음 페이지를 그린다. 테스트를 여럿 같이 돌리면 10초 가까이 걸린다.
  await expect(page).toHaveURL(/\/method$/, { timeout: 20_000 });
  await expect(page.getByRole("heading", { level: 1, name: "점수 하나로 정하지 않아요" })).toBeVisible();
  await expect(nav.getByRole("link", { name: "평가 방법" })).toHaveAttribute("aria-current", "page");
  await expect(page.getByRole("heading", { name: "네 가지 판정" })).toBeVisible();
  await expect(page.getByText("가장 나쁜 경우에도 정답률이 5%p 넘게 떨어지지 않고")).toBeVisible();
  await expect(page.getByRole("link", { name: "예시로 비교해 보기" })).toHaveCount(0); // 로그인 전에는 예시 비교 대신 로그인부터
  await expect(page.getByRole("link", { name: "예시 결과 바로 보기" })).toHaveAttribute("href", "/?view=result&example=1");
  await expect(page.getByRole("link", { name: "로그인하고 시작하기" })).toHaveAttribute("href", "/login");
  await nav.getByRole("link", { name: "작동 방식" }).click();
  await expect(page).toHaveURL(/\/#hm-flow$/, { timeout: 20_000 });
  await expect(page.getByRole("heading", { name: "등록부터 결정까지" })).toBeInViewport();
});

test("sends signed-out visitors to login instead of opening the app screens by address", async ({ page }) => {
  await api(page, null);
  for (const url of ["/?view=test", "/?view=test&step=1", "/?view=agents", "/?view=history"]) {
    await page.goto(url);
    await expect(page).toHaveURL(/\/login\?need=1$/, { timeout: 20_000 });
    await expect(page.getByRole("button", { name: "예시 에이전트", exact: true })).toHaveCount(0);
  }
});

test("opens the example result read-only for signed-out visitors", async ({ page }) => {
  await api(page, null);
  await page.goto("/?view=result&example=1");
  await expect(page.locator(".result-verdict h1")).toBeVisible({ timeout: 20_000 });
  await expect(page).toHaveURL(/view=result&example=1/);
  await expect(page.getByRole("navigation", { name: "비교 단계" })).toHaveCount(0); // 다른 단계로는 갈 수 없다
  await expect(page.locator(".result-limits")).toBeVisible(); // 예시 데이터라는 고지는 그대로
});

test("opens the FAQ from the intro menu and the footer", async ({ page }) => {
  await api(page, null);
  await page.goto("/");
  const nav = page.getByRole("navigation", { name: "서비스 안내" });
  await expect(page.getByRole("link", { name: "사용 가이드" })).toHaveCount(0); // 사용 가이드 페이지는 없앴다
  await nav.getByRole("link", { name: "자주 묻는 질문" }).click();
  await expect(page).toHaveURL(/\/faq$/, { timeout: 20_000 }); // 개발 서버는 누른 뒤에야 다음 페이지를 그린다
  const question = page.getByRole("button", { name: "Plus는 자동으로 다시 결제되나요?" });
  const answer = page.getByText("자동으로 다시 결제되지 않아서 해지할 필요가 없어요.", { exact: false });
  await expect(answer).toBeHidden(); // 답은 질문을 눌러야 펼쳐진다
  await question.click();
  await expect(answer).toBeVisible();
  await expect(question).toHaveAttribute("aria-expanded", "true");
  const other = page.getByRole("button", { name: "비교 결과는 언제까지 조회할 수 있나요?" }); // 아코디언: 다른 질문을 펼치면 앞 질문은 접힌다
  await other.click();
  await expect(other).toHaveAttribute("aria-expanded", "true");
  await expect(question).toHaveAttribute("aria-expanded", "false");
  await expect(answer).toBeHidden();
  const tabs = page.getByRole("group", { name: "질문 분류" }); // 분류는 큰 제목 대신 위쪽 태그로 고른다
  await expect(tabs.getByRole("button")).toHaveText(["전체", "시작하기", "시험과 결과", "요금제와 계정"]);
  await expect(tabs.getByRole("button", { name: "전체" })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("heading", { level: 2, name: "요금제와 계정" })).toHaveCount(0);
  await tabs.getByRole("button", { name: "요금제와 계정" }).click();
  await expect(tabs.getByRole("button", { name: "요금제와 계정" })).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".hm-faq-item")).toHaveCount(4);
  await expect(page.getByText("로그인 없이 써 볼 수 있나요?")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "SlotBot에게 묻기" })).toBeVisible(); // 로그인 페이지를 뺀 소개 페이지에도 SlotBot 이 뜬다
  await tabs.getByRole("button", { name: "시작하기" }).click();
  await expect(page.getByText("로그인 없이 써 볼 수 있나요?")).toBeVisible();
  await tabs.getByRole("button", { name: "전체" }).click();
  const search = page.getByRole("searchbox", { name: "질문 검색" }); // 질문과 답 글자로 찾는다. 낱말이 여럿이면 모두 들어간 질문만 보인다
  await search.fill("언제까지 조회");
  await expect(page.locator(".hm-faq-item")).toHaveCount(1);
  await expect(page.getByRole("button", { name: "비교 결과는 언제까지 조회할 수 있나요?" })).toBeVisible();
  await search.fill("토스페이먼츠없는말");
  await expect(page.locator(".hm-faq-item")).toHaveCount(0);
  await expect(page.getByText("에 맞는 질문이 없어요.")).toBeVisible();
  await page.getByRole("button", { name: "검색어 지우기" }).click();
  await expect(page.locator(".hm-faq-item")).toHaveCount(13);
  await page.goto("/");
  const footer = page.locator(".hm-footer");
  await expect(footer.getByRole("link", { name: "자주 묻는 질문" })).toHaveAttribute("href", "/faq");
});

test("switches the theme from the profile menu on app screens without a top bar", async ({ page, isMobile }) => {
  test.skip(isMobile, "휴대폰은 프로필 메뉴 대신 설정 화면에서 테마를 바꾼다");
  await api(page, me);
  await page.goto("/?view=history");
  await expect(page.locator("header.top")).toHaveCount(0); // 단계가 없는 작업 화면에는 머리글이 없다
  await page.getByRole("button", { name: /홍길동|Free 요금제/ }).first().click();
  await page.getByRole("menuitem", { name: "어두운 테마로 변경" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(page.getByRole("menuitem", { name: "밝은 테마로 변경" })).toBeVisible();
});

test("shows the FAQ in the main menu after login too", async ({ page, isMobile }) => {
  test.skip(isMobile, "휴대폰은 위쪽 메뉴를 접고, 바닥글의 자주 묻는 질문으로 연다");
  await api(page, me);
  await page.goto("/");
  const menu = page.getByRole("navigation", { name: "주 메뉴" }).first();
  await menu.getByRole("link", { name: "자주 묻는 질문" }).click();
  await expect(page).toHaveURL(/\/faq$/, { timeout: 20_000 });
  await expect(page.getByRole("navigation", { name: "주 메뉴" }).getByRole("link", { name: "자주 묻는 질문" })).toHaveAttribute("aria-current", "page");
});

test("builds a GitHub issue from the contact form without sending anything itself", async ({ page }) => {
  await api(page, null);
  await page.goto("/");
  await expect(page.locator(".hm-footer").getByRole("link", { name: "문의 · 오류 제보" })).toHaveAttribute("href", "/contact");
  await page.goto("/contact");
  await expect(page.getByRole("heading", { level: 1, name: "문의 · 오류 제보" })).toBeVisible();
  const send = page.getByRole("button", { name: /GitHub 이슈로 보내기/ });
  await send.click();
  await expect(page.locator(".hm-contact").getByRole("alert")).toHaveText("제목을 적어 주세요."); // 페이지에는 Next 경고 영역도 alert 로 있다
  await expect(page.getByLabel("제목")).toBeFocused();
  await page.getByLabel("제목").fill("표가 비어 있어요");
  await page.getByLabel("어느 화면인가요?").selectOption("비교 결과");
  await page.getByLabel("내용").fill("결과 표에 아무것도 없어요");
  await page.context().route("https://github.com/**", (route) => route.fulfill({ body: "ok" })); // 실제 GitHub 로는 가지 않는다
  const opened = page.waitForEvent("popup");
  await send.click();
  const popup = await opened;
  await popup.waitForURL(/github\.com/);
  const url = new URL(popup.url());
  expect(url.origin + url.pathname).toBe("https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM/issues/new");
  expect(url.searchParams.get("title")).toBe("[오류 제보] 표가 비어 있어요");
  expect(url.searchParams.get("body")).toContain("- 화면: 비교 결과");
});

test("keeps the app menu instead of the intro menu after signing in", async ({ page }) => {
  await api(page, me);
  await page.goto("/");
  await expect(page.getByRole("navigation", { name: "서비스 안내" })).toHaveCount(0);
  await expect(page.locator(".hm-bar").getByRole("link", { name: "요금제", exact: true })).toBeVisible(); // 로그인한 홈에도 요금제 메뉴가 있다 (넓은 화면은 주 메뉴, 휴대폰은 오른쪽 위)
  await expect(page.getByRole("navigation", { name: "주 메뉴" }).first()).toBeAttached();
});

test("shows nothing signed-out on the pricing page while checking a signed-in account", async ({ page, isMobile }) => {
  let release = () => {};
  const held = new Promise<void>((resolve) => { release = resolve; });
  await api(page, null);
  await page.route("**/api/auth/me", async (route) => { await held; await route.fulfill({ json: { ...me, subscription_krw: 9900 } }); });
  await page.goto("/pricing");
  await expect(page.getByRole("heading", { name: "첫 평가는 무료예요" })).toBeVisible();
  // 확인하는 동안: 소개 메뉴, 비로그인 버튼, "가격 준비 중"이 보이면 안 된다
  await expect(page.getByRole("navigation", { name: "서비스 안내" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "무료로 시작하기" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Plus 시작하기" })).toHaveCount(0);
  await expect(page.getByText("가격 준비 중")).toHaveCount(0);
  release();
  await expect(page.getByText("9,900원")).toBeVisible();
  await expect(page.getByRole("link", { name: "Plus로 업그레이드" })).toBeVisible();
  if (!isMobile) await expect(page.getByRole("navigation", { name: "주 메뉴" }).getByRole("link", { name: "요금제" })).toHaveAttribute("aria-current", "page");
});

test("agent cards offer delete without an archive button", async ({ page }) => {
  await api(page, me);
  await page.route("**/api/agents", (route) => route.fulfill({ json: { agents: [{ agent_id: 7, name: "배포 도우미", archived: false, runner: false, agent_version_id: 70, slots: [{ id: 3, name: "GitHub 조회" }] }] } })); // 브라우저 카드는 서버에 살아 있을 때만 보인다
  await page.addInitScript(() => localStorage.setItem("slotagent-ui-v1", JSON.stringify({ agents: [{ id: "srv-7", name: "배포 도우미", job: "배포 상태를 알려 줘요.", model: "gpt-4.1-mini", method: "file", tools: ["GitHub"], discovery: "configured", serverVersionId: 70, serverAgentId: 7, serverSlots: [{ id: 3, name: "GitHub 조회" }] }], history: [], dailyCalls: 300, theme: "light" })));
  await page.goto("/?view=agents");
  await expect(page.getByRole("heading", { name: "배포 도우미" })).toBeVisible();
  await expect(page.getByRole("link", { name: /비교/ })).toHaveCount(0); // 비교는 '시험하기' 화면에서만 시작한다
  await expect(page.getByRole("button", { name: "배포 도우미 삭제" })).toBeVisible(); // 삭제 API(①, 12/27)가 생겨 보관 버튼은 숨긴다
  await expect(page.getByRole("button", { name: "배포 도우미 보관하기" })).toHaveCount(0);
});

test("deletes a server agent after warning that it cannot be undone", async ({ page }) => {
  await api(page, me);
  await page.route("**/api/agents", (route) => route.fulfill({ json: { agents: [{ agent_id: 7, name: "배포 도우미", archived: false, runner: false, agent_version_id: 70, slots: [{ id: 3, name: "GitHub 조회" }] }] } })); // 브라우저 카드는 서버에 살아 있을 때만 보인다
  let refuse = true;
  const deleted: string[] = [];
  await page.route("**/api/agents/7", (route) => {
    deleted.push(route.request().method());
    if (refuse) return route.fulfill({ status: 422, json: { code: "invalid_spec", message: "진행 중인 비교가 있어 삭제할 수 없습니다." } });
    return route.fulfill({ status: 204, body: "" });
  });
  await page.addInitScript(() => localStorage.setItem("slotagent-ui-v1", JSON.stringify({ agents: [{ id: "srv-7", name: "배포 도우미", job: "배포 상태를 알려 줘요.", model: "gpt-4.1-mini", method: "file", tools: ["GitHub"], discovery: "configured", serverVersionId: 70, serverAgentId: 7, serverSlots: [{ id: 3, name: "GitHub 조회" }] }], history: [], dailyCalls: 300, theme: "light" })));
  await page.goto("/?view=agents");
  await page.getByRole("button", { name: "배포 도우미 삭제" }).click();
  const ask = page.getByRole("dialog", { name: "‘배포 도우미’ 에이전트를 삭제할까요?" });
  await expect(ask).toContainText("되돌릴 수 없어요. 지난 비교 결과는 남아요.");
  await expect(ask.getByRole("button", { name: "취소" })).toBeFocused();
  await ask.getByRole("button", { name: "삭제하기" }).click();
  await expect(ask.getByRole("alert")).toContainText("진행 중인 비교"); // 422 문구를 창 안에 그대로
  await expect(ask).toBeVisible();
  refuse = false;
  await ask.getByRole("button", { name: "삭제하기" }).click();
  await expect(page.getByText("‘배포 도우미’ 에이전트를 삭제했어요.")).toBeVisible();
  expect(deleted).toEqual(["DELETE", "DELETE"]);
  await expect(page.getByRole("button", { name: "배포 도우미 삭제" })).toHaveCount(0);
});

test("lists agents registered on the server even when this browser has none", async ({ page }) => {
  await api(page, me);
  let fail = true;
  await page.route("**/api/agents", (route) => fail ? route.fulfill({ status: 500, json: {} }) : route.fulfill({ json: { agents: [
    { agent_id: 13, name: "다른 곳에서 등록", archived: false, runner: false, agent_version_id: 130, slots: [{ id: 31, name: "GitHub 조회" }] },
    { agent_id: 9, name: "보관한 것", archived: true, runner: false },
    { agent_id: 7, name: "배포 도우미", archived: false, runner: false },
  ] } }));
  await page.route("**/api/agents/*", (route) => route.request().method() === "DELETE" ? route.fulfill({ status: 204, body: "" }) : route.fallback());
  await page.goto("/?view=agents");
  await expect(page.getByText("서버에 등록된 에이전트를 불러오지 못했어요.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "첫 에이전트를 등록해 볼까요?" })).toHaveCount(0); // 못 불러온 것을 없다고 하지 않는다
  fail = false;
  await page.getByRole("button", { name: "다시 불러오기" }).click();
  await expect(page.getByRole("article")).toHaveCount(2); // 보관한 것은 뺀다
  await expect(page.getByRole("heading", { name: "다른 곳에서 등록" })).toBeVisible();
  await expect(page.getByRole("link", { name: /비교 만들기/ })).toHaveCount(0);
  // 새 비교에서도 고를 수 있다. 바꿀 부분이 없는 에이전트는 이유를 보여 준다
  await page.goto("/?view=test&step=1");
  await expect(page.getByRole("article")).toHaveCount(2);
  await expect(page.getByRole("link", { name: "다른 곳에서 등록 GitHub 조회 비교 만들기" })).toHaveAttribute("href", "/?view=test&version=130&slot=31");
  await expect(page.getByRole("article").filter({ hasText: "배포 도우미" })).toContainText("바꿔서 비교할 수 있는 부분이 없어요.");
  await page.goto("/?view=agents");
  // 이 브라우저에도 있는 에이전트는 한 번만 나오고, 삭제하면 서버 목록 카드로 되살아나지 않는다
  await page.evaluate(() => localStorage.setItem("slotagent-ui-v1", JSON.stringify({ agents: [{ id: "srv-7", name: "배포 도우미", job: "배포", model: "gpt-4.1-mini", method: "file", tools: ["GitHub"], discovery: "configured", serverVersionId: 70, serverAgentId: 7, serverSlots: [{ id: 3, name: "GitHub 조회" }] }], history: [], dailyCalls: 300, theme: "light" })));
  await page.reload();
  await expect(page.getByRole("heading", { name: "다른 곳에서 등록" })).toBeVisible();
  await expect(page.getByRole("article")).toHaveCount(2);
  for (const [name, left] of [["배포 도우미", 1], ["다른 곳에서 등록", 0]] as const) {
    await page.getByRole("button", { name: `${name} 삭제` }).click();
    await page.getByRole("dialog", { name: `‘${name}’ 에이전트를 삭제할까요?` }).getByRole("button", { name: "삭제하기" }).click();
    await expect(page.getByRole("article")).toHaveCount(left);
  }
});

test("Free users get a Plus prompt instead of an agent-vs-agent comparison", async ({ page }) => {
  await api(page, me);
  await page.route("**/api/agents", (route) => route.fulfill({ json: { agents: [
    { agent_id: 27, name: "운영 도우미", archived: false, runner: false, agent_version_id: 270, slots: [{ id: 5, name: "GitHub 조회" }, { id: 6, name: "에이전트 전체" }] },
    { agent_id: 28, name: "전체만 있는 도우미", archived: false, runner: false, agent_version_id: 280, slots: [{ id: 7, name: "에이전트 전체" }] },
  ] } }));
  await page.goto("/?view=test&step=1");
  const menu = page.getByRole("button", { name: "운영 도우미 비교 만들기 메뉴" });
  await menu.click();
  await expect(page.getByRole("link", { name: "운영 도우미 다른 에이전트와 비교하기" })).toContainText("Plus 전용");
  await page.getByRole("link", { name: "운영 도우미 다른 에이전트와 비교하기" }).click();
  const ask = page.getByRole("dialog", { name: "다른 에이전트와 비교하려면 Plus로 업그레이드해 주세요" });
  await expect(ask).toBeVisible();
  await expect(page).toHaveURL(/view=test/); // 비교 화면으로 넘어가지 않는다
  await expect(ask.getByRole("link", { name: "Plus로 업그레이드" })).toHaveAttribute("href", "/pricing");
  await expect(ask.getByRole("button", { name: "닫기" })).toBeFocused();
  await ask.getByRole("button", { name: "닫기" }).click();
  await expect(ask).toBeHidden();
  await expect(menu).toBeFocused();
  // 도구 자리는 Free 에서도 그대로 간다
  await menu.click();
  await expect(page.getByRole("link", { name: "운영 도우미 GitHub 조회 비교 만들기" })).toHaveAttribute("href", "/?view=test&version=270&slot=5");
  await page.keyboard.press("Escape");
  // 자리가 '에이전트 전체' 하나뿐인 버튼도 같은 안내
  await page.getByRole("link", { name: "전체만 있는 도우미 다른 에이전트와 비교하기" }).click();
  await expect(ask).toBeVisible();
});

test("hides saved cards the server archived or never had, and finds agents by name", async ({ page }) => {
  await api(page, me);
  await page.route("**/api/agents", (route) => route.fulfill({ json: { agents: [
    { agent_id: 34, name: "운영 도우미", archived: false, runner: false, agent_version_id: 340, slots: [{ id: 5, name: "GitHub 조회" }] },
    { agent_id: 36, name: "배포 도우미", archived: false, runner: false, agent_version_id: 360, slots: [{ id: 6, name: "GitHub 조회" }] },
    { agent_id: 28, name: "보관한 도우미", archived: true, runner: false, agent_version_id: 280, slots: [] },
  ] } }));
  const saved = (id: number, name: string) => ({ id: `srv-${id}`, name, job: "일", model: "gpt-4.1-mini", method: "file", tools: ["GitHub"], discovery: "configured", serverVersionId: id * 10, serverAgentId: id, serverSlots: [] });
  await page.addInitScript((agents) => localStorage.setItem("slotagent-ui-v1", JSON.stringify({ agents, history: [], dailyCalls: 300, theme: "light" })),
    [saved(34, "운영 도우미"), saved(28, "보관한 도우미"), saved(27, "다른 계정 도우미")]);
  await page.goto("/?view=agents");
  await expect(page.getByRole("heading", { name: "운영 도우미" })).toBeVisible();
  await expect(page.getByRole("article")).toHaveCount(2); // 서버에 살아 있는 2개만. 보관된 것·다른 계정 것은 뺀다
  await expect(page.getByRole("heading", { name: "보관한 도우미" })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "다른 계정 도우미" })).toHaveCount(0);

  await page.goto("/?view=test&step=1");
  const search = page.getByRole("searchbox", { name: "에이전트 이름 검색" });
  await expect(page.getByRole("article")).toHaveCount(2);
  await search.fill("배 포");   // 띄어쓰기 무시
  await expect(page.getByRole("article")).toHaveCount(1);
  await expect(page.getByRole("heading", { name: "배포 도우미" })).toBeVisible();
  await search.fill("없는 이름");
  await expect(page.getByRole("article")).toHaveCount(0);
  await expect(page.getByText("‘없는 이름’ 이름의 에이전트가 없어요.")).toBeVisible();
  await search.fill("");
  await expect(page.getByRole("article")).toHaveCount(2);
});

test("agent cards fold their registered tools into a dropdown", async ({ page }) => {
  await api(page, me);
  await page.route("**/api/agents", (route) => route.fulfill({ json: { agents: [
    { agent_id: 7, name: "배포 도우미", archived: false, runner: false, agent_version_id: 70, slots: [{ id: 3, name: "GitHub 조회" }] },
    { agent_id: 13, name: "다른 곳에서 등록", archived: false, runner: false, agent_version_id: 130, slots: [{ id: 31, name: "Slack 보내기" }, { id: 32, name: "에이전트 전체" }] },
  ] } }));
  await page.addInitScript(() => localStorage.setItem("slotagent-ui-v1", JSON.stringify({ agents: [{ id: "srv-7", name: "배포 도우미", job: "배포", model: "gpt-4.1-mini", method: "file", tools: ["GitHub 조회", "Slack 보내기", "Jira 이슈 만들기"], discovery: "configured", serverVersionId: 70, serverAgentId: 7, serverSlots: [] }], history: [], dailyCalls: 300, theme: "light" })));
  await page.goto("/?view=agents");
  const mine = page.getByRole("article").filter({ hasText: "배포 도우미" });
  const tools = mine.locator("details.agent-tools");
  await expect(tools.locator("summary")).toHaveText("등록된 도구 3개");
  await expect(tools.getByText("Jira 이슈 만들기")).toBeHidden(); // 처음에는 접혀 있다
  await tools.locator("summary").click();
  await expect(tools.getByRole("listitem")).toHaveText(["GitHub 조회", "Slack 보내기", "Jira 이슈 만들기"]);
  // 서버 목록에서만 온 카드는 바꿀 수 있는 도구만 알 수 있다
  const other = page.getByRole("article").filter({ hasText: "다른 곳에서 등록" }).locator("details.agent-tools");
  await other.locator("summary").click();
  await expect(other.getByRole("listitem")).toHaveText(["Slack 보내기"]);
  await expect(other).toContainText("전체 도구 목록은 아직 볼 수 없어요");
});

// 비교 만들기 화면은 칸을 접고 펼친다. 이미 펼쳐져 있으면 그대로 둔다
const openSection = async (page: Page, name: string) => {
  const button = page.getByRole("button", { name, exact: true });
  // 처음 열 칸이 늦게 정해지면 '닫힘'을 읽고 누르는 사이에 칸이 열려, 누른 것이 도로 접을 수 있다. 열릴 때까지 다시 확인한다
  await expect(async () => {
    if (await button.getAttribute("aria-expanded") !== "true") await button.click();
    await expect(button).toHaveAttribute("aria-expanded", "true", { timeout: 1000 });
  }).toPass({ timeout: 10000 });
};

const mockPacks = (page: Page) => page.route("**/api/packs", (route) => route.fulfill({ json: { packs: [
  { pack_version_id: 9, name: "IT 운영", version: "v0.5", dev_tasks: 150, held_tasks: 200 },
  { pack_version_id: 1, name: "IT 운영", version: "v0.1", dev_tasks: 10, held_tasks: 5 },
] } }));

test("opens a real comparison inside the app without reloading the page", async ({ page }) => {
  await api(page, me);
  await mockPacks(page);
  await page.route("**/api/agents", (route) => route.fulfill({ json: { agents: [
    { agent_id: 13, name: "다른 곳에서 등록", archived: false, runner: false, agent_version_id: 130, slots: [{ id: 31, name: "GitHub 조회" }] },
  ] } }));
  await page.route("**/api/slots/31/candidates", (route) => route.fulfill({ json: { slot_id: 31, candidates: [
    { candidate_id: 5, label: "A", name: "지금 구성", component_kind: "tool_bundle", is_baseline: true, spec_hash: "A" }] } }));
  await page.goto("/?view=test&step=1");
  await page.evaluate(() => { (window as unknown as { stayed: boolean }).stayed = true; });
  await page.getByRole("link", { name: "다른 곳에서 등록 GitHub 조회 비교 만들기" }).click();
  await expect(page).toHaveURL(/\/\?view=test&version=130&slot=31$/);
  await expect(page.getByRole("heading", { name: "비교 만들기", exact: true })).toBeVisible();
  expect(await page.evaluate(() => (window as unknown as { stayed?: boolean }).stayed)).toBe(true); // 페이지를 새로 불러오지 않았다
  await expect(page.getByRole("navigation", { name: "주 메뉴" })).toBeVisible(); // 예시 흐름과 같은 왼쪽 메뉴
  await expect(page.locator(".steps [aria-current=\"step\"]")).toContainText("후보 고르기"); // 같은 단계 줄에서 2단계
  await expect(page.locator(".steps")).toContainText("다른 곳에서 등록"); // 1단계 아래에 고른 에이전트
  await expect(page.getByRole("list", { name: "진행 단계" })).toHaveCount(0); // /live 에서 쓰던 단계 표시는 앱 안에서 그리지 않는다
  await page.goBack(); // 뒤로 가면 에이전트 고르기로 돌아온다
  await expect(page.getByRole("heading", { name: "에이전트 고르기" })).toBeVisible();
  await page.goto("/live?version=130&slot=31"); // 예전 주소는 앱 안 주소로 넘어간다
  await expect(page).toHaveURL(/\/\?view=test&version=130&slot=31$/);
});

test("picks already registered candidates when making a comparison", async ({ page }) => {
  await api(page, me);
  await mockPacks(page);
  const candidate = (candidate_id: number, label: string) => ({ candidate_id, label, name: `도구 ${label}`, component_kind: "tool_bundle", is_baseline: label === "A", spec_hash: label });
  await page.route("**/api/slots/31/candidates", (route) => route.fulfill({ json: { slot_id: 31, candidates: [candidate(5, "A"), candidate(6, "B"), candidate(7, "C"), candidate(8, "D")] } }));
  const sent: unknown[] = [];
  await page.route("**/api/experiments/plan-proposal", (route) => {
    sent.push(route.request().postDataJSON());
    return route.fulfill({ json: { n_templates: 1, n_tasks: 2, reps: 1, trials: 6, warnings: [] } });
  });
  await page.goto("/live?version=130&slot=31");
  await page.getByRole("radio", { name: /IT 운영 v0\.5/ }).check(); // 문제 세트를 고르면 아직 안 고른 목적 칸, 그다음 후보 칸이 열린다
  await page.getByRole("radio", { name: /최종 평가 문항/ }).check(); // 목적은 기본으로 골라 두지 않는다
  await expect(page.getByRole("button", { name: "어떤 문제로 시험할까요?", exact: true })).toHaveAttribute("aria-expanded", "false");
  const boxes = page.getByRole("group", { name: "비교할 후보 고르기" }).getByRole("checkbox");
  await expect(boxes).toHaveCount(3); // 기준 후보는 늘 들어가서 고르는 목록에 없다
  await boxes.nth(0).check();
  await boxes.nth(1).check();
  await expect(boxes.nth(2)).toBeDisabled(); // 후보는 2개까지
  await boxes.nth(0).uncheck();
  await boxes.nth(2).check();
  const save = page.getByRole("button", { name: "저장하고 실행 화면으로" });
  await expect(page.getByText("총 6번", { exact: true })).toBeVisible(); // 다 고르면 시험 규모를 바로 받아 온다
  await expect(save).toBeEnabled();
  expect(sent.at(-1)).toEqual({ agent_version_id: 130, slot_id: 31, pack_version_id: 9, candidate_ids: [5, 7, 8] });
  await page.screenshot({ path: `test-results/live-setup-${test.info().project.name}.png`, fullPage: true });
  const count = sent.length;
  await openSection(page, "어떤 목적으로 풀까요?");
  await page.getByRole("radio", { name: /연습 문항/ }).check(); // 문항을 바꾸면 계획을 다시 받는다
  await expect.poll(() => sent.length).toBeGreaterThan(count);
  expect(sent.at(-1)).toEqual({ agent_version_id: 130, slot_id: 31, pack_version_id: 9, candidate_ids: [5, 7, 8], split: "dev" });
  await expect(save).toBeEnabled();
  await openSection(page, "무엇과 비교할까요?");
  await boxes.nth(1).uncheck(); // 후보를 바꾸면 그 후보로 계획을 다시 받는다
  await expect.poll(() => sent.at(-1)).toEqual({ agent_version_id: 130, slot_id: 31, pack_version_id: 9, candidate_ids: [5, 8], split: "dev" });
});

test("starts practice with a few tasks spread over the plan", async ({ page }) => {
  await api(page, me);
  await mockPacks(page);
  const candidate = (candidate_id: number, label: string) => ({ candidate_id, label, name: `도구 ${label}`, component_kind: "tool_bundle", is_baseline: label === "A", spec_hash: label });
  await page.route("**/api/slots/31/candidates", (route) => route.fulfill({ json: { slot_id: 31, candidates: [candidate(5, "A"), candidate(6, "B")] } }));
  const tasks = Array.from({ length: 20 }, (_, i) => ({ task_id: 100 + i, batch_no: 1 }));
  const proposed: { reps?: number }[] = [];
  await page.route("**/api/experiments/plan-proposal", (route) => {
    const body = route.request().postDataJSON();
    proposed.push(body);
    const reps = body.reps ?? 3;
    return route.fulfill({ json: { prereg: { schema_version: 1, max_env_retries: 2 }, plan: { schema_version: 1, tasks }, as_of: "2026-12-26T00:00:00Z", n_templates: 4, n_tasks: 20, reps, trials: 40 * reps } });
  });
  let created: { reps: number; prereg: { max_env_retries: number }; plan: { tasks: { task_id: number }[] } } | undefined;
  await page.route("**/api/experiments", (route) => { created = route.request().postDataJSON(); return route.fulfill({ json: { experiment_id: 77 } }); });
  await page.goto("/live?version=130&slot=31");
  await page.getByRole("radio", { name: /IT 운영 v0\.5/ }).check();
  await expect(page.getByRole("radio", { name: /연습 문항/ })).not.toBeChecked(); // 목적은 기본으로 골라 두지 않는다
  await expect(page.getByRole("group", { name: "연습 문항 수" })).toHaveCount(0); // 연습을 고르기 전에는 문항 수를 묻지 않는다
  await page.getByRole("radio", { name: /연습 문항/ }).check();
  await page.getByRole("group", { name: "연습 문항 수" }).getByRole("radio", { name: "5문항", exact: true }).check();
  await openSection(page, "무엇과 비교할까요?");
  await page.getByRole("checkbox", { name: /도구 B/ }).check();
  await expect(page.getByText("연습 5문항을 한 번씩만 푸는 작은 계획이에요.")).toBeVisible();
  await expect(page.getByText("총 10번", { exact: true })).toBeVisible(); // 후보 2개 x 5문항 x 1번
  await page.screenshot({ path: `test-results/live-small-${test.info().project.name}.png`, fullPage: true });
  expect(proposed.at(-1)?.reps).toBe(1);
  await page.getByRole("button", { name: "저장하고 실행 화면으로" }).click(); // 저장하면 앱 안에서 바로 실행 단계로 간다
  await expect(page).toHaveURL(/\/\?experiment=77$/);
  await expect(page.locator(".steps [aria-current=\"step\"]")).toContainText("시험하기");
  expect(created?.reps).toBe(1);
  expect(created?.prereg.max_env_retries).toBe(2);
  expect(created?.plan.tasks.map((task) => task.task_id)).toEqual([100, 104, 108, 112, 116]);
});

test("whole-agent comparison asks the purpose first and suggests 5 practice tasks", async ({ page }) => {
  await api(page, { ...me, plan: "subscription" }); // 에이전트끼리 비교는 Plus 전용
  await mockPacks(page);
  const candidate = (candidate_id: number, label: string) => ({ candidate_id, label, name: `에이전트 ${label}`, component_kind: "whole_agent", is_baseline: label === "A", spec_hash: label });
  await page.route("**/api/slots/31/candidates", (route) => route.fulfill({ json: route.request().method() === "POST" ? { candidate_id: 6 } : { slot_id: 31, candidates: [candidate(5, "A"), candidate(6, "B")] } }));
  await page.route("**/api/slots/31/opponents", (route) => route.fulfill({ json: { opponents: [{ agent_version_id: 70, name: "상대", own: true }] } }));
  const tasks = Array.from({ length: 20 }, (_, i) => ({ task_id: 100 + i, batch_no: 1 }));
  const sent: { split?: string; reps?: number }[] = [];
  await page.route("**/api/experiments/plan-proposal", (route) => {
    const body = route.request().postDataJSON();
    sent.push(body);
    const reps = body.reps ?? 3;
    return route.fulfill({ json: { prereg: { schema_version: 1, max_env_retries: 2 }, plan: { schema_version: 1, tasks }, as_of: "2026-12-28T00:00:00Z", n_templates: 4, n_tasks: 20, reps, trials: 40 * reps } });
  });
  await page.goto("/live?version=130&slot=31");
  await page.getByRole("radio", { name: /IT 운영 v0\.5/ }).check();
  await expect(page.getByRole("radio", { name: /연습 문항/ })).not.toBeChecked(); // 목적은 에이전트 비교에서도 기본으로 골라 두지 않는다
  await expect(page.getByRole("radio", { name: /최종 평가 문항/ })).not.toBeChecked();
  await page.getByRole("radio", { name: /연습 문항/ }).check();
  await expect(page.getByRole("group", { name: "연습 문항 수" }).getByRole("radio", { name: "5문항", exact: true })).toBeChecked(); // 연습을 고르면 비용을 줄이려 5문항을 먼저 골라 둔다
  await openSection(page, "다른 에이전트와 비교");
  await page.getByRole("radio", { name: /상대/ }).check();
  await expect(page.getByText("총 10번", { exact: true })).toBeVisible(); // 에이전트 2개 x 5문항 x 1번
  expect(sent.at(-1)).toMatchObject({ split: "dev", reps: 1 });
  await openSection(page, "어떤 목적으로 풀까요?");
  await page.getByRole("radio", { name: /최종 평가 문항/ }).check();
  await expect(page.getByRole("group", { name: "연습 문항 수" })).toHaveCount(0);
  await expect(page.getByText("총 120번", { exact: true })).toBeVisible();
  expect(sent.at(-1)?.split).toBeUndefined();
  expect(sent.at(-1)?.reps).toBeUndefined();
});

test("says which part of an uploaded agent file is wrong", async ({ page }) => {
  await api(page, me);
  await page.goto("/?view=register");
  await page.getByRole("button", { name: /모델·지시·도구를 알아요/ }).click();
  await page.getByText("등록 파일에 무엇을 적나요?").click();
  const downloading = page.waitForEvent("download");
  await page.getByRole("link", { name: "가장 짧은 예시(YAML)" }).click();
  const saved = test.info().outputPath("agent-minimal.yaml");
  await (await downloading).saveAs(saved);
  await page.screenshot({ path: `test-results/register-guide-${test.info().project.name}.png`, fullPage: true });
  const input = page.getByLabel("설정 파일 (JSON·YAML)");
  const text = readFileSync(saved, "utf8");
  await input.setInputFiles({ name: "agent.yaml", mimeType: "text/yaml", buffer: Buffer.from(text.replace("access: read", "access: reading")) });
  await expect(page.getByRole("main").getByRole("alert")).toContainText("도구 list_releases의 access는 read(읽기)나 write(쓰기)여야 해요.");
  await input.setInputFiles(saved);
  await expect(page.locator(".read-list")).toContainText("배포 도우미"); // 올린 파일 내용은 "파일에서 이렇게 읽었어요"에서 확인한다
  await expect(page.getByRole("main").getByRole("alert")).toHaveCount(0);
});

test("makes comparison candidates automatically", async ({ page }) => {
  await api(page, me);
  await mockPacks(page);
  const candidates = [{ candidate_id: 5, label: "A", name: "지금 구성", component_kind: "tool_bundle", is_baseline: true, spec_hash: "A" }];
  await page.route("**/api/slots/31/candidates", (route) => route.fulfill({ json: { slot_id: 31, candidates } }));
  let sent: unknown;
  await page.route("**/api/slots/31/candidates/auto", (route) => {
    sent = route.request().postDataJSON();
    const made = { candidate_id: 6, label: "S", name: "도구를 검색해서 쓰기" };
    candidates.push({ ...made, component_kind: "tool_search", is_baseline: false, spec_hash: "S" });
    return route.fulfill({ json: { candidates: [made], skipped: ["뺄 수 있는 도구를 찾지 못했어요."] } });
  });
  await page.route("**/api/experiments/plan-proposal", (route) => route.fulfill({ json: { n_templates: 1, n_tasks: 2, reps: 1, trials: 4, warnings: [] } }));
  await page.goto("/live?version=130&slot=31");
  const make = page.getByRole("button", { name: "후보 자동으로 만들기" });
  await expect(page.getByRole("radio", { name: /IT 운영 v0\.5 최종 평가 200문항/ })).toBeVisible(); // 처음에는 문제 세트 칸이 열려 있다
  await openSection(page, "무엇과 비교할까요?");
  await expect(make).toBeDisabled();
  await expect(page.locator("#candidate-json")).toBeHidden();
  await openSection(page, "어떤 문제로 시험할까요?");
  await page.getByRole("radio", { name: /IT 운영 v0\.5/ }).check();
  await page.getByRole("radio", { name: /최종 평가 문항/ }).check(); // 목적은 기본으로 골라 두지 않는다
  await make.click();
  await expect(page.getByRole("checkbox", { name: /도구를 검색해서 쓰기/ })).toBeChecked();
  await expect(page.getByText("뺄 수 있는 도구를 찾지 못했어요.")).toBeVisible();
  await expect(page.getByRole("button", { name: "저장하고 실행 화면으로" })).toBeEnabled();
  expect(sent).toEqual({ pack_version_id: 9 });
});

test("picks an opponent agent on the whole-agent slot", async ({ page }) => {
  // 다른 사용자의 에이전트와 비교는 Plus 전용(dev 464eb629)
  await api(page, { ...me, plan: "subscription", comparisons_left: null });
  const candidates = [{ candidate_id: 5, label: "A", name: "지금 구성", component_kind: "whole_agent", is_baseline: true, spec_hash: "A" }];
  const sent: unknown[] = [];
  await page.route("**/api/slots/31/candidates", (route) => {
    if (route.request().method() === "GET") return route.fulfill({ json: { slot_id: 31, candidates } });
    sent.push(route.request().postDataJSON());
    candidates.push({ candidate_id: 9, label: "V12", name: "배포 도우미", component_kind: "whole_agent", is_baseline: false, spec_hash: "V12" });
    return route.fulfill({ json: { candidate_id: 9 } });
  });
  await page.route("**/api/slots/31/opponents", (route) => route.fulfill({ json: { opponents: [
    { agent_version_id: 12, name: "배포 도우미", own: false },
    { agent_version_id: 20, name: "내 두 번째 도우미", own: true },
  ] } }));
  await page.goto("/live?version=130&slot=31");
  await expect(page.getByRole("heading", { name: "에이전트 비교 만들기" })).toBeVisible();
  await openSection(page, "다른 에이전트와 비교");
  await expect(page.getByText("상대에게서는 모델, 지시문, 역할만 가져와요.")).toBeVisible();
  await expect(page.getByText("다른 사용자의 지시문은 보여 주지 않아요.")).toBeVisible();
  await expect(page.getByRole("button", { name: "후보 자동으로 만들기" })).toHaveCount(0);
  await expect(page.getByRole("group", { name: /내 에이전트/ }).getByRole("radio")).toHaveCount(1);
  await page.getByRole("group", { name: /다른 사용자의 에이전트/ }).getByRole("radio", { name: /배포 도우미/ }).check();
  await expect(page.getByText("상대: 배포 도우미 (후보 #9)")).toBeVisible();
  expect(sent).toEqual([{ label: "V12", name: "배포 도우미", idempotency_key: "opponent-31-12",
    component_spec: { schema_version: 1, kind: "whole_agent", run_by: "engine", agent_version_id: 12 } }]);
  await expect(page.getByRole("button", { name: "저장하고 실행 화면으로" })).toBeVisible();
});

test("says so when no agent can be an opponent yet", async ({ page }) => {
  await api(page, { ...me, plan: "subscription", comparisons_left: null }); // Free 는 목록 대신 Plus 안내가 나온다
  await page.route("**/api/slots/31/candidates", (route) => route.fulfill({ json: { slot_id: 31, candidates: [
    { candidate_id: 5, label: "A", name: "지금 구성", component_kind: "whole_agent", is_baseline: true, spec_hash: "A" }] } }));
  await page.route("**/api/slots/31/opponents", (route) => route.fulfill({ json: { opponents: [] } }));
  await page.goto("/live?version=130&slot=31");
  await openSection(page, "다른 에이전트와 비교");
  await expect(page.getByText("비교할 수 있는 에이전트가 아직 없어요")).toBeVisible();
});

test("example agent is not a registered card, and a saved agent is deleted after asking once", async ({ page }) => {
  await api(page, me);
  await page.goto("/?view=agents");
  await expect(async () => { // 화면이 준비되기 전에 누르면 아무 일도 없어서, 넘어갈 때까지 다시 누른다
    await page.getByRole("button", { name: "예시로 비교해 보기" }).click(); // 예시는 카드로 추가하지 않고 바로 비교로 간다
    await expect(page.getByRole("heading", { name: "후보 고르기" })).toBeVisible({ timeout: 1000 });
  }).toPass({ timeout: 15000 });
  await page.goto("/?view=agents");
  await expect(page.getByRole("heading", { name: "첫 에이전트를 등록해 볼까요?" })).toBeVisible();
  // 로그인한 계정의 에이전트는 계정별 저장본(slotagent-agents-v1:<user_id>)에 둔다
  await page.evaluate(() => localStorage.setItem("slotagent-agents-v1:1", JSON.stringify([{ id: "local-1", name: "메모 도우미", job: "메모", model: "gpt-4.1-mini", method: "file", tools: ["GitHub"], discovery: "configured" }])));
  await page.reload();
  const remove = page.getByRole("button", { name: /삭제$/ });
  await expect(remove).toHaveCount(1);
  const ask = page.getByRole("dialog", { name: /에이전트를 삭제할까요\?/ });
  await remove.click();
  await expect(ask.getByRole("button", { name: "취소" })).toBeFocused();
  await page.keyboard.press("Escape"); // 취소하면 그대로
  await expect(ask).toBeHidden();
  await expect(remove).toHaveCount(1);
  await remove.click();
  await ask.getByRole("button", { name: "삭제하기" }).click();
  await expect(page.getByText("에이전트를 삭제했어요.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "첫 에이전트를 등록해 볼까요?" })).toBeVisible();
  await expect(page.getByRole("heading", { level: 1 })).toBeFocused();
  await page.reload(); // 이 브라우저 목록에서 지워져 새로 고쳐도 다시 나오지 않는다
  await expect(page.getByRole("heading", { name: "첫 에이전트를 등록해 볼까요?" })).toBeVisible();
});

test("goes back to the top of the home page", async ({ page }) => {
  await api(page, null);
  await page.goto("/");
  const top = page.getByRole("button", { name: "맨 위로" });
  await expect(top).toBeHidden(); // 첫 화면에서는 숨긴다
  await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
  await top.click();
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(0);
  await expect(page.getByRole("heading", { level: 1 })).toBeFocused();
  await expect(top).toBeHidden();
});

test("deletes a comparison from the history after asking once", async ({ page }) => {
  const agent = { id: "sample", name: "우리 팀 GitHub 도우미", job: "배포 상태를 알려 줘요.", model: "GPT-4.1 mini", method: "example", tools: ["GitHub"], discovery: "example" };
  const row = (id: string, date: string) => ({ id, agent, candidates: ["C"], targets: [], preference: "balanced", date, dailyCalls: 300 });
  await page.addInitScript((saved) => { if (!localStorage.getItem("slotagent-ui-v1")) localStorage.setItem("slotagent-ui-v1", JSON.stringify(saved)); },
    { agents: [agent], history: [row("h1", "2026. 12. 20."), row("h2", "2026. 12. 21.")], dailyCalls: 300, theme: "light" });
  await api(page, me);
  await page.goto("/?view=history");
  const remove = page.getByRole("button", { name: /비교 기록 삭제$/ });
  await expect(remove).toHaveCount(2);
  const ask = page.getByRole("dialog", { name: "이 비교 기록을 삭제할까요?" });
  await page.getByRole("button", { name: "2026. 12. 20. 우리 팀 GitHub 도우미 비교 기록 삭제" }).click();
  await expect(ask.getByRole("button", { name: "취소" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(remove).toHaveCount(2);
  await page.getByRole("button", { name: "2026. 12. 20. 우리 팀 GitHub 도우미 비교 기록 삭제" }).click();
  await ask.getByRole("button", { name: "삭제하기" }).click();
  await expect(page.getByText("비교 기록을 삭제했어요.")).toBeVisible();
  await expect(remove).toHaveCount(1);
  await expect(page.getByRole("cell", { name: /^2026\. 12\. 21\./ })).toBeVisible(); // 완료일 칸에 조회 기한도 함께 있다
  await expect(page.getByRole("heading", { level: 1 })).toBeFocused();
  await page.reload();
  await expect(remove).toHaveCount(1);
  await remove.click();
  await ask.getByRole("button", { name: "삭제하기" }).click();
  await expect(page.getByRole("heading", { name: "아직 비교 기록이 없어요" })).toBeVisible();
});

/** 홈 위쪽 메뉴에는 설정이 없어서, 작업 화면으로 들어간 뒤 옆 메뉴에서 연다. */
async function openSettings(page: Page) {
  const menu = page.getByRole("navigation", { name: "주 메뉴" });
  await menu.getByRole("button", { name: "새 비교", exact: true }).click();
  await menu.getByRole("button", { name: "설정", exact: true }).click();
}

test("keeps settings in this browser and never asks for an API key", async ({ page }, info) => {
  await api(page, me);
  await page.goto("/");
  await openSettings(page);
  await expect(page.getByRole("heading", { name: "설정", exact: true })).toBeVisible();
  const tab = (name: string) => page.getByRole("tab", { name, exact: true });
  await expect(tab("계정")).toHaveAttribute("aria-selected", "true"); // 처음에는 계정만 보인다
  await expect(page.locator("#settings-account .friendly-facts")).toContainText("요금제Free");
  await tab("연결").click();
  await expect(page.getByRole("heading", { name: "계정 정보" })).toHaveCount(0); // 누른 탭만 보인다
  await expect(page.getByLabel(/API 키/)).toHaveCount(0); // 키를 받는 칸이 없다
  await expect(page.getByText("API 키는 여기에 입력하지 않아요.")).toBeVisible();
  await page.keyboard.press("ArrowUp"); // 화살표로 탭을 옮긴다
  await expect(tab("비교 기본값")).toBeFocused();
  await expect(tab("비교 기본값")).toHaveAttribute("aria-selected", "true");
  await tab("화면").click();
  const theme = page.getByRole("group", { name: "테마" });
  await theme.getByRole("button", { name: "어둡게" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await tab("비교 기본값").click();
  await page.getByRole("group", { name: "가장 중요한 기준" }).getByRole("button", { name: "속도" }).click();
  await tab("데이터").click();
  await expect(page.getByRole("button", { name: "기록 지우기" })).toBeDisabled(); // 지울 기록이 없다
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "JSON 받기" }).click();
  expect((await download).suggestedFilename()).toMatch(/^slotagent-data-\d{4}-\d{2}-\d{2}\.json$/);
  if (info.project.name !== "mobile") await page.screenshot({ path: info.outputPath("settings.png"), fullPage: true });
  await page.evaluate(() => sessionStorage.clear()); // 새 탭처럼: 비교 설정 초안 없이 저장된 기본값만 남긴다
  await page.reload();
  await openSettings(page);
  await tab("비교 기본값").click();
  await expect(page.getByRole("group", { name: "가장 중요한 기준" }).getByRole("button", { name: "속도" })).toHaveAttribute("aria-pressed", "true");
  await tab("화면").click();
  await expect(page.getByRole("group", { name: "테마" }).getByRole("button", { name: "어둡게" })).toHaveAttribute("aria-pressed", "true");
});

test("tells Plus users there is nothing to cancel", async ({ page }) => {
  await api(page, { ...me, plan: "subscription", comparisons_left: null, plan_expires_at: "2027-01-16T03:00:00+00:00", subscription_krw: 9900 });
  await page.goto("/");
  await openSettings(page);
  const card = page.locator("#settings-account"); // 요금제는 계정 탭 카드에서 보여 준다
  await expect(card.locator(".friendly-facts")).toContainText("Plus (2027. 1. 16.까지)");
  const note = card.getByText("자동으로 다시 결제되지 않아서 해지할 필요가 없어요. 이 날짜가 지나면 Free로 돌아가요.");
  await expect(note).toBeVisible();
  expect((await note.innerText()).split("\n")).toHaveLength(2); // 문장마다 줄을 바꾼다
});


test("SlotBot sends the selected evaluation split and displays it in the proposal", async ({ page }) => {
  await api(page, me);
  await mockPacks(page);
  const candidates = [
    { candidate_id: 4, label: "A", name: "GitHub 조회", component_kind: "tool_bundle", is_baseline: true, spec_hash: "A" },
    { candidate_id: 16, label: "S", name: "도구 검색", component_kind: "tool_search", is_baseline: false, spec_hash: "S" },
  ];
  const posted: Record<string, unknown>[] = [];
  const approvals: Record<string, unknown>[] = [];
  await page.route("**/api/slots/4/candidates", route => route.fulfill({json: {slot_id: 4, candidates}}));
  await page.route("**/api/chat/threads", route => {
    posted.push(route.request().postDataJSON());
    return route.fulfill({json: {thread_id: "0123456789abcdef0123456789abcdef", pending: {kind: "goal", goal: {text: "비용 절감"}}}});
  });
  await page.route("**/api/chat/threads/*/answers", route => {
    const approval = route.request().postDataJSON();
    approvals.push(approval);
    if (approval.kind === "plan") return route.fulfill({json: {thread_id: "0123456789abcdef0123456789abcdef", pending: {kind: "draft", experiment_id: 99}}});
    return route.fulfill({json: {
    thread_id: "0123456789abcdef0123456789abcdef", pending: {kind: "plan", hash: "test", summary:
      {candidates: [4, 16], n_tasks: posted[posted.length - 1].split === "dev" ? 150 : 200, reps: 3, trials: posted[posted.length - 1].split === "dev" ? 900 : 1200, reason: "기준 후보 A (#4)와 비교 후보 S (#16)", split: posted[posted.length - 1].split}}
    }});
  });
  await page.goto("/live?version=1&slot=4");
  await page.getByRole("radio", { name: /IT 운영 v0\.1/ }).check();
  await page.getByRole("radio", { name: /최종 평가 문항/ }).check(); // 목적은 기본으로 골라 두지 않는다
  await page.getByRole("checkbox", {name: /도구 검색/}).check();
  await openSection(page, "어떤 목적으로 풀까요?");
  const opener = page.getByRole("button", {name: "SlotBot에게 묻기", exact: true});
  const widget = page.locator("#global-slotbot");
  await expect(opener).toHaveCount(1);
  await expect(page.locator("main").getByRole("heading", {name: "SlotBot으로 실험 준비"})).toHaveCount(0);
  for (const split of ["dev", "held"]) {
    await page.getByRole("radio", {name: split === "dev" ? /연습 문항/ : /최종 평가 문항/}).check();
    await opener.click();
    await widget.getByRole("button", {name: "실험 초안 만들기"}).click();
    await expect(widget.getByRole("textbox", { name: "SlotBot에게 질문" })).toHaveCount(0);
    await widget.getByRole("textbox", {name: "무엇을 비교하고 싶나요?"}).fill("비용 절감");
    await widget.getByRole("button", {name: "목표 보내기"}).click();
    await widget.getByRole("button", {name: "목표 확인", exact: true}).click();
    await expect(widget.getByText(split === "dev" ? "평가 문항: 연습 문항" : "평가 문항: 최종 평가 문항")).toBeVisible();
    await expect(widget.getByText(split === "dev" ? /문항 150개/ : /문항 200개/)).toBeVisible();
    expect(posted[posted.length - 1]).toMatchObject({agent_version_id: 1, slot_id: 4, pack_version_id: 1, split});
    await widget.getByRole("button", {name: "일반 질문"}).click();
    await expect(widget.getByRole("textbox", {name: "SlotBot에게 질문"})).toBeVisible();
    await widget.getByRole("button", {name: "실험 초안 만들기"}).click();
    await widget.getByRole("button", {name: "SlotBot 닫기"}).click();
    await opener.click();
    await expect(widget.getByRole("button", {name: "계획 승인 및 초안 저장"})).toBeVisible();
    await widget.getByRole("button", {name: "계획 승인 및 초안 저장"}).click();
    await expect(widget.getByRole("link", {name: "실험 실행 화면 열기"})).toHaveAttribute("href", "/?experiment=99");
    await widget.getByRole("button", {name: "SlotBot 닫기"}).click();
  }
  expect(approvals.map(({kind}) => kind)).toEqual(["goal", "plan", "goal", "plan"]);
  expect(approvals[1]).toMatchObject({kind: "plan", action: "approve", approval_hash: "test"});
  await page.goto("/pricing");
  await opener.click();
  await expect(widget.getByRole("button", {name: "실험 초안 만들기"})).toHaveCount(0);
});
