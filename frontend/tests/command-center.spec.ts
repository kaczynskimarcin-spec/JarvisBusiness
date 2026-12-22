import { test, expect, Page } from "@playwright/test";

const token = process.env.JARVIS_E2E_TOKEN;
const owner =
  process.env.JARVIS_E2E_OWNER_TOKEN || process.env.JARVIS_OWNER_TOKEN;
const headers = {
  Authorization: "Bearer " + token,
  "X-Owner-Token": owner || "",
};
async function login(page: Page, withOwner = false) {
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
    .getByRole("button", { name: "Uruchom proces Mock", exact: false })
    .click();
  await expect(
    page.getByRole("dialog", { name: "Nowy proces Mock" }),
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
  const navigation = page.locator("nav button");
  const count = await navigation.count();
  for (let i = 0; i < count; i++) {
    await navigation.nth(i).click();
    await expect(page.locator("header h1")).not.toBeEmpty();
  }
  await page
    .getByRole("button", { name: "Centrum operacyjne", exact: false })
    .first()
    .click();
  await expect(
    page.getByRole("heading", { name: "Mapa współpracy" }),
  ).toBeVisible();
  expect(errors).toEqual([]);
});

test("command center: backend handoffs, owner decision, pause, resume, stop and results", async ({
  page,
}) => {
  test.skip(!token || !owner, "Requires isolated Mock caller and owner tokens");
  test.setTimeout(240000);
  await login(page, true);
  const title = `UI Mock ${test.info().project.name} ${Date.now()}`;
  await page
    .getByRole("button", { name: "Uruchom proces Mock", exact: false })
    .click();
  await page.getByLabel("Nazwa procesu Mock").fill(title);
  await page.getByRole("button", { name: "Uruchom Mock", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: title, exact: true }),
  ).toBeVisible();
  const flows = await page.request.get("/v1/workflows", { headers });
  const flow = (await flows.json()).find((w: any) => w.brief.title === title);
  expect(flow.provider).toBe("mock");
  const workflowId = flow.id;
  await expect
    .poll(
      () =>
        page.locator('[data-testid="map-link"][data-active="true"]').count(),
      { timeout: 60000 },
    )
    .toBeGreaterThan(0);
  const audit = await (
    await page.request.get("/v1/command-center", { headers })
  ).json();
  const active = await page
    .locator('[data-testid="map-link"][data-active="true"]')
    .evaluateAll((nodes) =>
      nodes.map((n) => [
        n.getAttribute("data-source"),
        n.getAttribute("data-target"),
      ]),
    );
  for (const [source, target] of active)
    expect(
      audit.events.some(
        (e: any) =>
          e.event === "agent.handoff" &&
          e.details.source_agent === source &&
          e.details.target_agent === target,
      ),
    ).toBeTruthy();
  await expect
    .poll(
      async () => {
        const state = await page.request.get(`/v1/workflows/${workflowId}`, {
          headers,
        });
        return (await state.json()).status;
      },
      { timeout: 60000 },
    )
    .toBe("waiting_approval");
  await expect(page.locator(".decision-pair")).toContainText(
    "Mock · symulacja",
  );
  const state = await (
    await page.request.get(`/v1/workflows/${workflowId}`, { headers })
  ).json();
  const approval = page
    .locator(".approval-preview")
    .filter({ hasText: workflowId });
  // The scope is expandable, but its DOM contains the owner-visible workflow identifier.
  // The backend can commit just after the dashboard's five-second approval poll.
  await expect(approval).toHaveCount(1, { timeout: 20000 });
  await approval
    .getByRole("button", { name: "Zatwierdź", exact: true })
    .click();
  await expect
    .poll(
      async () =>
        (
          await (
            await page.request.get(`/v1/workflows/${workflowId}`, { headers })
          ).json()
        ).status,
      { timeout: 60000 },
    )
    .toBe("completed");
  const done = await (
    await page.request.get(`/v1/workflows/${workflowId}`, { headers })
  ).json();
  expect(done.stages).toHaveLength(11);
  expect(
    done.stages.every((s: any) => s.job.result.simulation === true),
  ).toBeTruthy();
  await page.getByTestId("agent-node-product-creator").click();
  await page.getByRole("tab", { name: "Wyniki", exact: true }).click();
  await expect(page.locator(".result-record").first()).toBeVisible();
  await page.getByRole("button", { name: "Zamknij szczegóły agenta" }).click();
  // A separate queued process exercises controls while the worker is safely paused by the API.
  const control = await (
    await page.request.post("/v1/workflows", {
      headers: { ...headers, "Idempotency-Key": crypto.randomUUID() },
      data: {
        title: title + " control",
        niches: ["ui controls"],
        provider: "mock",
        max_cost_usd: "0",
      },
    })
  ).json();
  await page.request.post(`/v1/workflows/${control.id}/control`, {
    headers,
    data: { action: "pause" },
  });
  await page.getByLabel("Wybierz proces").selectOption(control.id);
  const task = await (
    await page.request.post("/v1/agent-jobs", {
      headers: { ...headers, "Idempotency-Key": crypto.randomUUID() },
      data: {
        agent_id: "market-research",
        provider: "mock",
        text: "{}",
        workflow_id: control.id,
        stage: "browser-controls",
        max_cost_usd: "0",
      },
    })
  ).json();
  await page.getByTestId("agent-node-market-research").click();
  const drawer = page.getByRole("dialog", { name: /Szczegóły agenta/ });
  await drawer.getByLabel("Zadanie agenta").selectOption(task.id);
  await expect(drawer.getByText(task.id, { exact: true })).toBeVisible();
  await drawer
    .getByRole("button", { name: "Wstrzymaj zadanie", exact: true })
    .click();
  await drawer
    .getByRole("button", { name: "Wznów zadanie", exact: true })
    .click();
  await drawer
    .getByRole("button", { name: "Zatrzymaj zadanie", exact: true })
    .click();
  await expect
    .poll(
      async () =>
        (
          await (
            await page.request.get(`/v1/jobs/${task.id}`, { headers })
          ).json()
        ).status,
    )
    .toBe("failed");
  await drawer
    .getByRole("button", { name: "Zamknij szczegóły agenta" })
    .click();
  await expect(
    page.getByRole("button", { name: "Wznów proces", exact: false }),
  ).toBeEnabled();
  await page
    .getByRole("button", { name: "Wznów proces", exact: false })
    .click();
  await page
    .getByRole("button", { name: "Wstrzymaj proces", exact: false })
    .click();
  await expect(page.locator(".process-panel .cc-pill").first()).toHaveText(
    /Wstrzymany/,
  );
  await page
    .getByRole("button", { name: "Zatrzymaj proces", exact: false })
    .click();
  await expect(page.locator(".process-panel .cc-pill").first()).toHaveText(
    /Zatrzymany/,
  );
  const system = await (
    await page.request.get("/v1/system", { headers })
  ).json();
  expect(system.paid_calls_enabled).toBe(false);
  expect(system.tokens.input_tokens).toBe(0);
  expect(audit.campaign.products).toBe(0);
  expect(state.gate_approval_id).toBeTruthy();
  const reject = await (
    await page.request.post("/v1/workflows", {
      headers: { ...headers, "Idempotency-Key": crypto.randomUUID() },
      data: {
        title: title + " reject",
        niches: ["ui reject"],
        provider: "mock",
        max_cost_usd: "0",
      },
    })
  ).json();
  await expect
    .poll(
      async () =>
        (
          await (
            await page.request.get(`/v1/workflows/${reject.id}`, { headers })
          ).json()
        ).status,
      { timeout: 60000 },
    )
    .toBe("waiting_approval");
  const rejected = page
    .locator(".approval-preview")
    .filter({ hasText: reject.id });
  await expect(rejected).toHaveCount(1, { timeout: 20000 });
  await rejected.getByRole("button", { name: "Odrzuć", exact: true }).click();
  await expect
    .poll(
      async () =>
        (
          await (
            await page.request.get(`/v1/workflows/${reject.id}`, { headers })
          ).json()
        ).status,
    )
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
    page.getByText("Połączono z backendem", { exact: false }),
  ).toBeVisible();
  await expect(page.locator('[data-active="true"]')).toHaveCount(0);
});
