import { test, expect } from "@playwright/test";
test("real dashboard login, agents, workflow form and permission-safe views", async ({
  page,
}) => {
  const token = process.env.JARVIS_E2E_TOKEN;
  test.skip(!token, "Requires local test token; never commit credentials");
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "Połącz z JARVIS" }),
  ).toBeVisible();
  await page.getByLabel("Token dostępu").fill(token!);
  await page.getByRole("button", { name: "Otwórz centrum" }).click();
  await expect(
    page.getByRole("heading", { name: "Centrum operacyjne" }),
  ).toBeVisible();
  await expect(
    page.getByText("Tryb MOCK — wyniki agentów są symulacją"),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Zespół agentów", exact: false })
    .first()
    .click();
  await expect(
    page.getByRole("heading", { name: "Independent Reviewer", exact: true }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Przepływy pracy", exact: false })
    .first()
    .click();
  await expect(
    page.getByRole("heading", { name: "Od researchu do prototypu" }),
  ).toBeVisible();
  await page
    .getByLabel("Nazwa eksperymentu")
    .fill("Browser E2E mock experiment");
  await page.getByRole("button", { name: "Uruchom przepływ" }).click();
  await expect(
    page.getByText("Zapisano. Stan został odświeżony."),
  ).toBeVisible();
  await expect(
    page.getByText("Browser E2E mock experiment").first(),
  ).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth + 1,
    ),
  ).toBeTruthy();
  expect(await page.evaluate(() => window.innerWidth)).toBeLessThanOrEqual(
    page.viewportSize()!.width + 1,
  );
  await page.screenshot({
    path: `../artifacts/dashboard-${test.info().project.name}.png`,
    fullPage: true,
  });
});
