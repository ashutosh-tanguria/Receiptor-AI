import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "tests",
  workers: 1,
  webServer: process.env.RECEIPTOR_TEST_URL ? undefined : [
    {
      command: `../../scripts/dev-ocr.sh uv --directory ../api run --frozen python -c 'from uvicorn import run; from receiptor.config import ROOT, Settings; from receiptor.main import create_app; run(create_app(Settings(_env_file=None, database_url="sqlite:///" + str(ROOT / ".receiptor/playwright.sqlite3"))), host="127.0.0.1", port=8000, access_log=False)'`,
      url: "http://localhost:8000/ready",
      reuseExistingServer: true,
      timeout: 60_000,
    },
    {
      command: "npm run start -- --hostname 127.0.0.1",
      url: "http://localhost:3000",
      reuseExistingServer: true,
      timeout: 60_000,
    },
  ],
  timeout: 115_000,
  expect: { timeout: 30_000 },
  use: {
    browserName: "chromium",
    launchOptions: { executablePath: process.env.RECEIPTOR_CHROMIUM_EXECUTABLE },
    baseURL: process.env.RECEIPTOR_TEST_URL || "http://localhost:3000",
    trace: "retain-on-failure",
  },
});
