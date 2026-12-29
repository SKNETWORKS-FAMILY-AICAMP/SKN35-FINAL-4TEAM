import { expect, test, type Page } from "@playwright/test";

const me = { user_id: 1, name: "나", email: null, plan: "subscription", providers: ["google"], comparisons_left: null, plan_expires_at: null, subscription_krw: 40000 };
const version = { agent_version_id: 34, version_no: 1, slot_id: 56, candidate_id: 78, pack_version_id: 9, agent: { name: "my-agent", version: "1" }, models: ["gpt-5.4-mini"] };
const empty = { agent_id: 12, name: "고객 문의 봇", waiting: true, linked: false, version: null as typeof version | null, run: null as object | null,
  versions: [] as object[], tool_slots: [] as object[], compare: null as object | null };
const soon = () => new Date(Date.now() + 600_000).toISOString();

async function server(page: Page, { account = me, open = true, state = empty, agents = [] as object[] } = {}) {
  const now = { state: { ...empty, ...state } };
  await page.route("**/api/auth/options", (route) => route.fulfill({ json: { providers: ["google"], consent_version: "draft-2" } }));
  await page.route("**/api/auth/me", (route) => route.fulfill({ json: account }));
  await page.route("**/api/agents", (route) => route.fulfill({ json: { agents, cli_open: open } }));
  await page.route("**/api/agents/cli/12", (route) => route.fulfill({ json: now.state }));
  return now;
}
const tile = (page: Page) => page.getByRole("button", { name: /실행 프로그램이 있어요/ });

test("registers by name and moves on when the terminal connects", async ({ page }) => {
  const now = await server(page);
  const sent: unknown[] = [];
  await page.route("**/api/agents/cli", (route) => { sent.push(route.request().postDataJSON()); return route.fulfill({ json: { agent_id: 12, connection_code: "code-1", expires_at: soon() } }); });
  await page.goto("/?view=register");
  await page.getByText("방식별로 무엇까지 테스트됩니까?").click();
  await expect(page.getByRole("columnheader", { name: "Runner · 실행 프로그램" })).toBeVisible();
  await tile(page).click();
  await page.getByRole("button", { name: "연결 코드 받기" }).click();
  await expect(page.getByText("에이전트 이름을 적어 주십시오.")).toBeVisible();
  await page.getByLabel("에이전트 이름").fill("고객 문의 봇");
  await page.getByRole("button", { name: "연결 코드 받기" }).click();
  await expect(page.getByRole("heading", { name: "내 PC의 터미널에서 실행해 주십시오" })).toBeFocused();
  await expect(page).toHaveURL(/method=local&id=12/);
  const short = page.getByLabel("실행할 명령", { exact: true }), copyShort = page.getByRole("button", { name: "실행할 명령 복사", exact: true });
  const line = page.getByLabel("직접 설정한 명령", { exact: true }), copy = page.getByRole("button", { name: "직접 설정한 명령 복사", exact: true });
  await page.route("**/api/runner/install", (route) => route.fulfill({ json: { path: "/api/runner/install/9.a/slotagent_runner-0.1.0-py3-none-any.whl", minutes: 10 } }));
  await page.getByRole("button", { name: "설치 명령 받기" }).click();
  await expect(page.getByLabel("설치할 명령")).toHaveText(/^python -m pip install uv; python -m uv tool install --python 3\.12 --reinstall http\S*\.whl; python -m uv tool update-shell$/);
  await page.getByRole("button", { name: "uv가 있어요" }).click();
  await expect(page.getByLabel("설치할 명령")).toHaveText(/^uv tool install --python 3\.12 --reinstall http\S*\.whl; uv tool update-shell$/);
  await expect(short).toHaveText(`slotagent-runner agent --url ${new URL(page.url()).origin} --code code-1 --profile agent-12`); // 나머지는 러너가 물어본다
  await expect(copyShort).toBeDisabled(); // 진짜 도구를 껐다고 확인하기 전
  await page.getByRole("checkbox", { name: /진짜 도구를 껐고/ }).check();
  await expect(copyShort).toBeEnabled();
  await page.locator(".local-connect").screenshot({ path: `test-results/local-connect-${test.info().project.name}.png` });
  await page.getByText("직접 설정하기 (다른 회사 모델, 두 버전 비교)").click();
  await expect(line).toContainText("--code code-1 --profile agent-12");
  await expect(copy).toBeDisabled(); // 모델 회사를 고르기 전
  await page.getByRole("button", { name: "Anthropic", exact: true }).click();
  await expect(line).toContainText("--pass-env ANTHROPIC_API_KEY -- python my_agent.py");
  await expect(copy).toBeEnabled();
  await page.getByRole("button", { name: "키가 필요 없어요" }).click(); // 고른 회사가 풀린다
  await expect(line).not.toContainText("--pass-env");
  await expect(copy).toBeEnabled();
  await page.getByRole("button", { name: "OpenAI", exact: true }).click();
  await page.getByRole("button", { name: "다른 회사" }).click();
  await page.getByLabel("다른 회사의 키 이름").fill("sk-secret-value"); // 키 값을 붙여 넣으면 막는다
  await expect(copy).toBeDisabled();
  await expect(page.getByText("키 값은 넣지 마십시오")).toBeVisible();
  await page.getByLabel("다른 회사의 키 이름").fill("OTHER_KEY");
  await page.getByLabel("모델 서버 주소").fill("https://api.mistral.ai/v1");
  await expect(copy).toBeDisabled();
  await page.getByLabel("모델 서버 주소").fill("api.mistral.ai");
  await expect(line).toContainText("--pass-env OPENAI_API_KEY --pass-env OTHER_KEY --allow-host api.mistral.ai -- python my_agent.py");
  await expect(copy).toBeEnabled();
  await page.locator(".local-connect").screenshot({ path: `test-results/local-keys-${test.info().project.name}.png` });
  now.state = { ...empty, waiting: false, linked: true, version };
  await expect(page.getByRole("heading", { name: "내 PC와 연결됐습니다" })).toBeFocused({ timeout: 10_000 });
  await expect(page.getByText("gpt-5.4-mini")).toBeVisible();
  await page.getByText("실행할 명령 보기").click(); // 내 실제 도구
  await expect(page.getByLabel("풀고 비교하기 명령")).toContainText("--profile agent-12 --own-tasks eval.json");
  expect(sent).toEqual([{ name: "고객 문의 봇" }]); // 실행 명령과 키 이름은 보내지 않는다
});

test("asks for a new code after a reload", async ({ page }) => {
  await server(page);
  await page.route("**/api/agents/12/runner/link-code", (route) => route.fulfill({ json: { connection_code: "code-2", expires_at: soon() } }));
  await page.goto("/?view=register&method=local&id=12");
  await expect(page.getByLabel("실행할 명령", { exact: true })).toContainText("<연결 코드>");
  await page.getByRole("button", { name: "새 코드 받기" }).click();
  await expect(page.getByLabel("실행할 명령", { exact: true })).toContainText("--code code-2");
  await expect(page.getByText("연결을 기다리고 있습니다")).toBeVisible();
});

test("shows the grading cost before starting and then the counts", async ({ page }) => {
  const now = await server(page, { state: { ...empty, waiting: false, linked: true, version } });
  const calls: Record<string, unknown>[] = [];
  const tasks = Array.from({ length: 14 }, (_, i) => ({ task_id: i + 1, batch_no: 1 }));
  await page.route("**/api/experiments/plan-proposal", (route) => route.fulfill({ json: { prereg: {}, plan: { schema_version: 1, tasks }, reps: 1, n_templates: 14, n_tasks: 14, trials: 14, as_of: "2026-12-28T00:00:00Z" } }));
  await page.route("**/api/experiments", (route) => { calls.push(route.request().postDataJSON()); return route.fulfill({ json: { experiment_id: 5, status: "draft" } }); });
  await page.route("**/api/experiments/5/run-quote", (route) => route.fulfill({ json: { trials: 3, estimated_krw: null, judge_krw: [40, 90], budget_krw: null, quote_id: "q" } }));
  await page.route("**/api/experiments/5/run-approved", (route) => { calls.push(route.request().postDataJSON()); now.state = { ...now.state, run: { experiment_id: 5, status: "running", total: 3, ended: 1, running: 1, passed: 0, held: 0, failed: 0 } };
    return route.fulfill({ json: { experiment_id: 5, status: "running", trials_total: 3 } }); });
  await page.goto("/?view=register&method=local&id=12");
  await page.getByRole("button", { name: "연습 문항 풀기" }).click();
  await expect(page.getByRole("group", { name: "채점 비용 확인" })).toContainText("40~90원");
  expect(calls).toHaveLength(1); // 확인하기 전에는 시작하지 않는다
  expect(calls[0]).toMatchObject({ kind: "diagnose", candidates: [78], plan: { tasks: [{ task_id: 1 }, { task_id: 5 }, { task_id: 10 }] } });
  await page.getByRole("button", { name: "확인하고 시작하기" }).click();
  await expect(page.getByText("문항을 풀고 있습니다 · 1 / 3")).toBeVisible({ timeout: 10_000 });
  expect(calls[1]).toEqual({ quote_id: "q", budget_krw: 90, confirmed: true });
  now.state = { ...now.state, run: { experiment_id: 5, status: "done", total: 3, ended: 3, running: 0, passed: 1, held: 1, failed: 0 } };
  await expect(page.getByText("3문항을 모두 풀었습니다")).toBeVisible({ timeout: 10_000 });
  await expect(page.getByRole("status").filter({ hasText: "모두 풀었습니다" })).toContainText(/통과\s*1\s*보류\s*1\s*실패\s*0\s*채점 못 함\s*1/);
});

test("connects two versions at once and compares versions or tools", async ({ page }) => {
  const slots = [{ slot_id: 57, candidate_id: 79, name: "GitHub 조회", tools: 32 }];
  const one = { agent_version_id: 34, version_no: 1, agent: { name: "my-agent", version: "1" }, models: [] };
  const now = await server(page, { state: { ...empty, waiting: false, linked: true, version, versions: [one], tool_slots: slots } });
  const made: Record<string, unknown>[] = [];
  const tasks = Array.from({ length: 70 }, (_, i) => ({ task_id: i + 1, batch_no: 1 }));
  await page.route("**/api/agents/12/runner/link-code", (route) => route.fulfill({ json: { connection_code: "code-2", expires_at: soon() } }));
  await page.route("**/api/experiments/plan-proposal", (route) => route.fulfill({ json: { prereg: {}, plan: { schema_version: 1, tasks }, reps: 1, n_templates: 14, n_tasks: 70, trials: 140, as_of: "2026-12-28T00:00:00Z" } }));
  await page.route("**/api/experiments", (route) => { made.push(route.request().postDataJSON()); return route.fulfill({ json: { experiment_id: 5, status: "draft" } }); });
  await page.route("**/api/experiments/5/run-quote", (route) => route.fulfill({ json: { trials: 28, estimated_krw: null, judge_krw: [40, 90], budget_krw: null, quote_id: "q" } }));
  await page.route("**/api/slots/57/candidates/auto", (route) => route.fulfill({ json: { candidates: [{ candidate_id: 80, label: "S", name: "도구를 검색해서 쓰기" }], skipped: [] } }));
  await page.route("**/api/agents/cli/12/versions/34/against/35", (route) => route.fulfill({ json: { slot_id: 56, baseline_candidate_id: 78, candidate_id: 81 } }));
  await page.goto("/?view=register&method=local&id=12");
  const card = page.getByRole("region", { name: "무엇이 더 나은지 비교하기" }), begin = card.getByRole("button", { name: "비교 시작하기" });
  await expect(begin).toBeDisabled(); // 바꿀 도구를 고르기 전
  await card.getByRole("button", { name: "GitHub 조회 32개" }).click();
  await expect(card.getByRole("button", { name: "도구를 검색해서 쓰기" })).toHaveAttribute("aria-pressed", "true");
  await begin.click();
  await expect(card.getByRole("group", { name: "채점 비용 확인" })).toBeVisible();
  expect(made[0]).toMatchObject({ kind: "compare", slot_id: 57, candidates: [79, 80] });
  expect((made[0].plan as { tasks: object[] }).tasks).toHaveLength(14);
  await card.getByRole("button", { name: "에이전트 버전" }).click();
  await expect(card.getByText("아직 연결한 버전이 하나입니다")).toBeVisible();

  now.state = { ...now.state, waiting: true }; // 새 코드를 쓸 때까지 기다리는 중
  await page.getByRole("button", { name: "다시 연결하기" }).click();
  await page.getByText("직접 설정하기 (다른 회사 모델, 두 버전 비교)").click();
  await page.getByText("두 버전을 함께 연결해 비교하기").click();
  await page.getByLabel("다른 버전의 실행 명령").fill("python v2.py");
  await page.getByRole("button", { name: "OpenAI", exact: true }).click();
  await expect(page.getByLabel("직접 설정한 명령", { exact: true })).toContainText(/--agent-version 1 --agent-version 2 .* -- python my_agent\.py "\{mcp_url\}" --vs python v2\.py$/);
  now.state = { ...now.state, waiting: false, version: { ...version, agent_version_id: 35, version_no: 2 }, versions: [{ ...one, agent_version_id: 35, version_no: 2 }, one] };
  await page.reload();
  await expect(card.getByLabel("지금 버전")).toHaveValue("34");
  await expect(card.getByLabel("비교할 버전")).toHaveValue("35");
  await begin.click();
  await expect(card.getByRole("group", { name: "채점 비용 확인" })).toBeVisible();
  expect(made[1]).toMatchObject({ kind: "compare", agent_version_id: 34, slot_id: 56, candidates: [78, 81] });
});

test("continues from my agents instead of offering a comparison", async ({ page }) => {
  await server(page, { agents: [{ agent_id: 12, name: "고객 문의 봇", archived: false, runner: true, cli: true, agent_version_id: 34, slots: [{ id: 56, name: "에이전트 전체" }], tools: [] }],
    state: { ...empty, waiting: false, linked: true, version } });
  await page.goto("/?view=test&step=1");
  await expect(page.getByRole("button", { name: "고객 문의 봇 연습 문항 풀기" })).toBeVisible();
  await expect(page.getByRole("link", { name: /다른 에이전트와 비교하기/ })).toHaveCount(0);
  await page.goto("/?view=agents");
  await page.getByRole("button", { name: "고객 문의 봇 연습 문항 풀기" }).click();
  await expect(page.getByRole("heading", { name: "내 PC와 연결됐습니다" })).toBeVisible();
  await page.goBack();
  await expect(page.getByRole("heading", { name: "내 에이전트" })).toBeVisible();
});

test("is hidden where the server has not opened it and locked on Free", async ({ page }) => {
  await server(page, { open: false });
  await page.goto("/?view=register");
  await expect(page.getByRole("heading", { name: "에이전트를 어떻게 등록하시겠습니까?" })).toBeVisible();
  await expect(tile(page)).toHaveCount(0);
  await expect(page.getByRole("button", { name: /회사 안에서만 돌아갑니다/ })).toBeVisible(); // 러너는 설정 파일 방식만
  await page.unrouteAll();
  await server(page);
  await page.goto("/?view=register");
  await page.getByRole("button", { name: /설정 파일만 있어요/ }).click();
  await expect(page).toHaveURL(/method=runner/);
  await page.unrouteAll();
  await server(page, { account: { ...me, plan: "free" } });
  await page.goto("/?view=register&method=local");
  await expect(page.getByRole("heading", { name: "에이전트를 어떻게 등록하시겠습니까?" })).toBeVisible();
  await expect(page.getByRole("link", { name: /러너로 내 PC에서 실행/ })).toHaveAttribute("href", "/pricing");
  await expect(tile(page)).toHaveCount(0);
});
