import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";

// The mock answers with the first two cards of each list in this file.
type Card = { oracle_id: string; name: string };
const data: { gaps: { cards: Card[] }[]; cuts: Card[] } = JSON.parse(readFileSync(path.join(__dirname, "../mock/data/suggestions.json"), "utf8"));
const [add1, add2] = data.gaps.flatMap((g) => g.cards);
const [cut1] = data.cuts;

const CHATS = "http://127.0.0.1:8100/api/v1/decks/1/chats";
const box = (page: Page) => page.getByRole("textbox", { name: "Message" });
const messages = (page: Page) => page.getByRole("group", { name: "Messages" });
const side = (page: Page) => page.getByRole("complementary", { name: "What if" });
const list = (page: Page) => page.getByRole("navigation", { name: "Conversations" });
const DONE = { timeout: 10_000 };

async function ask(page: Page, question: string) {
  await box(page).fill(question);
  await page.getByRole("button", { name: "Send" }).click();
  await expect(messages(page).getByText(question, { exact: true })).toBeVisible();
}

/** Changes the conversation the page gets, on top of what the mock has. */
async function change(page: Page, edit: (chat: { memory?: unknown; messages: Record<string, unknown>[] }) => void) {
  await page.route(/\/chats\/\d+$/, async (r) => {
    if (r.request().method() !== "GET") return r.fallback();
    const response = await r.fetch();
    const chat = await response.json();
    edit(chat);
    await r.fulfill({ response, json: chat });
  });
  await page.reload();
}

test.beforeEach(async ({ page, request }) => {
  // The deck page asks for about 100 pictures, and the next tab's code waits behind them when Scryfall is slow.
  await page.route(/scryfall\.io/, (r) => r.abort());
  for (const c of (await (await request.get(CHATS)).json()).chats) await request.delete(`${CHATS}/${c.id}`);
  await page.goto("/decks/1");
  await page.getByRole("navigation", { name: "This deck" }).getByRole("link", { name: "Chat" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Chat" })).toBeAttached();
});

test("opening the tab asks the AI nothing, and a starter question only fills the box", async ({ page }) => {
  const sent: string[] = [];
  page.on("request", (r) => { if (r.method() === "POST") sent.push(r.url()); });
  const starters = messages(page).getByRole("list", { name: "Questions to start with" }).getByRole("button");
  await expect(starters.first()).toBeVisible();
  const question = (await starters.first().textContent())!;
  await starters.first().click();
  await expect(box(page)).toHaveValue(question);
  await expect(box(page)).toBeFocused();
  await expect(page.getByText(/\d+ of 30 messages left today, shared by everyone/)).toBeVisible();
  expect(sent).toEqual([]);
});

test("steps show while it works, then the answer with separate lists of cards", async ({ page }) => {
  await box(page).fill("What should I change?");
  await box(page).press("Enter");
  await expect(messages(page)).toContainText("Looking at the app's cards to add…");
  await expect(page.getByRole("button", { name: "Stop", exact: true })).toBeVisible();
  await expect(messages(page)).toContainText("Trying 2 cards to add and 2 cards to cut…");
  const toAdd = messages(page).getByRole("region", { name: "Cards to add" });
  const toCut = messages(page).getByRole("region", { name: "Cards to cut" });
  await expect(toAdd.getByRole("listitem")).toHaveCount(2, DONE);
  await expect(toAdd).toContainText(add1.name);
  await expect(toCut).toContainText(cut1.name);
  await expect(toAdd).not.toContainText(cut1.name);
  await expect(messages(page)).toContainText("Looked at 2 things");
  await expect(messages(page).getByRole("listitem").filter({ hasText: "It is cheap to cast" })).toBeVisible();
  await expect(box(page)).toHaveValue("");
  await expect(list(page).getByRole("button", { name: /What should I change\?/ })).toHaveAttribute("aria-current", "true");
  await expect(side(page).getByRole("row", { name: /^Cards \d/ })).toHaveText(/Cards100100/);
});

test("leaving in the middle loses nothing", async ({ page }) => {
  await ask(page, "Will this survive?");
  await page.getByRole("navigation", { name: "This deck" }).getByRole("link", { name: "Synergy" }).click();
  await expect(page).toHaveURL(/synergy/);
  await page.goto("/decks/1/chat");
  await expect(messages(page).getByText("Will this survive?")).toBeVisible();
  await expect(messages(page)).toContainText("The deck wants more support", DONE);
});

test("recommended cards go on the same trial list as on Suggestions, and along with the next question", async ({ page }) => {
  await ask(page, "What to add?");
  await messages(page).getByRole("button", { name: `Add ${add2.name} on the trial list` }).click(DONE);
  await expect(page.getByText(/Your trial list \(1 card to add\) goes along/)).toBeVisible();
  await side(page).getByRole("button", { name: "Add to my trial list" }).click();
  await expect(side(page).getByRole("button", { name: "✓ On your trial list" })).toBeDisabled();
  const sent = page.waitForRequest((r) => r.method() === "POST" && r.url().endsWith("/messages"));
  await ask(page, "And now?");
  const body = (await sent).postDataJSON();
  expect(body.trial_add).toEqual([add2.oracle_id, add1.oracle_id]);
  expect(body.trial_cut).toEqual(data.cuts.slice(0, 2).map((c) => c.oracle_id));
  await side(page).getByRole("link", { name: "See the trial list" }).click();
  const trial = page.getByRole("complementary", { name: "Trial list" });
  await expect(trial).toContainText("Add (2)");
  await expect(trial).toContainText("Cut (2)");
});

test("a question can be stopped and asked again", async ({ page }) => {
  await ask(page, "Stop this");
  await expect(messages(page)).toContainText("Looking at the app's cards to add…");
  await page.getByRole("button", { name: "Stop", exact: true }).click();
  await expect(page.getByRole("button", { name: "Stopping…" })).toBeDisabled();
  await expect(messages(page)).toContainText("Stopping when this step is done…");
  await expect(messages(page)).toContainText("Stopped before there was an answer.");
  await messages(page).getByRole("button", { name: "Ask again" }).click();
  await expect(messages(page).getByText("Stop this", { exact: true })).toHaveCount(2);
  await expect(messages(page)).toContainText("The deck wants more support", DONE);
});

test("no answer: it says why and the question can be asked again", async ({ page }) => {
  await ask(page, "Please fail");
  await expect(messages(page)).toContainText("The AI did not answer. Try again.", DONE);
  await expect(messages(page).getByRole("button", { name: "Ask again" })).toBeEnabled();
});

test("a refused question stays in the box", async ({ page }) => {
  await box(page).fill("Over the limit");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.locator("form").getByRole("alert")).toContainText("Today's messages are used up.");
  await expect(box(page)).toHaveValue("Over the limit");
});

test("conversations are kept apart, and one can be deleted after a confirmation", async ({ page }) => {
  await ask(page, "First talk");
  // While it is answered, a new conversation has to wait.
  await list(page).getByRole("button", { name: "New conversation" }).click();
  await box(page).fill("Second talk");
  await expect(page.getByText("Another conversation on this deck is being answered.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Send" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Send" })).toBeEnabled({ timeout: 15_000 });
  await page.getByRole("button", { name: "Send" }).click();
  await expect(messages(page).getByText("Second talk")).toBeVisible();
  await expect(messages(page)).toContainText("The deck wants more support", DONE);
  await expect(messages(page)).not.toContainText("First talk");

  await page.getByRole("button", { name: "Delete conversation" }).click();
  const dialog = page.getByRole("dialog", { name: "Delete this conversation?" });
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await expect(messages(page)).toContainText("Second talk");
  await page.getByRole("button", { name: "Delete conversation" }).click();
  await dialog.getByRole("button", { name: "Delete", exact: true }).click();
  await expect(messages(page)).toContainText("First talk");
  await expect(list(page)).not.toContainText("Second talk");
});

test("a changed deck is marked where it happened, and old changes are not compared", async ({ page }) => {
  await ask(page, "Before the import");
  await expect(messages(page)).toContainText("The deck wants more support", DONE);
  const figures = { cards: 100, bracket: 4, power: 7, synergy: 50 };
  await change(page, ({ messages: [m] }) => {
    m.deck_version_id = 999;
    m.deck_change = { added: [{ oracle_id: "x", name: "Forest", qty: 2 }], removed: [add1], before: figures, after: { ...figures, bracket: 3 } };
  });
  await messages(page).getByText("The deck changed here: 2 added, 1 removed").click();
  await expect(messages(page)).toContainText("Added: 2 Forest");
  await expect(messages(page)).toContainText("Bracket 4 to 3");
  await expect(messages(page)).toContainText("The deck has changed since this answer.");
  await expect(side(page)).toContainText("tried on the old list");
  await expect(side(page).getByRole("table")).toHaveCount(0);
});

test("a card that is wrong or unread is marked and can't go on the trial list", async ({ page }) => {
  await ask(page, "Odd cards");
  await expect(messages(page)).toContainText("The deck wants more support", DONE);
  await change(page, ({ messages: [m] }) => {
    m.cards = [
      { name: "Made Up Card", role: "add", reason: "Sounds nice.", in_deck: false, game_changer: false, checked: false, problem: "unknown" },
      { name: add1.name, oracle_id: add1.oracle_id, role: "add", in_deck: false, game_changer: false, checked: false },
      { name: "Only Named", oracle_id: "y", role: "mention", in_deck: false, game_changer: false, checked: true },
    ];
  });
  const toAdd = messages(page).getByRole("region", { name: "Cards to add" });
  await expect(toAdd.getByRole("listitem").first()).toContainText("No card has this name");
  await expect(toAdd.getByRole("listitem").first().getByRole("button")).toHaveCount(0);
  await expect(toAdd.getByRole("listitem").nth(1)).toContainText("Not checked");
  await expect(messages(page).getByRole("region", { name: "Also mentioned" })).toHaveCount(0);
});

test("a long conversation shows what the AI remembers", async ({ page }) => {
  await ask(page, "Long talk");
  await expect(messages(page)).toContainText("The deck wants more support", DONE);
  await expect(side(page)).not.toContainText("What the AI remembers");
  await change(page, (chat) => {
    chat.memory = { goals: [], rules: ["No infinite combos"], decisions: [], open_ideas: [], understanding: [] };
  });
  await side(page).getByText("What the AI remembers").click();
  await expect(side(page).getByRole("region", { name: "Your wishes and limits" })).toContainText("No infinite combos");
  await expect(side(page).getByRole("region", { name: "What you want" })).toHaveCount(0);
});

for (const [name, state] of [
  ["the AI is off", { status: "off", message: "AI is off: set LLM_API_KEY." }],
  ["the messages are used up", { status: "on", message: "Today's messages are used up. They start again at midnight UTC." }],
] as const) {
  test(`when ${name}, conversations can be read but not continued`, async ({ page }) => {
    await ask(page, "Old question");
    await expect(messages(page)).toContainText("The deck wants more support", DONE);
    await page.route("**/decks/1/chats", async (r) => {
      const response = await r.fetch();
      await r.fulfill({ response, json: { ...(await response.json()), ...state, left: 0 } });
    });
    await page.reload();
    await expect(messages(page)).toContainText("Old question");
    await expect(page.locator("form").getByText(state.message)).toBeInViewport();
    await expect(box(page)).toBeDisabled();
    await expect(page.getByRole("button", { name: "Send" })).toBeDisabled();
  });
}

test("a failed load says so and can be tried again", async ({ page }) => {
  await page.route("**/decks/1/chats", (r) => r.fulfill({ status: 503, json: { error: { code: "service_unavailable", message: "The llm service isn't responding." } } }));
  await page.reload();
  await expect(page.locator("main").getByRole("alert")).toContainText("The llm service isn't responding.");
  await page.unroute("**/decks/1/chats");
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(box(page)).toBeEnabled();
});

test("the message box stays in view and only the messages scroll", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 600 });
  await ask(page, "A long answer");
  await expect(messages(page)).toContainText("The deck wants more support", DONE);
  await expect(box(page)).toBeInViewport();
  const [tall, wide] = await page.evaluate(() => [document.documentElement.scrollHeight - window.innerHeight, document.documentElement.scrollWidth - window.innerWidth]);
  expect(tall).toBeLessThanOrEqual(0);
  expect(wide).toBeLessThanOrEqual(0);
  await expect(messages(page).getByText("A long answer")).toBeInViewport();
});

test("cards like a named card and cards by what they do say how they were found", async ({ page }) => {
  await ask(page, "Cards like this one?");
  const toAdd = messages(page).getByRole("region", { name: "Cards to add" });
  await expect(toAdd.getByRole("listitem").first()).toContainText(`Found by a search: like ${cut1.name}, mana value up to 3`, DONE);
  await expect(toAdd.getByRole("listitem").nth(1)).toContainText("Found by a search: tags theft-cast, tutor-from-opponent");
  await expect(toAdd.getByRole("listitem").nth(2)).toContainText("Found by a search: “cast card opponent”");
  await messages(page).getByText("Looked at 3 things").click();
  const steps = messages(page).getByRole("listitem");
  await expect(steps.filter({ hasText: `Looked for cards like ${cut1.name}, mana value up to 3` })).toHaveCount(1);
  await expect(steps.filter({ hasText: "Looked for cards that cast cards from opponents" })).toHaveCount(1);
  await expect(steps.filter({ hasText: "Looked for cards with tags theft-cast, tutor-from-opponent" })).toHaveCount(1);
});

test("cards from outside the deck say how they were found, and one no search found can't be tried", async ({ page }) => {
  await ask(page, "Search for ramp");
  const toAdd = messages(page).getByRole("region", { name: "Cards to add" });
  await expect(toAdd.getByRole("listitem").first()).toContainText("Found by a search: tag ramp, mana value up to 3", DONE);
  await expect(toAdd.getByRole("listitem").nth(1)).toContainText("You named it");
  const toCut = messages(page).getByRole("region", { name: "Cards to cut" });
  await expect(toCut).not.toContainText("Found");
  const recalled = toAdd.getByRole("listitem").nth(2);
  await expect(recalled).toContainText("No search found this card");
  await expect(recalled).not.toContainText("Found");
  await expect(recalled.getByRole("button")).toHaveCount(0);
  await expect(toAdd.getByRole("listitem").first().getByRole("button", { name: /^Add .* on the trial list$/ })).toBeVisible();
});
