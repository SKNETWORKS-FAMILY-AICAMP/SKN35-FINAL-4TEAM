import { expect, test } from "@playwright/test";
import example from "../../contracts/examples/grading_analysis_report.json";

test("labels report evidence and grouped success rates with the matching candidate pair", async ({ page }) => {
  const [legacyReport] = example.report_content;
  const group = {
    dimension: "서버 방식", label: "고정 호출", tasks: 10, baseline_rate: 0.8,
  };
  await page.route("**/api/experiments/91/status", (route) => route.fulfill({ json: {
    status: "done", trials: { pending: 0, running: 0, finished: 3, error: 0, cancelled: 0 },
    trials_total: 3, cost_krw: 0,
  } }));
  await page.route("**/api/experiments/91/results?final=true", (route) => route.fulfill({ json: {
    reports: [{ kind: "unified", report_id: 81 }],
    comparisons: [
      { comparison_id: 42, label: "B", baseline_label: "A" },
      { comparison_id: 41, label: "S", baseline_label: "A" },
    ],
  } }));
  await page.route("**/api/reports/81", (route) => route.fulfill({ json: {
    experiment_id: 91, report_id: 81,
    content: {
      ...legacyReport,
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
  await expect(report.getByText("S − A · 성공 1건당 비용 기준 2원 · 후보 1원")).toBeVisible();
  await expect(report.getByText("B − A · 최소 차이 (실측) · 우월성 12%p")).toBeVisible();
  await expect(report.getByText("이전 보고서 근거", { exact: true })).toBeVisible();
  const search = report.getByRole("heading", { name: "S − A #41" });
  const bundle = report.getByRole("heading", { name: "B − A #42" });
  await expect(search.locator("..")).toContainText("기준 80.0% · 후보 90.0%");
  await expect(bundle.locator("..")).toContainText("기준 80.0% · 후보 60.0%");
});
