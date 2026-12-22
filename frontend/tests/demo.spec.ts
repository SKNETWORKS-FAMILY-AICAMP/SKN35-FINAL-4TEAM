import { test, expect, type Page } from "@playwright/test";
import spec from "../public/examples/agent-spec.json";

// 로그인을 켜지 않은 서버의 체험 흐름을 봅니다. 로그인 전 홈에는 작업 메뉴가 없습니다 (login.spec.ts).
test.beforeEach(async ({ page }) => {
  await page.route("**/api/auth/options", (route) => route.fulfill({ json: { providers: [], consent_version: null } }));
});

// 개발 서버는 화면이 켜지기 전의 버튼을 먼저 보여 줄 수 있어, 등록 화면이 열릴 때까지 다시 누릅니다.
async function openRegistration(page: Page) {
  const method = page.getByRole("button", { name: "파일 업로드로 연결" });
  await expect(async () => {
    if (!await method.isVisible()) await page.getByRole("button", { name: "내 에이전트 등록하기" }).click({ timeout: 3000 });
    await expect(method).toBeVisible({ timeout: 1000 });
  }).toPass({ timeout: 20000 });
}

test("comparison completes, keeps a snapshot and restores it after reload", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "끼워 보고 결정하세요" })).toBeVisible();
  // Hiding the caret edits the range input and can trip a hydration warning in dev.
  await page.screenshot({ path: `test-results/home-${test.info().project.name}.png`, fullPage: true, caret: "initial" });
  await page.getByRole("navigation", { name: "주 메뉴" }).getByRole("button", { name: "새 비교", exact: true }).click();
  await page.getByRole("button", { name: "이 에이전트로 계속하기" }).click();
  const custom = page.getByRole("checkbox", { name: "직접 만든 도구 비교에 포함" });
  await custom.uncheck();
  await page.getByRole("checkbox", { name: "필요한 것만 비교에 포함" }).uncheck();
  await expect(page.getByRole("button", { name: "이 후보들로 시험 정하기" })).toBeDisabled();
  await page.getByRole("checkbox", { name: "필요한 것만 비교에 포함" }).check();
  await page.getByRole("button", { name: "이 후보들로 시험 정하기" }).click();
  await expect(page.getByText("184회", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "안전하게 시험 시작하기" }).click();
  await page.getByRole("button", { name: "이 설정으로 예시 시험 시작" }).click();
  await page.getByRole("button", { name: "시험 중단", exact: true }).click();
  await expect(page.getByRole("heading", { name: "무엇이 더 나아지면 좋을까요?" })).toBeVisible();
  await page.getByRole("button", { name: "안전하게 시험 시작하기" }).click();
  await page.getByRole("button", { name: "이 설정으로 예시 시험 시작" }).click();
  await page.getByRole("button", { name: "완료 예시 보기" }).click();
  await expect(page.getByRole("heading", { name: "조건부 채택", exact: true })).toBeVisible();
  await page.screenshot({ path: `test-results/results-${test.info().project.name}.png`, fullPage: true });
  await expect(page.getByRole("navigation", { name: "비교 단계" }).getByRole("button")).toHaveCount(5);
  await page.evaluate(() => { window.print = () => { document.body.dataset.printRequested = "true"; }; });
  await page.getByRole("button", { name: "예시 PDF로 저장" }).click();
  await expect(page.locator("body")).toHaveAttribute("data-print-requested", "true");
  await page.getByRole("navigation", { name: "주 메뉴" }).getByRole("button", { name: "비교 기록", exact: true }).click();
  await expect(page.getByRole("row")).toHaveCount(2);
  await page.reload();
  await page.getByRole("navigation", { name: "주 메뉴" }).getByRole("button", { name: "비교 기록", exact: true }).click();
  await page.getByRole("button", { name: "결과 다시 보기" }).click();
  await expect(page.getByText("예시 비교 데이터 · 하루 300회 사용 가정", { exact: false })).toBeVisible();
  expect(errors).toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
});

for (const format of ["json", "yaml"]) {
  test(`file registration sends the reviewed ${format} spec to the server`, async ({ page }) => {
    const submissions: unknown[] = [];
    await page.route("**/api/agents", async (route) => {
      submissions.push(route.request().postDataJSON());
      if (submissions.length === 1) {
        await route.fulfill({ status: 422, json: { message: "등록 설정을 확인해 주세요." } });
        return;
      }
      await route.fulfill({ json: {
        agent_id: 42, agent_version_id: 51,
        slots: [{ slot_id: 8, name: "GitHub 조회", comparable: true, baseline_candidate_id: 10 }],
      } });
    });
    await page.goto("/");
    await openRegistration(page);
    await page.getByRole("button", { name: "파일 업로드로 연결" }).click();
    const input = page.getByLabel("설정 파일 (JSON·YAML)");
    await input.setInputFiles({ name: "invalid.json", mimeType: "application/json", buffer: Buffer.from('{"tools":"bad"}') });
    await expect(page.getByRole("main").getByRole("alert")).toContainText("구성 명세 형식");
    const downloadReady = page.waitForEvent("download");
    await page.getByRole("link", { name: format.toUpperCase() + " 예시 다운로드" }).click();
    const download = await downloadReady;
    const filename = "agent-spec." + format;
    expect(download.suggestedFilename()).toBe(filename);
    const downloadedPath = test.info().outputPath(filename);
    await download.saveAs(downloadedPath);
    await input.setInputFiles(downloadedPath);
    await expect(page.getByLabel("에이전트 이름")).toHaveValue(spec.name);
    await page.getByLabel("에이전트 이름").fill("확인한 에이전트");
    await page.getByRole("button", { name: "다음", exact: true }).click();
    await page.getByRole("button", { name: "다음", exact: true }).click();
    await expect(page.getByRole("main").getByRole("alert")).toContainText("확인란에 체크");
    await page.getByRole("checkbox", { name: "도구의 읽기·쓰기 구분과 시험 방식을 확인했어요." }).check();
    await page.getByRole("button", { name: "다음", exact: true }).click();
    await page.getByRole("button", { name: "서버에 등록", exact: true }).click();
    await expect(page.getByRole("main").getByRole("alert")).toContainText("등록 설정을 확인해 주세요.");
    await page.getByRole("button", { name: "서버에 등록", exact: true }).click();
    await expect(page.getByText(/에이전트 #42 · 버전 #51/)).toBeVisible();
    await expect(page.getByText(/기준 후보 #10/)).toBeVisible();
    expect(submissions).toEqual(Array.from({ length: 2 }, () => ({ ...spec, name: "확인한 에이전트" })));
    await page.getByRole("button", { name: "내 에이전트 보기" }).click();
    await expect(page.getByText("서버 등록됨")).toBeVisible();
    await expect(page.getByText("서버 버전 #51")).toBeVisible();
  });
}

test("budget blocks start, saved plan stays distinct from example results", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("button", { name: "자세히 보기", exact: true })).toHaveCount(0);
  await page.getByRole("navigation", { name: "주 메뉴" }).getByRole("button", { name: "새 비교", exact: true }).click();
  await page.getByRole("button", { name: "이 에이전트로 계속하기" }).click();
  await page.getByRole("button", { name: "이 후보들로 시험 정하기" }).click();
  await page.getByLabel("문제마다 몇 번 풀까요?").selectOption("3");
  await page.getByLabel("이번 시험에 쓸 최대 금액 (원)").fill("40");
  await expect(page.getByRole("button", { name: "안전하게 시험 시작하기" })).toBeDisabled();
  await page.getByRole("button", { name: /예산에 맞춰.*문제로 줄이기/ }).click();
  await expect(page.getByRole("button", { name: "안전하게 시험 시작하기" })).toBeEnabled();
  await page.screenshot({ path: `test-results/settings-${test.info().project.name}.png`, fullPage: true });
  await page.getByRole("button", { name: "안전하게 시험 시작하기" }).click();
  await expect(page.getByRole("heading", { name: "이 계획으로 예시 시험을 볼까요?" })).toBeVisible();
  await expect(page.getByRole("button", { name: "시험 중단", exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "이 설정으로 예시 시험 시작" }).click();
  await page.getByRole("button", { name: "완료 예시 보기" }).click();
  await expect(page.getByText("저장한 시험 계획은", { exact: false })).toContainText("3문제 × 3번");
  await page.getByRole("button", { name: "자세히 보기", exact: true }).click();
  await expect(page.getByRole("heading", { name: "처음 어디에서 막혔나요?" })).toBeVisible();
  await page.getByRole("button", { name: "실패 설명 예시 열기" }).click();
  await expect(page.getByRole("heading", { name: "이슈 #142를 고친 PR이 처음 포함된 배포 버전은?" })).toBeVisible();
  await page.screenshot({ path: `test-results/details-${test.info().project.name}.png`, fullPage: true });
  await page.emulateMedia({ media: "print" });
  await expect(page.getByRole("heading", { name: "판정의 근거와 평가 조건" })).toBeVisible();
  if (test.info().project.name === "desktop") await page.pdf({ path: "test-results/summary.pdf", format: "A4", printBackground: true, preferCSSPageSize: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
});

test("API registration explains diagnosis and never enables replacement verdicts", async ({ page }) => {
  await page.goto("/");
  await openRegistration(page);
  await page.getByRole("button", { name: "API로 연결" }).click();
  await page.getByLabel("API 주소").fill("https://example.com/agent");
  await page.getByLabel("에이전트 이름").fill("운영 에이전트");
  await page.getByLabel("어떤 일을 맡고 있나요?").fill("배포 상태를 확인해요");
  await page.getByLabel("에이전트에게 주는 기본 지시").fill("조회한 정보만 답해 주세요");
  await page.screenshot({ path: `test-results/registration-${test.info().project.name}.png`, fullPage: true });
  await page.getByRole("button", { name: "다음", exact: true }).click();
  await expect(page.getByText("설정을 바꿔 실행할 수 없어", { exact: false })).toBeVisible();
  await page.getByRole("button", { name: "다음", exact: true }).click();
  await page.getByRole("button", { name: "등록 정보 저장", exact: true }).click();
  await page.getByRole("button", { name: "이 에이전트로 계속하기" }).click();
  await expect(page.getByText("진단만 가능", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "이 후보들로 시험 정하기" })).toBeDisabled();
});

test("preview is not history, dark theme persists and helper answers safely", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "어두운 테마로 변경" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.getByRole("button", { name: "결과 예시 먼저 보기" }).click();
  await page.getByRole("button", { name: "SlotBot에게 묻기" }).click();
  await page.getByRole("button", { name: "진짜로 메시지가 가?" }).click();
  await expect(page.getByRole("log")).toContainText("외부 API를 호출하거나 메시지를 보내지 않으며");
  await page.getByRole("button", { name: "SlotBot 닫기" }).click();
  await page.getByRole("navigation", { name: "주 메뉴" }).getByRole("button", { name: "비교 기록", exact: true }).click();
  await expect(page.getByRole("heading", { name: "아직 비교 기록이 없어요" })).toBeVisible();
});

test("home shows the verdict with its reason and starts with the example agent", async ({ page }) => {
  await page.goto("/");
  const device = page.locator(".hm-read");
  await expect(device.locator("div").first()).toContainText("조건부 채택");
  await expect(device).toContainText("+15번");
  await expect(page.getByRole("heading", { name: "왜 조건부 채택인가요?" })).toBeVisible();
  await expect(page.getByRole("figure")).toContainText("−1.2 ~ +40.2%p");
  await page.getByRole("button", { name: /^직접 만든 도구 도구 1개/ }).click();
  await expect(page.getByRole("heading", { name: "왜 판단 보류인가요?" })).toBeVisible();
  await expect(page.getByRole("slider", { name: "하루 사용 횟수" })).toHaveAttribute("aria-valuetext", "하루 300회");
  await page.getByRole("button", { name: "첫 비교 시작하기" }).click();
  await expect(page.getByRole("button", { name: /예시 에이전트 우리 팀 GitHub 도우미/ })).toHaveAttribute("aria-pressed", "true");
});

test("pulling the home lever swaps the tool set and the verdict", async ({ page }) => {
  await page.goto("/");
  const verdict = page.locator(".hm-read .hm-verdict");
  await expect(verdict).toContainText("조건부 채택");
  const lever = page.getByRole("button", { name: "레버 당기기, 다음 도구 묶음으로 바꾸기" });
  await lever.focus();
  await page.keyboard.press("Enter"); // 키보드로도 당길 수 있음
  await expect(verdict).toContainText("비교 기준", { timeout: 6000 });
  await expect(page.getByRole("button", { name: /^지금 쓰는 도구 도구 26개/ })).toHaveAttribute("aria-pressed", "true");
  const box = await lever.boundingBox();
  await page.mouse.move(box!.x + box!.width / 2, box!.y + box!.height / 2);
  await page.mouse.down();
  await page.mouse.move(box!.x + 160, box!.y + 420, { steps: 8 }); // 끌어내렸다 놓기
  await page.mouse.up();
  await expect(verdict).toContainText("판단 보류", { timeout: 6000 });
});

test("back, forward and reload keep the current screen", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "첫 비교 시작하기" }).click();
  await page.getByRole("button", { name: "이 에이전트로 계속하기" }).click();
  await page.getByRole("checkbox", { name: "직접 만든 도구 비교에 포함" }).uncheck();
  await expect(page).toHaveURL(/\?view=test&step=2&pick=C$/);
  await page.reload();
  await expect(page.getByRole("checkbox", { name: "직접 만든 도구 비교에 포함" })).not.toBeChecked();
  await page.getByRole("button", { name: "이 후보들로 시험 정하기" }).click();
  await page.getByRole("button", { name: "안전하게 시험 시작하기" }).click();
  await page.getByRole("button", { name: "이 설정으로 예시 시험 시작" }).click();
  await page.goBack(); // 시험 중이면 멈추고 시험 정하기에 남는다
  await expect(page.getByRole("heading", { name: "무엇이 더 나아지면 좋을까요?" })).toBeVisible();
  await expect(page).toHaveURL(/step=3/);
  await page.getByRole("button", { name: "안전하게 시험 시작하기" }).click();
  await page.getByRole("button", { name: "이 설정으로 예시 시험 시작" }).click();
  await page.getByRole("button", { name: "완료 예시 보기" }).click();
  const result = page.getByRole("heading", { name: "조건부 채택", exact: true });
  await expect(result).toBeVisible();
  await expect(page).toHaveURL(/\?view=result&id=/);
  await page.reload();
  await expect(result).toBeVisible();
  await page.goBack();
  await expect(page.getByRole("heading", { name: "무엇이 더 나아지면 좋을까요?" })).toBeVisible();
  await page.goForward();
  await expect(result).toBeVisible();
  for (let i = 0; i < 4; i += 1) await page.goBack();
  await expect(page.getByRole("heading", { name: "끼워 보고 결정하세요" })).toBeVisible();
});

test("example result opens from a link and a missing result explains itself", async ({ page }) => {
  await page.goto("/?view=result&example=1");
  await expect(page.getByRole("heading", { name: "조건부 채택", exact: true })).toBeVisible();
  await page.goto("/?view=result&id=missing");
  await expect(page.getByText("이 결과는 비교를 실행한 브라우저에서만 볼 수 있어요.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "비교 기록", exact: true })).toBeVisible();
});

test("home keeps keyboard order, returns focus from chat and answers about the example", async ({ page }) => {
  await page.goto("/");
  const opener = page.getByRole("button", { name: "SlotBot에게 묻기" });
  await expect(async () => {
    if (!await page.getByRole("log").isVisible()) await opener.click({ timeout: 3000 });
    await expect(page.getByRole("log")).toBeVisible({ timeout: 1000 });
  }).toPass({ timeout: 20000 });
  await page.getByRole("button", { name: "왜 조건부 채택이야?" }).click();
  await expect(page.getByRole("log")).toContainText("범위에 0이 들어 있어");
  await page.keyboard.press("Escape");
  await expect(opener).toBeFocused();
  await page.reload();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "본문으로 건너뛰기" })).toBeFocused();
  const table = page.getByRole("table", { name: "문제 유형별로 맞힌 횟수" });
  await expect(table.getByRole("row")).toHaveCount(6);
  await page.getByRole("button", { name: /똑같이 맞힌 유형 6개도 보기/ }).click();
  await expect(table.getByRole("row")).toHaveCount(12);
});

// 같은 예시 수치라도 고른 기준과 후보에 따라 판정과 설명이 함께 바뀌어야 한다.
for (const c of [
  { pick: "CA", criterion: "비용", verdict: "조건부 채택", range: "−1.2 ~ +40.2%p", caution: "작성자로 PR 찾기", target: "‘필요한 것만’은" },
  { pick: "CA", criterion: "성능", verdict: "판단 보류", range: "−1.2 ~ +40.2%p", caution: "작성자로 PR 찾기", target: "‘필요한 것만’은" },
  { pick: "A", criterion: "속도", verdict: "판단 보류", range: "−23.3 ~ +12.5%p", caution: "18번은 답을 찾을 도구가 아예 없었어요", target: "‘직접 만든 도구’는" },
]) {
  test(`result explains the verdict for ${c.pick} by ${c.criterion}`, async ({ page }) => {
    await page.goto(`/?view=test&step=3&pick=${c.pick}`);
    const criterion = page.locator(".preset").filter({ has: page.getByText(c.criterion, { exact: true }) });
    await expect(async () => { await criterion.click(); await expect(criterion).toHaveAttribute("aria-pressed", "true", { timeout: 500 }); }).toPass({ timeout: 15000 });
    await page.getByRole("button", { name: "안전하게 시험 시작하기" }).click();
    await page.getByRole("button", { name: "이 설정으로 예시 시험 시작" }).click();
    await page.getByRole("button", { name: "완료 예시 보기" }).click();
    await expect(page.getByRole("heading", { name: c.verdict, exact: true })).toBeVisible();
    const card = page.locator(".result-verdict");
    await expect(card).toContainText(`고른 기준: ${c.criterion}`);
    await expect(card.getByRole("figure")).toContainText(c.range);
    if (c.verdict === "판단 보류") await expect(card).toContainText("몇 문제가 더 필요한지는");
    await expect(page.locator(".result-warning")).toContainText(c.caution);
    await expect(page.locator(".result-kpis")).toContainText("느린 답변(p90)은 2.7 →");
    await expect(page.locator(".result-limits")).toContainText("모델은 GPT-4.1 mini 하나예요.");
    await page.getByRole("button", { name: "SlotBot에게 묻기" }).click();
    const log = page.getByRole("log");
    for (const question of ["왜 이 판정이야?", "속도는 얼마나 빨라져?"]) {
      await page.getByLabel("SlotBot에게 질문").fill(question);
      await page.getByRole("button", { name: "질문 보내기" }).click();
    }
    await expect(log).toContainText(`이번 판정은 ‘${c.verdict}’`);
    await expect(log).toContainText(c.target);
    await expect(log).toContainText("답변 시간은 중앙값 기준");
    await expect(log).not.toContainText("하루 300회 기준");
    await page.emulateMedia({ media: "print" });
    const report = page.locator(".demo-print-report");
    await expect(report).toContainText(`고른 기준: ${c.criterion}`);
    await expect(report).toContainText(c.range);
    await expect(report).toContainText("따로 만든 실험 코드");
    await expect(page.locator(".skip-link")).toBeHidden();
  });
}

for (const format of ["json", "yaml"]) {
  test(`runner registration submits its reviewed ${format} manifest instead of a browser-only record`, async ({ page }) => {
    const submissions: unknown[] = [];
    await page.route("**/api/agents", async (route) => {
      submissions.push(route.request().postDataJSON());
      await route.fulfill({ json: { agent_id: 72, agent_version_id: 81,
        slots: [{ slot_id: 9, name: "GitHub", comparable: true, baseline_candidate_id: 11 }] } });
    });
    await page.goto("/");
    await openRegistration(page);
    await page.getByRole("button", { name: "Runner로 연결" }).click();
    const input = page.getByLabel("설정 파일 (JSON·YAML)");
    await input.setInputFiles({name: "wrong.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify(spec))});
    await expect(page.getByRole("main").getByRole("alert")).toContainText("구성 명세 형식");
    const pending = page.waitForEvent("download");
    await page.getByRole("link", { name: format.toUpperCase() + " 예시 다운로드" }).click();
    const download = await pending;
    const filename = "runner-spec." + format;
    expect(download.suggestedFilename()).toBe(filename);
    const path = test.info().outputPath(filename);
    await download.saveAs(path);
    await input.setInputFiles(path);
    await expect(page.getByLabel("에이전트 이름")).toHaveValue(spec.name);
    await page.getByRole("button", { name: "다음", exact: true }).click();
    await page.getByRole("checkbox", { name: "도구의 읽기·쓰기 구분과 시험 방식을 확인했어요." }).check();
    await page.getByRole("button", { name: "다음", exact: true }).click();
    await page.getByRole("button", { name: "서버에 등록", exact: true }).click();
    await expect(page.getByText(/에이전트 #72 · 버전 #81/)).toBeVisible();
    expect(submissions).toEqual([{...spec, version: {...spec.version, connection_type: "runner"}}]);
    await expect(page.getByRole("link", {name: "연결 코드 받기 (내 에이전트)"})).toHaveAttribute("href", "/login");
  });
}

test("runner registration rejects test_space manifests and disables the unsupported choice", async ({ page }) => {
  let submitted = 0;
  await page.route("**/api/agents", async (route) => { submitted += 1; await route.fulfill({ status: 500, json: {} }); });
  const manifest = (write_mode: string) => ({ name: "runner.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify({
    ...spec, version: { ...spec.version, connection_type: "runner", spec: { ...spec.version.spec,
      tools: [...spec.version.spec.tools, { ...spec.version.spec.tools[0], name: "create_issue", access: "write", write_mode }] } },
  })) });
  await page.goto("/");
  await openRegistration(page);
  await page.getByRole("button", { name: "Runner로 연결" }).click();
  const input = page.getByLabel("설정 파일 (JSON·YAML)");
  const alert = page.getByRole("main").getByRole("alert");
  await input.setInputFiles(manifest("test_space"));
  await expect(alert).toContainText("test_space");
  await expect(alert).toContainText("create_issue 도구의 write_mode를 fake로");
  await page.getByRole("button", { name: "다음", exact: true }).click();
  await expect(alert).toContainText("먼저 올바른 JSON·YAML 설정 파일");
  await input.setInputFiles(manifest("fake"));
  await expect(page.getByLabel("에이전트 이름")).toHaveValue(spec.name);
  await expect(alert).toBeHidden();
  await page.getByRole("button", { name: "다음", exact: true }).click();
  await expect(page.getByRole("radio", { name: /내 테스트 공간에서 실행하기 \(준비 중\)/ })).toBeDisabled();
  await expect(page.getByRole("radio", { name: /보내지 않고 기록만 남기기/ })).toBeChecked();
  await page.screenshot({ path: test.info().outputPath("runner-write-mode.png"), fullPage: true });
  expect(submitted).toBe(0);
});
