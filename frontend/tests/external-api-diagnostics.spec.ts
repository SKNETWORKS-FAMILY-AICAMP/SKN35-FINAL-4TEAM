import { expect, test } from "@playwright/test";
import type { ComparisonReport } from "../src/features/slotagent/external-diagnostics";

test("reference A/B comparison uses two real fixture APIs and safety consent", async ({ page }) => {
  test.skip(process.env.SLOTAGENT_LIVE_DIAGNOSTIC_UI !== "1", "Start configured local fixture and API first");
  await page.goto("/api-diagnostics/compare");
  await page.waitForURL("**/api-diagnostics/compare");
  await expect(page.getByRole("heading", { name: "외부 API A/B 비교" })).toBeVisible();
  await page.getByLabel("테스트 질문").fill("배포 상태\n이슈 조회");
  await expect(page.getByText("2 / 5", { exact: false })).toBeVisible();
  const run = page.getByRole("button", { name: "A/B 비교 실행" });
  await expect(run).toBeDisabled();
  await page.getByRole("checkbox").check();
  await expect(run).toBeEnabled();
  const response = page.waitForResponse(res => res.url().endsWith("/api/diagnostics/external/compare"));
  await run.click();
  expect((await response).status()).toBe(200);
  await expect(page.getByRole("heading", { name: "2건 모두 A와 B 둘 다 정상으로 답했습니다" })).toBeVisible();
  const rows = page.getByRole("list", { name: "질문별 비교" }).getByRole("listitem");
  await expect(rows.locator(".diag-row-status", { hasText: "정상" })).toHaveCount(4);
  for (const row of await rows.all()) await row.getByRole("button").click();
  await expect(page.getByText("B: 배포 상태", { exact: true })).toBeVisible();
  await expect(page.getByText("B: 이슈 조회", { exact: true })).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "JSON 다운로드" }).click();
  expect((await download).suggestedFilename()).toBe("slotagent-api-reference-comparison.json");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("back button returns to the previous page, or home when opened directly", async ({ page }) => {
  await page.goto("/faq");
  await page.goto("/api-diagnostics/compare");
  await page.getByRole("button", { name: "이전 페이지" }).click();
  await page.waitForURL("**/faq");

  const fresh = await page.context().newPage();
  await fresh.goto("/api-diagnostics/compare");
  await fresh.getByRole("button", { name: "이전 페이지" }).click();
  await fresh.waitForURL((url) => url.pathname === "/");
  await fresh.close();
});

test("A/B comparison shows both sides per question without naming a winner", async ({ page }) => {
  const side = (output: string, elapsed: number) => ({ status: "ok" as const, error_code: null, http_status: 200, elapsed_ms: elapsed, output });
  const report: ComparisonReport = {
    schema_version: 1, kind: "external_api_reference_comparison", generated_at: "2026-12-28T00:00:00Z",
    notice: "", unavailable_metrics: [], scope: { A: "local_demo", B: "local_demo" },
    results: [
      { trial_id: 1, input: "배포 상태", A: side("A: 배포 상태", 1200), B: side("B: 배포 상태", 900) },
      { trial_id: 2, input: "이슈 조회", A: side("A: 이슈 조회", 1000),
        B: { status: "failed", error_code: "timeout", http_status: null, elapsed_ms: 5000, output: null } },
    ],
  };
  await page.route("**/api/diagnostics/external/compare", async (request) => {
    expect(request.request().postDataJSON()).toEqual({ questions: ["배포 상태", "이슈 조회"], read_only_confirmed: true });
    await request.fulfill({ json: report });
  });
  await page.goto("/api-diagnostics/compare");
  await page.getByLabel("테스트 질문").fill("배포 상태\n이슈 조회");
  const run = page.getByRole("button", { name: "A/B 비교 실행" });
  await expect(run).toBeDisabled();
  await page.getByRole("checkbox").check();
  await run.click();
  await expect(page.getByRole("heading", { name: "2건 중 A는 2건, B는 1건 정상으로 답했습니다" })).toBeVisible();
  const b = page.getByRole("region", { name: /후보 B/ });
  await expect(b.getByText("호출 실패", { exact: true }).locator("xpath=following-sibling::dd[1]")).toHaveText("1건");
  const rows = page.getByRole("list", { name: "질문별 비교" }).getByRole("listitem");
  await expect(rows).toHaveCount(2);
  await expect(rows.nth(1).locator(".diag-row-status", { hasText: "시간 초과" })).toHaveCount(1);
  await rows.nth(1).getByRole("button").click();
  await expect(rows.nth(1).getByText("A: 이슈 조회", { exact: true })).toBeVisible();
  await expect(rows.nth(1).getByText("시간 초과로 답을 받지 못했습니다.", { exact: true })).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "JSON 다운로드" }).click();
  expect((await download).suggestedFilename()).toBe("slotagent-api-reference-comparison.json");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});


test("legacy basic page redirects to comparison", async ({ page }) => {
  await page.goto("/api-diagnostics");
  await expect(page).toHaveURL(/\/api-diagnostics\/compare$/);
  await expect(page.getByRole("heading", { name: "외부 API A/B 비교" })).toBeVisible();
  await expect(page.getByRole("link", { name: "기본 진단" })).toHaveCount(0);
});


test("comparison limits questions and never calls before consent", async ({ page }) => {
  let requested = false;
  await page.route("**/api/diagnostics/external/compare", async request => { requested = true; await request.abort(); });
  await page.goto("/api-diagnostics/compare");
  await page.getByLabel("테스트 질문").fill("1\n2\n3\n4\n5\n6");
  await page.getByRole("checkbox").check();
  await expect(page.getByRole("button", { name: "A/B 비교 실행" })).toBeDisabled();
  expect(requested).toBe(false);
});
