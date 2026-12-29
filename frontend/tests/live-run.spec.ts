import { expect, test } from "@playwright/test";

const me = { user_id: 1, email: "me@example.com", name: "나", org_id: null, created_at: "2026-12-18T00:00:00Z", plan: "free",
  usage: { free_runs: 2, runs_used: 0, runs_left: 2, resets_at: null, public_agents: 5, public_agents_used: 1, history: 3 }, identities: [], signed_in_with: "google" };
const trial = (trial_id: number, status: "running" | "ended", sec: number) =>
  ({ trial_id, label: trial_id % 2 ? "A" : "B", task_no: Math.ceil(trial_id / 2), rep: 1, run_no: 1, status, sec });

test("connects the runner from the running experiment", async ({ page }) => {
  let runner = { connection: "runner", agent_id: 51, linked: false, waiting: true, providers: ["anthropic"], servers: ["github", "my tools"] };
  await page.route("**/api/**", (route) => route.fulfill({ json: {} }));
  await page.route("**/api/agents", (route) => route.fulfill({ json: { agents: [] } }));
  await page.route("**/api/auth/options", (route) => route.fulfill({ json: { providers: ["google"] } }));
  await page.route("**/api/auth/me", (route) => route.fulfill({ json: { ...me, plan: "subscription" } }));
  await page.route("**/api/agents/51/runner/link-code", (route) => route.fulfill({ json: { connection_code: "code-abc", expires_at: "2026-12-29T01:00:00Z" } }));
  await page.route("**/api/runner/install", (route) => route.fulfill({ json: { path: "/api/runner/install/9.a/slotagent_runner-0.1.0-py3-none-any.whl", minutes: 10 } }));
  await page.route("**/api/experiments/7/runner", (route) => route.fulfill({ json: runner }));
  await page.route("**/api/experiments/7/status", (route) => route.fulfill({ json: { experiment_id: 7, status: "running", stop_reason: null, trials_total: 2,
    trials: { pending: 2, running: 0, finished: 0, error: 0, cancelled: 0 }, env_reruns: 0, cost_krw: 0, budget_krw: 3000,
    latest_grading_run_id: null, latest_analysis_id: null, failed_jobs: [], grading_continue: null, progress: { elapsed_sec: 5, grading: null, recent_trials: [] } } }));
  await page.goto("/?experiment=7");
  const panel = page.getByRole("region", { name: "러너 연결" });
  await expect(panel.getByRole("heading")).toHaveText("내 PC의 러너를 기다리고 있습니다");
  await expect(page.getByText("비교는 서버에서 계속 됩니다")).toHaveCount(0);
  await panel.getByRole("button", { name: "설치 명령 받기" }).click();
  await expect(panel.getByLabel("설치할 명령")).toContainText("uv tool install");
  await panel.getByRole("button", { name: "연결 코드 받기" }).click();
  await expect(panel.getByLabel("연결 코드", { exact: true })).toHaveText("code-abc");
  await expect(panel.getByLabel("러너 켜는 명령", { exact: true })).toHaveText(
    `slotagent-runner start --base-url ${new URL(page.url()).origin} --profile agent-51 --provider anthropic --mcp-server github --mcp-server 'my tools'`);
  await expect(panel).toContainText("Anthropic 키를 물어봅니다");
  await expect(panel).toContainText("필요한 도구 서버는 github, my tools입니다");
  await panel.getByText("설정 파일이 어디 있는지 모르겠습니다").click();
  await expect(panel.getByLabel("Claude Desktop 설정 파일 여는 명령", { exact: true })).toHaveText('notepad "$env:APPDATA\\Claude\\claude_desktop_config.json"');
  await panel.getByText("설정 파일이 없습니다. 새로 만들겠습니다").click();
  expect(Object.keys(JSON.parse(await panel.getByLabel("설정 파일 예시", { exact: true }).innerText()).mcpServers)).toEqual(["github", "my tools"]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: `test-results/live-run-runner-${test.info().project.name}.png`, fullPage: true });
  runner = { ...runner, linked: true, waiting: false };
  await expect(panel).toHaveCount(0, { timeout: 10000 });   // 러너가 풀기 시작하면 안내가 사라진다
  await expect(page.getByText("비교는 서버에서 계속 됩니다")).toBeVisible();
});

test("shows elapsed time, a growing log and the grading stage", async ({ page }) => {
  // finished: 끝난 풀이 수, graded: 채점 수(null 이면 채점 전)
  let now: { finished: number; graded: number | null; stopped?: boolean } = { finished: 6, graded: null };
  await page.route("**/api/**", (route) => route.fulfill({ json: {} }));
  await page.route("**/api/agents", (route) => route.fulfill({ json: { agents: [] } }));
  await page.route("**/api/auth/options", (route) => route.fulfill({ json: { providers: ["google"] } }));
  await page.route("**/api/auth/me", (route) => route.fulfill({ json: me }));
  await page.route("**/api/experiments/7/stop", (route) => { now = { ...now, stopped: true }; return route.fulfill({ json: {} }); });
  await page.route("**/api/experiments/7/status", (route) => {
    const { finished, graded, stopped } = now, running = Math.min(4, 40 - finished);
    const ended = Array.from({ length: finished }, (_, i) => trial(finished - i, "ended", 28));
    return route.fulfill({ json: { experiment_id: 7, status: stopped ? "stopped" : "running", stop_reason: stopped ? "user" : null, trials_total: 40,
      trials: { pending: 40 - finished - running, running, finished, error: 0, cancelled: 0 }, env_reruns: 0, cost_krw: 120, budget_krw: 3000,
      latest_grading_run_id: graded == null ? null : 3, latest_analysis_id: null, failed_jobs: [], grading_continue: null,
      progress: { elapsed_sec: 3725, grading: graded == null ? null : { graded, total: 40 },
        recent_trials: [...Array.from({ length: running }, (_, i) => trial(finished + 1 + i, "running", 9)), ...ended].slice(0, 30) } } });
  });
  await page.goto("/?experiment=7");
  const log = page.getByRole("log", { name: "풀이 기록" }), timer = page.getByRole("timer");
  await expect(timer).toHaveText(/^1:02:0[5-9]$/);
  await expect(log.getByText("풀이 끝")).toHaveCount(6);
  await expect(log.getByText("푸는 중")).toHaveCount(4);
  await page.screenshot({ path: `test-results/live-run-solving-${test.info().project.name}.png`, fullPage: true });

  // 서버가 최근 30개만 줘도 앞에 쌓인 줄은 남고, 순서는 끝난 순서대로다
  now = { finished: 30, graded: null };
  await expect(log.getByText("풀이 끝")).toHaveCount(30, { timeout: 10000 });
  now = { finished: 40, graded: 12 };
  await expect(log.getByText("풀이 끝")).toHaveCount(40, { timeout: 10000 });
  await expect(log.locator("p").first()).toContainText("A 1번 문항");
  await expect(page.getByRole("region", { name: "진행 단계" })).toContainText("12 / 40 채점");
  await expect(log).toContainText("채점 12 / 40");
  expect(await log.evaluate((el) => el.scrollHeight - el.scrollTop - el.clientHeight)).toBeLessThan(2);
  await page.screenshot({ path: `test-results/live-run-grading-${test.info().project.name}.png`, fullPage: true });

  await page.getByRole("button", { name: "비교 멈추기" }).click();
  await page.getByRole("dialog", { name: "비교를 멈추시겠습니까?" }).getByRole("button", { name: "멈추기", exact: true }).click();
  await expect(page.getByText("마지막 기록까지")).toBeVisible();
  await expect(timer).toHaveText("1:02:05");
  await page.waitForTimeout(1500);
  await expect(timer).toHaveText("1:02:05");
});
