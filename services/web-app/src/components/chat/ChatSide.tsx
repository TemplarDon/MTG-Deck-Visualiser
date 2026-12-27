"use client";
/** Right of the messages: the changes the AI tried last, and what it remembers of a long conversation. */
import Link from "next/link";
import type { Chat, ChatMessage } from "@/api/client";
import { Button } from "@/components/ui";
import { Measures } from "@/components/suggestions/Measures";
import type { useTrial } from "@/components/suggestions/useTrial";
import type { TrialControls } from "./Message";
import s from "./chat.module.css";

type Named = NonNullable<ChatMessage["changes"]>["add"];

/** Each card once, with its number of copies. */
function counted(cards: Named) {
  const out = new Map<string, { oracle_id: string; name: string; copies: number }>();
  for (const c of cards) out.set(c.oracle_id, { ...c, copies: (out.get(c.oracle_id)?.copies ?? 0) + 1 });
  return [...out.values()];
}

export function ChatSide({ chat, versionId, trial, state }: {
  chat: Chat | null;
  versionId: number;
  trial: TrialControls;
  state: ReturnType<typeof useTrial>;
}) {
  const tried = chat?.messages.findLast((m) => m.changes);
  const current = tried?.deck_version_id === versionId ? tried.changes : undefined;
  return (
    <aside className={s.side} aria-label="What if">
      <h2 className={s.sideTitle}>What if</h2>
      {current ? (
        <WhatIf changes={current} trial={trial} state={state} />
      ) : (
        <p className={s.hint}>
          {tried
            ? "The last changes were tried on the old list. Ask again to compare with the new one."
            : "When the AI tries changes on a copy of the deck, the before and after shows here."}
        </p>
      )}
      {chat?.memory ? <Remembered memory={chat.memory} /> : null}
    </aside>
  );
}

function WhatIf({ changes, trial, state }: { changes: NonNullable<ChatMessage["changes"]>; trial: TrialControls; state: ReturnType<typeof useTrial> }) {
  const lists = { add: counted(changes.add), cut: counted(changes.cut) };
  const free = (side: "add" | "cut") => lists[side].filter((c) => !trial.has(side, c.oracle_id) && trial.can(side, c.oracle_id));
  const missing = { add: free("add"), cut: free("cut") };
  const done = missing.add.length + missing.cut.length === 0;
  const copies = [...lists.add, ...lists.cut].some((c) => c.copies > 1);
  return (
    <>
      <p className={s.hint}>
        Tried on a copy of the deck.{changes.matches_answer ? "" : " The answer recommends a slightly different set of cards."}
      </p>
      {(["add", "cut"] as const).map((side) =>
        lists[side].length ? (
          <section key={side} aria-label={side === "add" ? "Tried adding" : "Tried cutting"}>
            <h3 className={s.groupTitle}>{side === "add" ? "Add" : "Cut"} ({changes[side].length})</h3>
            <ul className={s.triedList}>
              {lists[side].map((c) => (
                <li key={c.oracle_id}><span data-card={c.oracle_id}>{c.copies > 1 ? `${c.copies} ${c.name}` : c.name}</span></li>
              ))}
            </ul>
          </section>
        ) : null,
      )}
      <Measures before={changes.before} after={changes.after} />
      <Button variant="primary" disabled={done} onClick={() => state.addAll(missing)}>
        {done ? "✓ On your trial list" : "Add to my trial list"}
      </Button>
      <p className={s.hint}>
        Your saved deck is not changed.{copies ? " The trial list holds one copy of each card." : ""}{" "}
        <Link href={`/decks/${trial.deckId}/suggestions`}>See the trial list</Link>
      </p>
    </>
  );
}

const TITLES = [
  ["goals", "What you want"],
  ["rules", "Your wishes and limits"],
  ["decisions", "Decided"],
  ["open_ideas", "Not settled"],
  ["understanding", "About the deck"],
] as const;

function Remembered({ memory }: { memory: NonNullable<Chat["memory"]> }) {
  return (
    <details className={s.memory}>
      <summary>What the AI remembers</summary>
      <p className={s.hint}>Its notes on your older messages. If something is wrong, say so in the chat.</p>
      {TITLES.map(([key, title]) =>
        memory[key].length ? (
          <section key={key} aria-label={title}>
            <h3 className={s.groupTitle}>{title}</h3>
            <ul className={s.points}>{memory[key].map((line, i) => <li key={i}>{line}</li>)}</ul>
          </section>
        ) : null,
      )}
    </details>
  );
}
