import { expect, test } from "@playwright/test";

// A keyword the AI proposed (ai_generated in the deck's analysis) carries an "AI" tag with the accessible text
// "AI-generated keyword". Curated keywords do not.
test("an AI-proposed keyword shows the AI tag on the Balance tab", async ({ page }) => {
  await page.goto("/decks/1/synergy");
  const row = page.getByRole("button", { name: /^Creatures dying/ });
  await expect(row.getByText("AI-generated keyword", { exact: true })).toBeAttached();
  await expect(row.getByTitle("AI-generated keyword")).toBeVisible();
});

test("an AI-proposed keyword shows the AI tag in the keyword info popup", async ({ page }) => {
  await page.goto("/decks/1/synergy?kw=dies_trigger");
  const info = page.getByRole("button", { name: "What Death trigger means" });
  await info.first().hover();
  const popup = page.getByRole("tooltip");
  await expect(popup).toBeVisible();
  await expect(popup.getByTitle("AI-generated keyword")).toHaveCount(1);
});
