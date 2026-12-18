import { expect, test } from "@playwright/test";

test("the Graph lab draws a force graph of keywords and of cards", async ({ page }) => {
  await page.goto("/decks/1/synergy?view=lab");
  await expect(page.getByText("Experimental", { exact: true })).toBeVisible();
  const figure = page.getByRole("figure", { name: "Synergy force graph" });
  await expect(figure.locator("canvas").first()).toBeVisible({ timeout: 15000 });
  await expect(page.getByText(/with a direction/)).toBeVisible();

  await page.getByRole("button", { name: "Keywords", exact: true }).click();
  await expect(page.getByText(/keywords · \d+ links/)).toBeVisible();

  await page.getByRole("button", { name: "Cards", exact: true }).click();
  await expect(page.getByText(/cards · \d+ links/)).toBeVisible();
  await expect(figure.locator("canvas").first()).toBeVisible({ timeout: 15000 });
});

test("the Graph lab tab fits 375 px without horizontal page scroll", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 800 });
  await page.goto("/decks/1/synergy?view=lab");
  await page.getByRole("figure", { name: "Synergy force graph" }).locator("canvas").first().waitFor({ timeout: 15000 });
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(0);
});
