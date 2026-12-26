import { expect, Page } from "@playwright/test";

export const token = process.env.JARVIS_E2E_TOKEN;
export const owner =
  process.env.JARVIS_E2E_OWNER_TOKEN || process.env.JARVIS_OWNER_TOKEN;
export const headers = {
  Authorization: "Bearer " + token,
  "X-Owner-Token": owner || "",
};

export async function login(page: Page, withOwner = false) {
  await page.goto("/");
  await page.getByLabel("Token dostępu").fill(token!);
  if (withOwner)
    await page.getByLabel("Token właściciela", { exact: false }).fill(owner!);
  await page.getByRole("button", { name: "Otwórz centrum" }).click();
  await expect(
    page.getByRole("heading", { name: "Mapa współpracy" }),
  ).toBeVisible();
  await expect(page.locator(".agent-node")).toHaveCount(9);
}

/** Opens a main section; the sidebar is behind a toggle on narrow screens. */
export async function openSection(page: Page, name: string) {
  const toggle = page.getByRole("button", { name: "Otwórz menu", exact: true });
  if (await toggle.isVisible()) await toggle.click();
  await page
    .getByRole("navigation", { name: "Główna nawigacja" })
    .getByRole("button", { name, exact: true })
    .click();
  await expect(page.locator("header h1")).toHaveText(name);
}

/** Opens a view grouped under the configuration section. */
export async function openConfiguration(page: Page, name: string) {
  await openSection(page, "Konfiguracja");
  await page
    .locator(".os-settings-card")
    .filter({ has: page.getByText(name, { exact: true }) })
    .click();
  await expect(page.locator("header h1")).toHaveText(name);
}

export async function expectNoHorizontalOverflow(page: Page) {
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth + 1,
    ),
  ).toBeTruthy();
}
