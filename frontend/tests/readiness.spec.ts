import { test, expect } from "@playwright/test";
import { login, openConfiguration, token } from "./helpers";

test("readiness: real dashboard and backend without launching jobs", async ({
  page,
}) => {
  test.skip(!token, "Requires local caller token");
  await login(page);
  await openConfiguration(page, "Zespół agentów");
  await expect(
    page.getByRole("heading", { name: "Independent Reviewer", exact: true }),
  ).toBeVisible();
  await openConfiguration(page, "Research");
  await expect(
    page.getByRole("heading", {
      name: "Oceny kampanii · niezależne decyzje",
    }),
  ).toBeVisible();
  await page.getByText("Źródła i narzędzia researchu", { exact: false }).click();
  await expect(page.getByLabel("Nisze researchu")).toBeVisible();
  if (process.env.JARVIS_E2E_REAL_RESEARCH === "1") {
    await expect(page.locator(".source-grid article")).toHaveCount(100);
    await page
      .getByRole("button", { name: "Pokaż więcej źródeł", exact: false })
      .click();
    await expect(page.locator(".source-grid article")).toHaveCount(200);
    await page.waitForTimeout(5500);
    await expect(page.locator(".source-grid article")).toHaveCount(200);
    await expect(page.locator(".source-grid a").first()).toHaveAttribute(
      "href",
      /^https:\/\//,
    );
  }
  await page.screenshot({
    path: `../artifacts/readiness-${test.info().project.name}.png`,
    fullPage: false,
  });
});
