import { expect, test } from "@playwright/test";
import example from "../../contracts/examples/grading_analysis_report.json";

for (const restricted of [false, true]) test(`labels report evidence and ${restricted ? "suppresses restricted" : "shows grouped"} success rates`, async ({ page }) => {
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
      premises: [...(restricted ? ["B · HTTP MCP 포함: 고정 자료 아님 — 외부 서버 자료가 시행 사이에 달라질 수 있습니다."] : []), "평가 한계(G0): 사용한 문항·도구·환경에 한정합니다."],
      evidence: [
        { comparison_id: 41, text: "성공 1건당 비용 기준 2원 · 후보 1원" },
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
  const report = page.getByRole("region", { name: "실험 결과" });
  const premises = report.getByRole("region", { name: "평가 전제 및 해석 한계" });
  if (restricted) await expect(premises.getByText("B · HTTP MCP 포함: 고정 자료 아님", { exact: false })).toBeVisible();
  await expect(report.getByRole("link", { name: "리포트 PDF 다운로드" })).toHaveAttribute("href", "/api/reports/81/pdf");
  await expect(premises.getByText("평가 한계(G0)", { exact: false })).toBeVisible();
  await expect(report.getByText("S − A · 성공 1건당 비용 기준 2원 · 후보 1원")).toBeVisible();
  await expect(report.getByText("B − A · 최소 차이 (실측) · 우월성 12%p")).toBeVisible();
  await expect(report.getByText("이전 보고서 근거", { exact: true })).toBeVisible();
  const search = report.getByRole("heading", { name: "S − A #41" });
  const bundle = report.getByRole("heading", { name: "B − A #42" });
  if (restricted) {
    await expect(search).toHaveCount(0);
    await expect(bundle).toHaveCount(0);
  } else {
    await expect(search.locator("..")).toContainText("기준 80.0% · 후보 90.0%");
    await expect(bundle.locator("..")).toContainText("기준 80.0% · 후보 60.0%");
  }
});
