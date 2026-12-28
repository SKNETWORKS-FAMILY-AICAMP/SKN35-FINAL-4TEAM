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
  const method = page.getByRole("button", { name: /모델·지시·도구를 알아요/ });
  await expect(async () => {
    if (!await method.isVisible()) await page.getByRole("button", { name: "내 에이전트 등록하기" }).first().click({ timeout: 3000 });
    await expect(method).toBeVisible({ timeout: 1000 });
  }).toPass({ timeout: 20000 });
}

test("comparison completes, keeps a snapshot and restores it after reload", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "바꾸기 전, 시험해 보세요" })).toBeVisible();
  // Hiding the caret edits the range input and can trip a hydration warning in dev.
  await page.screenshot({ path: `test-results/home-${test.info().project.name}.png`, fullPage: true, caret: "initial" });
  await page.getByRole("navigation", { name: "주 메뉴" }).getByRole("button", { name: "새 비교", exact: true }).click();
  await page.getByRole("button", { name: "예시 에이전트", exact: true }).click(); // 예시 에이전트를 고른 채 후보 고르기로 바로 간다
  const custom = page.getByRole("checkbox", { name: "직접 만든 도구 비교에 포함" });
  await custom.uncheck();
  await page.getByRole("checkbox", { name: "필요한 것만 비교에 포함" }).uncheck();
  await expect(page.getByRole("button", { name: "다음 · 기준과 예산 정하기" })).toBeDisabled();
  await page.getByRole("checkbox", { name: "필요한 것만 비교에 포함" }).check();
  await page.getByRole("button", { name: "다음 · 기준과 예산 정하기" }).click();
  await expect(page.getByText("46문제 × 2번 × 도구 2개 = 184번")).toBeVisible();
  await page.getByRole("button", { name: "비교 계획 확인하기" }).click();
  await page.getByRole("button", { name: "이 설정으로 예시 비교 시작" }).click();
  await page.getByRole("button", { name: "비교 중단", exact: true }).click();
  await expect(page.getByRole("heading", { name: "기준·예산 정하기" })).toBeVisible();
  await page.getByRole("button", { name: "비교 계획 확인하기" }).click();
  await page.getByRole("button", { name: "이 설정으로 예시 비교 시작" }).click();
  await page.getByRole("button", { name: "기다리지 않고 결과 보기" }).click();
  await expect(page.getByRole("heading", { name: "조건부 채택", exact: true })).toBeVisible();
  await page.screenshot({ path: `test-results/results-${test.info().project.name}.png`, fullPage: true });
  await expect(page.getByRole("navigation", { name: "비교 단계" }).getByRole("button")).toHaveCount(5);
  await page.route("**/api/demo-report/pdf?*", async route => {
    const params = new URL(route.request().url()).searchParams;
    expect(params.get("selection")).toBe("C");
    expect(params.get("preference")).toBe("cost");
    expect(params.get("daily_calls")).toBe("300");
    await route.fulfill({ contentType: "application/pdf", body: "%PDF-1.4 mock" });
  });
  const pdfLinks = page.getByRole("link", { name: "리포트(PDF) 다운로드", exact: true });
  await expect(pdfLinks).toHaveCount(2);
  for (const link of await pdfLinks.all()) {
    const pdfReady = page.waitForEvent("download");
    await link.click();
    expect((await pdfReady).suggestedFilename()).toBe("slotagent-demo-report.pdf");
  }
  await page.getByRole("navigation", { name: "주 메뉴" }).getByRole("button", { name: "비교 기록", exact: true }).click();
  await expect(page.getByRole("row")).toHaveCount(2);
  await expect(page.getByRole("cell", { name: /까지\s*7일 남음/ })).toBeVisible(); // Free 는 완료일부터 7일 조회, Plus 는 구독 중 기한 없음
  await page.reload();
  await page.getByRole("navigation", { name: "주 메뉴" }).getByRole("button", { name: "비교 기록", exact: true }).click();
  const again = page.getByRole("button", { name: "결과 다시 보기" });
  // 휴대폰에서 Playwright 의 자동 스크롤·클릭이 이 버튼 칸(td)에 막히는 일이 있어(사람이 누르면 버튼이 맞는 것은 확인함), 키보드로 누른다
  await again.focus();
  await page.keyboard.press("Enter");
  await expect(page.locator(".result-limits")).toContainText("하루 300번 쓴다고 가정했어요");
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
    await page.getByRole("button", { name: /모델·지시·도구를 알아요/ }).click();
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
    await page.getByRole("checkbox", { name: "실제로 바꾸는 도구와 시험 방식을 확인했어요." }).check();
    await page.getByRole("button", { name: "다음", exact: true }).click();
    await page.getByRole("button", { name: "서버에 등록", exact: true }).click();
    await expect(page.getByRole("main").getByRole("alert")).toContainText("등록 설정을 확인해 주세요.");
    await page.getByRole("button", { name: "서버에 등록", exact: true }).click();
    await expect(page.getByText(/에이전트 #42 · 버전 #51/)).toBeAttached(); // 등록 번호는 "기술 정보"에 접혀 있다
    await expect(page.getByRole("heading", { name: "에이전트를 등록했어요" })).toBeFocused();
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

test("budget blocks start, saved plan stays distinct from example results", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("button", { name: "근거 자세히 보기", exact: true })).toHaveCount(0);
  await page.getByRole("navigation", { name: "주 메뉴" }).getByRole("button", { name: "새 비교", exact: true }).click();
  await page.getByRole("button", { name: "예시 에이전트", exact: true }).click(); // 예시 에이전트를 고른 채 후보 고르기로 바로 간다
  await page.getByRole("button", { name: "다음 · 기준과 예산 정하기" }).click();
  await page.getByLabel("문제마다 몇 번 풀까요?").selectOption("3");
  await page.getByLabel("이번 비교에 쓸 최대 금액 (원)").fill("40");
  await expect(page.getByRole("button", { name: "비교 계획 확인하기" })).toBeDisabled();
  await page.getByRole("button", { name: /예산에 맞춰.*문제로 줄이기/ }).click();
  await expect(page.getByRole("button", { name: "비교 계획 확인하기" })).toBeEnabled();
  await page.screenshot({ path: `test-results/settings-${test.info().project.name}.png`, fullPage: true });
  await page.getByRole("button", { name: "비교 계획 확인하기" }).click();
  await expect(page.getByRole("heading", { name: "이 계획으로 예시 비교를 볼까요?" })).toBeVisible();
  await expect(page.getByRole("button", { name: "비교 중단", exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "이 설정으로 예시 비교 시작" }).click();
  await page.getByRole("button", { name: "기다리지 않고 결과 보기" }).click();
  await expect(page.getByText("저장한 비교 계획은", { exact: false })).toContainText("3문제 × 3번");
  await expect(page.getByRole("heading", { name: "처음 어디에서 막혔나요?" })).toBeVisible();
  await page.getByRole("button", { name: "실패 설명 예시 열기" }).click();
  await expect(page.getByRole("heading", { name: "이슈 #142를 고친 PR이 처음 포함된 배포 버전은?" })).toBeVisible();
  await page.screenshot({ path: `test-results/details-${test.info().project.name}.png`, fullPage: true });
  await page.emulateMedia({ media: "print" });
  await expect(page.getByRole("heading", { name: "판정 근거와 비교 조건" })).toBeVisible();
  if (test.info().project.name === "desktop") await page.pdf({ path: "test-results/summary.pdf", format: "A4", printBackground: true, preferCSSPageSize: true });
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
    await page.getByRole("button", { name: /회사 안에서만 돌아가요/ }).click();
    await expect(page.getByText("준비 중이에요. 지금은 기본 정보만")).toHaveCount(0);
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
    await page.getByRole("checkbox", { name: "실제로 바꾸는 도구와 시험 방식을 확인했어요." }).check();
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
  await expect(page.getByRole("heading", { name: "API 주소만 있어요" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "준비 중인 방식" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "외부 API 기본 진단 시작하기" })).toHaveAttribute("href", "/api-diagnostics");
  await expect(page.getByRole("link", { name: "외부 API 비교 진단 시작하기" })).toHaveAttribute("href", "/api-diagnostics/compare");
  await page.getByRole("button", { name: /API 주소 적어 두기/ }).click();
  await expect(page.getByRole("link", { name: "서버 지정 API A/B 비교 시작하기" })).toHaveAttribute("href", "/api-diagnostics/compare");
  await page.getByLabel("API 주소").fill("https://example.com/agent");
  await page.getByLabel("에이전트 이름").fill("운영 에이전트");
  await expect(page.getByText("이 주소로 요청을 보내지 않아요.")).toBeVisible();
  await page.getByRole("button", { name: "이 브라우저에 저장", exact: true }).click(); // API 주소 등록은 한 화면, 필수는 주소·이름·하는 일
  await expect(page.getByRole("alert").filter({ hasText: "하는 일" })).toHaveText("에이전트 이름과 하는 일을 적어 주세요.");
  await page.getByLabel("하는 일").fill("배포 상태를 확인해요"); // 모델·기본 지시는 선택이라 비워 둔다
  await page.screenshot({ path: `test-results/registration-${test.info().project.name}.png`, fullPage: true });
  await page.getByRole("button", { name: "이 브라우저에 저장", exact: true }).click();
  await page.getByRole("button", { name: /후보 고르기로/ }).click(); // 브라우저에 둔 에이전트는 카드를 누르면 바로 다음 단계로 간다
  await expect(page.getByText("서버 지정 API 진단 가능", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "다음 · 기준과 예산 정하기" })).toBeDisabled();
});

test("preview is not history, dark theme persists and helper answers safely", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "어두운 테마로 변경" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.goto("/?view=result&example=1"); // 홈에는 결과 예시 버튼이 없어 주소로 연다
  await page.getByRole("button", { name: "SlotBot에게 묻기" }).click();
  await expect(page.getByRole("button", { name: "어디까지 믿을 수 있어?" })).toBeVisible(); // 결과 화면에서는 결과에 맞는 질문을 권한다
  await page.locator("#demo-chat input").fill("진짜로 메시지가 가?");
  await page.locator("#demo-chat input").press("Enter");
  await expect(page.getByRole("log")).toContainText("외부 API를 호출하거나 메시지를 보내지 않으며");
  await page.getByRole("button", { name: "SlotBot 닫기" }).click();
  await page.getByRole("navigation", { name: "주 메뉴" }).getByRole("button", { name: "비교 기록", exact: true }).click();
  await expect(page.getByRole("heading", { name: "아직 비교 기록이 없어요" })).toBeVisible();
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
  await page.getByRole("button", { name: "예시 에이전트", exact: true }).click();
  await expect(page.getByRole("heading", { name: "후보 고르기" })).toBeVisible(); // 고른 채로 바로 다음 단계
  await expect(page.locator(".agent-line")).toContainText("우리 팀 GitHub 도우미");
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
  await page.getByRole("button", { name: "예시 에이전트", exact: true }).click(); // 예시 에이전트를 고른 채 후보 고르기로 바로 간다
  await page.getByRole("checkbox", { name: "직접 만든 도구 비교에 포함" }).uncheck();
  await expect(page).toHaveURL(/\?view=test&step=2&pick=C$/);
  await page.reload();
  await expect(page.getByRole("checkbox", { name: "직접 만든 도구 비교에 포함" })).not.toBeChecked();
  await page.getByRole("button", { name: "다음 · 기준과 예산 정하기" }).click();
  await page.getByRole("button", { name: "비교 계획 확인하기" }).click();
  await page.getByRole("button", { name: "이 설정으로 예시 비교 시작" }).click();
  await page.goBack(); // 시험 중이면 멈추고 기준·예산 정하기에 남는다
  await expect(page.getByRole("heading", { name: "기준·예산 정하기" })).toBeVisible();
  await expect(page).toHaveURL(/step=3/);
  await page.getByRole("button", { name: "비교 계획 확인하기" }).click();
  await page.getByRole("button", { name: "이 설정으로 예시 비교 시작" }).click();
  await page.getByRole("button", { name: "기다리지 않고 결과 보기" }).click();
  const result = page.getByRole("heading", { name: "조건부 채택", exact: true });
  await expect(result).toBeVisible();
  await expect(page).toHaveURL(/\?view=result&id=/);
  await page.reload();
  await expect(result).toBeVisible();
  await page.goBack();
  await expect(page.getByRole("heading", { name: "기준·예산 정하기" })).toBeVisible();
  await page.goForward();
  await expect(result).toBeVisible();
  for (let i = 0; i < 4; i += 1) await page.goBack();
  await expect(page.getByRole("heading", { name: "바꾸기 전, 시험해 보세요" })).toBeVisible();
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
  await page.getByRole("button", { name: "왜 따져 보고 바꾸라고 해?" }).click();
  await expect(page.getByRole("log")).toContainText("범위에 0이 들어 있어");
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

// 같은 예시 수치라도 고른 기준과 후보에 따라 판정과 설명이 함께 바뀌어야 한다.
for (const c of [
  { pick: "CA", criterion: "비용", verdict: "조건부 채택", range: "−1.2 ~ +40.2%p", caution: "작성자로 PR 찾기", target: "‘필요한 것만’은" },
  { pick: "CA", criterion: "성능", verdict: "판단 보류", range: "−1.2 ~ +40.2%p", caution: "작성자로 PR 찾기", target: "‘필요한 것만’은" },
  { pick: "A", criterion: "속도", verdict: "판단 보류", range: "−23.3 ~ +12.5%p", caution: "18번은 답을 찾을 도구가 아예 없었어요", target: "‘직접 만든 도구’는" },
  // 예시 기록에는 답변 시간 차이의 95% 신뢰구간이 없어, 속도를 고르면 빨라졌다고 판정하지 않는다 (서버 규칙과 같게).
  { pick: "CA", criterion: "속도", verdict: "판단 보류", range: "−1.2 ~ +40.2%p", caution: "작성자로 PR 찾기", target: "‘필요한 것만’은", reason: "빨라졌다고 말하기 어려워" },
]) {
  test(`result explains the verdict for ${c.pick} by ${c.criterion}`, async ({ page }) => {
    await page.goto(`/?view=test&step=3&pick=${c.pick}`);
    const criterion = page.locator(".preset").filter({ has: page.getByText(c.criterion, { exact: true }) });
    await expect(async () => { await criterion.click(); await expect(criterion).toHaveAttribute("aria-checked", "true", { timeout: 500 }); }).toPass({ timeout: 15000 });
    await page.getByRole("button", { name: "비교 계획 확인하기" }).click();
    await page.getByRole("button", { name: "이 설정으로 예시 비교 시작" }).click();
    await page.getByRole("button", { name: "기다리지 않고 결과 보기" }).click();
    await expect(page.getByRole("heading", { name: c.verdict, exact: true })).toBeVisible();
    const card = page.locator(".result-verdict");
    await expect(card.locator(".result-reason")).toHaveText(VERDICT_DESCRIPTION[c.verdict === "판단 보류" ? "hold" : "conditional"]);
    await expect(card).toContainText(`고른 기준: ${c.criterion}`);
    // 신뢰구간 그림과 판정 근거 문장은 판정 카드 아래 "통계적 판정 근거" 칸에 있다 (16afc3a5)
    const analysis = page.locator(".single-result-analysis");
    await expect(analysis.getByRole("figure")).toContainText(c.range);
    if (c.verdict === "판단 보류") await expect(analysis).toContainText("몇 문제가 더 필요한지는");
    if (c.reason) await expect(analysis).toContainText(c.reason);
    await expect(page.locator(".result-warning")).toContainText(c.caution);
    await expect(page.locator(".result-kpis")).toContainText("오래 걸린 답변(p90)은 2.7 →");
    await expect(page.locator(".result-limits")).toContainText("모델은 GPT-4.1 mini 하나예요.");
    await page.getByRole("button", { name: "SlotBot에게 묻기" }).click();
    const log = page.getByRole("log");
    for (const question of ["왜 이 판정이야?", "속도는 얼마나 빨라져?"]) {
      await page.getByLabel("SlotBot에게 질문").fill(question);
      await page.getByRole("button", { name: "질문 보내기" }).click();
    }
    await expect(log).toContainText(`이번 결론은 ‘${c.verdict}’`);
    await expect(log).toContainText(c.target);
    await expect(log).toContainText("보통 걸리는 답변 시간(중앙값)은");
    await expect(log).not.toContainText("하루 300회 기준");
    await page.emulateMedia({ media: "print" });
    const report = page.locator(".demo-print-report");
    await expect(report).toContainText(`고른 기준: ${c.criterion}`);
    await expect(report).toContainText(c.range);
    await expect(report).toContainText("따로 만든 실행 코드");
    await expect(page.locator(".skip-link")).toBeHidden();
  });
}

test("settings lock once the experiment starts and unlock only for a new comparison", async ({ page }) => {
  await page.goto("/?view=test&step=3&pick=CA");
  await page.getByRole("button", { name: "비교 계획 확인하기" }).click();
  await page.getByRole("button", { name: "이 설정으로 예시 비교 시작" }).click();
  await page.getByRole("button", { name: "기다리지 않고 결과 보기" }).click();
  const verdict = page.getByRole("heading", { name: "조건부 채택", exact: true });
  await expect(verdict).toBeVisible();
  await page.getByRole("navigation", { name: "비교 단계" }).getByRole("button", { name: /기준·예산 정하기/ }).click();
  await expect(page.getByText("이 설정으로 이미 비교를 시작해서 잠가 뒀어요.")).toBeVisible();
  await expect(page.getByRole("radio", { name: /속도/ })).toBeDisabled();
  await expect(page.getByRole("button", { name: "비교 계획 확인하기" })).toHaveCount(0);
  await page.getByRole("button", { name: "결과로 돌아가기" }).click();
  await expect(verdict).toBeVisible();
  await page.getByRole("navigation", { name: "비교 단계" }).getByRole("button", { name: /후보 고르기/ }).click();
  await expect(page.getByLabel("직접 만든 도구 비교에 포함")).toBeDisabled();
  await page.getByRole("button", { name: "이 설정에서 새 비교 시작하기" }).click();
  await expect(page.getByLabel("직접 만든 도구 비교에 포함")).toBeEnabled();
  await page.getByRole("button", { name: "다음 · 기준과 예산 정하기" }).click();
  await page.getByRole("radio", { name: /속도/ }).click();
  await expect(page.getByRole("radio", { name: /속도/ })).toHaveAttribute("aria-checked", "true");
  await expect(page.locator("#preference-rule")).toContainText("범위(95% 신뢰구간) 전체가 빨라지는 쪽일 때만");
});

test("settings survive reload, explain blocked start and keep the review screen in history", async ({ page }) => {
  await page.goto("/?view=test&step=3&pick=CA");
  await expect(page).toHaveTitle("기준·예산 정하기 · SlotAgent");
  await page.locator(".preset").filter({ hasText: "속도" }).click();
  const tasks = page.getByLabel("풀어 볼 문제 수");
  await tasks.fill("0");
  await expect(tasks).toHaveAttribute("aria-invalid", "true");
  await expect(page.locator("#tasks-error")).toBeVisible();
  await expect(page.locator("#start-why")).toHaveText("입력한 값을 먼저 고쳐 주세요.");
  await tasks.fill("30");
  await page.getByLabel("이번 비교에 쓸 최대 금액 (원)").fill("10");
  await expect(page.getByText("이 계획에는 최소", { exact: false })).toBeVisible();
  await page.getByRole("button", { name: /예산에 맞춰.*문제로 줄이기/ }).click();
  await expect(tasks).toBeFocused();
  await expect(page.getByRole("status").filter({ hasText: "문제 수를" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("radio", { name: /속도/ })).toHaveAttribute("aria-checked", "true");
  await expect(page.getByLabel("이번 비교에 쓸 최대 금액 (원)")).toHaveValue("10");
  await page.getByRole("button", { name: "비교 계획 확인하기" }).click();
  const review = page.getByRole("heading", { name: "이 계획으로 예시 비교를 볼까요?", level: 1 });
  await expect(review).toBeFocused();
  await page.goBack();
  await expect(page.getByRole("heading", { name: "기준·예산 정하기" })).toBeVisible();
  await expect(page.getByLabel("풀어 볼 문제 수")).toBeVisible();
});

test("result separates held from conditional, shows details directly and points to a next step", async ({ page }) => {
  await page.goto("/?view=result&example=1");
  await expect(page).toHaveTitle("비교 결과 · SlotAgent");
  await expect(page.locator("h1.verdict-cond")).toHaveText("조건부 채택");
  await expect(page.locator(".result-label.hold")).toHaveText("판단 보류");
  await expect(page.getByText("지금보다 정답률 −23.3 ~ +12.5%p 사이로 달라질 수 있어요")).toBeVisible();
  await expect(page.getByRole("heading", { name: "숫자를 조금 더 자세히 볼까요?" })).toBeVisible();
  await expect(page.getByText("한도 5% 넘음", { exact: false })).toBeVisible();
  await expect(page.getByRole("button", { name: "내 에이전트 등록하기" })).toBeVisible();
  await page.getByRole("button", { name: "SlotBot에게 묻기" }).click();
  await page.getByRole("button", { name: "어디까지 믿을 수 있어?" }).click();
  await expect(page.getByRole("log")).toContainText("실제 서비스 성능을 보장하지는 않아요");
  await expect(page.getByRole("navigation", { name: "비교 단계" }).getByRole("button", { name: /시험하기$/ })).toBeDisabled();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
});

test("criterion is a radio group and legacy result address shows the single page", async ({ page }) => {
  await page.goto("/?view=test&step=3&pick=CA");
  const cost = page.getByRole("radio", { name: /비용/ });
  await expect(page.getByRole("radiogroup", { name: "가장 중요한 기준" })).toBeVisible();
  await cost.focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("radio", { name: /속도/ })).toBeFocused();
  await expect(page.getByRole("radio", { name: /속도/ })).toHaveAttribute("aria-checked", "true");
  await page.goto("/?view=result&example=1&detail=1");
  await expect(page.getByRole("heading", { name: "숫자를 조금 더 자세히 볼까요?" })).toBeVisible();
  await expect(page.getByRole("button", { name: "근거 접기", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "근거 자세히 보기", exact: true })).toHaveCount(0);
  await page.goto("/?view=result&example=1");
  await expect(page.getByRole("heading", { name: "숫자를 조금 더 자세히 볼까요?" })).toBeVisible();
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
  await expect(page.getByRole("heading", { name: "에이전트를 어떻게 등록할까요?" })).toBeVisible();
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
  await expect(page.getByRole("heading", { name: "아직 등록한 에이전트가 없어요" })).toBeVisible(); // 등록한 에이전트가 없으면 계속하기 대신 등록 안내를 띄운다
  await expect(page.getByRole("button", { name: "이 에이전트로 계속하기" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "에이전트 등록하러 가기" })).toBeVisible();
  await page.getByRole("button", { name: "예시 에이전트", exact: true }).click();
  await expect(page.getByRole("heading", { name: "후보 고르기" })).toBeVisible();
  await page.goBack(); // 1단계로 돌아와도 예시 카드는 없고, 등록 안내가 다시 보인다
  await expect(page.getByRole("heading", { name: "에이전트 고르기" })).toBeVisible();
  await expect(page.getByRole("button", { name: /우리 팀 GitHub 도우미/ })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "에이전트 등록하러 가기" })).toBeVisible();
});

test("example only keeps the first step, replay asks before leaving and a reload explains the stop", async ({ page }) => {
  await page.goto("/?view=test&step=1");
  await page.getByRole("button", { name: "예시 에이전트", exact: true }).click();
  const nav = page.getByRole("navigation", { name: "주 메뉴" });
  await nav.getByRole("button", { name: "홈", exact: true }).click();
  await nav.getByRole("button", { name: "새 비교", exact: true }).click();
  // 예시 에이전트만 불러왔으면 건너뛰지 않고 1단계의 등록 안내를 보여 준다
  await expect(page).toHaveURL(/\?view=test&step=1$/);
  await expect(page.getByRole("heading", { name: "아직 등록한 에이전트가 없어요" })).toBeVisible();
  await page.getByRole("button", { name: "예시 에이전트", exact: true }).click();
  await expect(page.getByRole("heading", { name: "후보 고르기" })).toBeVisible();
  await expect(page.locator(".agent-line")).toContainText("우리 팀 GitHub 도우미");
  await page.getByRole("button", { name: "다음 · 기준과 예산 정하기" }).click();
  await page.getByRole("button", { name: "비교 계획 확인하기" }).click();
  await page.getByRole("button", { name: "이 설정으로 예시 비교 시작" }).click();
  await nav.getByRole("button", { name: "비교 기록", exact: true }).click();
  const ask = page.getByRole("heading", { name: "예시 재생을 중단하고 ‘비교 기록’(으)로 갈까요?" });
  await expect(ask).toBeFocused();
  await page.getByRole("button", { name: "계속 재생하기" }).click();
  await expect(ask).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole("status").filter({ hasText: "새로고침해서 예시 재생이 멈췄어요" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "기준·예산 정하기" })).toBeVisible();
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
    await page.getByRole("button", { name: /모델·지시·도구를 알아요/ }).click();
    const fetchButton = page.getByRole("button", { name: "가져오기", exact: true });
    if (format === "json") {
      const url = page.getByLabel("공개 저장소의 파일 주소"); // 올리기 칸 바로 아래 주소 한 줄
      await url.fill("https://evil.test/my-team/my-agent/blob/main/config/agent-spec.json");
      await expect(url).toHaveAttribute("aria-invalid", "true");
      await expect(page.getByText("형태의 파일 주소를 넣어 주세요")).toBeVisible();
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
    await expect(alert).toContainText(format === "json" ? "파일 내용을 읽지 못했어요" : "설정 파일 형식");
    await page.getByRole("button", { name: "다음", exact: true }).click();
    await expect(alert).toContainText("먼저 JSON·YAML 설정 파일을 골라 주세요.");
    expect(submissions).toHaveLength(0);
    await fetchButton.click();
    await expect(page.locator(".read-list")).toContainText(spec.name); // 올린 파일 내용은 "파일에서 이렇게 읽었어요"에서 확인한다
    await expect(page.getByText(`${filename}을(를) 읽었어요`, { exact: false })).toBeVisible();
    expect(submissions).toHaveLength(0);
    await page.getByRole("button", { name: "이름 수정" }).click();
    await page.getByLabel("에이전트 이름").fill("GitHub에서 확인한 에이전트");
    await page.getByRole("button", { name: "다음", exact: true }).click();
    await page.getByRole("checkbox", { name: "실제로 바꾸는 도구와 시험 방식을 확인했어요." }).check();
    await page.getByRole("button", { name: "다음", exact: true }).click();
    await page.getByRole("button", { name: "서버에 등록", exact: true }).click();
    await expect(page.getByRole("heading", { name: "에이전트를 등록했어요" })).toBeVisible();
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
    await page.getByRole("button", { name: /모델·지시·도구를 알아요/ }).click();
    const downloadReady = page.waitForEvent("download");
    await page.getByText("등록 파일에 무엇을 적나요?").click(); // 구조 예시는 형식 안내 안에 있다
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
    await page.getByRole("checkbox", { name: "실제로 바꾸는 도구와 시험 방식을 확인했어요." }).check();
    await page.getByRole("button", { name: "다음", exact: true }).click();
    await page.getByRole("button", { name: "서버에 등록", exact: true }).click();
    await expect(page.getByRole("heading", { name: "에이전트를 등록했어요" })).toBeVisible();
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
  await page.getByText("방식별로 무엇까지 테스트되나요?").click();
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
  await expect(dialog.getByLabel("내 PC에서 실행해 연결 (Runner) JSON 예시")).toContainText('"connection_type": "runner"');

  // 형식이 틀린 내용은 어디가 다른지 알려 준다
  const input = dialog.getByLabel("바꿀 설정 (JSON 또는 YAML)");
  await input.fill('{"name": "도우미", "version": {"connection_type": "spec_upload"}}');
  await dialog.getByRole("button", { name: "YAML로 바꾸기" }).click();
  await expect(dialog.getByRole("alert")).toContainText("connection_type이 runner");
  await expect(dialog.getByLabel("바꾼 YAML")).toContainText("connection_type: spec_upload");

  // 맞는 형식의 JSON은 YAML로 바꾸고 형식에 맞다고 알려 준다
  await input.fill(JSON.stringify(runnerSpec));
  await dialog.getByRole("button", { name: "YAML로 바꾸기" }).click();
  await expect(dialog.getByRole("status")).toContainText("형식에 맞아요");
  await expect(dialog.getByLabel("바꾼 YAML")).toContainText("connection_type: runner");
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
});

test("format guide on the upload step converts YAML to JSON and uploads it", async ({ page }) => {
  await page.goto("/");
  await openRegistration(page);
  await page.getByRole("button", { name: /모델·지시·도구를 알아요/ }).click();
  await page.getByRole("button", { name: "형식 안내·JSON↔YAML 바꾸기" }).click();
  const dialog = page.getByRole("dialog", { name: "설정 파일 형식 안내" });
  const minimal = await readFile(path.join(__dirname, "../public/examples/agent-minimal.yaml"), "utf8");
  await dialog.getByLabel("바꿀 설정 (JSON 또는 YAML)").fill(minimal);
  await dialog.getByRole("button", { name: "JSON으로 바꾸기" }).click();
  await expect(dialog.getByRole("status")).toContainText("설정 파일로 등록 형식에 맞아요");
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
  await page.getByRole("button", { name: /모델·지시·도구를 알아요/ }).click();
  await page.getByLabel("설정 파일 (JSON·YAML)").setInputFiles({ name: "custom.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify(custom)) });
  await expect(page.getByRole("note").filter({ hasText: "직접 만든 도구 1개는 이 방식에서 비교할 수 없어요" })).toBeVisible();
});
