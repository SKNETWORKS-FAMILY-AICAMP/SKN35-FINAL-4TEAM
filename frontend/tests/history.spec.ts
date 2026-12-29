import { test, expect, type Page } from "@playwright/test";

// 비교 기록 화면: 서버의 실제 비교 목록(GET /api/experiments, ① 12/29)과 이 브라우저의 예시 기록을 한 표에 보여 준다.
const me = { user_id: 1, name: "홍길동", email: null, plan: "free", providers: ["google"], comparisons_left: 1, plan_expires_at: null, subscription_krw: null };
const day = 86_400_000;
const iso = (daysAgo: number) => new Date(Date.now() - daysAgo * day).toISOString();
type Row = Record<string, unknown>;
function experiment(id: number, status: string, extra: Row = {}): Row {
  const finished = status === "locked" || status === "running" ? null : iso(1);
  return { experiment_id: id, agent_name: `운영 도우미 ${id}`, agent_version: 1, slot_name: "GitHub 조회",
    candidates: [{ label: "A", name: "지금 구성", role: "baseline", verdict: null }, { label: "B", name: "필요한 도구만 5개", role: "candidate", verdict: status === "done" ? "hold" : null }],
    status, stop_reason: status === "stopped" ? "user" : null, created_at: new Date(Date.now() - 2 * day + id * 60_000).toISOString(), finished_at: finished, // 번호가 클수록 새 비교
    view_expires_at: finished ? new Date(Date.now() + 6 * day).toISOString() : null, expired: false, ...extra };
}
type Listing = { experiments: Row[]; next_before: number | null } | "fail"; // "fail": 그 쪽만 500
async function api(page: Page, pages: Record<string, Listing> | "fail", account: Row = me) {
  const calls: { limit: string | null; before: string | null }[] = []; // 요청마다 limit·before 값
  await page.route("**/api/auth/options", (route) => route.fulfill({ json: { providers: ["google"], consent_version: "draft-2" } }));
  await page.route("**/api/auth/me", (route) => route.fulfill({ json: account }));
  await page.route("**/api/agents", (route) => route.fulfill({ json: { agents: [] } }));
  await page.route(/\/api\/experiments\?/, (route) => {
    if (pages === "fail") return route.fulfill({ status: 500, json: { message: "서버 오류" } });
    const url = new URL(route.request().url());
    calls.push({ limit: url.searchParams.get("limit"), before: url.searchParams.get("before") });
    const listing = pages[url.searchParams.get("before") ?? "first"] ?? { experiments: [], next_before: null };
    if (listing === "fail") return route.fulfill({ status: 500, json: { message: "서버 오류" } });
    return route.fulfill({ json: listing });
  });
  return calls;
}
const sampleAgent = { id: "sample", name: "우리 팀 GitHub 도우미", job: "배포 상태를 알려 줘요.", model: "GPT-4.1 mini", method: "example", tools: ["GitHub"], discovery: "example" };
const example = { id: "h1", agent: sampleAgent, candidates: ["C"], targets: [], preference: "balanced", date: "12월 20일 10:00", doneAt: iso(3), dailyCalls: 300 };

test("shows server comparisons with the example, counts only real ones, and pages past 20", async ({ page }) => {
  // 첫 쪽 20건: 진행 중·완료(채택)·완료(보류 2후보)·중단·실패·기한 지남 + 나머지 완료. 둘째 쪽 1건
  const first = [
    experiment(80, "running"),
    experiment(79, "done", { candidates: [{ label: "A", name: "지금 구성", role: "baseline", verdict: null }, { label: "B", name: "필요한 도구만 5개", role: "candidate", verdict: "adopt" }] }),
    experiment(78, "done", { candidates: [{ label: "A", name: "지금 구성", role: "baseline", verdict: null }, { label: "B", name: "필요한 도구만 5개", role: "candidate", verdict: "hold" }, { label: "C", name: "직접 만든 도구", role: "candidate", verdict: "conditional" }] }),
    experiment(77, "stopped"), experiment(76, "failed"),
    experiment(70, "done", { expired: true, view_expires_at: iso(2), finished_at: iso(9), candidates: [{ label: "A", name: "지금 구성", role: "baseline", verdict: null }, { label: "B", name: "필요한 도구만 5개", role: "candidate", verdict: null }] }),
    ...Array.from({ length: 14 }, (_, i) => experiment(69 - i, "done")),
  ];
  const pages: Record<string, Listing> = { first: { experiments: first, next_before: 56 }, "56": "fail" }; // 둘째 쪽은 처음엔 실패
  const calls = await api(page, pages);
  await page.addInitScript((saved) => { if (!localStorage.getItem("slotagent-ui-v1")) localStorage.setItem("slotagent-ui-v1", JSON.stringify(saved)); },
    { agents: [sampleAgent], history: [example], dailyCalls: 300, theme: "light" });
  await page.goto("/?view=history");
  const kpis = page.getByLabel("비교 기록 요약 (실제 비교만)");
  await expect(kpis).toContainText("비교한 횟수20번 이상"); // 예시 1건은 세지 않는다. 다음 쪽이 있으면 "이상"
  expect(calls[0]).toEqual({ limit: "100", before: null }); // 요약·검색·필터는 불러온 것 안에서만 되므로 한 번에 최대치로 받는다
  await expect(kpis).toContainText("바꾸기를 권한 비교2번 이상"); // adopt 1 + conditional 1. 다른 요약도 불러온 것만 센 값이라 "이상"
  await expect(kpis).toContainText("진행 중1건 이상");
  await expect(page.getByRole("heading", { name: "최근 비교 21건 이상" })).toBeVisible();
  // 표는 5건씩 끊어 보여 주고, 쪽 표시로 넘긴다. 최신순이라 첫 쪽은 #80~#76
  const table = page.getByRole("table"), pager = page.getByRole("navigation", { name: "비교 기록 쪽 넘기기" });
  const next = pager.getByRole("button", { name: "다음 5건" }), prev = pager.getByRole("button", { name: "이전 5건" });
  await expect(table.getByRole("row")).toHaveCount(6); // 머리글 + 5
  await expect(pager).toContainText("1 / 5쪽 · 1–5 / 21건");
  await expect(prev).toBeDisabled();
  await expect(table.locator(".verdict-tag", { hasText: "진행 중" })).toBeVisible();
  await expect(table.locator(".verdict-tag", { hasText: "중단" })).toBeVisible();
  await expect(table.locator(".verdict-tag", { hasText: "실패" })).toBeVisible();
  await expect(table.getByText("B 판단 보류")).toBeVisible(); // 후보마다 판정
  await expect(table.getByText("C 조건부 채택")).toBeVisible();
  await expect(table.getByText("B 필요한 도구만 5개 · C 직접 만든 도구")).toBeVisible();
  await expect(page.getByRole("link", { name: "진행 화면 보기" }).first()).toHaveAttribute("href", "/?experiment=80");
  await expect(page.getByRole("link", { name: "결과 다시 보기" }).first()).toHaveAttribute("href", "/?experiment=79&step=5");
  await expect(page.getByText("예시 데이터", { exact: true })).toHaveCount(0); // 예시는 가장 오래돼 마지막 쪽에 있다
  // 둘째 쪽: 기한 지남은 결과 대신 구독 안내
  await next.click();
  await expect(pager).toContainText("2 / 5쪽 · 6–10 / 21건");
  await expect(table.getByText("운영 도우미 80")).toHaveCount(0);
  const expiredRow = table.getByRole("row").filter({ hasText: "운영 도우미 70" });
  await expect(expiredRow).toContainText("기한 지남");
  await expiredRow.getByRole("button", { name: "결과 다시 보기" }).click();
  const dialog = page.getByRole("dialog", { name: "조회 기한이 지난 비교입니다" });
  await expect(dialog.getByRole("link", { name: "Plus 구독 안내" })).toHaveAttribute("href", "/pricing");
  await dialog.getByRole("button", { name: "닫기" }).click();
  // 판정 필터는 그 판정을 받은 후보가 하나라도 있는 비교를 남기고, 첫 쪽으로 돌아간다. 5건 이하면 쪽 표시가 없다
  await page.getByRole("button", { name: "채택", exact: true }).click();
  await expect(table.getByRole("row")).toHaveCount(2); // 머리글 + #79
  await expect(pager).toHaveCount(0);
  await page.getByRole("button", { name: "전체" }).click();
  await expect(pager).toContainText("1 / 5쪽");
  // 다음 쪽이 실패하면 불러온 비교는 그대로 두고, 다시 불러오기는 그 쪽부터 이어 받는다
  await page.getByRole("button", { name: "이전 비교 더 보기" }).click();
  const moreAlert = page.locator(".history-alert");
  await expect(moreAlert).toContainText("이전 비교를 더 불러오지 못했습니다");
  await expect(kpis).toContainText("비교한 횟수20번 이상");
  await expect(page.getByText("운영 도우미 80")).toBeVisible();
  pages["56"] = { experiments: [experiment(55, "done")], next_before: null };
  await moreAlert.getByRole("button", { name: "다시 불러오기" }).click();
  await expect(moreAlert).toHaveCount(0);
  expect(calls.slice(-2).map((c) => c.before)).toEqual(["56", "56"]);
  await expect(kpis).toContainText("비교한 횟수21번");
  await expect(kpis).toContainText("진행 중1건");
  await expect(kpis).not.toContainText("이상");
  await expect(page.getByRole("button", { name: "이전 비교 더 보기" })).toHaveCount(0);
  await expect(pager).toContainText("1 / 5쪽 · 1–5 / 22건");
  // 마지막 쪽: 가장 오래된 서버 비교와 예시 줄. 삭제는 예시 줄에만 있다
  for (let i = 0; i < 4; i++) await next.click();
  await expect(pager).toContainText("5 / 5쪽 · 21–22 / 22건");
  await expect(next).toBeDisabled();
  await expect(page.getByText("운영 도우미 55")).toBeVisible();
  await expect(page.getByText("예시 데이터", { exact: true })).toHaveCount(1); // 예시 줄에만 붙는다
  await expect(page.getByRole("button", { name: /비교 기록 삭제$/ })).toHaveCount(1); // 실제 비교 줄에는 삭제가 없다
  for (let i = 0; i < 4; i++) await prev.click();
  await expect(pager).toContainText("1 / 5쪽");
  // 완료는 앱 안에서 결과 화면으로 간다
  await page.getByRole("link", { name: "결과 다시 보기" }).first().click();
  await expect(page).toHaveURL(/\?experiment=79&step=5$/);
});

test("empty list shows the empty state and a failure keeps the example rows", async ({ page }) => {
  await api(page, {});
  await page.goto("/?view=history");
  await expect(page.getByRole("heading", { name: "아직 비교 기록이 없습니다" })).toBeVisible();
  await expect(page.getByLabel("비교 기록 요약 (실제 비교만)")).toHaveCount(0);
});

test("a server failure keeps the example rows and offers a retry", async ({ page }) => {
  await api(page, "fail");
  await page.addInitScript((saved) => { if (!localStorage.getItem("slotagent-ui-v1")) localStorage.setItem("slotagent-ui-v1", JSON.stringify(saved)); },
    { agents: [sampleAgent], history: [example], dailyCalls: 300, theme: "light" });
  await page.goto("/?view=history");
  await expect(page.locator(".history-alert")).toContainText("서버의 비교 기록을 불러오지 못했습니다");
  await expect(page.getByText("예시 데이터", { exact: true })).toBeVisible();
  await expect(page.getByLabel("비교 기록 요약 (실제 비교만)")).toHaveCount(0); // 요약 숫자에 예시를 섞지 않는다
});
