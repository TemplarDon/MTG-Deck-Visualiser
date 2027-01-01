import Link from "next/link";
import type { ChatMessage } from "@/api/client";
import { Badge, Button } from "@/components/ui";
import { CardText } from "@/components/ui/CardText";
import { cardPicture } from "@/components/ui/cardRegistry";
import type { TrialSide } from "@/components/suggestions/useTrial";
import { blocksOf, foundText, problemText, stepText, type ChatCard } from "./words";
import s from "./chat.module.css";
import { fullCardImage, smallCardImage } from "@/components/ui/cardImage";

/** What the message needs to know about the deck as it is now. */
export type TrialControls = {
  deckId: number;
  has: (side: TrialSide, id: string) => boolean;
  /** Whether the card can go on that side of the trial list now. The deck may have changed since the answer. */
  can: (side: TrialSide, id: string) => boolean;
  toggle: (side: TrialSide, card: { oracle_id: string; name: string }) => void;
};

/** One question with everything that came of it. */
export function Message({ message: m, trial, stopping = false, onAskAgain }: {
  message: ChatMessage;
  trial: TrialControls;
  stopping?: boolean;
  onAskAgain?: () => void;
}) {
  const running = m.status === "queued" || m.status === "running";
  return (
    <article className={s.turn} aria-label={`Question: ${m.question.slice(0, 80)}`}>
      {m.deck_change ? <DeckChange change={m.deck_change} /> : null}
      <p className={s.question}>{m.question}</p>
      {running || m.status === "failed" || m.status === "stopped" ? (
        <ul className={s.live}>
          {m.steps.map((step, i) => {
            const now = running && step.outcome === "running";
            return (
              <li key={i} className={now ? s.now : undefined}>
                <span aria-hidden="true" className={s.mark}>{now ? "●" : step.outcome === "ok" ? "✓" : "–"}</span>
                {stepText(!running && step.outcome === "running" ? { ...step, outcome: "stopped" } : step)}
              </li>
            );
          })}
          {running && (stopping || m.steps.at(-1)?.outcome !== "running") ? (
            <li className={s.now}>
              <span aria-hidden="true" className={s.mark}>●</span>
              {stopping ? "Stopping when this step is done…" : m.status === "queued" ? "Waiting to start…" : "Thinking…"}
            </li>
          ) : null}
        </ul>
      ) : null}
      {m.status === "done" ? <Answer message={m} trial={trial} /> : null}
      {m.status === "failed" || m.status === "stopped" ? (
        <div className={s.notice}>
          <p>{m.status === "stopped" ? "Stopped before there was an answer." : (m.error ?? "Something went wrong.")}</p>
          {onAskAgain ? <Button onClick={onAskAgain}>Ask again</Button> : null}
        </div>
      ) : null}
    </article>
  );
}

function DeckChange({ change }: { change: NonNullable<ChatMessage["deck_change"]> }) {
  const count = (cards: { qty?: number }[]) => cards.reduce((n, c) => n + (c.qty ?? 1), 0);
  const parts = [
    change.added.length ? `${count(change.added)} added` : "",
    change.removed.length ? `${count(change.removed)} removed` : "",
    change.commanders ? "new commander" : "",
  ].filter(Boolean);
  const names = (cards: typeof change.added) => cards.map((c) => ((c.qty ?? 1) > 1 ? `${c.qty} ${c.name}` : c.name)).join(", ");
  const { before, after } = change;
  const moved = [
    before.bracket !== after.bracket ? `Bracket ${before.bracket} to ${after.bracket}` : "",
    before.power !== after.power ? `Power ${before.power.toFixed(1)} to ${after.power.toFixed(1)}` : "",
    before.synergy !== after.synergy ? `Synergy ${before.synergy.toFixed(1)} to ${after.synergy.toFixed(1)}` : "",
  ].filter(Boolean);
  return (
    <details className={s.deckChange}>
      <summary><span>The deck changed here: {parts.join(", ")}</span></summary>
      {change.commanders ? <p>Commander now: {change.commanders.join(" and ") || "none"}</p> : null}
      {change.added.length ? <p>Added: <CardText text={names(change.added)} /></p> : null}
      {change.removed.length ? <p>Removed: <CardText text={names(change.removed)} /></p> : null}
      {moved.length ? <p>{moved.join(" · ")}</p> : null}
    </details>
  );
}

const GROUPS: { role: ChatCard["role"]; title: string }[] = [
  { role: "add", title: "Cards to add" },
  { role: "cut", title: "Cards to cut" },
  { role: "keep", title: "Cards to keep" },
  { role: "mention", title: "Also mentioned" },
];

function Answer({ message: m, trial }: { message: ChatMessage; trial: TrialControls }) {
  return (
    <div className={s.answer}>
      {m.steps.length ? (
        <details className={s.steps}>
          <summary>Looked at {m.steps.length} {m.steps.length === 1 ? "thing" : "things"}</summary>
          <ul>{m.steps.map((step, i) => <li key={i}>{stepText(step)}</li>)}</ul>
        </details>
      ) : null}
      {blocksOf(m.answer ?? "").map((b, i) =>
        b.list ? (
          <ul key={i} className={s.points}>{b.lines.map((line, j) => <li key={j}><CardText text={line} /></li>)}</ul>
        ) : (
          <p key={i}><CardText text={b.lines.join(" ")} /></p>
        ),
      )}
      {GROUPS.map(({ role, title }) => {
        // A card that is only named is already in the text. It is listed when there is something to say about it.
        const cards = m.cards.filter((c) => c.role === role && (role !== "mention" || c.reason || problemText(c)));
        return cards.length ? (
          <section key={role} aria-label={title} className={s.group}>
            <h3 className={s.groupTitle}>{title}</h3>
            <ul className={s.cards}>{cards.map((c) => <CardRow key={c.name} card={c} trial={trial} />)}</ul>
          </section>
        ) : null;
      })}
    </div>
  );
}

function CardRow({ card: c, trial }: { card: ChatCard; trial: TrialControls }) {
  const id = c.oracle_id;
  const problem = problemText(c);
  const found = c.in_deck ? "" : foundText(c);
  const side = c.role === "add" || c.role === "cut" ? c.role : null;
  const picture = smallCardImage(c.image_uris) ?? fullCardImage(c.image_uris) ?? (id ? cardPicture(id)?.url : undefined);
  const on = side !== null && id !== undefined && trial.has(side, id);
  return (
    <li className={s.card}>
      <span className={s.thumb} data-card={id}>
        {picture ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img className="cardback" src={picture} alt="" width={146} height={204} loading="lazy" />
        ) : null}
      </span>
      <div className={s.cardText}>
        <span className={s.cardName}>
          {!id ? c.name : c.in_deck ? (
            <Link href={`/decks/${trial.deckId}/cards/${encodeURIComponent(id)}`} data-card={id}>{c.name}</Link>
          ) : (
            <a href={`https://scryfall.com/search?q=oracleid%3A${id}`} target="_blank" rel="noreferrer" data-card={id}>{c.name}</a>
          )}
          {c.game_changer ? <Badge kind="GC" /> : null}
        </span>
        {c.reason ? <p><CardText text={c.reason} /></p> : null}
        {found ? <p className={s.found}>{found}</p> : null}
        {problem ? <p className={s.problem}>{problem}</p> : null}
      </div>
      {side && id && !c.problem && (on || trial.can(side, id)) ? (
        <button
          type="button"
          className={on ? `${s.try} ${s.tryOn}` : s.try}
          aria-pressed={on}
          aria-label={`${side === "add" ? "Add" : "Cut"} ${c.name} on the trial list`}
          onClick={() => trial.toggle(side, { oracle_id: id, name: c.name })}
        >
          {on ? "✓ On trial" : side === "add" ? "Try adding" : "Try cutting"}
        </button>
      ) : null}
    </li>
  );
}
