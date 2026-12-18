import type { AnalysedCard, KeywordDef } from "@/api/client";
import { Badge } from "@/components/ui";
import {
  FILTERS,
  GROUP_MODES,
  filterCards,
  groupByKeyword,
  groupByManaValue,
  groupByType,
  matchesFilter,
  qtyOf,
  type CardFilter,
  type GroupMode,
  type StackGroup,
} from "./model";
import s from "./deck.module.css";

/** Show and Group-by controls. They sit in the page header (top right), next to Delete deck. */
export function CardControls({
  cards,
  filter,
  mode,
  onFilter,
  onMode,
}: {
  cards: AnalysedCard[];
  filter: CardFilter;
  mode: GroupMode;
  onFilter: (filter: CardFilter) => void;
  onMode: (mode: GroupMode) => void;
}) {
  const hasMaybe = cards.some((c) => c.board === "maybe");
  return (
    <div className={s.controls}>
      <div className={s.controlGroup}>
        <span className={s.controlLabel} id="show-label">
          Show
        </span>
        <div role="group" aria-labelledby="show-label" className={s.segGroup}>
          {FILTERS.filter((f) => f.id !== "maybe" || hasMaybe).map((f) => (
            <button
              key={f.id}
              type="button"
              className={`${s.seg} ${filter === f.id ? s.segOn : ""}`}
              aria-pressed={filter === f.id}
              onClick={() => onFilter(f.id)}
            >
              {f.label} <span className={s.segCount}>{qtyOf(filterCards(cards, f.id))}</span>
            </button>
          ))}
        </div>
      </div>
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
    </div>
  );
}

/**
 * Stacks of cards that wrap onto new rows (no sideways scrolling). Cards that don't match the Show
 * filter stay in place but fade, and each stack header counts "matching of all".
 */
export function CardStacks({
  cards,
  keywords,
  filter,
  mode,
  selectedId,
  onSelect,
}: {
  cards: AnalysedCard[];
  keywords: KeywordDef[];
  filter: CardFilter;
  mode: GroupMode;
  selectedId: string | null;
  onSelect: (oracleId: string) => void;
}) {
  const groups =
    mode === "type" ? groupByType(cards) : mode === "mv" ? groupByManaValue(cards) : groupByKeyword(cards, keywords);

  return (
    <section className={s.stacksCol} aria-label="Cards">
      {groups.length === 0 ? (
        <p className={s.empty}>No cards in this view.</p>
      ) : (
        <div className={s.stackRow}>
          {groups.map((group) => (
            <Stack key={group.key} group={group} filter={filter} selectedId={selectedId} onSelect={onSelect} />
          ))}
        </div>
      )}
    </section>
  );
}

function Stack({
  group,
  filter,
  selectedId,
  onSelect,
}: {
  group: StackGroup;
  filter: CardFilter;
  selectedId: string | null;
  onSelect: (oracleId: string) => void;
}) {
  return (
    <div className={s.stack}>
      <div className={s.stackHead}>
        <h3 className={s.stackName}>{group.name}</h3>
        <span className={s.stackCount}>
          {filter === "all"
            ? qtyOf(group.cards)
            : `${qtyOf(filterCards(group.cards, filter))} of ${qtyOf(group.cards)}`}
        </span>
      </div>
      <ul className={s.stackList}>
        {group.cards.map((card) => (
          <li key={card.oracle_id}>
            <CardRow
              card={card}
              selected={card.oracle_id === selectedId}
              dim={!matchesFilter(card, filter)}
              onSelect={onSelect}
            />
          </li>
        ))}
      </ul>
    </div>
  );
}

function CardRow({
  card,
  selected,
  dim,
  onSelect,
}: {
  card: AnalysedCard;
  selected: boolean;
  dim: boolean;
  onSelect: (oracleId: string) => void;
}) {
  const art = card.image_uris?.art_crop ?? card.image_uris?.small;
  return (
    <button
      type="button"
      className={`${s.row} ${selected ? s.rowOn : ""} ${dim ? s.rowDim : ""}`}
      aria-pressed={selected}
      onClick={() => onSelect(card.oracle_id)}
    >
      {art ? (
        // Scryfall art; lazy so a long stack does not load every image up front.
        // eslint-disable-next-line @next/next/no-img-element
        <img className={s.art} src={art} alt={card.name} loading="lazy" width={36} height={50} />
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
          <span className={s.rowScore}>Synergy {card.score}</span>
        </span>
      </span>
    </button>
  );
}
