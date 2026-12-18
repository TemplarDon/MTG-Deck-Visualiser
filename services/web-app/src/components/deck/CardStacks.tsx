import { preconnect } from "react-dom";
import type { AnalysedCard, KeywordDef } from "@/api/client";
import { Badge } from "@/components/ui";
import {
  asideCards,
  deckCards,
  GROUP_MODES,
  groupByKeyword,
  groupByManaValue,
  groupByType,
  qtyOf,
  type GroupMode,
  type StackGroup,
} from "./model";
import { CardTile } from "./CardImages";
import { CARD_SIZES, type CardSize, type DeckView } from "./useDeckView";
import s from "./deck.module.css";

/** Group-by and View controls. They sit in the page header (top right), next to Delete deck. */
export function CardControls({
  cards,
  mode,
  onMode,
  view,
  size,
  onView,
  onSize,
}: {
  mode: GroupMode;
  onMode: (mode: GroupMode) => void;
  view: DeckView;
  size: CardSize;
  onView: (view: DeckView) => void;
  onSize: (size: CardSize) => void;
}) {
  return (
    <div className={s.controls}>
      <div className={s.controlGroup}>
        <span className={s.controlLabel} id="group-label">
          Group by
        </span>
        <div role="group" aria-labelledby="group-label" className={s.segGroup}>
          {GROUP_MODES.map((m) => (
            <button
              key={m.id}
              type="button"
              className={`${s.seg} ${mode === m.id ? s.segOn : ""}`}
              aria-pressed={mode === m.id}
              onClick={() => onMode(m.id)}
            >
              {m.label}
            </button>
          ))}
        </div>
      </div>
      <div className={s.controlGroup}>
        <span className={s.controlLabel} id="view-label">
          View
        </span>
        <div role="group" aria-labelledby="view-label" className={s.segGroup}>
          {(["list", "cards"] as const).map((v) => (
            <button
              key={v}
              type="button"
              className={`${s.seg} ${view === v ? s.segOn : ""}`}
              aria-pressed={view === v}
              onClick={() => onView(v)}
            >
              {v === "list" ? "List" : "Cards"}
            </button>
          ))}
        </div>
        {view === "cards" ? (
          <div role="group" aria-label="Card size" className={s.segGroup}>
            {CARD_SIZES.map((z) => (
              <button
                key={z.id}
                type="button"
                className={`${s.seg} ${s.segSmall} ${size === z.id ? s.segOn : ""}`}
                aria-pressed={size === z.id}
                aria-label={`Card size ${z.label}, ${z.width} pixels wide`}
                onClick={() => onSize(z.id)}
              >
                {z.label}
              </button>
            ))}
          </div>
        ) : null}
      </div>
    </div>
  );
}

/**
 * Stacks of cards that wrap onto new rows (no sideways scrolling).
 */
export function CardStacks({
  cards,
  keywords,
  mode,
  view,
  size,
  selectedId,
  onSelect,
}: {
  cards: AnalysedCard[];
  keywords: KeywordDef[];
  mode: GroupMode;
  view: DeckView;
  size: CardSize;
  selectedId: string | null;
  onSelect: (oracleId: string) => void;
}) {
  // Card images and art thumbnails all come from this host: open the connection early.
  preconnect("https://cards.scryfall.io");
  const cardsView = view === "cards";
  const width = CARD_SIZES.find((z) => z.id === size)?.width ?? 220;
  const counted = deckCards(cards);
  const aside = asideCards(cards);
  const groups =
    mode === "type" ? groupByType(counted) : mode === "mv" ? groupByManaValue(counted) : groupByKeyword(counted, keywords);

  return (
    <section className={s.stacksCol} aria-label="Cards">
      {groups.length === 0 ? (
        <p className={s.empty}>No cards in this view.</p>
      ) : (
        <div
          className={cardsView ? s.stackCol : s.stackRow}
          style={cardsView ? ({ "--card-w": `${width}px` } as React.CSSProperties) : undefined}
        >
          {groups.map((group, gi) => (
            <Stack
              key={group.key}
              group={group}
              cardsView={cardsView}
              first={gi === 0}
              selectedId={selectedId}
              onSelect={onSelect}
            />
          ))}
        </div>
      )}
      {aside.length > 0 ? (
        <div className={s.aside} data-testid="aside-cards">
          <p className={s.asideNote}>Not part of the deck. These cards are left out of every count and score.</p>
          <div
            className={cardsView ? s.stackCol : s.stackRow}
            style={cardsView ? ({ "--card-w": `${width}px` } as React.CSSProperties) : undefined}
          >
            <Stack
              group={{ key: "aside", name: "Maybeboard and sideboard", cards: aside }}
              cardsView={cardsView}
              first={false}
              selectedId={selectedId}
              onSelect={onSelect}
            />
          </div>
        </div>
      ) : null}
    </section>
  );
}

function Stack({
  group,
  cardsView,
  first,
  selectedId,
  onSelect,
}: {
  group: StackGroup;
  cardsView: boolean;
  first: boolean;
  selectedId: string | null;
  onSelect: (oracleId: string) => void;
}) {
  return (
    <div className={cardsView ? s.stackWide : s.stack}>
      <div className={s.stackHead}>
        <h3 className={s.stackName}>{group.name}</h3>
        <span className={s.stackCount}>{qtyOf(group.cards)}</span>
      </div>
      <ul className={cardsView ? s.tileGrid : s.stackList}>
        {group.cards.map((card, i) => (
          <li key={card.oracle_id}>
            {cardsView ? (
              <CardTile
                card={card}
                selected={card.oracle_id === selectedId}
                priority={first && i < 6}
                onSelect={onSelect}
              />
            ) : (
            <CardRow
              card={card}
              selected={card.oracle_id === selectedId}
              onSelect={onSelect}
            />
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

function CardRow({
  card,
  selected,
  onSelect,
}: {
  card: AnalysedCard;
  selected: boolean;
  onSelect: (oracleId: string) => void;
}) {
  const art = card.image_uris?.art_crop ?? card.image_uris?.small;
  return (
    <button
      type="button"
      className={`${s.row} ${selected ? s.rowOn : ""}`}
      aria-pressed={selected}
      data-card={card.oracle_id}
      onClick={() => onSelect(card.oracle_id)}
    >
      {art ? (
        // Scryfall art; lazy so a long stack does not load every image up front.
        // eslint-disable-next-line @next/next/no-img-element
        <img className={`cardback ${s.art}`} src={art} alt={card.name} loading="lazy" width={36} height={50} />
      ) : (
        <span className={s.art} aria-hidden="true" />
      )}
      <span className={s.rowBody}>
        <span className={s.rowTitle}>
          <span className={s.rowName}>{card.name}</span>
          {card.qty > 1 ? <span className={`${s.qty} mono`}>×{card.qty}</span> : null}
          {card.badges.length > 0 ? (
            <span className={s.badges}>
              {card.badges.map((b) => (
                <Badge key={b} kind={b} />
              ))}
            </span>
          ) : null}
        </span>
        <span className={s.rowMeta}>
          <span className={s.rowType}>{card.type_line}</span>
          {card.board === "maybe" ? null : <span className={s.rowScore}>Synergy {card.score}</span>}
        </span>
      </span>
    </button>
  );
}
