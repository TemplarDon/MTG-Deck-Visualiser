import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";

// The mock API (mock/server.mjs) has two saved decks and one pending import.

test("My decks lists every deck with its bracket and power, and the pending import", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "My decks" })).toBeVisible();
  await page.getByRole("button", { name: "Table" }).click();
  await expect(page.getByText("2 Commander decks saved on this computer")).toBeVisible();

  const table = page.getByRole("table", { name: "Saved decks" });

  const korvold = table.getByRole("row").filter({ hasText: "Korvold Land Sacrifice" });
  await expect(korvold.getByText("B4 High-Power")).toBeVisible();
  // Read the expected power from the mock so regenerating mock data doesn't break the test.
  const decks = JSON.parse(readFileSync(join(__dirname, "..", "mock", "data", "decks.json"), "utf8")).decks;
  await expect(korvold.getByText(decks[0].power.toFixed(1), { exact: true })).toBeVisible();
  await expect(korvold.getByText("aim 3 · 1 over")).toBeVisible();
  await expect(korvold.getByRole("link", { name: /Korvold Land Sacrifice/ })).toHaveAttribute("href", "/decks/1");

  const budget = table.getByRole("row").filter({ hasText: "Korvold Budget Build" });
  await expect(budget.getByText("B2 Battlecruiser")).toBeVisible();
  await expect(budget.getByText("matches your aim")).toBeVisible();
  await expect(budget.getByText("4.4", { exact: true })).toBeVisible();

  const pending = table.getByRole("row").filter({ hasText: "Tezzeret Artifacts" });
  await expect(pending.getByText("Pick a commander")).toBeVisible();
  await expect(pending.getByRole("link", { name: /Tezzeret Artifacts/ })).toHaveAttribute("href", "/import?resume=7");
});

test("My decks has no horizontal page scroll at 375 px", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto("/");
  await page.getByRole("button", { name: "Table" }).click();
  await expect(page.getByRole("table", { name: "Saved decks" })).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(0);
});

test("My decks opens on the shelf, one tile per deck, and remembers Table", async ({ page }) => {
  await page.goto("/");
  const shelf = page.getByRole("list", { name: "Saved decks" });
  await expect(shelf.getByRole("listitem")).toHaveCount(3);
  const korvold = shelf.getByRole("listitem").filter({ hasText: "Korvold Land Sacrifice" });
  await expect(korvold.getByText("aim 3 · 1 over")).toBeVisible();
  await expect(korvold.getByRole("link", { name: /Korvold Land Sacrifice/ })).toHaveAttribute("href", "/decks/1");
  await page.getByRole("button", { name: "Table" }).click();
  await page.reload();
  await expect(page.getByRole("table", { name: "Saved decks" })).toBeVisible();
});
