import { expect, test, type Page } from "@playwright/test";

const me = { user_id: 1, email: "me@example.com", name: "나", org_id: null, created_at: "2026-12-18T00:00:00Z", plan: "free",
  usage: { free_runs: 2, runs_used: 0, runs_left: 2, resets_at: null, public_agents: 5, public_agents_used: 1, history: 3 }, identities: [], signed_in_with: "google" };
const pack = (pack_version_id: number, version: string) => ({ pack_version_id, name: "IT 운영", version, dev_tasks: 150, held_tasks: 200,
  task_types: 70, services: ["github", "slack"], examples: ["{repo}의 실패한 배포를 모아줘."] });

// 고른 칸은 접히므로 소개를 보려면 다시 편다
const openPack = async (page: Page) => {
  const button = page.getByRole("button", { name: "시험 문제", exact: true });
  await expect(async () => {
    if (await button.getAttribute("aria-expanded") !== "true") await button.click();
    await expect(button).toHaveAttribute("aria-expanded", "true", { timeout: 1000 });
  }).toPass({ timeout: 10000 });
};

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
  const choose = async (version: RegExp) => { await openPack(page); await page.getByRole("radio", { name: version }).check(); await openPack(page); };
  const about = page.getByRole("group", { name: "고른 문제 세트 소개" });
  const save = page.getByRole("button", { name: "저장하고 실행 화면으로" });
  await page.route("**/api/experiments/plan-proposal", (route) => route.fulfill({ json: { n_templates: 1, n_tasks: 2, reps: 1, trials: 4, warnings: [] } }));
  await choose(/v0\.5/);
  await page.getByRole("button", { name: "풀이 목적" }).click();
  await page.getByRole("radio", { name: /최종 평가 문항/ }).check();
  await page.getByRole("checkbox", { name: /도구 B/ }).check();
  await expect(save).toBeEnabled();
  await choose(/v0\.3/);
  await expect(about.getByRole("group", { name: "연습 도구로 바꾸기" })).toContainText("44개 중 29개가 연습 도구와 달라서(read_log, list_runs 등)");
  await expect(save).toBeDisabled();
  await about.scrollIntoViewIfNeeded();
  await page.screenshot({ path: `test-results/pack-misfit-${test.info().project.name}.png` });
  await choose(/v0\.2/);
  await expect(about).toContainText("미리 알 수 없습니다");
  await expect(save).toBeEnabled();
  await choose(/v0\.5/);
  await expect(page.getByRole("radio", { name: /v0\.5/ })).toHaveAccessibleName(/문제 종류 70가지.*GitHub, Slack/);
  await expect(about).toContainText("○○의 실패한 배포를 모아줘.");
  await expect(about).toContainText("44개를 모두 쓸 수 있습니다");
  await expect(save).toBeEnabled();
  await page.screenshot({ path: `test-results/pack-fit-${test.info().project.name}.png` });
});

test("continues with practice tools when my tools differ", async ({ page }) => {
  await page.route("**/api/auth/options", (route) => route.fulfill({ json: { providers: ["google"] } }));
  await page.route("**/api/auth/me", (route) => route.fulfill({ json: me }));
  await page.route("**/api/packs", (route) => route.fulfill({ json: { packs: [pack(9, "v0.5")] } }));
  await page.route("**/api/slots/31/pack-fit", (route) => route.fulfill({ json: { own_tasks: false, fits: [{ pack_version_id: 9, fit: { read_tools: 3, matched: 0, mismatched: ["a", "b", "c"], unlabeled: 0 } }] } }));
  await page.route("**/api/slots/4*/pack-fit", (route) => route.fulfill({ json: { own_tasks: false, fits: [{ pack_version_id: 9, fit: { read_tools: 53, matched: 53, mismatched: [], unlabeled: 0 } }] } }));
  await page.route("**/api/slots/*/candidates", (route) => { const slot = Number(route.request().url().match(/slots\/(\d+)/)![1]);
    return route.fulfill({ json: { slot_id: slot, candidates: [{ candidate_id: slot * 10, label: "A", name: `기준 ${slot}`, component_kind: "tool_bundle", is_baseline: true, spec_hash: "A" }] } }); });
  let sent: unknown;
  await page.route("**/api/slots/31/practice-version", (route) => { sent = route.request().postDataJSON();
    const slot = (slot_id: number, name: string, service: string | null, access: string | null, comparable = true) => ({ slot_id, name, service, access, comparable, not_comparable_reason: comparable ? null : "쓰기", baseline_candidate_id: slot_id * 10 });
    return route.fulfill({ json: { agent_id: 1, agent_version_id: 131, slots: [slot(41, "GitHub 조회", "github", "read"), slot(42, "GitHub 쓰기", "github", "write", false), slot(43, "에이전트 전체", null, null)] } }); });
  await page.goto("/live?version=130&slot=31");
  await expect(page.getByText("지금은 IT 운영 업무만 정식으로 비교합니다.")).toBeVisible();
  const change = page.getByRole("group", { name: "연습 도구로 바꾸기" });
  await expect(change).toContainText("내 도구의 성능은 아닙니다");
  await expect(page.getByText("내 도구로 만든 문제로 시험하기")).toHaveCount(0);
  await change.scrollIntoViewIfNeeded();
  await page.screenshot({ path: `test-results/practice-before-${test.info().project.name}.png` });
  await change.getByRole("button", { name: "연습 도구로 바꿔서 계속하기" }).click();
  await expect(change).toHaveCount(0);
  await openPack(page);
  await expect(page.getByText("연습 도구로 바꾼 새 버전 #131으로 이어 갑니다")).toBeVisible();
  await expect(page.getByText("53개를 모두 쓸 수 있습니다")).toBeVisible();
  await expect(change).toHaveCount(0);
  expect(sent).toEqual({ pack_version_id: 9 });
  await expect(page).toHaveURL(/version=131&slot=41/);
  await openPack(page);
  const part = page.getByLabel("바꿔 볼 부분");
  await expect(part.locator("option")).toHaveText(["GitHub 조회", "에이전트 전체"]);
  await part.selectOption("43");
  await expect(page).toHaveURL(/version=131&slot=43/);
  await openPack(page);
  await part.selectOption("41");
  await page.getByRole("button", { name: "비교 대상", exact: true }).click();
  await expect(page.getByRole("button", { name: "후보 자동으로 만들기" })).toBeEnabled();
  await page.screenshot({ path: `test-results/practice-after-${test.info().project.name}.png`, fullPage: true });
});
