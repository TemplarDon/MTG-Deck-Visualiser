import { expect, test } from "@playwright/test";

// The "i" button beside a keyword explains what it means, what an enabler is and what a payoff is.
test("the keyword info popup explains the keyword, its enablers and its payoffs", async ({ page }) => {
  await page.goto("/decks/1/synergy?view=themes");
  const info = page.getByRole("complementary", { name: "Theme details" }).getByRole("button", { name: /^What .+ means$/ });
  await info.first().hover();
  const popup = page.getByRole("tooltip");
  await expect(popup).toBeVisible();
  await expect(popup.getByText("Enabler", { exact: true })).toBeVisible();
  await expect(popup.getByText("Payoff", { exact: true })).toBeVisible();

  // A click pins it open; Escape closes it.
  await info.first().click();
  await page.mouse.move(5, 5);
  await expect(popup).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(popup).toHaveCount(0);
});

test("keyword tags in the Deck card panel have an info button", async ({ page }) => {
  await page.goto("/decks/1?view=list");
  await page.getByRole("region", { name: "Cards" }).getByRole("button").filter({ hasText: "Synergy" }).first().click();
  const side = page.getByRole("complementary", { name: "Side panel" });
  await expect(side.getByRole("button", { name: /^What .+ means$/ }).first()).toBeVisible();
});
