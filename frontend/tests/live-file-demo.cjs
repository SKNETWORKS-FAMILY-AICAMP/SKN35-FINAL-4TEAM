const assert = require("node:assert/strict");
const { createServer } = require("node:http");
const path = require("node:path");
const next = require("next");
const { chromium } = require("@playwright/test");
const examples = require("../../contracts/examples/api_and_jobs.json");

async function main() {
  const hostname = "127.0.0.1";
  const server = createServer();
  await new Promise((resolve) => server.listen(0, hostname, resolve));
  const { port } = server.address();
  const app = next({ dev: true, webpack: true, dir: process.cwd(), hostname, port });
  let browser;
  let page;
  try {
    await app.prepare();
    server.on("request", app.getRequestHandler());
    browser = await chromium.launch({ executablePath: process.env.SLOTAGENT_BROWSER });
    page = await browser.newPage({ baseURL: `http://${hostname}:${port}` });
    await page.goto("/");
    await page.getByRole("button", { name: "내 에이전트 등록하기" }).first().click();
    await page.getByRole("button", { name: /설정 파일로 등록/ }).click();
    await page.locator("#config-file").setInputFiles(path.resolve("../backend/tests/data/minimal_file_spec.json"));
    await page.getByRole("button", { name: "다음", exact: true }).click();
    await page.getByRole("checkbox", { name: "도구의 읽기·쓰기 구분과 시험 방식을 확인했어요." }).check();
    await page.getByRole("button", { name: "다음", exact: true }).click();
    const registration = page.waitForResponse((r) => r.url().endsWith("/api/agents") && r.request().method() === "POST");
    await page.getByRole("button", { name: "서버에 등록", exact: true }).click();
    const saved = await registration;
    assert.equal(saved.status(), 200, await saved.text());
    const agent = await saved.json();
    const slot = agent.slots.find((row) => row.comparable);
    await page.getByRole("link", { name: /비교 만들기/ }).click();
    await page.waitForURL(new RegExp(`/\\?view=test&version=${agent.agent_version_id}&slot=${slot.slot_id}$`)); // 앱 안에서 비교 만들기가 열린다
    await page.locator(`input[name="pack"][value="${process.env.SLOTAGENT_DEMO_PACK}"]`).check(); // 고르면 후보 칸이 열린다
    await page.getByText("직접 만든 후보가 있다면 JSON으로 넣기").click();
    await page.locator("#candidate-json").fill(JSON.stringify(examples["api.register_candidate_request"]));
    await page.getByRole("button", { name: "후보 추가" }).click();
    const save =page.getByRole("button", { name: "저장하고 실행 화면으로" });
    await save.waitFor({ state: "visible" });
    await page.waitForFunction(() => [...document.querySelectorAll("button")].some((b) => b.textContent === "저장하고 실행 화면으로" && !b.disabled));
    await save.click();
    const pdf = page.locator(".result-header-download").getByRole("link", { name: "리포트(PDF) 다운로드", exact: true });
    await pdf.waitFor({ state: "visible", timeout: 90000 });
    const experimentId = new URL(page.url()).searchParams.get("experiment");
    const status = await page.request.get(`/api/experiments/${experimentId}/status`);
    const data = await status.json();
    assert.equal(data.status, "done");
    assert.equal(data.trials.finished, data.trials_total);
    const result = await page.request.get(`/api/experiments/${experimentId}/results?final=true`);
    assert.equal(result.status(), 200);
    const { reports, primary_report_id } = await result.json();
    assert.equal(primary_report_id, reports[0].report_id);
    assert.deepEqual(Object.keys(reports[0]), ["report_id"]);
    assert.equal(await pdf.getAttribute("href"), `/api/reports/${reports[0].report_id}/pdf`);
    console.log(`Browser demo passed. Experiment ${experimentId}, ${data.trials_total} trials, report ${reports[0].report_id}.`);
  } catch (error) {
    if (page) console.error((await page.locator("body").innerText()).slice(0, 1500));
    throw error;
  } finally {
    if (browser) await browser.close();
    server.close();
    await app.close();
  }
}

main().then(() => process.exit(0), (error) => {
  console.error(error);
  process.exit(1);
});
