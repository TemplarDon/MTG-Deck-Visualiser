"use client";
/**
 * The shelf (canvas v6 My decks board): one tile per deck, the commander's painting on top and the deck's verdicts
 * under it, each tile in its own deck tint. Pending imports come after the decks, as tiles that finish the import.
 */
import Link from "next/link";
import type { CSSProperties } from "react";
import type { DeckSummary, PendingImport } from "@/api/client";
import { BracketChip, ManaPips } from "@/components/ui";
import { DeleteDeckButton } from "@/components/ui/DeleteDeckButton";
import { registerCards } from "@/components/ui/cardRegistry";
import { CardText } from "@/components/ui/CardText";
import { artImage } from "@/components/ui/cardImage";
import { deckTint } from "@/components/ui/deckTint";
import { bracketNote, commanderNames } from "./DecksTable";
import { openedText } from "./format";
import s from "./home.module.css";

function DeckTile({ deck, onDeleted }: { deck: DeckSummary; onDeleted: (id: number) => void }) {
  registerCards(deck.commanders);
  const note = bracketNote(deck);
  const art = deck.commanders.map((c) => artImage(c.image_uris)).find(Boolean);
  return (
    <li className={s.tile} style={{ "--tile-tint": deckTint(deck.color_identity) } as CSSProperties}>
      <Link href={`/decks/${deck.id}`} className={s.tileLink}>
        {art ? (
          // Plain img on purpose: Scryfall URLs are used as-is.
          // eslint-disable-next-line @next/next/no-img-element
          <img className={s.tileArt} src={art} alt="" loading="lazy" decoding="async" />
        ) : (
          <span className={s.tileArt} aria-hidden="true" />
        )}
        <span className={s.tileBody}>
          <span className={s.deckName}>{deck.name}</span>
          <span className={s.deckMeta}>
            <CardText text={commanderNames(deck)} /> · {openedText(deck)}
          </span>
        </span>
      </Link>
      <div className={s.tileFacts}>
        <span className={s.tileVerdict}>
          <span className={s.bracketCell}>
            <BracketChip bracket={deck.bracket} />
            {note ? <span className={note.warn ? s.warnText : s.okText}>{note.text}</span> : null}
          </span>
          <ManaPips colors={deck.color_identity} />
        </span>
        <span className={s.tilePower}>
          {deck.power != null ? (
            <>
              <span className={s.power}>{deck.power.toFixed(1)}</span>
              <span className={s.powerScale}>/10</span>
              <span className={s.tileMeter} aria-hidden="true">
                <span style={{ width: `${Math.max(0, Math.min(10, deck.power)) * 10}%` }} />
              </span>
            </>
          ) : (
            <span className={s.none}>Power n/a</span>
          )}
          <DeleteDeckButton deckId={deck.id} deckName={deck.name} onDeleted={() => onDeleted(deck.id)} compact />
        </span>
      </div>
    </li>
  );
}

function PendingTile({ pending, onRemoved }: { pending: PendingImport; onRemoved: (id: number) => void }) {
  const name = pending.deck_name || pending.url || "Text list";
  const commanders = pending.commander_names ?? [];
  return (
    <li className={`${s.tile} ${s.tilePending}`}>
      <Link href={`/import?resume=${pending.id}`} className={s.tileLink}>
        <span className={s.tileArt} aria-hidden="true" />
        <span className={s.tileBody}>
          <span className={s.deckName}>{name}</span>
          <span className={s.deckMeta}>{commanders.length ? `${commanders.join(" & ")} · ` : ""}import not finished</span>
        </span>
      </Link>
      <div className={s.tileFacts}>
        <span className={s.bracketCell}>
          {pending.reason ? <span className={s.warnText}>{pending.reason}</span> : null}
          <Link href={`/import?resume=${pending.id}`} className={s.finishLink}>
            Finish import →
          </Link>
        </span>
        <DeleteDeckButton deckId={pending.id} deckName={name} onDeleted={() => onRemoved(pending.id)} kind="import" compact />
      </div>
    </li>
  );
}

export function DeckShelf({
  decks,
  pending,
  onDeleted,
  onImportRemoved,
}: {
  decks: DeckSummary[];
  pending: PendingImport[];
  onDeleted: (id: number) => void;
  onImportRemoved: (id: number) => void;
}) {
  return (
    <ul className={s.shelf} aria-label="Saved decks">
      {decks.map((d) => (
        <DeckTile key={d.id} deck={d} onDeleted={onDeleted} />
      ))}
      {pending.map((p) => (
        <PendingTile key={`pending-${p.id}`} pending={p} onRemoved={onImportRemoved} />
      ))}
    </ul>
  );
}
