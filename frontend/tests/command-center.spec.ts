import { test, expect, Page } from "@playwright/test";
import { headers, login, openSection, owner, token } from "./helpers";

test("command center: all nine agents, tabs, navigation and no historical animations", async ({
  page,
}) => {
  test.skip(!token, "Requires test caller token");
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await login(page);
  await expect(
    page.locator('[data-testid="map-link"][data-active="true"]'),
  ).toHaveCount(0);
  const ids = await page
    .locator(".agent-node")
    .evaluateAll((nodes) => nodes.map((n) => n.getAttribute("data-testid")));
  for (const id of ids) {
    await page.getByTestId(id!).click();
    const dialog = page.getByRole("dialog", { name: /Szczegóły agenta/ });
    await expect(dialog).toBeVisible();
    await expect(
      dialog.getByText("Bieżące zadanie", { exact: true }),
    ).toBeVisible();
    await dialog.getByRole("tab", { name: "Instrukcje", exact: true }).click();
    await expect(dialog.locator(".instructions-text")).not.toBeEmpty();
    await dialog.getByRole("tab", { name: "Historia", exact: true }).click();
    await expect(dialog.getByRole("tabpanel")).toBeVisible();
    await dialog.getByRole("tab", { name: "Wyniki", exact: true }).click();
    await dialog.getByRole("tab", { name: "Szczegóły", exact: true }).click();
    await page.keyboard.press("Escape");
    await expect(dialog).toHaveCount(0);
  }
  await page.getByRole("button", { name: "Przekazania", exact: true }).click();
  await page.getByRole("button", { name: "Błędy", exact: true }).click();
  await page.getByRole("button", { name: "Wszystkie", exact: true }).click();
  await page
    .getByRole("button", { name: "Wstrzymaj dziennik", exact: true })
    .click();
  await expect(
    page.getByText("Podgląd dziennika wstrzymany.", { exact: false }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Wznów dziennik", exact: true })
    .click();
  await page
    .getByRole("button", { name: "＋ Nowa kampania", exact: true })
    .click();
  await expect(
    page.getByRole("dialog", { name: "Nowa kampania Mock" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Anuluj", exact: true }).click();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth + 1,
    ),
  ).toBeTruthy();
  await page.screenshot({
    path: `../artifacts/command-${test.info().project.name}.png`,
    fullPage: true,
  });
  for (const name of ["Kampanie", "Produkty", "Decyzje", "Konfiguracja"])
    await openSection(page, name);
  await openSection(page, "Centrum operacyjne");
  await expect(
    page.getByRole("heading", { name: "Mapa współpracy" }),
  ).toBeVisible();
  expect(errors).toEqual([]);
});

/** Creates a campaign outside the autonomous scope: owner niches with a separate owner gate before production. */
async function createGated(page: Page, title: string) {
  return (
    await page.request.post("/v1/workflows", {
      headers: { ...headers, "Idempotency-Key": crypto.randomUUID() },
      data: {
        title,
        niches: ["ui gate"],
        provider: "mock",
        orchestration: "legacy",
        max_cost_usd: "0",
      },
    })
  ).json();
}
async function workflow(page: Page, id: string) {
  return (await page.request.get(`/v1/workflows/${id}`, { headers })).json();
}
async function openProcess(page: Page, id: string) {
  const panel = page.locator(".process-panel");
  await panel.getByText("Proces i niezależne oceny").click();
  await panel.getByLabel("Wybierz proces").selectOption(id);
  return panel;
}

test("command center: a campaign without evidence starts on request and waits for the owner before production", async ({
  page,
}) => {
  test.skip(!token || !owner, "Requires isolated Mock caller and owner tokens");
  test.setTimeout(120000);
  await login(page, true);
  const title = `Przebieg ${test.info().project.name} ${Date.now()}`;
  await page
    .getByRole("button", { name: "＋ Nowa kampania", exact: true })
    .click();
  await page.getByLabel("Nazwa kampanii Mock").fill(title);
  await page
    .getByRole("dialog", { name: "Nowa kampania Mock" })
    .getByRole("button", { name: "Utwórz wersję roboczą" })
    .click();
  const panel = page.locator(".process-panel");
  await panel.getByText("Proces i niezależne oceny").click();
  await expect(
    panel.getByRole("heading", { name: title, exact: true }),
  ).toBeVisible();
  const created = (
    await (await page.request.get("/v1/workflows", { headers })).json()
  ).find((w: any) => w.brief.title === title);
  expect(created.provider).toBe("mock");
  expect(created.status).toBe("paused"); // Creating a campaign never starts it.
  await panel.getByRole("button", { name: "Uruchom kampanię" }).click();
  await expect
    .poll(async () => (await workflow(page, created.id)).status, {
      timeout: 90000,
    })
    .toBe("waiting_approval");
  const stages = (await workflow(page, created.id)).stages.map(
    (s: any) => s.stage,
  );
  expect(stages).toContain("order");
  expect(stages).not.toContain("product"); // Nothing is produced without the owner's decision.
});

test("command center: backend handoffs, owner decision and results", async ({
  page,
}) => {
  test.skip(!token || !owner, "Requires isolated Mock caller and owner tokens");
  test.setTimeout(180000);
  await login(page, true);
  const flow = await createGated(page, `Bramka ${Date.now()}`);
  await openProcess(page, flow.id);
  const links = page.locator('[data-testid="map-link"][data-active="true"]');
  await expect
    .poll(() => links.count(), { timeout: 60000 })
    .toBeGreaterThan(0);
  const active = await links.evaluateAll((nodes) =>
    nodes.map((n) => [
      n.getAttribute("data-source"),
      n.getAttribute("data-target"),
    ]),
  );
  const observed = await (
    await page.request.get("/v1/command-center", { headers })
  ).json();
  for (const [source, target] of active)
    expect(
      observed.events.some(
        (e: any) =>
          e.event === "agent.handoff" &&
          e.details.source_agent === source &&
          e.details.target_agent === target,
      ),
    ).toBeTruthy();
  await expect
    .poll(async () => (await workflow(page, flow.id)).status, {
      timeout: 60000,
    })
    .toBe("waiting_approval");
  // The scope is expandable, but its DOM contains the owner-visible workflow identifier.
  const approval = page
    .locator(".approval-preview")
    .filter({ hasText: flow.id });
  await expect(approval).toHaveCount(1, { timeout: 20000 });
  await approval
    .getByRole("button", { name: "Zatwierdź zakres", exact: true })
    .click();
  await expect
    .poll(async () => (await workflow(page, flow.id)).status, {
      timeout: 90000,
    })
    .toBe("completed");
  const done = await workflow(page, flow.id);
  expect(done.gate_approval_id).toBeTruthy();
  expect(done.stages).toHaveLength(8);
  expect(
    done.stages.every((s: any) => s.job.result.simulation === true),
  ).toBeTruthy();
  await page.getByTestId("agent-node-product-creator").click();
  await page.getByRole("tab", { name: "Wyniki", exact: true }).click();
  await expect(page.locator(".result-record").first()).toBeVisible();
  await page.getByRole("button", { name: "Zamknij szczegóły agenta" }).click();
  const system = await (
    await page.request.get("/v1/system", { headers })
  ).json();
  expect(system.paid_calls_enabled).toBe(false);
  expect(system.tokens.input_tokens).toBe(0);
});

test("command center: owner pauses, resumes, stops and rejects", async ({
  page,
}) => {
  test.skip(!token || !owner, "Requires isolated Mock caller and owner tokens");
  test.setTimeout(120000);
  await login(page, true);
  const flow = await createGated(page, `Sterowanie ${Date.now()}`);
  const panel = await openProcess(page, flow.id);
  await panel.getByRole("button", { name: "Wstrzymaj", exact: true }).click();
  await expect(panel.locator(".cc-pill").first()).toHaveText(/Wstrzyman/);
  await panel
    .getByRole("button", { name: /^(Wznów|Uruchom kampanię)$/ })
    .click();
  await panel.getByRole("button", { name: "Zatrzymaj", exact: true }).click();
  await panel.getByRole("button", { name: "Tak, zatrzymaj" }).click();
  await expect(panel.locator(".cc-pill").first()).toHaveText(/Zatrzyman/);
  const rejected = await createGated(page, `Odrzucenie ${Date.now()}`);
  const approval = page
    .locator(".approval-preview")
    .filter({ hasText: rejected.id });
  await expect(approval).toHaveCount(1, { timeout: 80000 });
  await approval.getByRole("button", { name: "Odrzuć", exact: true }).click();
  await expect
    .poll(async () => (await workflow(page, rejected.id)).status)
    .toBe("stopped");
});

test("command center: offline state suppresses animations and reconnects", async ({
  page,
}) => {
  test.skip(!token, "Requires caller token");
  await login(page);
  await page.route("**/v1/command-center?*", (route) => route.continue());
  await page.route("**/v1/command-center", (route) =>
    route.fulfill({
      status: 503,
      contentType: "application/json",
      body: JSON.stringify({ detail: "test outage" }),
    }),
  );
  await expect(page.getByText("Brak łączności · dane nieaktualne")).toBeVisible(
    { timeout: 15000 },
  );
  await expect(page.locator('[data-active="true"]')).toHaveCount(0);
  await page.unroute("**/v1/command-center");
  await page
    .getByRole("button", { name: "Połącz ponownie", exact: true })
    .click();
  await expect(
    page.getByText("Aktualne dane", { exact: false }),
  ).toBeVisible();
  await expect(page.locator('[data-active="true"]')).toHaveCount(0);
});
