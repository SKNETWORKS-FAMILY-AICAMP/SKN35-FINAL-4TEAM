import { expect, test } from "@playwright/test";

test("shows basic API diagnostic examples from API registration", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "첫 비교 시작하기" }).click();
  await page.getByRole("button", { name: "API로 연결" }).click();
  await page.getByRole("link", { name: "기본 진단 결과 예시 보기" }).click();
  await expect(page.getByRole("heading", { name: "외부 API 기본 진단 결과" })).toBeVisible();
  const summary = page.getByRole("region", { name: "기본 진단 report 예시" });
  for (const [label, count] of [
    ["전체 호출", "4건"],
    ["정상 응답", "1건"],
    ["연결·인증 실패", "1건"],
    ["시간 초과·응답 형식 오류", "2건"],
  ]) {
    await expect(summary.getByText(label, { exact: true }).locator("xpath=following-sibling::dd[1]")).toHaveText(count);
  }

  for (const [title, http, format] of [
    ["정상 응답", "HTTP 200", "정상"],
    ["인증 실패", "HTTP 401", "확인하지 못함"],
    ["시간 초과", "HTTP 응답 없음", "확인하지 못함"],
    ["응답 형식 오류", "HTTP 200", "형식 오류"],
  ]) {
    const card = page.getByRole("article", { name: title, exact: true });
    await expect(card.getByText(http, { exact: true })).toBeVisible();
    await expect(card.getByRole("definition").nth(1)).toHaveText(format);
    for (const metric of ["비용", "도구별 진단"]) {
      const value = card.getByText(metric, { exact: true }).locator("xpath=following-sibling::dd[1]");
      await expect(value).toHaveText("측정 불가");
    }
  }

  const normal = page.getByRole("article", { name: "정상 응답" });
  await expect(normal.getByText("배포 상태 확인", { exact: true })).toBeVisible();
  await expect(normal.getByText("local-test-v1", { exact: true })).toBeVisible();
  await expect(normal.getByText("38.2 ms", { exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});
