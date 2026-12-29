import { expect, test } from "@playwright/test";
import example from "../../contracts/examples/grading_analysis_report.json";
import { VERDICT_DESCRIPTION } from "../src/features/slotagent/result-presentation";

// Older report fixtures don't expose the new API; keep all result tests isolated from the backend.
test.beforeEach(async ({ page }) => {
  await page.route("**/api/experiments/*/attempt-costs", route => route.fulfill({ status: 404, json: {} }));
});

for (const mode of ["complete", "missing", "zero", "unavailable", "stored"] as const) test(`monthly cost simulation: ${mode}`, async ({ page }) => {
  const { kind: _kind, ...legacyReport } = example.report_content[0];
  const candidates = legacyReport.candidates.map(({ monthly_cost_krw: _cost, ...candidate }) => mode === "stored" ? { ...candidate, monthly_cost_krw: 123 } : candidate);
  const storedAssumption = "예상 월 비용 = 풀이 1회 평균 기록 비용 × 월 3,000회 (환경 오류 제외 최종 시행 기준). 실제 청구액은 아닙니다.";
  const content = { ...legacyReport, candidates, premises: ["평가 한계(G0): 사용한 문항과 환경에 한정합니다.", storedAssumption], comparison_table: legacyReport.comparison_table.map(pair => ({ ...pair, rows: pair.rows.map(row => row.metric === "예상 월 비용" ? { ...row, baseline: "산출 불가", candidate: "산출 불가", change: "산출 불가" } : row) })) };
  await page.route("**/api/auth/options", route => route.fulfill({ json: { providers: [], consent_version: "draft-2" } }));
  await page.route("**/api/experiments/96/comparison-summary", route => route.fulfill({ json: { kind: "standard", summary: null } }));
  await page.route("**/api/experiments/96/status", route => route.fulfill({ json: { status: "done", trials: { pending: 0, running: 0, finished: 20, error: 0, cancelled: 0 }, trials_total: 20, cost_krw: 0 } }));
  await page.route("**/api/experiments/96/results?final=true", route => route.fulfill({ json: { reports: [{ report_id: 86 }], primary_report_id: 86, comparisons: [] } }));
  await page.route("**/api/reports/86", route => route.fulfill({ json: { experiment_id: 96, report_id: 86, content } }));
  await page.route("**/api/experiments/96/attempt-costs", route => mode === "unavailable" ? route.fulfill({ status: 404, json: {} }) : route.fulfill({ json: { experiment_id: 96, candidates: [
    { label: "B", role: "candidate", trials: 20, trials_with_cost: mode === "missing" ? 19 : 20, avg_cost_krw: mode === "missing" ? null : mode === "zero" ? 0 : 10.125 },
    { label: "A", role: "baseline", trials: 20, trials_with_cost: 20, avg_cost_krw: 13.685 },
  ] } }));
  await page.goto("/?experiment=96");
  const input = page.getByLabel("월 예상 호출 수 (회)");
  // 후보 카드마다 "한 달 예상 비용" 칸이 있으므로, 카드 영역 전체에서 값을 찾는다
  const card = page.getByRole("region", { name: "핵심 비교 지표" });
  const row = page.getByRole("row").filter({ has: page.getByRole("rowheader", { name: "예상 월 비용", exact: true }) });
  const premises = page.getByRole("region", { name: "평가 전제 및 해석 한계" });
  await expect(card).toContainText(mode === "stored" ? "123원" : "월 호출 수 입력 필요");
  await expect(premises).toContainText(mode === "stored" ? storedAssumption : "월 호출 수 미입력");
  await input.fill("3000");
  await expect(premises).toContainText("월 3,000회");
  await expect(premises).not.toContainText(storedAssumption);
  await expect(premises).toContainText("평가 한계(G0): 사용한 문항과 환경에 한정합니다.");
  for (const link of await page.getByRole("link", { name: "PDF 리포트 다운로드" }).all()) await expect(link).toHaveAttribute("href", "/api/reports/86/pdf?monthly_calls=3000");
  if (mode === "unavailable") {
    await expect(page.getByText("평균 비용을 불러오지 못했습니다.", { exact: false })).toBeVisible();
    await expect(card).toContainText("산출 불가");
    await expect(page.getByRole("region", { name: "종합 판정" })).toBeVisible();
  } else {
    await expect(card).toContainText("41,055원");
    await expect(row).toContainText("41,055원");
    const candidate = mode === "missing" ? "산출 불가 (비용 기록 19/20건)" : mode === "zero" ? "0원" : "30,375원";
    for (const section of [card, row]) await expect(section).toContainText(candidate);
    const delta = mode === "missing" ? "산출 불가" : mode === "zero" ? "-41,055원" : "-10,680원";
    await expect(row).toContainText(delta);
    await input.fill("10000");
    for (const link of await page.getByRole("link", { name: "PDF 리포트 다운로드" }).all()) await expect(link).toHaveAttribute("href", "/api/reports/86/pdf?monthly_calls=10000");
    for (const section of [card, row]) await expect(section).toContainText("136,850원");
  }
  await input.fill("10000");
  await expect(premises).toContainText("월 10,000회");
  await expect(premises).not.toContainText("월 3,000회");
  await input.fill("-1");
  await expect(input).toHaveAttribute("aria-invalid", "true");
  await expect(page.getByText("1 이상의 정수 호출 수를 입력해 주십시오.")).toBeVisible();
  await expect(premises).toContainText("월 호출 수가 올바르지 않아");
  await expect(premises).not.toContainText("월 10,000회");
  await input.fill("");
  await expect(card).toContainText(mode === "stored" ? "123원" : "월 호출 수 입력 필요");
  await expect(premises).toContainText(mode === "stored" ? storedAssumption : "월 호출 수 미입력");
  for (const link of await page.getByRole("link", { name: "PDF 리포트 다운로드" }).all()) await expect(link).toHaveAttribute("href", "/api/reports/86/pdf");
});

for (const verdict of ["adopt", "conditional", "hold", "reject"] as const) test(`renders ${verdict} meaning and stored failure evidence`, async ({ page }) => {
  const { kind: _kind, ...legacyReport } = example.report_content[0];
  await page.route("**/api/auth/options", route => route.fulfill({ json: { providers: [], consent_version: "draft-2" } }));
  await page.route("**/api/experiments/95/comparison-summary", route => route.fulfill({ json: { kind: "standard", summary: null } }));
  await page.route("**/api/experiments/95/status", route => route.fulfill({ json: { status: "done", trials: { pending: 0, running: 0, finished: 3, error: 0, cancelled: 0 }, trials_total: 3, cost_krw: 0 } }));
  await page.route("**/api/experiments/95/results?final=true", route => route.fulfill({ json: { reports: [{ report_id: 85 }], primary_report_id: 85, comparisons: [] } }));
  await page.route("**/api/reports/85", route => route.fulfill({ json: { experiment_id: 95, report_id: 85, content: {
    ...legacyReport, verdict, comparison_table: legacyReport.comparison_table.map(pair => ({ ...pair, verdict })),
    evidence: [{ trial_id: 1234, text: "B · EXAMPLE · 첫 실패 유형: argument" }],
    detail: { ...legacyReport.detail, fail_types: { B: { argument: 1 } } },
  } } }));
  await page.goto("/?experiment=95");
  const report = page.getByRole("region", { name: "비교 결과" });
  const summary = report.getByRole("region", { name: "종합 판정" });
  await expect(summary).toHaveAttribute("data-verdict", verdict);
  await expect(summary.getByRole("heading", { name: { adopt: "채택", conditional: "조건부 채택", hold: "판단 보류", reject: "기각" }[verdict], exact: true })).toBeVisible();
  await expect(summary.getByText(VERDICT_DESCRIPTION[verdict], { exact: true })).toBeVisible();
  await expect(report.locator("caption").getByText(VERDICT_DESCRIPTION[verdict], { exact: true })).toBeVisible();
  await expect(report.getByText("도구 인자 오류", { exact: false }).first()).toBeVisible();
  await report.getByRole("tab", { name: "문제별 기록" }).click();
  await expect(report.getByRole("button", { name: "시행 1234 근거 보기" })).toBeVisible();
});

for (const variant of ["normal", "customer", "customer-stdio", "isolation", "table-restricted"]) test(`labels report evidence and ${variant} success rates`, async ({ page }) => {
  const restricted = variant !== "normal";
  const { kind: _kind, ...legacyReport } = example.report_content[0];
  const group = {
    dimension: "서버 방식", label: "고정 호출", tasks: 10, baseline_rate: 0.8,
  };
  await page.route("**/api/auth/options", (route) => route.fulfill({ json: { providers: [], consent_version: "draft-2" } }));
  await page.route("**/api/experiments/91/comparison-summary", (route) =>
    route.fulfill({ json: { kind: "standard", summary: null } }));
  await page.route("**/api/experiments/91/status", (route) => route.fulfill({ json: {
    status: "done", trials: { pending: 0, running: 0, finished: 3, error: 0, cancelled: 0 },
    trials_total: 3, cost_krw: 0,
  } }));
  await page.route("**/api/experiments/91/results?final=true", (route) => route.fulfill({ json: {
    reports: [{ report_id: 80 }, { report_id: 81 }], primary_report_id: 81,
    comparisons: [
      { comparison_id: 42, label: "B", baseline_label: "A" },
      { comparison_id: 41, label: "S", baseline_label: "A" },
    ],
  } }));
  await page.route("**/api/reports/81", (route) => route.fulfill({ json: {
    experiment_id: 91, report_id: 81,
    content: {
      ...legacyReport,
      premises: [
        ...(variant === "customer" ? ["B · HTTP MCP 포함: 고정 자료 아님 — 외부 서버 자료가 시행 사이에 달라질 수 있습니다."] : []),
        ...(variant === "customer-stdio" ? ["B · stdio MCP: 고객 실행 환경의 자료 고정 여부는 별도 확인이 필요합니다."] : []),
        "평가 한계(G0): 사용한 문항·도구·환경에 한정합니다.",
      ],
      comparison_table: legacyReport.comparison_table.map((pair) => ({ ...pair, rows: pair.rows.map((row) =>
        variant === "table-restricted" && row.metric === "성공률"
          ? { ...row, baseline: "표시 제한", candidate: "표시 제한", change: "표시 제한", interval: "표시 제한" }
          : row) })),
      evidence: [
        ...(variant === "isolation" ? [{ comparison_id: 42, text: "격리 기록 미확인 때문에 3쌍 제외" }] : []),
        { comparison_id: 41, text: "성공 1건당 비용 기준 2원 · 후보 1원" },
        { comparison_id: 42, text: "A 100.0%, B 100.0%, 차이(B−A) +0.0%p · 1개 유형 중 1개 포함 · 격리 검증 2쌍 제외 · 신뢰구간 산출 불가 · hold: 추가 문항 필요" },
        { comparison_id: 42, text: "최소 차이 (실측) · 우월성 12%p" },
        { comparison_id: 99, text: "이전 보고서 근거" },
      ],
      detail: { ...legacyReport.detail, pilot_comparisons: [
        { comparison_id: 41, detectable_difference: null, groups: [{ ...group, candidate_rate: 0.9 }] },
        { comparison_id: 42, detectable_difference: null, groups: [{ ...group, candidate_rate: 0.6 }] },
      ] },
    },
  } }));

  await page.goto("/?experiment=91");
  const report = page.getByRole("region", { name: "비교 결과" });
  const premises = report.getByRole("region", { name: "평가 전제 및 해석 한계" });
  if (variant === "customer") await expect(premises.getByText("B · HTTP MCP 포함: 고정 자료 아님", { exact: false })).toBeVisible();
  if (variant === "customer-stdio") await expect(premises.getByText("고객 실행 환경", { exact: false })).toBeVisible();
  if (variant === "isolation") await expect(report.getByText("격리 기록 미확인 때문에 3쌍 제외", { exact: false })).toBeVisible();
  const pdfLinks = report.getByRole("link", { name: "PDF 리포트 다운로드", exact: true });
  await expect(pdfLinks).toHaveCount(1);
  for (const link of await pdfLinks.all()) await expect(link).toHaveAttribute("href", "/api/reports/81/pdf");
  await expect(premises.getByText("평가 한계(G0)", { exact: false })).toBeVisible();
  await expect(report.getByText("S − A · 성공 1건당 비용 기준 2원 · 후보 1원")).toBeVisible();
  await expect(report.getByText("이전 보고서 근거", { exact: true })).toBeVisible();
  await expect(report.getByText("격리 검증 2쌍 제외", { exact: false })).toBeVisible();
  const successRow = report.getByRole("row").filter({ has: page.getByRole("rowheader", { name: "성공률", exact: true }) });
  const search = report.getByRole("heading", { name: "S − A #41" });
  const bundle = report.getByRole("heading", { name: "B − A #42" });
  const summary = report.getByRole("region", { name: "핵심 비교 지표" });
  await expect(summary).toBeVisible();
  await expect(report.getByRole("region", { name: "통계적 판정 근거" })).toBeVisible();
  if (restricted) {
    await expect(summary.getByText("표시 제한", { exact: true })).toHaveCount(2); // 기준·후보 카드
    await expect(summary.getByText("66.7%", { exact: true })).toHaveCount(0);
    await expect(report.getByRole("tab", { name: "보조 보고 단위" })).toHaveCount(0);
    await expect(successRow.getByRole("cell", { name: "표시 제한", exact: true })).toHaveCount(4);
    await expect(report.getByText("A 100.0%, B 100.0%", { exact: false })).toHaveCount(0);
    await expect(report.getByText("우월성 12%p", { exact: false })).toHaveCount(0);
    await expect(report.getByText("성공률 비교 수치 표시 제한 · 1개 유형 중 1개 포함 · 격리 검증 2쌍 제외 · 신뢰구간 산출 불가 · hold: 추가 문항 필요", { exact: false })).toBeVisible();
    await expect(search).toHaveCount(0);
    await expect(bundle).toHaveCount(0);
  } else {
    await expect(summary.getByText("66.7%", { exact: true })).toHaveCount(2); // 기준·후보 카드
    await expect(successRow.getByRole("cell", { name: "66.7%", exact: true })).toHaveCount(2);
    await expect(report.getByText("A 100.0%, B 100.0%", { exact: false })).toBeVisible();
    await expect(report.getByText("B − A · 최소 차이 (실측) · 우월성 12%p")).toBeVisible();
    await report.getByRole("tab", { name: "보조 보고 단위" }).click();
    await expect(search.locator("..")).toContainText("기준 80.0% · 후보 90.0%");
    await expect(bundle.locator("..")).toContainText("기준 80.0% · 후보 60.0%");
  }
});

test("makes improved candidates from practice failures and registers after a check", async ({ page }) => {
  const { kind: _kind, ...legacyReport } = example.report_content[0];
  await page.route("**/api/auth/options", (route) => route.fulfill({ json: { providers: [], consent_version: "draft-2" } }));
  await page.route("**/api/experiments/92/comparison-summary", (route) => route.fulfill({ json: { kind: "standard", summary: null } }));
  await page.route("**/api/experiments/92/status", (route) => route.fulfill({ json: {
    status: "done", trials: { pending: 0, running: 0, finished: 3, error: 0, cancelled: 0 }, trials_total: 3, cost_krw: 0 } }));
  await page.route("**/api/experiments/92/results?final=true", (route) => route.fulfill({ json: {
    reports: [{ report_id: 82 }], primary_report_id: 82, comparisons: [] } }));
  await page.route("**/api/reports/82", (route) => route.fulfill({ json: { experiment_id: 92, report_id: 82, content: legacyReport } }));
  const register = { label: "S-describe", name: "S 개선", component_spec: { schema_version: 1 }, idempotency_key: "k" };
  let calls = 0;
  await page.route("**/api/experiments/92/drafts", (route) => {
    calls += 1;
    if (calls === 1) return route.fulfill({ status: 422, json: { code: "invalid_spec", message: "연습 문항으로 비교한 결과에서만 고친 후보를 만들 수 있습니다." } });
    return route.fulfill({ json: { slot_id: 31, agent_version_id: 130, status: calls === 2 ? "running" : "done", drafts: calls === 2 ? [] : [
      { label: "S", method: "promote", status: "no_cause", changes: [], shown: [], check: [], register: null },
      { label: "S", method: "describe", status: "draft", changes: [{ tool: "list_issues", before: "이슈 조회", after: "열린 이슈를 찾을 때 써요" }], shown: [], check: ["list_issues"], register },
    ] } });
  });
  let sent: unknown;
  await page.route("**/api/slots/31/candidates", (route) => { sent = route.request().postDataJSON(); return route.fulfill({ json: { candidate_id: 8 } }); });

  await page.goto("/?experiment=92");
  const section = page.getByRole("region", { name: "후보 개선" });
  const make = section.getByRole("button", { name: "개선 후보 생성" });
  await make.click();
  await expect(section.getByRole("alert")).toContainText("연습 문항으로 비교한 결과에서만");
  await make.click();
  await expect(section.getByText("열린 이슈를 찾을 때 써요")).toBeVisible();
  await expect(section.getByText("개선에 활용할 만한 도구 사용 차이를 찾지 못했습니다.")).toBeVisible();
  await expect(section.getByText(/채점에 쓰는 낱말/)).toBeVisible();
  await section.screenshot({ path: `test-results/drafts-${test.info().project.name}.png` });
  expect(sent).toBeUndefined(); // 확인하기 전에는 등록하지 않는다
  await section.getByRole("button", { name: "확인했고 후보로 등록" }).click();
  await expect(section.getByText("후보로 등록했습니다.")).toBeVisible();
  expect(sent).toEqual(register);
  await expect(section.getByRole("link", { name: "고친 후보로 다시 비교하기" })).toHaveAttribute("href", "/?view=test&version=130&slot=31");
});


test("a budget stop during grading explains itself and continues after consent", async ({ page }) => {
  let continued = false;
  let sent: { request_id: string; add_krw: number; confirmed: boolean } | undefined;
  await page.route("**/api/auth/options", (route) => route.fulfill({ json: { providers: [], consent_version: "draft-2" } }));
  await page.route("**/api/experiments/94/status", (route) => route.fulfill({ json: {
    status: continued ? "running" : "stopped", stop_reason: continued ? null : "budget",
    trials: { pending: 0, running: 0, finished: 10, error: 0, cancelled: 0 },
    trials_total: 10, cost_krw: 703.916, budget_krw: continued ? 1700 : 700, latest_grading_run_id: 26, latest_analysis_id: null,
    grading_continue: continued ? null : { graded: 6, total: 10, min_add_krw: 996 },
  } }));
  await page.route("**/api/experiments/94/grading/continue", (route) => {
    sent = route.request().postDataJSON(); continued = true;
    return route.fulfill({ json: {} });
  });
  await page.goto("/?experiment=94");
  await expect(page.getByText(/채점 중에 예산을 다 써서 멈췄습니다/)).toBeVisible();
  await expect(page.getByText("채점 중단", { exact: true })).toBeVisible();
  await expect(page.getByText("채점 시작", { exact: true })).toHaveCount(0);
  const form = page.getByRole("region", { name: "채점 이어하기" });
  await expect(form.getByText(/10개 중 6개까지/)).toBeVisible();
  await form.getByLabel("추가 예산 (원)").fill("995");
  await expect(form.getByRole("checkbox")).toBeDisabled();
  await form.getByLabel("추가 예산 (원)").fill("1000");
  await expect(form.getByRole("button")).toBeDisabled();
  await form.getByRole("checkbox").check();
  await form.screenshot({ path: `test-results/continue-${test.info().project.name}.png` });
  await form.getByRole("button", { name: "예산 더하고 이어하기" }).click();
  await expect(form).toHaveCount(0);
  await expect(page.getByText("채점 시작", { exact: true })).toBeVisible();
  expect(sent).toEqual({ request_id: expect.stringMatching(/^[0-9a-f-]{36}$/), add_krw: 1000, confirmed: true });
});

test("draft run requires quote and budget before sending a single start request", async ({ page }) => {
  let running = false;
  let requests = 0;
  await page.route("**/api/auth/options", (route) => route.fulfill({ json: { providers: [], consent_version: "draft-2" } }));
  await page.route("**/api/experiments/93/status", (route) => route.fulfill({ json: {
    status: running ? "running" : "draft", trials: { pending: 2, running: 0, finished: 0, error: 0, cancelled: 0 },
    trials_total: 2, cost_krw: 0, budget_krw: running ? 1000 : null,
  } }));
  await page.route("**/api/experiments/93/run-quote", (route) => route.fulfill({ json: {
    trials: 2, estimated_krw: [20, 100], judge_krw: [5, 60], budget_krw: null, quote_id: "quote",
  } }));
  await page.route("**/api/experiments/93/run", (route) => { requests++; return route.fulfill({ status: 500 }); });
  await page.route("**/api/experiments/93/run-approved", (route) => {
    requests++;
    expect(route.request().postDataJSON()).toEqual({ quote_id: "quote", budget_krw: 1000, confirmed: true });
    running = true;
    return route.fulfill({ json: { status: "running", trials_total: 2 } });
  });
  await page.goto("/?experiment=93");
  const approval = page.getByRole("region", { name: "비교 실행 승인" });
  const start = approval.getByRole("button", { name: "예산 승인 및 평가 시작" });
  await expect(approval.getByText("20~100원")).toBeVisible();
  await approval.getByText("예상 비용 산정 방식").click(); // 모델·채점 비용 내역은 산정 방식 안에 있다
  await expect(approval.getByText("5~60원")).toBeVisible();
  await expect(approval.getByText("100원 이상이어야 시작할 수 있습니다.")).toBeVisible();
  await expect(start).toBeDisabled();
  expect(requests).toBe(0);
  await approval.getByLabel("실행 예산 (원)").fill("1");
  await expect(approval.getByText("99원 더 넣어야 시작할 수 있습니다.")).toBeVisible();
  await expect(start).toBeDisabled();
  await approval.getByRole("button", { name: "최소 예산 100원" }).click(); // 빠른 입력 버튼은 예산 칸을 채운다
  await expect(approval.getByLabel("실행 예산 (원)")).toHaveValue("100");
  await expect(start).toBeEnabled();
  await approval.getByLabel("실행 예산 (원)").fill("1000");
  await expect(approval.getByText("최대 예상 비용보다 900원 여유가 있습니다.")).toBeVisible();
  await expect(approval.getByRole("checkbox")).toHaveCount(0); // 실행 동의 체크박스 없이 버튼 승인만으로 시작한다
  expect(requests).toBe(0);
  await start.click();
  await expect(approval).toHaveCount(0);
  expect(requests).toBe(1);
});

test("a job that finally failed can be retried while the run is still going", async ({ page }) => {
  let resumed = false;
  let calls = 0;
  await page.route("**/api/auth/options", (route) => route.fulfill({ json: { providers: [], consent_version: "draft-2" } }));
  await page.route("**/api/experiments/97/status", (route) => route.fulfill({ json: {
    experiment_id: 97, status: "running", trials: { pending: 0, running: resumed ? 1 : 0, finished: 9, error: resumed ? 0 : 1, cancelled: 0 },
    trials_total: 10, cost_krw: 120, budget_krw: 1000,
    failed_jobs: resumed ? [] : [
      { job_id: 501, kind: "run_trial", ref_id: 3301, attempts: 3, last_error: "agent_http_error", resumable: true },
      { job_id: 502, kind: "report", ref_id: 12, attempts: 3, last_error: null, resumable: false },
    ],
  } }));
  await page.route("**/api/experiments/97/jobs/501/resume", (route) => {
    calls++; resumed = true;
    return route.fulfill({ json: { job_id: 501, resumed: true, closed: false } });
  });
  await page.goto("/?experiment=97");
  await expect(page.getByText("끝내 실패한 작업이 있습니다")).toBeVisible();
  await expect(page.getByText("다시 시도할 수 없는 작업입니다")).toBeVisible();
  await page.getByRole("button", { name: "다시 시도", exact: true }).click();
  await expect(page.getByText("다시 시도하도록 넣었습니다. 곧 진행 상황에 반영됩니다.")).toBeVisible();
  await expect(page.getByText("끝내 실패한 작업이 있습니다")).toHaveCount(0);
  expect(calls).toBe(1);
});

test("a run that ended in failure explains it and offers a new comparison", async ({ page }) => {
  await page.route("**/api/auth/options", (route) => route.fulfill({ json: { providers: [], consent_version: "draft-2" } }));
  await page.route("**/api/experiments/98/status", (route) => route.fulfill({ json: {
    experiment_id: 98, status: "failed", stop_reason: "job_failed", trials: { pending: 0, running: 0, finished: 0, error: 10, cancelled: 0 },
    trials_total: 10, cost_krw: 0, budget_krw: 807,
  } }));
  await page.goto("/?experiment=98");
  await expect(page.getByText(/작업이 여러 번 실패해서 멈췄습니다\. 풀이가 모두 오류로 끝났습니다/)).toBeVisible();
  await expect(page.getByText("성공한 풀이")).toBeVisible();
  await expect(page.getByRole("button", { name: "다시 시도", exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "새 비교로 다시 시도" }).click();
  await expect(page).not.toHaveURL(/experiment=98/);
});
