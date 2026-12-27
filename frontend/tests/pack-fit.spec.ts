import { expect, test } from "@playwright/test";

const me = { user_id: 1, email: "me@example.com", name: "나", org_id: null, created_at: "2026-12-18T00:00:00Z", plan: "free",
  usage: { free_runs: 2, runs_used: 0, runs_left: 2, resets_at: null, public_agents: 5, public_agents_used: 1, history: 3 }, identities: [], signed_in_with: "google" };
const pack = (pack_version_id: number, version: string) => ({ pack_version_id, name: "IT 운영", version, dev_tasks: 150, held_tasks: 200,
  task_types: 70, services: ["github", "slack"], examples: ["{repo}의 실패한 배포를 모아줘."] });

test("explains each task set and says before planning whether my tools fit", async ({ page }) => {
  await page.route("**/api/auth/options", (route) => route.fulfill({ json: { providers: ["google"] } }));
  await page.route("**/api/auth/me", (route) => route.fulfill({ json: me }));
  await page.route("**/api/packs", (route) => route.fulfill({ json: { packs: [pack(9, "v0.5"), pack(7, "v0.3"), pack(6, "v0.2")] } }));
  await page.route("**/api/slots/31/pack-fit", (route) => route.fulfill({ json: { fits: [
    { pack_version_id: 9, fit: { read_tools: 44, matched: 44, mismatched: [] } },
    { pack_version_id: 7, fit: { read_tools: 44, matched: 15, mismatched: ["read_log", "list_runs"] } },
    { pack_version_id: 6, fit: null },
  ] } }));
  const candidate = (candidate_id: number, label: string) => ({ candidate_id, label, name: `도구 ${label}`, component_kind: "tool_bundle", is_baseline: label === "A", spec_hash: label });
  await page.route("**/api/slots/31/candidates", (route) => route.fulfill({ json: { slot_id: 31, candidates: [candidate(5, "A"), candidate(6, "B")] } }));
  await page.goto("/live?version=130&slot=31");
  await page.getByRole("checkbox", { name: /도구 B/ }).check();
  const choose = page.getByLabel("시험 문제 세트", { exact: true });
  const about = page.getByRole("group", { name: "고른 문제 세트 소개" });
  const plan = page.getByRole("button", { name: "시험 규모 정하기" });
  await choose.selectOption("7");
  await expect(about.getByRole("alert")).toContainText("44개 중 29개가 이 세트의 연습 도구와 달라요(read_log, list_runs 등)");
  await expect(plan).toBeDisabled();
  await about.scrollIntoViewIfNeeded();
  await page.screenshot({ path: `test-results/pack-misfit-${test.info().project.name}.png` });
  await choose.selectOption("6");
  await expect(about).toContainText("미리 알 수 없어요");
  await expect(plan).toBeEnabled();
  await choose.selectOption("9");
  await expect(about).toContainText("GitHub, Slack · 문제 종류 70가지");
  await expect(about).toContainText("○○의 실패한 배포를 모아줘.");
  await expect(about).toContainText("44개를 모두 쓸 수 있어요");
  await expect(plan).toBeEnabled();
  await page.screenshot({ path: `test-results/pack-fit-${test.info().project.name}.png` });
});
