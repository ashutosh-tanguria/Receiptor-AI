import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "tests",
  workers: 1,
  timeout: 115_000,
  expect: { timeout: 30_000 },
  use: {
    browserName: "chromium",
    launchOptions: { executablePath: process.env.RECEIPTOR_CHROMIUM_EXECUTABLE },
    baseURL: process.env.RECEIPTOR_TEST_URL || "http://localhost:3000",
    trace: "retain-on-failure",
  },
});
