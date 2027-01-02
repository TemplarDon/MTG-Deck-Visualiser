import { expect, test } from "@playwright/test";

test("deleting a deck from My decks asks first, then removes the row", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Table" }).click();
  const rows = page.locator("table tbody tr");
  await rows.first().waitFor();
  const before = await rows.count();
  const first = page.getByRole("button", { name: /^Delete / }).first();
  const label = await first.getAttribute("aria-label");
  await first.click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await expect(rows).toHaveCount(before);

  await page.getByRole("button", { name: label! }).click();
  const del = page.waitForRequest((r) => r.method() === "DELETE" && /\/api\/v1\/decks\/\d+$/.test(r.url()));
  await page.getByRole("dialog").getByRole("button", { name: "Delete deck" }).click();
  await del;
  await expect(rows).toHaveCount(before - 1);
});

test("deleting from the Deck page returns to My decks", async ({ page }) => {
  await page.goto("/decks/1");
  await page.getByRole("button", { name: /^Delete / }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete deck" }).click();
  await expect(page).toHaveURL(/\/$/);
});
