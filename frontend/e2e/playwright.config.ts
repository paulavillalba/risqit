import { defineConfig, devices } from "@playwright/test";

// End-to-end suite (increment 7.5, P13): Chromium, Firefox and Microsoft Edge against the real
// stack (risqit-e2e Compose project, throwaway database). Serial: the live simulation is one at a
// time and the tests share the database.
export default defineConfig({
  testDir: "./tests",
  timeout: 90_000,
  expect: { timeout: 15_000 },
  workers: 1,
  fullyParallel: false,
  retries: 0,
  reporter: [["list"], ["html", { outputFolder: "report", open: "never" }]],
  use: {
    baseURL: process.env.BASE_URL ?? "https://localhost",
    ignoreHTTPSErrors: true, // self-signed certificate (documented limitation)
    locale: "es-AR",
    timezoneId: "America/Argentina/Buenos_Aires",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    { name: "setup", testMatch: /global\.setup\.ts/ },
    { name: "chromium", use: { ...devices["Desktop Chrome"] }, dependencies: ["setup"] },
    { name: "firefox", use: { ...devices["Desktop Firefox"] }, dependencies: ["setup"] },
    { name: "edge", use: { ...devices["Desktop Edge"], channel: "msedge" }, dependencies: ["setup"] },
  ],
});
