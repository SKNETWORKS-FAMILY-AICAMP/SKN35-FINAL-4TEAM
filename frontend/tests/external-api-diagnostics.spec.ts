import { expect, test } from "@playwright/test";
import type { ComparisonReport, DiagnosticReport } from "../src/features/slotagent/external-diagnostics";

const route = "**/api/diagnostics/external/basic";
const normal: DiagnosticReport = {
  schema_version: 1,
  kind: "external_api_basic_diagnostic",
  generated_at: "2026-12-17T00:00:00Z",
  scope: "local_demo",
  control_level: "C1",
  version_source: "agent_reported_unverified",
  version_consistency: "consistent",
  agent_versions: ["local-test-v1"],
  unavailable_metrics: ["token_cost", "tool_diagnostics", "task_success_rate", "slot_replacement_verdict"],
  notice: "Response-only diagnosis",
  summary: {
    requested: 2, attempted: 2, succeeded: 2, failed: 0, authentication_failed: 0,
    skipped: 0, stopped_reason: null, diagnostic_error_rate: 0,
    diagnostic_error_rate_denominator: 2, mean_success_elapsed_ms: 38.2,
  },
  results: ["배포 상태", "장애 알림"].map((input, index) => ({
    trial_id: index + 1, input, status: "ok", error_code: null, http_status: 200,
    response_format_valid: true, output: `응답: ${input}`, agent_version: "local-test-v1",
    elapsed_ms: 38.2, unavailable_metrics: ["token_cost", "tool_diagnostics"],
  })),
};

test("runs diagnosis from registration and downloads the actual report", async ({ page }) => {
  // 로그인 없이 등록을 여는 흐름이라, 실제 API 서버의 로그인 설정과 상관없게 막아 둔다.
  await page.route("**/api/auth/options", (r) => r.fulfill({ json: { providers: [], consent_version: null } }));
  await page.route(route, async (request) => {
    expect(request.request().postDataJSON()).toEqual({ questions: ["배포 상태", "장애 알림"] });
    await new Promise((resolve) => setTimeout(resolve, 300));
    await request.fulfill({ json: normal });
  });
  await page.goto("/");
  const apiMethod = page.getByRole("button", { name: /API 주소 적어 두기/ });
  // A cold Next.js dev server can show prerendered buttons before hydration.
  // Retry the home action until registration actually opens.
  await expect(async () => {
    if (!await apiMethod.isVisible()) {
      await page.getByRole("button", { name: "내 에이전트 등록하기" }).first().click({ timeout: 3000 });
    }
    await expect(apiMethod).toBeVisible({ timeout: 1000 });
  }).toPass({ timeout: 20000 });
  await expect(page.getByRole("link", { name: "외부 API 비교 진단 시작하기" })).toHaveAttribute("href", "/api-diagnostics/compare");
  await page.getByRole("link", { name: "외부 API 기본 진단 시작하기" }).click();
  await expect(page.getByRole("heading", { name: "외부 API 응답 진단" })).toBeVisible();
  const run = page.getByRole("button", { name: "진단 실행" });
  await expect(run).toBeDisabled();
  await page.getByLabel("테스트 질문").fill("배포 상태\n장애 알림");
  await run.click();
  await expect(page.getByRole("status")).toContainText("응답을 기다리고");
  await expect(page.getByRole("button", { name: "진단 중…" })).toBeDisabled();

  const summary = page.getByRole("region", { name: "2건 모두 정상으로 답했습니다" });
  await expect(summary).toBeVisible();
  await expect(summary.getByText("오류율 (인증 실패 제외)", { exact: true }).locator("xpath=following-sibling::dd[1]")).toHaveText("0.0%");
  await summary.getByText("자세한 숫자 보기").click();
  for (const [label, value] of [["실제 호출", "2건"], ["정상 응답", "2건"], ["인증 실패", "0건"], ["기타 오류", "0건"]]) {
    await expect(summary.locator("details").getByText(label, { exact: true }).locator("xpath=following-sibling::dd[1]")).toHaveText(value);
  }
  const rows = page.getByRole("list", { name: "질문별 결과" }).getByRole("listitem");
  await expect(rows).toHaveCount(2);
  await expect(rows.getByRole("button", { name: /정상/ })).toHaveCount(2);
  const first = rows.first();
  await first.getByRole("button").click();
  await expect(first.getByRole("button")).toHaveAttribute("aria-expanded", "true");
  await expect(first.getByText("응답: 배포 상태", { exact: true })).toBeVisible();
  await expect(first.getByText("HTTP", { exact: true }).locator("xpath=following-sibling::dd[1]")).toHaveText("200");
  await expect(first.getByText("측정 불가", { exact: true })).toHaveCount(2);
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "JSON 다운로드" }).click();
  expect((await download).suggestedFilename()).toBe("slotagent-api-diagnostic.json");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("shows authentication stop and configuration errors without a stale report", async ({ page }) => {
  const auth: DiagnosticReport = {
    ...normal, control_level: "C0", version_consistency: "insufficient", agent_versions: [],
    summary: {
      ...normal.summary, requested: 2, attempted: 1, succeeded: 0, failed: 1,
      authentication_failed: 1, skipped: 1, stopped_reason: "authentication_failed",
      diagnostic_error_rate: null, diagnostic_error_rate_denominator: 0, mean_success_elapsed_ms: null,
    },
    results: [{
      ...normal.results[0], status: "failed", error_code: "authentication_failed",
      http_status: 401, output: null, agent_version: null, response_format_valid: null,
    }],
  };
  let calls = 0;
  await page.route(route, async (request) => {
    if (++calls === 1) await request.fulfill({ json: auth });
    else if (calls === 2) await request.fulfill({ status: 503, json: { code: "invalid_spec" } });
    else await request.fulfill({ status: 429, json: { code: "invalid_spec" } });
  });
  await page.goto("/api-diagnostics");
  await page.getByLabel("테스트 질문").fill("배포 상태\n장애 알림");
  await page.getByRole("button", { name: "진단 실행" }).click();
  await expect(page.getByText("인증 실패로 남은 호출을 중단했습니다.", { exact: false })).toBeVisible();
  await expect(page.getByRole("heading", { name: "정상으로 답한 질문이 없습니다" })).toBeVisible();
  const rows = page.getByRole("list", { name: "질문별 결과" }).getByRole("listitem");
  await expect(rows.nth(0).getByText("인증 실패", { exact: true })).toBeVisible();
  await expect(rows.nth(1).getByText("미실행", { exact: true })).toBeVisible();
  await rows.nth(0).getByRole("button").click();
  await expect(rows.nth(0).getByText("HTTP", { exact: true }).locator("xpath=following-sibling::dd[1]")).toHaveText("401");
  await page.getByRole("button", { name: "진단 실행" }).click();
  await expect(page.getByRole("main").getByRole("alert")).toContainText("진단 대상이 설정되지 않았거나 연결 설정이 올바르지 않습니다");
  await expect(page.getByRole("list", { name: "질문별 결과" })).toHaveCount(0);
  await page.getByRole("button", { name: "진단 실행" }).click();
  await expect(page.getByRole("main").getByRole("alert")).toContainText("진단 호출 한도에 도달했습니다");
});

test("limits questions and does not request data before submit", async ({ page }) => {
  let requested = false;
  await page.route(route, (request) => {
    requested = true;
    return request.fulfill({ json: normal });
  });
  await page.goto("/api-diagnostics");
  await page.getByLabel("테스트 질문").fill("1\n2\n3\n4\n5\n6");
  await expect(page.getByRole("button", { name: "진단 실행" })).toBeDisabled();
  expect(requested).toBe(false);
});

test("real local backend report (opt-in)", async ({ page }) => {
  test.skip(process.env.SLOTAGENT_LIVE_DIAGNOSTIC_UI !== "1", "Start configured local fixture and API first");
  await page.goto("/api-diagnostics");
  const questions = ["실제 HTTP 테스트 1", "실제 HTTP 테스트 2"];
  await page.getByLabel("테스트 질문").fill(questions.join("\n"));
  const response = page.waitForResponse((res) => res.url().endsWith("/api/diagnostics/external/basic"));
  await page.getByRole("button", { name: "진단 실행" }).click();
  const actual = await response;
  expect(actual.status()).toBe(200);
  const report = await actual.json() as DiagnosticReport;
  expect(report.summary.succeeded).toBe(2);
  expect(report.results.map((row) => row.output)).toEqual(questions);
  await expect(page.getByRole("region", { name: "2건 모두 정상으로 답했습니다" })).toBeVisible();
  await expect(page.getByRole("list", { name: "질문별 결과" }).getByRole("button", { name: /정상/ })).toHaveCount(2);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("reference A/B comparison uses two real fixture APIs and safety consent", async ({ page }) => {
  test.skip(process.env.SLOTAGENT_LIVE_DIAGNOSTIC_UI !== "1", "Start configured local fixture and API first");
  await page.goto("/api-diagnostics");
  await page.getByRole("link", { name: "API A/B 비교" }).click();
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
  await page.goto("/api-diagnostics");
  await page.getByRole("button", { name: "이전 페이지" }).click();
  await page.waitForURL("**/faq");

  const fresh = await page.context().newPage();
  await fresh.goto("/api-diagnostics");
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
