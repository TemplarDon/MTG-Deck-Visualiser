import { defineConfig } from "@playwright/test";

// End-to-end checks against the real stack (docker compose up -d), on http://127.0.0.1:3000.
// Needs internet for the Archidekt fetch. Run: pnpm exec playwright test -c playwright.live.config.ts
export default defineConfig({
  testDir: "./tests-live",
  timeout: 60_000,
  retries: 0,
  workers: 1,
  use: { baseURL: "http://127.0.0.1:3000", trace: "off" },
});
