import { test, expect } from "@playwright/test";
import {
  expectNoHorizontalOverflow,
  login,
  openConfiguration,
  openSection,
  owner,
  token,
} from "./helpers";

test("dashboard: login, agents and permission-safe campaign form", async ({
  page,
}) => {
  test.skip(!token, "Requires local test token; never commit credentials");
  await login(page);
  await openConfiguration(page, "Zespół agentów");
  await expect(
    page.getByRole("heading", { name: "Independent Reviewer", exact: true }),
  ).toBeVisible();
  await openConfiguration(page, "Wnioski i rozwój");
  await expect(
    page.getByRole("heading", { name: "Wnioski z kampanii" }),
  ).toBeVisible();
  await openSection(page, "Kampanie");
  await page.getByText("＋ Utwórz kampanię").click();
  await page.getByLabel("Nazwa", { exact: true }).fill("Without owner");
  await expect(
    page.getByRole("button", { name: "Utwórz wersję roboczą" }),
  ).toBeDisabled();
  await expectNoHorizontalOverflow(page);
});

test("dashboard: owner creates a paused campaign, starts and stops it", async ({
  page,
}) => {
  test.skip(!token || !owner, "Requires isolated caller and owner tokens");
  await login(page, true);
  await openSection(page, "Kampanie");
  const title = `Przebieg ${test.info().project.name} ${Date.now()}`;
  await page.getByText("＋ Utwórz kampanię").click();
  await page.getByLabel("Nazwa", { exact: true }).fill(title);
  await page
    .getByLabel("Cel dla zespołu")
    .fill("Sprawdzenie formularza na izolowanej bazie testowej");
  await page.getByRole("button", { name: "Utwórz wersję roboczą" }).click();
  const current = page.locator(".campaign-current");
  await expect(current).toContainText(title);
  await expect(
    page.locator(".campaign-list-row").filter({ hasText: title }),
  ).toContainText("Wstrzyman");
  await current.getByRole("button", { name: "Uruchom kampanię" }).click();
  await expect(current.getByRole("status")).toContainText("uruchomiona");
  await current.getByRole("button", { name: "Zatrzymaj", exact: true }).click();
  await current.getByRole("button", { name: "Tak, zatrzymaj" }).click();
  await expect(current.getByRole("status")).toContainText("zatrzymana");
  await expectNoHorizontalOverflow(page);
  await page.screenshot({
    path: `../artifacts/dashboard-${test.info().project.name}.png`,
    fullPage: true,
  });
});
