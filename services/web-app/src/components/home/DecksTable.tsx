"use client";
/** The saved decks table: one row per deck, then one row per pending import. */
import Link from "next/link";
import type { DeckSummary, PendingImport } from "@/api/client";
import { BracketChip, ManaPips } from "@/components/ui";
import { openedText, sourceFromUrl, sourceLabel } from "./format";
import s from "./home.module.css";
import { DeleteDeckButton } from "@/components/ui/DeleteDeckButton";
import { registerCards } from "@/components/ui/cardRegistry";
import { CardText } from "@/components/ui/CardText";

/** Commander names joined with " & ", e.g. "Tymna & Kraum". */
function commanderNames(deck: DeckSummary): string {
  return deck.commanders.map((c) => c.name).join(" & ");
}

/** The note beside the bracket chip: "aim 3 · 1 over", "matches your aim", or nothing. */
function bracketNote(deck: DeckSummary): { text: string; warn: boolean } | null {
  if (deck.bracket == null || deck.target_bracket == null) return null;
  const over = deck.over_by ?? 0;
  if (over > 0) return { text: `aim ${deck.target_bracket} · ${over} over`, warn: true };
  return { text: "matches your aim", warn: false };
}

function DeckRow({ deck, onDeleted }: { deck: DeckSummary; onDeleted: (id: number) => void }) {
  registerCards(deck.commanders);
  const note = bracketNote(deck);
  return (
    <tr>
      <th scope="row" className={s.rowHead}>
        <Link href={`/decks/${deck.id}`} className={s.nameLink}>
          <span className={s.deckName}>{deck.name}</span>
          <span className={s.deckMeta}>
            <CardText text={commanderNames(deck)} /> · {openedText(deck)}
          </span>
        </Link>
      </th>
      <td>
        <ManaPips colors={deck.color_identity} />
      </td>
      <td>
        <span className={s.bracketCell}>
          <BracketChip bracket={deck.bracket} />
          {note ? <span className={note.warn ? s.warnText : s.okText}>{note.text}</span> : null}
        </span>
      </td>
      <td>
        {deck.power != null ? (
          <>
            <span className={s.power}>{deck.power.toFixed(1)}</span>
            <span className={s.powerScale}> / 10</span>
          </>
        ) : (
          <span className={s.none}>n/a</span>
        )}
      </td>
      <td className={s.source}>{sourceLabel(deck.source_site)}</td>
      <td className={s.actionsCell}>
        <DeleteDeckButton deckId={deck.id} deckName={deck.name} onDeleted={() => onDeleted(deck.id)} compact />
      </td>
    </tr>
  );
}

function PendingRow({ pending, onRemoved }: { pending: PendingImport; onRemoved: (id: number) => void }) {
  const commanders = pending.commander_names ?? [];
  const meta = commanders.length ? `${commanders.join(" & ")} · import not finished` : "import not finished";
  return (
    <tr>
      <th scope="row" className={s.rowHead}>
        <Link href={`/import?resume=${pending.id}`} className={s.nameLink}>
          <span className={s.deckName}>{pending.deck_name || pending.url || "Text list"}</span>
          <span className={s.deckMeta}>{meta}</span>
        </Link>
      </th>
      <td className={s.none}>—</td>
      <td>
        <span className={s.bracketCell}>
          <BracketChip bracket={null} />
          {pending.reason ? <span className={s.warnText}>{pending.reason}</span> : null}
          <Link href={`/import?resume=${pending.id}`} className={s.finishLink}>
            Finish import →
          </Link>
        </span>
      </td>
      <td className={s.none}>n/a</td>
      <td className={s.source}>{sourceFromUrl(pending.url)}</td>
      <td className={s.actionsCell}>
        <DeleteDeckButton
          deckId={pending.id}
          deckName={pending.deck_name || pending.url || "Text list"}
          onDeleted={() => onRemoved(pending.id)}
          kind="import"
          compact
        />
      </td>
    </tr>
  );
}

/** Table with the column headers from the mockup. Wide enough to scroll inside its own box. */
export function DecksTable({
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
    <table className={s.table} aria-label="Saved decks">
      <thead>
        <tr>
          <th scope="col" style={{ width: "34%" }}>Deck</th>
          <th scope="col" style={{ width: "14%" }}>Colours</th>
          <th scope="col" style={{ width: "18%" }}>Bracket</th>
          <th scope="col" style={{ width: "12%" }}>Power</th>
          <th scope="col" style={{ width: "12%" }}>Source</th>
          <th scope="col" style={{ width: "10%" }}>Actions</th>
        </tr>
      </thead>
      <tbody>
        {decks.map((d) => (
          <DeckRow key={d.id} deck={d} onDeleted={onDeleted} />
        ))}
        {pending.map((p) => (
          <PendingRow key={`pending-${p.id}`} pending={p} onRemoved={onImportRemoved} />
        ))}
      </tbody>
    </table>
  );
}
