import { test, expect } from "@playwright/test";

test("readiness: real dashboard and backend without launching jobs", async ({
  page,
}) => {
  const token = process.env.JARVIS_E2E_TOKEN;
  test.skip(!token, "Requires local caller token");
  await page.goto("/");
  await page.getByLabel("Token dostępu").fill(token!);
  await page.getByRole("button", { name: "Otwórz centrum" }).click();
  await expect(
    page.getByRole("heading", { name: "Centrum operacyjne" }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Zespół agentów", exact: false })
    .first()
    .click();
  await expect(
    page.getByRole("heading", { name: "Independent Reviewer", exact: true }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Research i źródła", exact: false })
    .first()
    .click();
  if (process.env.JARVIS_E2E_REAL_RESEARCH === "1") {
    await expect(
      page.getByRole("heading", { name: "100 → 10 → 3: niezależne oceny" }),
    ).toBeVisible();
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
  await page
    .getByRole("heading", { name: "100 → 10 → 3: niezależne oceny" })
    .scrollIntoViewIfNeeded();
  await page.screenshot({
    path: `../artifacts/pilot-001/dashboard-${test.info().project.name}.png`,
    fullPage: false,
  });
});
