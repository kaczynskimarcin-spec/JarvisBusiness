import { test, expect } from "@playwright/test";
import { readFile } from "node:fs/promises";

const token = process.env.JARVIS_E2E_TOKEN;
const owner =
  process.env.JARVIS_E2E_OWNER_TOKEN || process.env.JARVIS_OWNER_TOKEN;
test("products: actual files, 3D interaction, previews, QA, acceptance and downloads", async ({
  page,
}) => {
  test.skip(!token || !owner, "Requires isolated Mock caller and owner");
  test.setTimeout(240000);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/");
  await page.getByLabel("Token dostępu").fill(token!);
  await page.getByLabel("Token właściciela", { exact: false }).fill(owner!);
  await page.getByRole("button", { name: "Otwórz centrum" }).click();
  await page
    .getByRole("button", { name: "Produkty", exact: false })
    .first()
    .click();
  await expect(
    page.getByRole("heading", { name: "Od projektu do pliku." }),
  ).toBeVisible();
  const title = `Original files ${test.info().project.name} ${Date.now()}`;
  await page.getByLabel("Nazwa produktu", { exact: true }).fill(title);
  await expect(
    page.getByLabel("Blender · model i render", { exact: false }),
  ).toBeEnabled();
  await page.getByLabel("Blender · model i render", { exact: false }).check();
  await page.getByLabel("CadQuery · STL i STEP", { exact: false }).check();
  await page
    .getByRole("button", { name: "Utwórz rzeczywiste pliki", exact: false })
    .click();
  await expect(
    page.getByRole("button", { name: new RegExp(title) }),
  ).toBeVisible({ timeout: 150000 });
  await expect(
    page.getByRole("heading", { name: title, exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("img", { name: "Interaktywny podgląd modelu 3D" }),
  ).toBeVisible();
  const canvas = page.locator(".product-mesh canvas");
  const before = await canvas.evaluate((e: HTMLCanvasElement) => e.toDataURL());
  await page
    .getByRole("button", { name: "Przybliż model", exact: true })
    .click();
  await expect
    .poll(() => canvas.evaluate((e: HTMLCanvasElement) => e.toDataURL()))
    .not.toBe(before);
  await page.getByRole("button", { name: "Oddal model", exact: true }).click();
  await page.getByRole("button", { name: "Reset widoku", exact: true }).click();
  const box = await canvas.boundingBox();
  await page.mouse.move(box!.x + 100, box!.y + 80);
  await page.mouse.down();
  await page.mouse.move(box!.x + 150, box!.y + 110);
  await page.mouse.up();
  await expect
    .poll(() => canvas.evaluate((e: HTMLCanvasElement) => e.toDataURL()))
    .not.toBe(before);
  for (const name of [
    "render.png",
    "expense-tracker.xlsx",
    "workbook.pdf",
    "tray-drawing.svg",
    "workflow.n8n.json",
    "tray.scad",
    "generate-cadquery.py",
    "cadquery.step",
    "tray.blend",
  ]) {
    await page.getByLabel("Plik do podglądu").selectOption({ label: name });
    await expect(
      page.getByText("Odczytywanie pliku…", { exact: true }),
    ).toHaveCount(0);
    if (name === "render.png" || name.endsWith(".svg"))
      await expect(page.locator(".product-preview img")).toBeVisible();
    if (name.endsWith(".xlsx"))
      await expect(page.locator(".product-sheet table")).toBeVisible();
    if (name.endsWith(".pdf"))
      await expect(page.locator(".product-pdf")).toContainText(title);
    if (name.endsWith("n8n.json"))
      await expect(page.locator(".product-n8n")).toContainText("Manual start");
  }
  const download = page.waitForEvent("download");
  await page
    .getByRole("button", { name: "Pobierz render.png", exact: true })
    .click();
  const png = await download;
  expect(
    (await readFile((await png.path())!)).subarray(0, 4).toString("hex"),
  ).toBe("89504e47");
  const zipDownload = page.waitForEvent("download");
  await page
    .getByRole("button", { name: "Pobierz pakiet ZIP", exact: false })
    .click();
  const zip = await zipDownload;
  expect((await readFile((await zip.path())!)).subarray(0, 2).toString()).toBe(
    "PK",
  );
  await page.getByRole("tab", { name: "Raport jakości", exact: true }).click();
  await expect(
    page.getByRole("heading", {
      name: "Testy techniczne zakończone powodzeniem",
    }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Uruchom Quality Agent", exact: true })
    .click();
  await expect(
    page
      .locator(".product-detail details summary")
      .filter({ hasText: /^pass ·/ })
      .first(),
  ).toBeVisible({ timeout: 60000 });
  await page.getByRole("tab", { name: "Akceptacja", exact: true }).click();
  await page
    .getByRole("button", { name: "Przekaż do akceptacji", exact: true })
    .click();
  await page
    .getByLabel("Uzasadnienie decyzji")
    .fill("Accepted private prototype after real file checks; no publication.");
  await page
    .getByRole("button", { name: "Zaakceptuj prototyp", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Zaakceptowany prototyp", exact: true }),
  ).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth + 1,
    ),
  ).toBeTruthy();
  await page.getByRole("tab", { name: "Podgląd i pliki", exact: true }).click();
  await page
    .getByLabel("Plik do podglądu")
    .selectOption({ label: "blender.stl" });
  await expect(canvas).toBeVisible();
  await page.screenshot({
    path: `../artifacts/products-${test.info().project.name}.png`,
    fullPage: true,
  });
  expect(errors).toEqual([]);
});
