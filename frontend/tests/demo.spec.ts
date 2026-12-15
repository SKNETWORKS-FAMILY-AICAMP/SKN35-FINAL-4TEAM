import { test, expect } from "@playwright/test";
import spec from "../public/examples/agent-spec.json";

test("comparison completes, keeps a snapshot and restores it after reload", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "에이전트의 도구를 바꾸면 더 나아질까요?" })).toBeVisible();
  await page.screenshot({ path: `test-results/home-${test.info().project.name}.png`, fullPage: true });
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
  await expect(page.getByRole("heading", { name: "필요한 도구만 남기면, 더 가볍게 일할 수 있어요" })).toBeVisible();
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
    await page.getByRole("button", { name: "첫 비교 시작하기" }).click();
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
  await page.getByRole("button", { name: "첫 비교 시작하기" }).click();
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
