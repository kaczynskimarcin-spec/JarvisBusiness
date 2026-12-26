import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./tests",
  timeout: 60000,
  workers: 1, // Mutating scenarios share one real queue and must not race each other.
  use: {
    baseURL: process.env.JARVIS_E2E_URL || "http://127.0.0.1:8100",
    actionTimeout: 15000, // Report the blocked step instead of the whole-test timeout.
    trace: "retain-on-failure",
  },
  reporter: "list",
  projects: [
    {
      name: "desktop",
      use: { browserName: "chromium", viewport: { width: 1440, height: 1000 } },
    },
    {
      name: "mobile",
      use: {
        browserName: "chromium",
        viewport: { width: 390, height: 844 },
        isMobile: true,
      },
    },
  ],
});
