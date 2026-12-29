import { test, expect, type Page } from "@playwright/test";
import spec from "../public/examples/agent-spec.json";
import runnerSpec from "../public/examples/runner-spec.json";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { VERDICT_DESCRIPTION } from "../src/features/slotagent/result-presentation";

// 로그인을 켜지 않은 서버의 체험 흐름을 봅니다. 로그인 전 홈에는 작업 메뉴가 없습니다 (login.spec.ts).
test.beforeEach(async ({ page }) => {
  await page.route("**/api/auth/options", (route) => route.fulfill({ json: { providers: [], consent_version: null } }));
});

// 개발 서버는 화면이 켜지기 전의 버튼을 먼저 보여 줄 수 있어, 등록 화면이 열릴 때까지 다시 누릅니다.
async function openRegistration(page: Page) {
  const method = page.getByRole("button", { name: /모델·지시·도구를 알고 있습니다/ });
  await expect(async () => {
    if (!await method.isVisible()) await page.getByRole("button", { name: "내 에이전트 등록하기" }).first().click({ timeout: 3000 });
    await expect(method).toBeVisible({ timeout: 1000 });
  }).toPass({ timeout: 20000 });
}

// 예시 에이전트 비교는 실제 비교와 같은 화면(비교 만들기 → 비용 승인 → 진행 상황 → 결과)으로 간다. 답은 브라우저 안의 예시 기록이 준다 (example-backend).
async function openExample(page: Page) {
  const example = page.getByRole("button", { name: "예시 에이전트", exact: true });
  const heading = page.getByRole("heading", { name: "비교 만들기" });
  await expect(async () => {
    if (!await heading.isVisible()) await example.click({ timeout: 3000 });
    await expect(heading).toBeVisible({ timeout: 1000 });
  }).toPass({ timeout: 20000 });
}
async function makeExample(page: Page, picks: string[]) {
  await page.getByRole("radio", { name: /최종 평가 문항/ }).check();
  for (const name of picks) await page.getByRole("checkbox", { name: new RegExp(name) }).check();
  await page.getByRole("button", { name: "저장하고 실행 화면으로" }).click();
  await expect(page.getByRole("heading", { name: "비교 실행 전 비용 확인" })).toBeVisible();
}
async function approveExample(page: Page) {
  await page.getByRole("button", { name: /^딱 맞게/ }).click();
  await page.getByRole("button", { name: "승인하고 비교 시작" }).click();
}
const verdictLabel = (page: Page) => page.locator(".live-verdict-label");
test("chosen focus metrics (performance, cost, speed) are optional and lead the result cards", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("navigation", { name: "주 메뉴" }).getByRole("button", { name: "새 비교", exact: true }).click();
  await openExample(page);
  const focus = page.getByRole("button", { name: "중점 기준", exact: true });
  await expect(focus).toBeVisible();
  await page.getByRole("radio", { name: /최종 평가 문항/ }).check();
  await page.getByRole("checkbox", { name: /필요한 것만/ }).check();
  await expect(page.getByRole("button", { name: "저장하고 실행 화면으로" })).toBeEnabled(); // 고르지 않아도 저장할 수 있다
  await focus.click();
  await page.getByRole("checkbox", { name: /^속도/ }).check();
  await page.getByRole("checkbox", { name: /^비용/ }).check();
  await expect(page.locator(".lv-checklist")).toContainText("비용 · 속도");
  await page.screenshot({ path: `test-results/focus-setup-${test.info().project.name}.png`, fullPage: true });
  await page.getByRole("button", { name: "저장하고 실행 화면으로" }).click();
  await approveExample(page);
  await expect(verdictLabel(page)).toHaveText("조건부 채택", { timeout: 30000 });
  await expect(page.locator(".lr-focus-note")).toContainText("비용, 속도");
  const metrics = page.locator(".lr-card").first().locator(".lr-metric");
  await expect(metrics.nth(0)).toHaveClass(/is-focus/);
  await expect(metrics.nth(0)).toContainText("한 달 예상 비용");
  await expect(metrics.nth(1)).toContainText("답하는 시간");
  await expect(metrics.nth(2)).not.toHaveClass(/is-focus/);
  await page.locator(".lr-cards-section").screenshot({ path: `test-results/focus-result-${test.info().project.name}.png` });
});

test("example comparison runs through the same screens as a real one and survives reload", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "바꾸기 전, 시험부터" })).toBeVisible();
  // Hiding the caret edits the range input and can trip a hydration warning in dev.
  await page.screenshot({ path: `test-results/home-${test.info().project.name}.png`, fullPage: true, caret: "initial" });
  await page.getByRole("navigation", { name: "주 메뉴" }).getByRole("button", { name: "새 비교", exact: true }).click();
  await openExample(page);
  await expect(page.getByRole("button", { name: "저장하고 실행 화면으로" })).toBeDisabled();
  await expect(page.getByText("예시 기록을 다시 보여 주는 비교입니다.", { exact: false })).toBeHidden(); // 다 고르기 전에는 계획이 없다
  await page.getByRole("radio", { name: /최종 평가 문항/ }).check();
  await page.getByRole("checkbox", { name: /필요한 것만/ }).check();
  await expect(page.locator(".live-plan")).toContainText("기준·후보 2 × 문제 46 × 반복 2");
  await expect(page.getByText("예시 기록을 다시 보여 주는 비교입니다.", { exact: false })).toBeVisible();
  await page.getByRole("button", { name: "저장하고 실행 화면으로" }).click();
  await expect(page.getByRole("heading", { name: "비교 실행 전 비용 확인" })).toBeVisible();
  await expect(page).toHaveURL(/\?experiment=\d+/);
  await approveExample(page);
  await expect(page.getByRole("heading", { name: /비교 #\d+ 진행 상황/ })).toBeVisible();
  await expect(verdictLabel(page)).toHaveText("조건부 채택", { timeout: 30000 });
  await expect(page.getByRole("navigation", { name: "비교 단계" }).getByRole("button")).toHaveCount(4);
  await page.screenshot({ path: `test-results/results-${test.info().project.name}.png`, fullPage: true });
  await page.route("**/api/demo-report/pdf?*", async route => {
    const params = new URL(route.request().url()).searchParams;
    expect(params.get("selection")).toBe("C");
    expect(params.get("daily_calls")).toBe("300");
    await route.fulfill({ contentType: "application/pdf", body: "%PDF-1.4 mock" });
  });
  const pdfLinks = page.getByRole("link", { name: "리포트(PDF) 다운로드", exact: true });
  await expect(pdfLinks).toHaveCount(1);
  for (const link of await pdfLinks.all()) {
    const pdfReady = page.waitForEvent("download");
    await link.click();
    expect((await pdfReady).suggestedFilename()).toMatch(/^slotagent-report-\d+\.pdf$/);
  }
  await expect(page.getByRole("heading", { name: "평가 전제 및 해석 한계" })).toBeVisible();
  await expect(page.getByText("예시 기록을 다시 보여 준 결과입니다.", { exact: false })).toBeVisible();
  await page.reload();
  await expect(verdictLabel(page)).toHaveText("조건부 채택");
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
    await page.getByRole("button", { name: /모델·지시·도구를 알고 있습니다/ }).click();
    const input = page.getByLabel("설정 파일 (JSON·YAML)");
    await input.setInputFiles({ name: "invalid.json", mimeType: "application/json", buffer: Buffer.from('{"tools":"bad"}') });
    await expect(page.getByRole("main").getByRole("alert")).toContainText("설정 파일 형식");
    const downloadReady = page.waitForEvent("download");
    await page.getByRole("link", { name: format.toUpperCase() + " 예시 받기" }).click();
    const download = await downloadReady;
    const filename = "agent-spec." + format;
    expect(download.suggestedFilename()).toBe(filename);
    const downloadedPath = test.info().outputPath(filename);
    await download.saveAs(downloadedPath);
    await input.setInputFiles(downloadedPath);
    await expect(page.locator(".read-list")).toContainText(spec.name); // 올린 파일 내용은 "파일에서 이렇게 읽었어요"에서 확인한다
    await page.getByRole("button", { name: "이름 수정" }).click();
    await page.getByLabel("에이전트 이름").fill("확인한 에이전트");
    await page.getByRole("button", { name: "다음", exact: true }).click();
    await page.getByRole("button", { name: "다음", exact: true }).click();
    await expect(page.getByRole("main").getByRole("alert")).toContainText("확인란에 체크");
    await page.getByRole("checkbox", { name: "실제로 반영되는 도구와 시험 방식을 확인했습니다." }).check();
    await page.getByRole("button", { name: "다음", exact: true }).click();
    await page.getByRole("button", { name: "서버에 등록", exact: true }).click();
    await expect(page.getByRole("main").getByRole("alert")).toContainText("등록 설정을 확인해 주세요.");
    await page.getByRole("button", { name: "서버에 등록", exact: true }).click();
    await expect(page.getByText(/에이전트 #42 · 버전 #51/)).toBeAttached(); // 등록 번호는 "기술 정보"에 접혀 있다
    await expect(page.getByRole("heading", { name: "에이전트를 등록했습니다" })).toBeFocused();
    await expect(page).toHaveTitle("등록 완료 · 에이전트 등록 · SlotAgent");
    await expect(page.getByRole("link", { name: "GitHub 조회 비교 만들기" })).toHaveAttribute("href", "/?view=test&version=51&slot=8");
    // 파일 등록은 runtime 필수 칸을 채우고 최종 답을 submit_answer 로 받게 켠다 (registration.tsx)
    const runtime = { ...spec.version.spec.runtime, answer_tool: true }; // 예시 파일에는 runtime 이 다 적혀 있어 그대로 가고, answer_tool 만 켠다
    expect(submissions).toEqual(Array.from({ length: 2 }, () => ({ ...spec, name: "확인한 에이전트", version: { ...spec.version, spec: { ...spec.version.spec, runtime } } })));
    await page.getByRole("button", { name: "내 에이전트 보기" }).click();
    await expect(page.locator(".select-card .pill", { hasText: "서버에 등록됨" }).first()).toBeVisible();
    await expect(page.getByRole("link", { name: /비교 만들기$/ })).toHaveCount(0); // 내 에이전트 화면에는 비교 버튼을 두지 않는다
    await page.goto("/?view=test&step=1");
    await expect(page.getByRole("link", { name: /비교 만들기$/ }).first()).toHaveAttribute("href", /^\/\?view=test&version=51&slot=\d+$/); // 등록한 뒤에도 '시험하기'에서 실제 비교로 가는 길
  });
}

test("example run needs an approved budget and can be stopped like a real one", async ({ page }) => {
  await page.goto("/?view=test&step=1");
  await openExample(page);
  await makeExample(page, ["필요한 것만"]);
  await page.screenshot({ path: `test-results/settings-${test.info().project.name}.png`, fullPage: true });
  await page.getByLabel("이번 실행에 쓸 예산 (원)").fill("40");
  await expect(page.getByRole("button", { name: "승인하고 비교 시작" })).toBeDisabled();
  await approveExample(page);
  await page.getByRole("button", { name: "비교 멈추기" }).click();
  await page.getByRole("dialog", { name: "비교를 멈추시겠습니까?" }).getByRole("button", { name: "멈추기", exact: true }).click();
  await expect(page.getByText("직접 멈춘 비교입니다.", { exact: false })).toBeVisible();
  // 예시 결과 화면(주소로 여는 공개 예시)은 따로 남아 있다
  await page.goto("/?view=result&example=1");
  await expect(page.getByRole("heading", { name: "처음 어디에서 막혔습니까?" })).toBeVisible();
  await page.getByRole("button", { name: "실패 설명 예시 열기" }).click();
  await expect(page.getByRole("heading", { name: "이슈 #142를 고친 PR이 처음 포함된 배포 버전은?" })).toBeVisible();
  await page.emulateMedia({ media: "print" });
  await expect(page.getByRole("heading", { name: "판정 근거와 비교 조건" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
});

// dev 3fbf65e9 의 Runner 등록 테스트를 지금 화면 문구로 옮겼다. 병합하면서 빠졌던 것을 되살린다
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
    await page.getByRole("button", { name: /회사 안에서만 돌아갑니다/ }).click();
    await expect(page.getByText("준비 중입니다. 지금은 기본 정보만")).toHaveCount(0);
    const input = page.getByLabel("설정 파일 (JSON·YAML)");
    await input.setInputFiles({ name: "wrong.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify(spec)) }); // 일반 설정 파일은 받지 않는다
    await expect(page.getByRole("main").getByRole("alert")).toContainText("설정 파일 형식");
    const pending = page.waitForEvent("download");
    await page.getByRole("link", { name: format.toUpperCase() + " 예시 받기" }).click();
    const download = await pending;
    const filename = "runner-spec." + format;
    expect(download.suggestedFilename()).toBe(filename);
    const path = test.info().outputPath(filename);
    await download.saveAs(path);
    await input.setInputFiles(path);
    await expect(page.locator(".read-list")).toContainText(runnerSpec.name); // 올린 파일 내용은 "파일에서 이렇게 읽었어요"에서 확인한다
    await expect(page.getByRole("navigation", { name: "등록 단계" })).toContainText("PC에서 연결"); // 러너만 등록 뒤 남은 연결 단계를 보여 준다
    await page.getByRole("button", { name: "다음", exact: true }).click();
    await page.getByRole("checkbox", { name: "실제로 반영되는 도구와 시험 방식을 확인했습니다." }).check();
    await page.getByRole("button", { name: "다음", exact: true }).click();
    await page.getByRole("button", { name: "서버에 등록", exact: true }).click();
    await expect(page.getByText(/에이전트 #72 · 버전 #81/)).toBeVisible();
    expect(submissions).toEqual([runnerSpec]);
    await expect(page.getByRole("link", { name: "연결 코드 받기 (내 계정)" })).toHaveAttribute("href", "/login");
  });
}

test("API registration explains diagnosis and never enables replacement verdicts", async ({ page }) => {
  await page.goto("/");
  await openRegistration(page);
  await expect(page.getByRole("heading", { name: "API 주소만 있습니다" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "준비 중인 방식" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "외부 API 기본 진단 시작하기" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "외부 API 비교 진단 시작하기" })).toHaveAttribute("href", "/api-diagnostics/compare");
  await page.getByRole("button", { name: /API 주소 적어 두기/ }).click();
  await expect(page.getByRole("link", { name: "서버 지정 API A/B 비교 시작하기" })).toHaveAttribute("href", "/api-diagnostics/compare");
  await page.getByLabel("API 주소").fill("https://example.com/agent");
  await page.getByLabel("에이전트 이름").fill("운영 에이전트");
  await expect(page.getByText("이 주소로 요청을 보내지 않습니다.")).toBeVisible();
  await page.getByRole("button", { name: "이 브라우저에 저장", exact: true }).click(); // API 주소 등록은 한 화면, 필수는 주소·이름·하는 일
  await expect(page.getByRole("alert").filter({ hasText: "하는 일" })).toHaveText("에이전트 이름과 하는 일을 적어 주십시오.");
  await page.getByLabel("하는 일").fill("배포 상태를 확인해요"); // 모델·기본 지시는 선택이라 비워 둔다
  await page.screenshot({ path: `test-results/registration-${test.info().project.name}.png`, fullPage: true });
  await page.getByRole("button", { name: "이 브라우저에 저장", exact: true }).click();
  await page.getByRole("button", { name: /비교 만들기로/ }).click(); // 브라우저에 둔 에이전트는 카드를 누르면 바로 다음 단계로 간다
  await expect(page.getByText("서버 지정 API의 A/B 참고 비교는 가능하지만", { exact: false })).toBeVisible();
  await expect(page.getByRole("main").getByRole("link", { name: "외부 API 비교 진단 시작하기" })).toHaveAttribute("href", "/api-diagnostics/compare");
  await expect(page.getByRole("button", { name: "저장하고 실행 화면으로" })).toHaveCount(0); // 교체 비교는 만들 수 없다
});

test("preview is not history, home has no theme icon and helper answers safely", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("button", { name: /테마로 변경/ })).toHaveCount(0); // 머리글에는 테마 아이콘을 두지 않는다
  await page.goto("/?view=result&example=1"); // 홈에는 결과 예시 버튼이 없어 주소로 연다
  await page.getByRole("button", { name: "SlotBot에게 묻기" }).click();
  await expect(page.getByRole("button", { name: "어디까지 믿을 수 있어?" })).toBeVisible(); // 결과 화면에서는 결과에 맞는 질문을 권한다
  await page.locator("#demo-chat input").fill("진짜로 메시지가 가?");
  await page.locator("#demo-chat input").press("Enter");
  await expect(page.getByRole("log")).toContainText("외부 API를 호출하거나 메시지를 보내지 않으며");
  await page.getByRole("button", { name: "SlotBot 닫기" }).click();
  await page.getByRole("navigation", { name: "주 메뉴" }).getByRole("button", { name: "비교 기록", exact: true }).click();
  await expect(page.getByRole("heading", { name: "아직 비교 기록이 없습니다" })).toBeVisible();
});

test("home shows the verdict with its reason and starts with the example agent", async ({ page }) => {
  await page.goto("/");
  const device = page.locator(".hf-say");
  await expect(device).toContainText("비교 기준"); // 첫 화면은 지금 쓰는 도구 26개에서 시작한다
  const table = page.getByRole("table", { name: "도구 묶음별 결과" });
  await expect(table.getByRole("row", { name: /필요한 것만/ })).toContainText("+15번");
  await expect(page.getByRole("combobox", { name: "하루 사용" })).toHaveValue("300");
  await page.getByRole("button", { name: /^직접 만든 도구 도구 1개/ }).first().click();
  await expect(device).toContainText("판단 보류", { timeout: 6000 });
  await expect(table.getByRole("button", { name: /직접 만든 도구/ })).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "첫 비교 시작하기" }).click();
  const sample = page.getByRole("button", { name: /우리 팀 GitHub 도우미/ });
  await expect(sample).toHaveCount(0); // 예시 에이전트는 카드로 보여 주지 않는다
  await openExample(page); // 고른 채로 바로 다음 단계
  await expect(page.locator(".steps")).toContainText("우리 팀 GitHub 도우미");
});

test("the home flow swaps only the tool set by itself and on request", async ({ page }) => {
  await page.goto("/");
  const verdict = page.locator(".hf-say");
  const flow = page.locator(".hf");
  await expect(verdict).toContainText("비교 기준");
  await expect(flow.getByRole("img")).toHaveAccessibleName(/도구 26개/);
  await expect(flow).toContainText("모델 · 지시문"); // 바뀌지 않는 부분
  await expect(verdict).toContainText("조건부 채택", { timeout: 8000 }); // 저절로 다음 묶음(8개)으로 넘어간다
  await expect(flow.getByRole("img")).toHaveAccessibleName(/도구 8개/);
  await expect(flow.getByRole("button", { name: /^필요한 것만 도구 8개/ })).toHaveAttribute("aria-pressed", "true"); // 장면에 나온 묶음의 카드가 떠오른다
  await expect(flow.getByRole("button", { name: /^필요한 것만/ })).toContainText("98.9%");
  const pick = flow.getByRole("group", { name: "도구 묶음 고르기" });
  await pick.getByRole("button", { name: /^직접 만든 도구 도구 1개/ }).click(); // 직접 고를 수도 있다
  await expect(verdict).toContainText("판단 보류");
  await expect(pick.getByRole("button", { name: /^직접 만든 도구/ })).toHaveAttribute("aria-pressed", "true");
  await expect(verdict).toContainText("조건부 채택", { timeout: 8000 }); // 직접 골라도 자동 넘기기는 이어진다
  await flow.getByRole("button", { name: "자동 넘기기 멈추기" }).click();
  await page.waitForTimeout(5000); // 멈추면 넘어가지 않는다
  await expect(verdict).toContainText("조건부 채택");
  await flow.getByRole("button", { name: "자동 넘기기 다시 시작" }).click();
  await expect(verdict).toContainText("비교 기준", { timeout: 8000 }); // 26 → 8 → 1 → 8 다음은 처음(26개)으로
});

test("back, forward and reload keep the current screen", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "첫 비교 시작하기" }).click();
  await openExample(page);
  await expect(page).toHaveURL(/\?view=test&version=\d+&slot=\d+$/);
  await page.reload();
  await expect(page.getByRole("heading", { name: "비교 만들기" })).toBeVisible();
  await makeExample(page, ["필요한 것만"]);
  await page.reload(); // 저장한 비교는 새로 고쳐도 실행 화면으로 열린다
  await expect(page.getByRole("heading", { name: "비교 실행 전 비용 확인" })).toBeVisible();
  await approveExample(page);
  await expect(verdictLabel(page)).toHaveText("조건부 채택", { timeout: 30000 });
  await expect(page).toHaveURL(/\?experiment=\d+&step=5/);
  await page.reload();
  await expect(verdictLabel(page)).toBeVisible();
  await page.goBack();
  await expect(page.getByRole("heading", { name: /비교 #\d+ 진행 상황/ })).toBeVisible();
  await page.goForward();
  await expect(verdictLabel(page)).toBeVisible();
});

test("example result opens from a link and a missing result explains itself", async ({ page }) => {
  await page.goto("/?view=result&example=1");
  await expect(page.getByRole("heading", { name: "조건부 채택", exact: true })).toBeVisible();
  await page.goto("/?view=result&id=missing");
  await expect(page.getByText("이 결과는 비교를 실행한 브라우저에서만 볼 수 있습니다.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "비교 기록", exact: true })).toBeVisible();
});

test("home keeps keyboard order, returns focus from chat and answers about the example", async ({ page }) => {
  await page.goto("/");
  const opener = page.getByRole("button", { name: "SlotBot에게 묻기" });
  await expect(async () => {
    if (!await page.getByRole("log").isVisible()) await opener.click({ timeout: 3000 });
    await expect(page.getByRole("log")).toBeVisible({ timeout: 1000 });
  }).toPass({ timeout: 20000 });
  await page.getByRole("button", { name: "왜 따져 보고 바꾸라고 해?" }).click();
  await expect(page.getByRole("log")).toContainText("범위에 0이 들어 있습니다");
  await expect(page.locator("#demo-chat input")).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(opener).toBeFocused();
  await expect(page.locator("#demo-chat")).toHaveCount(0);
  await page.reload();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "본문으로 건너뛰기" })).toBeFocused();
  const table = page.getByRole("table", { name: "도구 묶음별 결과" });
  await expect(table.getByRole("row")).toHaveCount(4);
  await table.getByRole("button", { name: /지금 쓰는 도구/ }).click();
  await expect(page.locator(".hf-say")).toContainText("비교 기준", { timeout: 6000 });
});

// 고른 후보에 따라 판정과 근거가 함께 바뀐다. 판정 규칙은 예시 기록과 같은 비용 기준이다.
for (const c of [
  { name: "both", picks: ["필요한 것만", "직접 만든 도구"], verdict: "조건부 채택", range: "−1.2 ~ +40.2%p", risk: "작성자로 PR 찾기" },
  { name: "custom", picks: ["직접 만든 도구"], verdict: "판단 보류", range: "−23.3 ~ +12.5%p", risk: "18번은 답을 찾을 도구가 아예 없었습니다" },
]) {
  test(`example result explains the verdict for ${c.name}`, async ({ page }) => {
    await page.goto("/?view=test&step=1");
    await openExample(page);
    await makeExample(page, c.picks);
    await approveExample(page);
    await expect(verdictLabel(page)).toHaveText(c.verdict, { timeout: 30000 });
    await expect(page.locator(".live-verdict .result-verdict-meaning")).toHaveText(VERDICT_DESCRIPTION[c.verdict === "판단 보류" ? "hold" : "conditional"]);
    await expect(page.getByRole("heading", { name: "왜 이렇게 판정했습니까?" })).toBeVisible();
    await expect(page.locator("table").first()).toContainText(c.range);
    await expect(page.getByRole("heading", { name: "위험 요인" }).locator("..")).toContainText(c.risk);
    await expect(page.getByText("모델은 GPT-4.1 mini 하나입니다.", { exact: false })).toBeVisible();
  });
}
test("going back to 비교 만들기 after an example result starts a new comparison", async ({ page }) => {
  await page.goto("/?view=test&step=1");
  await openExample(page);
  await makeExample(page, ["필요한 것만"]);
  await approveExample(page);
  await expect(verdictLabel(page)).toBeVisible({ timeout: 30000 });
  await page.getByRole("navigation", { name: "비교 단계" }).getByRole("button", { name: /비교 만들기/ }).click();
  await expect(page.getByRole("heading", { name: "비교 만들기" })).toBeVisible();
  await expect(page.getByRole("radio", { name: /최종 평가 문항/ })).not.toBeChecked();
});

test("example explains that it only has final evaluation questions", async ({ page }) => {
  await page.goto("/?view=test&step=1");
  await openExample(page);
  await page.getByRole("radio", { name: /연습 문항/ }).check();
  await page.getByRole("button", { name: "비교 대상", exact: true }).click();
  await page.getByRole("checkbox", { name: /필요한 것만/ }).check();
  await expect(page.locator(".live-plan")).toContainText("예시 기록은 최종 평가 문항으로만 볼 수 있습니다.");
  await expect(page.getByRole("button", { name: "저장하고 실행 화면으로" })).toBeDisabled();
});

test("result separates held from conditional, shows details directly and points to a next step", async ({ page }) => {
  await page.goto("/?view=result&example=1");
  await expect(page).toHaveTitle("비교 결과 · SlotAgent");
  await expect(page.locator("h1.verdict-cond")).toHaveText("조건부 채택");
  await expect(page.locator(".result-label.hold")).toHaveText("판단 보류");
  await expect(page.getByText("지금보다 정답률 −23.3 ~ +12.5%p 사이로 달라질 수 있습니다")).toBeVisible();
  await expect(page.getByRole("heading", { name: "숫자를 조금 더 자세히 보시겠습니까?" })).toBeVisible();
  await expect(page.getByText("한도 5% 넘음", { exact: false })).toBeVisible();
  await expect(page.locator(".result-next")).toHaveCount(0); // 맨 아래 리포트·등록 영역은 없앴다
  await page.getByRole("button", { name: "SlotBot에게 묻기" }).click();
  await page.getByRole("button", { name: "어디까지 믿을 수 있어?" }).click();
  await expect(page.getByRole("log")).toContainText("실제 서비스 성능을 보장하지는 않습니다");
  await expect(page.getByRole("navigation", { name: "비교 단계" }).getByRole("button", { name: /시험하기$/ })).toBeDisabled();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
});

test("legacy result address shows the single page", async ({ page }) => {
  await page.goto("/?view=result&example=1&detail=1");
  await expect(page.getByRole("heading", { name: "숫자를 조금 더 자세히 보시겠습니까?" })).toBeVisible();
  await expect(page.getByRole("button", { name: "근거 접기", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "근거 자세히 보기", exact: true })).toHaveCount(0);
  await page.goto("/?view=result&example=1");
  await expect(page.getByRole("heading", { name: "숫자를 조금 더 자세히 보시겠습니까?" })).toBeVisible();
  await expect(page.locator(".result-limits .pill")).toHaveText("예시 데이터");
});

// 등록 단계마다 주소가 있어 뒤로 가기로 오가고, 등록 화면을 벗어났다 돌아와도 입력이 남는다.
test("registration steps follow back and forward and keep what was typed", async ({ page }) => {
  await page.goto("/");
  await openRegistration(page);
  // 설정 파일 없이 입력만으로 넘어가는 방식(API)으로 확인한다. Runner는 서버 등록이라 설정 파일이 있어야 다음 단계로 간다
  await page.getByRole("button", { name: /API 주소 적어 두기/ }).click();
  await expect(page.getByRole("heading", { name: "API 주소 적어 두기" })).toBeFocused();
  await expect(page).toHaveURL(/view=register&method=api&rstep=1/);
  await expect(page).toHaveTitle("에이전트 소개 · 에이전트 등록 · SlotAgent");
  await page.getByLabel("API 주소").fill("https://example.com/agent");
  await page.getByLabel("에이전트 이름").fill("기억할 에이전트");
  await page.getByLabel("하는 일").fill("배포를 확인해요");
  await page.goBack();
  await expect(page.getByRole("heading", { name: "에이전트를 어떻게 등록하시겠습니까?" })).toBeVisible();
  await page.goBack();
  await expect(page.getByRole("button", { name: /API 주소 적어 두기/ })).toHaveCount(0);
  await page.goForward(); await page.goForward();
  await expect(page.getByLabel("에이전트 이름")).toHaveValue("기억할 에이전트");
  await page.reload();
  await expect(page.getByLabel("하는 일")).toHaveValue("배포를 확인해요");
  await page.getByRole("button", { name: "취소", exact: true }).click();
  await expect(page.getByRole("button", { name: "계속 입력하기" })).toBeFocused();
  await page.getByRole("button", { name: "계속 입력하기" }).click();
  await expect(page.getByLabel("에이전트 이름")).toHaveValue("기억할 에이전트");
  await page.getByRole("button", { name: "취소", exact: true }).click();
  await page.getByRole("button", { name: "지우고 나가기" }).click();
  await page.getByRole("button", { name: "에이전트 등록", exact: true }).click();
  await page.getByRole("button", { name: /API 주소 적어 두기/ }).click();
  await expect(page.getByLabel("에이전트 이름")).toHaveValue("");
});

test("loads the example agent from its own button on the first step", async ({ page }) => {
  await page.goto("/?view=test&step=1");
  await expect(page.getByRole("button", { name: "홈으로" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /우리 팀 GitHub 도우미/ })).toHaveCount(0); // 예시 에이전트는 카드가 없다
  await expect(page.getByRole("heading", { name: "아직 등록한 에이전트가 없습니다" })).toBeVisible(); // 등록한 에이전트가 없으면 계속하기 대신 등록 안내를 띄운다
  await expect(page.getByRole("button", { name: "이 에이전트로 계속하기" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "에이전트 등록하러 가기" })).toBeVisible();
  await openExample(page);
  await page.goBack(); // 1단계로 돌아와도 예시 카드는 없고, 등록 안내가 다시 보인다
  await expect(page.getByRole("heading", { name: "에이전트 고르기" })).toBeVisible();
  await expect(page.getByRole("button", { name: /우리 팀 GitHub 도우미/ })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "에이전트 등록하러 가기" })).toBeVisible();
});

test("example run keeps going after leaving the screen, like a real one", async ({ page }) => {
  await page.goto("/?view=test&step=1");
  await openExample(page);
  const nav = page.getByRole("navigation", { name: "주 메뉴" });
  await nav.getByRole("button", { name: "홈", exact: true }).click();
  await nav.getByRole("button", { name: "새 비교", exact: true }).click();
  // 예시 에이전트만 불러왔으면 건너뛰지 않고 1단계의 등록 안내를 보여 준다
  await expect(page).toHaveURL(/\?view=test&step=1$/);
  await expect(page.getByRole("heading", { name: "아직 등록한 에이전트가 없습니다" })).toBeVisible();
  await openExample(page);
  await expect(page.locator(".steps")).toContainText("우리 팀 GitHub 도우미");
  await makeExample(page, ["필요한 것만"]);
  await approveExample(page);
  await expect(page.getByText("창을 닫아도 비교는 서버에서 계속 됩니다.", { exact: false })).toBeVisible();
  await nav.getByRole("button", { name: "비교 기록", exact: true }).click();
  await expect(page.getByRole("heading", { name: "비교 기록", exact: true })).toBeVisible();
  await page.goBack();
  await expect(verdictLabel(page)).toHaveText("조건부 채택", { timeout: 30000 });
});

for (const format of ["json", "yaml", "yml"]) {
  test(`GitHub ${format} spec uses the existing reviewed file registration`, async ({ page }) => {
    const submissions: unknown[] = [];
    const source = await readFile(path.join(__dirname, "../public/examples", `agent-spec.${format === "yml" ? "yaml" : format}`), "utf8");
    const filename = `agent-spec.${format}`;
    let fetches = 0;
    const ref = format === "json" ? "main" : "feature/demo";
    await page.route("**/api/agent-spec/github", (route) => {
      expect(route.request().postDataJSON()).toEqual({ repository: "my-team/my-agent", path: `config/${filename}`, ref });
      fetches++;
      if (fetches === 1) return route.fulfill({ status: 422, json: { message: "GitHub에서 파일을 가져오지 못했어요." } });
      if (fetches === 2) return route.fulfill({ json: { filename, content: "not an agent spec" } });
      return route.fulfill({ json: { filename, content: source } });
    });
    await page.route("**/api/agents", (route) => {
      submissions.push(route.request().postDataJSON());
      return route.fulfill({ json: { agent_id: 42, agent_version_id: 51, slots: [{ slot_id: 8, name: "GitHub 조회", comparable: true, baseline_candidate_id: 10 }] } });
    });
    await page.goto("/");
    await openRegistration(page);
    await page.getByRole("button", { name: /모델·지시·도구를 알고 있습니다/ }).click();
    const fetchButton = page.getByRole("button", { name: "가져오기", exact: true });
    if (format === "json") {
      const url = page.getByLabel("공개 저장소의 파일 주소"); // 올리기 칸 바로 아래 주소 한 줄
      await url.fill("https://evil.test/my-team/my-agent/blob/main/config/agent-spec.json");
      await expect(url).toHaveAttribute("aria-invalid", "true");
      await expect(page.getByText("형태의 파일 주소를 넣어 주십시오")).toBeVisible();
      await expect(fetchButton).toBeDisabled();
      expect(fetches).toBe(0);
      await url.fill(`https://github.com/my-team/my-agent/blob/main/config/${filename}`);
      const parsed = page.getByRole("list", { name: "주소에서 읽은 정보" }); // 주소를 넣으면 바로 읽어 보여 준다
      await expect(parsed).toContainText("my-team/my-agent");
      await expect(parsed).toContainText(ref);
      await expect(parsed).toContainText(`config/${filename}`);
    } else {
      await page.getByRole("button", { name: /직접 적기/ }).click(); // 브랜치에 /가 있으면 주소로 못 나눠 직접 적는다
      await page.getByLabel("저장소 (소유자/이름)").fill("my-team/my-agent");
      await page.getByLabel("브랜치·태그·커밋 (선택)").fill(ref);
      await page.getByLabel("파일 경로", { exact: true }).fill(`config/${filename}`);
    }
    const alert = page.getByRole("main").getByRole("alert");
    await fetchButton.click();
    await expect(alert).toContainText("GitHub에서 파일을 가져오지 못했어요.");
    await fetchButton.click();
    await expect(alert).toContainText(format === "json" ? "파일 내용을 읽지 못했습니다" : "설정 파일 형식");
    await page.getByRole("button", { name: "다음", exact: true }).click();
    await expect(alert).toContainText("먼저 JSON·YAML 설정 파일을 골라 주십시오.");
    expect(submissions).toHaveLength(0);
    await fetchButton.click();
    await expect(page.locator(".read-list")).toContainText(spec.name); // 올린 파일 내용은 "파일에서 이렇게 읽었어요"에서 확인한다
    await expect(page.getByText(`${filename}을(를) 읽었습니다`, { exact: false })).toBeVisible();
    expect(submissions).toHaveLength(0);
    await page.getByRole("button", { name: "이름 수정" }).click();
    await page.getByLabel("에이전트 이름").fill("GitHub에서 확인한 에이전트");
    await page.getByRole("button", { name: "다음", exact: true }).click();
    await page.getByRole("checkbox", { name: "실제로 반영되는 도구와 시험 방식을 확인했습니다." }).check();
    await page.getByRole("button", { name: "다음", exact: true }).click();
    await page.getByRole("button", { name: "서버에 등록", exact: true }).click();
    await expect(page.getByRole("heading", { name: "에이전트를 등록했습니다" })).toBeVisible();
    expect(submissions).toEqual([{ ...spec, name: "GitHub에서 확인한 에이전트" }]);
  });
}

for (const format of ["json", "yaml"]) {
  test(`structured ${format} spec shows its roles and sends its edges`, async ({ page }) => {
    let sent: { version: { spec: { roles: unknown[]; routing: { kind: string; edges: unknown[] } } } } | undefined;
    await page.route("**/api/agents", async (route) => {
      sent = route.request().postDataJSON();
      await route.fulfill({ json: { agent_id: 42, agent_version_id: 51, slots: [{ slot_id: 8, name: "GitHub 조회", comparable: true, baseline_candidate_id: 10 }] } });
    });
    await page.goto("/");
    await openRegistration(page);
    await page.getByRole("button", { name: /모델·지시·도구를 알고 있습니다/ }).click();
    const downloadReady = page.waitForEvent("download");
    await page.getByText("등록 파일에 무엇을 적습니까?").click(); // 구조 예시는 형식 안내 안에 있다
    await page.getByRole("link", { name: "구조 " + format.toUpperCase() }).click();
    const file = test.info().outputPath("agent-graph." + format);
    await (await downloadReady).saveAs(file);
    await page.getByLabel("설정 파일 (JSON·YAML)").setInputFiles(file);
    await page.getByRole("button", { name: "다음", exact: true }).click();
    const graph = page.getByRole("region", { name: "에이전트 구조" });
    await expect(graph.getByRole("listitem")).toHaveCount(3);
    await expect(graph).toContainText('→ investigator · verdict == "retry"일 때 · 최대 1번');
    await expect(graph).toContainText("앞 노드의 도구 결과도 받음");
    await graph.screenshot({ path: test.info().outputPath("graph.png") });
    await page.getByRole("checkbox", { name: "실제로 반영되는 도구와 시험 방식을 확인했습니다." }).check();
    await page.getByRole("button", { name: "다음", exact: true }).click();
    await page.getByRole("button", { name: "서버에 등록", exact: true }).click();
    await expect(page.getByRole("heading", { name: "에이전트를 등록했습니다" })).toBeVisible();
    expect(sent!.version.spec.roles).toHaveLength(3);
    expect(sent!.version.spec.routing).toEqual({ kind: "graph", edges: [
      { from: "investigator", to: "reviewer" },
      { from: "reviewer", to: "investigator", when: { field: "verdict", op: "==", value: "retry" }, max_times: 1 },
      { from: "reviewer", to: "operator" },
    ] });
  });
}

// 멘토링 피드백(12/28): 방식마다 무엇까지 테스트되는지 표로 보여 주고, 형식 안내 팝업에서 JSON·YAML 예시를 보고 서로 바꾼다
test("method screen explains test scope and the format guide converts JSON and YAML", async ({ page }) => {
  await page.goto("/");
  await openRegistration(page);
  await page.getByText("방식별로 무엇까지 테스트됩니까?").click();
  const table = page.getByRole("table", { name: "등록 방식별 테스트 범위" });
  await expect(table).toContainText("SlotAgent 연습 서버(MCP)의 도구");
  await expect(table).toContainText("직접 만든 도구·사내 도구 포함");

  await page.getByRole("button", { name: "형식 안내 보기" }).click();
  const dialog = page.getByRole("dialog", { name: "설정 파일 형식 안내" });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByLabel("설정 파일로 등록 YAML 예시")).toContainText("connection_type: spec_upload");
  await dialog.getByRole("button", { name: "JSON", exact: true }).click();
  await expect(dialog.getByLabel("설정 파일로 등록 JSON 예시")).toContainText('"connection_type": "spec_upload"');
  await dialog.getByRole("button", { name: "Runner로 연결" }).click();
  await expect(dialog.getByLabel("러너로 설정 파일 실행 (Runner) JSON 예시")).toContainText('"connection_type": "runner"');

  // 형식이 틀린 내용은 어디가 다른지 알려 준다
  const input = dialog.getByLabel("바꿀 설정 (JSON 또는 YAML)");
  await input.fill('{"name": "도우미", "version": {"connection_type": "spec_upload"}}');
  await dialog.getByRole("button", { name: "YAML로 바꾸기" }).click();
  await expect(dialog.getByRole("alert")).toContainText("connection_type이 runner");
  await expect(dialog.getByLabel("바꾼 YAML")).toContainText("connection_type: spec_upload");

  // 맞는 형식의 JSON은 YAML로 바꾸고 형식에 맞다고 알려 준다
  await input.fill(JSON.stringify(runnerSpec));
  await dialog.getByRole("button", { name: "YAML로 바꾸기" }).click();
  await expect(dialog.getByRole("status")).toContainText("형식에 맞습니다");
  await expect(dialog.getByLabel("바꾼 YAML")).toContainText("connection_type: runner");
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
});

test("format guide on the upload step converts YAML to JSON and uploads it", async ({ page }) => {
  await page.goto("/");
  await openRegistration(page);
  await page.getByRole("button", { name: /모델·지시·도구를 알고 있습니다/ }).click();
  await page.getByRole("button", { name: "형식 안내·JSON↔YAML 바꾸기" }).click();
  const dialog = page.getByRole("dialog", { name: "설정 파일 형식 안내" });
  const minimal = await readFile(path.join(__dirname, "../public/examples/agent-minimal.yaml"), "utf8");
  await dialog.getByLabel("바꿀 설정 (JSON 또는 YAML)").fill(minimal);
  await dialog.getByRole("button", { name: "JSON으로 바꾸기" }).click();
  await expect(dialog.getByRole("status")).toContainText("설정 파일로 등록 형식에 맞습니다");
  await expect(dialog.getByLabel("바꾼 JSON")).toContainText('"name": "배포 도우미"');
  await dialog.getByRole("button", { name: "이 내용으로 올리기" }).click();
  await expect(dialog).toBeHidden();
  await expect(page.locator(".file-done")).toContainText("agent-spec.json");
  await expect(page.locator(".read-list")).toContainText("배포 도우미");
});

test("file registration warns that custom tools need the runner", async ({ page }) => {
  const custom = structuredClone(spec);
  (custom.version.spec.tools[0] as { origin: string }).origin = "custom";
  await page.goto("/");
  await openRegistration(page);
  await page.getByRole("button", { name: /모델·지시·도구를 알고 있습니다/ }).click();
  await page.getByLabel("설정 파일 (JSON·YAML)").setInputFiles({ name: "custom.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify(custom)) });
  await expect(page.getByRole("note").filter({ hasText: "직접 만든 도구 1개는 이 방식에서 비교할 수 없습니다" })).toBeVisible();
});
