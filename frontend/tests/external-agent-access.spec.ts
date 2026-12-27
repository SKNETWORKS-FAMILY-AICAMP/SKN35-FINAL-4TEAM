import { expect, test } from "@playwright/test";

for (const plan of ["free", "subscription", "expired"] as const) {
  test(`formal external evaluation access: ${plan}`, async ({ page }) => {
    const paid = plan === "subscription";
    await page.route("**/api/auth/options", (r) => r.fulfill({ json: { providers: ["google"], consent_version: "v1" } }));
    await page.route("**/api/auth/me", (r) => r.fulfill({ json: { user_id: 1, name: "Test", plan: paid ? "subscription" : "free", providers: ["google"], comparisons_left: paid ? null : 1, plan_expires_at: plan === "expired" ? "2026-01-01T00:00:00Z" : null } }));
    const sent: unknown[] = [];
    await page.route("**/api/slots/31/candidates", (r) => {
      if (r.request().method() === "POST") { sent.push(r.request().postDataJSON()); return r.fulfill({ json: { candidate_id: 9 } }); }
      return r.fulfill({ json: { slot_id: 31, candidates: [
        { candidate_id: 5, label: "A", name: "Baseline", component_kind: "whole_agent", is_baseline: true, spec_hash: "A" },
        { candidate_id: 6, label: "B", name: "External CLI", component_kind: "whole_agent", is_baseline: false, spec_hash: "B", requires_subscription: true },
        { candidate_id: 7, label: "C", name: "Own agent", component_kind: "whole_agent", is_baseline: false, spec_hash: "C" },
      ] } });
    });
    await page.route("**/api/slots/31/opponents", (r) => r.fulfill({ json: { opponents: [
      { agent_version_id: 70, name: "Own opponent", own: true },
      ...(paid ? [{ agent_version_id: 80, name: "Other company", own: false }] : []),
    ] } }));
    await page.goto("/live?version=130&slot=31");
    await expect(page.getByRole("heading", { name: "다른 에이전트와 비교" })).toBeVisible();
    await expect(page.getByRole("group", { name: "비교할 에이전트" })).toBeVisible();
    await expect(page.getByRole("button", { name: "후보 자동으로 만들기" })).toHaveCount(0); // 도구 비교에서만 쓴다
    await expect(page.getByRole("radio", { name: /Own opponent/ })).toBeEnabled();
    const plusNote = page.getByText("다른 사용자의 에이전트나 외부 CLI 에이전트와 비교하려면 Plus가 필요해요.");
    if (paid) {
      await expect(plusNote).toHaveCount(0);
      await page.getByRole("radio", { name: /Other company/ }).check();
      await expect.poll(() => sent.length).toBe(1);
      expect(sent[0]).toMatchObject({ component_spec: { kind: "whole_agent", run_by: "engine", agent_version_id: 80 } });
    } else {
      await expect(plusNote).toBeVisible();
      await expect(page.getByRole("radio", { name: /Other company/ })).toHaveCount(0);
      await page.locator("details.live-json summary").click();
      await page.locator("#candidate-json").fill(JSON.stringify({ label: "D", name: "CLI", component_spec: { kind: "whole_agent", run_by: "cli" } }));
      await expect(page.locator("details.live-json").getByRole("button")).toBeDisabled();
      expect(sent).toEqual([]);
    }
  });
}
