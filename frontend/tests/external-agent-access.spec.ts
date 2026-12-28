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
      // 내 다른 에이전트와 비교도 Plus 전용이라 Free 에게는 서버가 빈 목록을 준다(①, 12/27)
      ...(paid ? [{ agent_version_id: 70, name: "Own opponent", own: true }, { agent_version_id: 80, name: "Other company", own: false }] : []),
    ] } }));
    await page.goto("/live?version=130&slot=31");
    await expect(page.getByRole("heading", { name: "다른 에이전트와 비교" })).toBeVisible();
    await expect(page.getByRole("button", { name: "후보 자동으로 만들기" })).toHaveCount(0); // 도구 비교에서만 쓴다
    const plusNote = page.getByText("다른 에이전트와 비교(내 다른 에이전트 포함)와 외부 에이전트 평가는 Plus 구독 회원만 이용할 수 있습니다.", { exact: false });
    if (paid) {
      await expect(plusNote).toHaveCount(0);
      const section = page.getByRole("button", { name: "다른 에이전트와 비교", exact: true });
      if (await section.getAttribute("aria-expanded") !== "true") await section.click(); // 문제 세트를 안 골랐으면 접혀 있다
      await expect(page.getByRole("group", { name: "비교할 에이전트" })).toBeVisible();
      await expect(page.getByRole("radio", { name: /Own opponent/ })).toBeEnabled();
      await page.getByRole("radio", { name: /Other company/ }).check();
      await expect.poll(() => sent.length).toBe(1);
      expect(sent[0]).toMatchObject({ component_spec: { kind: "whole_agent", run_by: "engine", agent_version_id: 80 } });
    } else {
      await expect(plusNote).toBeVisible();
      await expect(page.getByRole("link", { name: "Plus 요금제 보기" })).toHaveAttribute("href", "/pricing");
      await expect(page.getByText("비교할 수 있는 에이전트가 아직 없습니다")).toHaveCount(0); // 빈 목록이어도 Plus 안내가 먼저
      await expect(page.locator('input[name="opponent"]')).toHaveCount(0);
      await expect(page.locator("details.live-json")).toHaveCount(0); // 직접 넣는 후보도 Plus 전용이라 숨긴다
      expect(sent).toEqual([]);
    }
  });
}
