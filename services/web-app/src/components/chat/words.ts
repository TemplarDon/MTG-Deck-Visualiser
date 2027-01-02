/** Plain words for the chat: what the AI looked up, how it found a card, what is wrong with one, and questions to start with. */
import type { ChatMessage, DeckDetail, Suggestions } from "@/api/client";

type Step = ChatMessage["steps"][number];
export type ChatCard = ChatMessage["cards"][number];

const text = (v: unknown) => (typeof v === "string" ? v.replaceAll("_", " ") : "");
const names = (v: unknown) => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : []);
const joined = (v: unknown) => {
  const list = names(v);
  return list.length > 2 ? `${list.slice(0, -1).join(", ")} and ${list.at(-1)}` : list.join(" and ");
};
const some = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

/** "1 card to add and 2 cards to cut" */
export function countText(add: number, cut: number): string {
  return [add ? `${some(add, "card")} to add` : "", cut ? `${some(cut, "card")} to cut` : ""].filter(Boolean).join(" and ");
}

const REPORTS: Record<string, string> = {
  bracket: "the bracket rules", power: "the power score", synergy: "the synergy scores", themes: "the themes", health: "the health checks",
  mana: "the mana", combos: "the combos", ai_summary: "the AI summary",
};

const tags = (v: unknown) => (names(v).length ? `${names(v).length === 1 ? "tag" : "tags"} ${names(v).join(", ")}` : "");

/** The filters of a search in words, e.g. "like Memory Plunder, tag copy-ability, mana value up to 3". The AI wrote
 * them, except like_card and the tags a find_cards card holds, which the gateway records. */
export function filtersText(i: Record<string, unknown>): string {
  const num = (v: unknown) => (typeof v === "number" ? v : undefined);
  const [low, high] = [num(i.min_mana_value), num(i.max_mana_value)];
  const mana = low !== undefined && high !== undefined ? (low === high ? `mana value ${low}` : `mana value ${low} to ${high}`)
    : high !== undefined ? `mana value up to ${high}` : low !== undefined ? `mana value ${low} or more` : "";
  const words = text(i.words) ? `“${text(i.words)}”` : "";
  const like = typeof i.like_card === "string" && i.like_card ? `like ${i.like_card}` : "";
  return [like, tags(i.oracle_tags), text(i.job), text(i.theme), text(i.card_type), words, mana, i.most_played_first === true ? "most played first" : ""]
    .filter(Boolean).join(", ");
}

/** What a lookup was for, as [while it runs, once it is done]. The inputs were written by the AI, so any can be missing. */
function wording({ tool, inputs: i }: Step): [string, string] {
  const kind = [i.job, i.theme, i.card_type].map(text).filter(Boolean).join(", ");
  switch (tool) {
    case "search_cards": {
      const what = filtersText(i) || "cards";
      return [`Searching for cards: ${what}`, `Searched for cards: ${what}`];
    }
    case "find_cards": {
      const rest = filtersText({ ...i, words: undefined, oracle_tags: i.tags });
      const what = text(i.about) ? `that ${text(i.about)}${rest ? `, ${rest}` : ""}` : rest ? `with ${rest}` : "";
      return [`Looking for cards ${what || "for the deck"}`, `Looked for cards ${what || "for the deck"}`];
    }
    case "find_similar": {
      const rest = filtersText({ ...i, card: undefined });
      const what = `cards like ${text(i.card) || "a card"}${rest ? `, ${rest}` : ""}`;
      return [`Looking for ${what}`, `Looked for ${what}`];
    }
    case "find_tags":
      return [`Looking up card tags for “${text(i.words)}”`, `Looked up card tags for “${text(i.words)}”`];
    case "get_cards":
      return [`Reading ${joined(i.names) || "cards"}`, `Read ${joined(i.names) || "cards"}`];
    case "find_combos":
      return [`Looking for combos with ${joined(i.names)}`, `Looked for combos with ${joined(i.names)}`];
    case "get_deck_cards":
      return [`Going through the deck${kind ? `: ${kind}` : ""}`, `Went through the deck${kind ? `: ${kind}` : ""}`];
    case "get_deck_report": {
      const what = REPORTS[String(i.section)] ?? "the report";
      return [`Reading ${what} of this deck`, `Read ${what} of this deck`];
    }
    case "get_card_role":
      return [`Checking what ${text(i.name) || "a card"} does here`, `Checked what ${text(i.name) || "a card"} does here`];
    case "get_suggestions": {
      const what = i.kind === "cut" ? "cards to cut" : "cards to add";
      return [`Looking at the app's ${what}`, `Looked at the app's ${what}`];
    }
    case "try_changes": {
      const what = countText(names(i.add).length, names(i.cut).length) || "changes";
      return [`Trying ${what}`, `Tried ${what}`];
    }
  }
  return ["Looking something up", "Looked something up"];
}

export function stepText(step: Step): string {
  const [now, done] = wording(step);
  if (step.outcome === "running") return `${now}…`;
  return step.outcome === "ok" ? done : `${done} (no result)`;
}

/** Why a card can't be used as the AI says. "" when nothing is wrong. */
export function problemText(card: ChatCard): string {
  switch (card.problem) {
    case "unknown": return "No card has this name";
    case "not_legal": return "Not legal in Commander";
    case "off_colour": return "Outside the deck's colours";
    case "in_deck": return "Was already in the deck";
    case "not_in_deck": return "Wasn't in the deck";
    case "commander": return "It is the commander";
    case "not_found": return "No search found this card: the AI may have picked it from memory";
  }
  return card.checked ? "" : "Not checked: the AI didn't read this card";
}

/** How a card from outside the deck came into the answer. "" for deck cards and older answers. */
export function foundText(card: ChatCard): string {
  switch (card.found_by) {
    case "question": return "You named it";
    case "search": {
      const what = filtersText(card.search ?? {});
      return what ? `Found by a search: ${what}` : "Found by a search";
    }
    case "suggestions": return "From the app's suggestions";
    case "combos": return "Found in a known combo";
    case "earlier_answer": return "From an earlier answer here";
  }
  return "";
}

/** Written by code from what the app knows about the deck. Showing them asks the AI nothing. */
export function starterQuestions(deck: DeckDetail, suggestions: Suggestions | undefined): string[] {
  const { stats, bracket } = deck.analysis;
  const target = deck.intent.target_bracket;
  const open = 100 - stats.total_cards;
  const out: string[] = [];
  if (open > 0) out.push(`This deck has ${some(open, "open slot")}. What should I add first?`);
  if (target != null && bracket.estimate > target) out.push(`How do I get this deck to Bracket ${target}?`);
  const gap = suggestions?.gaps[0]?.title.match(/^Add more (.+)$/)?.[1];
  if (gap) out.push(`What are the best ${gap} for this deck?`);
  if (open <= 0) out.push("Which cards do the least here?");
  out.push("How does this deck win?");
  return out.slice(0, 4);
}

export type Block = { list: boolean; lines: string[] };

/** The AI writes plain paragraphs and "- " lists only. */
export function blocksOf(answer: string): Block[] {
  const blocks: Block[] = [];
  let open = false; // whether the next line continues the block before
  for (const raw of answer.split("\n")) {
    const line = raw.trim();
    if (!line) {
      open = false;
      continue;
    }
    const list = line.startsWith("- ");
    const words = list ? line.slice(2) : line;
    const last = blocks.at(-1);
    if (last?.list === list && (open || list)) last.lines.push(words);
    else blocks.push({ list, lines: [words] });
    open = true;
  }
  return blocks;
}

/** "Today", "Yesterday" or "5 days ago", by the reader's own calendar. */
export function dayText(iso: string, now = new Date()): string {
  const start = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((start(now) - start(new Date(iso))) / 86_400_000);
  return days <= 0 ? "Today" : days === 1 ? "Yesterday" : `${days} days ago`;
}
