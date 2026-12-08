import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./tests/lifecycle",
  timeout: 240_000,
  expect: { timeout: 20_000 },
  workers: 1,
  retries: 0,
  use: {
    ...devices["Desktop Chrome"],
    channel: "chromium",
    actionTimeout: 30_000,
    navigationTimeout: 60_000,
    baseURL: process.env.CLOUDVAULT_TEST_URL || "http://127.0.0.1:3101",
    trace: "off",
  },
});
