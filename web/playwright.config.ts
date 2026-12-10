import { defineConfig } from "@playwright/test";

// E2E tests run against `next dev` on port 3100, with the mock API (mock/server.mjs) on port 8100.
// Run: pnpm test:e2e [file]
export default defineConfig({
  testDir: "./tests",
  timeout: 30_000,
  retries: 0,
  workers: 1,
  use: { baseURL: "http://127.0.0.1:3100", trace: "off" },
  webServer: [
    {
      command: "node mock/server.mjs",
      url: "http://127.0.0.1:8100/api/v1/health",
      env: { MOCK_PORT: "8100" },
      reuseExistingServer: false,
    },
    {
      command: "pnpm exec next dev -p 3100",
      url: "http://127.0.0.1:3100",
      env: { API_URL: "http://127.0.0.1:8100" },
      reuseExistingServer: false,
      timeout: 120_000,
    },
  ],
});
