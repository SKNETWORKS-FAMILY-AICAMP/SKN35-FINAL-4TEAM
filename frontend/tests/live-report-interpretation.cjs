// Real Next.js page + real local test API; no intercepted or fabricated API responses.
const assert = require("node:assert/strict");
const { createServer } = require("node:http");
const { mkdir, readFile, writeFile } = require("node:fs/promises");
const path = require("node:path");
const next = require("next");
const { chromium } = require("@playwright/test");

async function main() {
  const api = new URL(process.env.SLOTAGENT_API);
  assert.equal(api.hostname, "127.0.0.1");
  assert.equal(api.protocol, "http:");
  assert.ok(api.port);
  const expected = JSON.parse(await readFile(process.env.SLOTAGENT_REPORT_E2E_EXPECTED, "utf8"));
  const output = process.env.SLOTAGENT_REPORT_E2E_OUTPUT;
  assert.ok(output);
  await mkdir(output, { recursive: true });
  const hostname = "127.0.0.1";
  const server = createServer();
  await new Promise((resolve) => server.listen(0, hostname, resolve));
  const { port } = server.address();
  const origin = `http://${hostname}:${port}`;
  const app = next({ dev: true, webpack: true, dir: process.cwd(), hostname, port });
  let browser;
  let page;
  try {
    await app.prepare();
    server.on("request", app.getRequestHandler());
    browser = await chromium.launch({ executablePath: process.env.SLOTAGENT_BROWSER });
    for (const [name, viewport] of [
      ["desktop", { width: 1440, height: 1000 }],
      ["mobile", { width: 390, height: 844 }],
    ]) {
      page = await browser.newPage({ baseURL: origin, viewport, acceptDownloads: true });
      // All page traffic stays local. Next rewrites API traffic to the temp API.
      await page.route("**/*", (route) => {
        return route.request().url().startsWith(origin + "/") ? route.continue() : route.abort();
      });
      const reportResponse = page.waitForResponse(
        (res) => res.url() === `${origin}/api/reports/${expected.report_id}` && res.status() === 200,
        { timeout: 90000 },
      );
      await page.goto(`/?experiment=${expected.experiment_id}`, { timeout: 90000 });
      const actual = await (await reportResponse).json();
      assert.deepEqual(actual.interpretation, expected.interpretation);
      const summary = page.getByRole("region", { name: "핵심 결과 해석", exact: true });
      const detail = page.getByRole("region", { name: "종합 결과 해석", exact: true });
      await summary.waitFor({ state: "visible", timeout: 90000 });
      await detail.waitFor({ state: "visible" });
      for (const sentence of actual.interpretation.executive_summary) {
        await summary.getByText(sentence, { exact: true }).waitFor({ state: "visible" });
      }
      await detail.getByText(actual.interpretation.summary, { exact: true }).waitFor({ state: "visible" });
      for (const pair of actual.interpretation.pairs) {
        for (const observation of pair.observations) {
          await detail.getByText(observation, { exact: true }).first().waitFor({ state: "visible" });
        }
      }
      const coverBox = await summary.boundingBox();
      const detailBox = await detail.boundingBox();
      assert.ok(coverBox && detailBox && coverBox.y < detailBox.y);
      assert.ok(coverBox.x >= 0 && coverBox.x + coverBox.width <= viewport.width + 1, "Summary overflows viewport");
      assert.ok(detailBox.x >= 0 && detailBox.x + detailBox.width <= viewport.width + 1, "Detail overflows viewport");
      const pdfLink = page.getByRole("link", { name: "리포트 PDF 다운로드" });
      assert.equal(await pdfLink.getAttribute("href"), `/api/reports/${expected.report_id}/pdf`);
      const pdf = await page.request.get(`/api/reports/${expected.report_id}/pdf`);
      assert.equal(pdf.status(), 200);
      const bytes = await pdf.body();
      assert.equal(bytes.subarray(0, 5).toString(), "%PDF-");
      if (name === "desktop") await writeFile(path.join(output, "temporary-db-report.pdf"), bytes);
      await page.screenshot({ path: path.join(output, `report-${name}.png`), fullPage: true, animations: "disabled" });
      console.log(`LIVE REPORT ${name.toUpperCase()} PASSED`);
      await page.close();
      page = null;
    }
  } catch (error) {
    if (page) await page.screenshot({ path: path.join(output, "report-failure.png"), fullPage: true }).catch(() => {});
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
