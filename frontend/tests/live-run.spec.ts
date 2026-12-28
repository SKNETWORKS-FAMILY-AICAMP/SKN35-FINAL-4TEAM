import { expect, test } from "@playwright/test";

const me = { user_id: 1, email: "me@example.com", name: "나", org_id: null, created_at: "2026-12-18T00:00:00Z", plan: "free",
  usage: { free_runs: 2, runs_used: 0, runs_left: 2, resets_at: null, public_agents: 5, public_agents_used: 1, history: 3 }, identities: [], signed_in_with: "google" };
const trial = (trial_id: number, status: "running" | "ended", sec: number) =>
  ({ trial_id, label: trial_id % 2 ? "A" : "B", task_no: Math.ceil(trial_id / 2), rep: 1, run_no: 1, status, sec });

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
  await expect(page.getByText(/풀이는 약 \d+분 남았어요/)).toBeVisible();
  await expect(log.getByText("풀이 끝")).toHaveCount(6);
  await expect(log.getByText("푸는 중")).toHaveCount(4);
  await page.screenshot({ path: `test-results/live-run-solving-${test.info().project.name}.png`, fullPage: true });

  // 서버가 최근 30개만 줘도 앞에 쌓인 줄은 남고, 순서는 끝난 순서대로다
  now = { finished: 30, graded: null };
  await expect(log.getByText("풀이 끝")).toHaveCount(30, { timeout: 10000 });
  now = { finished: 40, graded: 12 };
  await expect(log.getByText("풀이 끝")).toHaveCount(40, { timeout: 10000 });
  await expect(log.locator("p").first()).toContainText("A 1번 문항");
  await expect(page.getByRole("progressbar", { name: "채점 진행률" })).toHaveAttribute("aria-valuenow", "30");
  await expect(log).toContainText("채점 12 / 40");
  expect(await log.evaluate((el) => el.scrollHeight - el.scrollTop - el.clientHeight)).toBeLessThan(2);
  await page.screenshot({ path: `test-results/live-run-grading-${test.info().project.name}.png`, fullPage: true });

  await page.getByRole("button", { name: "비교 멈추기" }).click();
  await expect(page.getByText("마지막 기록까지")).toBeVisible();
  await expect(timer).toHaveText("1:02:05");
  await page.waitForTimeout(1500);
  await expect(timer).toHaveText("1:02:05");
});
