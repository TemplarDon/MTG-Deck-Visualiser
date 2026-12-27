"use client";
import { useEffect, useRef, useState } from "react";
import { preconnect } from "react-dom";
import type { AnalysedCard, KeywordDef } from "@/api/client";
import { Badge } from "@/components/ui";
import {
  asideCards,
  deckCards,
  GROUP_MODES,
  intoColumns,
  qtyOf,
  stacksFor,
  type GroupMode,
  type StackGroup,
} from "./model";
import { CardTile } from "./CardImages";
import { CARD_SIZES, type CardSize, type DeckView } from "./useDeckView";
import s from "./deck.module.css";
import { artImage, smallCardImage } from "@/components/ui/cardImage";

/** Group-by and View controls. They sit in the page header (top right), next to Delete deck. */
export function CardControls({
  mode,
  onMode,
  view,
  size,
  onView,
  onSize,
  categories,
}: {
  mode: GroupMode;
  onMode: (mode: GroupMode) => void;
  view: DeckView;
  size: CardSize;
  onView: (view: DeckView) => void;
  onSize: (size: CardSize) => void;
  /** The deck has site categories, so grouping by them is offered. */
  categories: boolean;
}) {
  return (
    <div className={s.controls}>
      <div className={s.controlGroup}>
        <span className={s.controlLabel} id="group-label">
          Group by
        </span>
        <div role="group" aria-labelledby="group-label" className={s.segGroup}>
          {GROUP_MODES.filter((m) => categories || m.id !== "category").map((m) => (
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

/** Card widths below this would be unreadable, so a narrow page still gets two columns of cards. */
const MIN_COLUMNS = 2;
const GAP = 14;
const LIST_WIDTH = 256;
const COLLAPSED_KEY = "deck-collapsed";
const ASIDE_KEY = "aside";

/** Which stacks are closed, remembered in this browser. */
function useCollapsed() {
  const [closed, setClosed] = useState<ReadonlySet<string>>(new Set());

  useEffect(() => {
    try {
      const saved: unknown = JSON.parse(window.localStorage.getItem(COLLAPSED_KEY) ?? "[]");
      // Restoring a saved choice after mount; the first render must match the server markup.
      // eslint-disable-next-line react-hooks/set-state-in-effect
      if (Array.isArray(saved)) setClosed(new Set(saved.filter((k): k is string => typeof k === "string")));
    } catch {
      // Blocked or garbled storage: everything starts open.
    }
  }, []);

  function setMany(keys: string[], shut: boolean) {
    const next = new Set(closed);
    for (const key of keys) {
      if (shut) next.add(key);
      else next.delete(key);
    }
    setClosed(next);
    try {
      window.localStorage.setItem(COLLAPSED_KEY, JSON.stringify([...next]));
    } catch {
      // The choice just is not remembered.
    }
  }

  return { closed, setMany };
}

/** How many columns of at least `width` px fit in the element, following its size. */
function useColumns(width: number, min: number) {
  const ref = useRef<HTMLDivElement>(null);
  const [count, setCount] = useState(4);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const measure = () => setCount(Math.max(min, Math.floor((el.clientWidth + GAP) / (width + GAP))));
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, [width, min]);
  return { ref, count };
}

/**
 * The deck: the commander in its own section with a list of the stacks beside them, and the other cards in a
 * grid of collapsible stacks. The maybeboard and sideboard follow in their own section.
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
  // Pictures we have no copy of yet come from this host: open the connection early.
  preconnect("https://cards.scryfall.io");
  const cardsView = view === "cards";
  const width = cardsView ? (CARD_SIZES.find((z) => z.id === size)?.width ?? 170) : LIST_WIDTH;
  const counted = deckCards(cards);
  const commanders = counted.filter((c) => c.group === "Commander");
  const aside = asideCards(cards);
  const groups = stacksFor(mode, counted.filter((c) => c.group !== "Commander"), keywords);
  const keyOf = (group: StackGroup) => `${mode}:${group.key}`;
  const { closed, setMany } = useCollapsed();
  const allClosed = groups.length > 0 && groups.every((g) => closed.has(keyOf(g)));
  const asideOpen = !closed.has(ASIDE_KEY);

  function jumpTo(group: StackGroup) {
    setMany([keyOf(group)], false);
    const instant = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    document.getElementById(`stack-${group.key}`)?.scrollIntoView({ block: "nearest", behavior: instant ? "auto" : "smooth" });
  }

  const common = { cardsView, selectedId, onSelect };

  return (
    <section className={s.stacksCol} aria-label="Cards">
      <div className={s.deckArea}>
        <div className={s.commanderCol}>
          {commanders.length > 0 ? (
            <div className={s.commander} data-testid="commander-section">
              <div className={s.stackHead}>
                <h3 className={s.stackName}>Commander</h3>
                <span className={s.stackCount}>{qtyOf(commanders)}</span>
              </div>
              <ul className={s.commanderList}>
                {commanders.map((card) => (
                  <li key={card.oracle_id}>
                    {cardsView ? (
                      <CardTile card={card} selected={card.oracle_id === selectedId} priority onSelect={onSelect} />
                    ) : (
                      <CardRow card={card} selected={card.oracle_id === selectedId} onSelect={onSelect} />
                    )}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          {groups.length > 0 ? (
            <nav className={s.jump} aria-label="Stacks">
              <button type="button" className={s.jumpAll} onClick={() => setMany(groups.map(keyOf), !allClosed)}>
                {allClosed ? "Expand all" : "Collapse all"}
              </button>
              <ul>
                {groups.map((group) => (
                  <li key={group.key}>
                    <button
                      type="button"
                      className={`${s.jumpItem} ${closed.has(keyOf(group)) ? s.jumpShut : ""}`}
                      onClick={() => jumpTo(group)}
                    >
                      <span className={s.jumpName}>{group.name}</span>
                      <span className={s.stackCount}>{qtyOf(group.cards)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </nav>
          ) : null}
        </div>
        <div className={s.deckMain}>
          {groups.length === 0 ? (
            <p className={s.empty}>No cards in this view.</p>
          ) : (
            <StackGrid
              {...common}
              groups={groups}
              width={width}
              level={3}
              isOpen={(g) => !closed.has(keyOf(g))}
              onToggle={(g) => setMany([keyOf(g)], !closed.has(keyOf(g)))}
              idPrefix="stack-"
            />
          )}
        </div>
      </div>
      {aside.length > 0 ? (
        <div className={s.aside} data-testid="aside-cards">
          <div className={s.stackHead}>
            <h3 className={s.stackName}>
              <button
                type="button"
                className={s.stackToggle}
                aria-expanded={asideOpen}
                onClick={() => setMany([ASIDE_KEY], asideOpen)}
              >
                <span className={s.chevron} aria-hidden="true" />
                Maybeboard and sideboard
              </button>
            </h3>
            <span className={s.stackCount}>{qtyOf(aside)}</span>
          </div>
          <p className={s.asideNote}>Not part of the deck. These cards are left out of every count and score.</p>
          {asideOpen ? (
            <StackGrid
              {...common}
              groups={stacksFor(mode, aside, keywords)}
              width={width}
              level={4}
              isOpen={(g) => !closed.has(`${ASIDE_KEY}:${keyOf(g)}`)}
              onToggle={(g) => setMany([`${ASIDE_KEY}:${keyOf(g)}`], !closed.has(`${ASIDE_KEY}:${keyOf(g)}`))}
              idPrefix="aside-stack-"
            />
          ) : null}
        </div>
      ) : null}
    </section>
  );
}

type StackProps = {
  cardsView: boolean;
  selectedId: string | null;
  onSelect: (oracleId: string) => void;
  level: 3 | 4;
  idPrefix: string;
  isOpen: (group: StackGroup) => boolean;
  onToggle: (group: StackGroup) => void;
};

/** Stacks dealt into as many columns as fit. */
function StackGrid({ groups, width, ...rest }: StackProps & { groups: StackGroup[]; width: number }) {
  const { ref, count } = useColumns(width, rest.cardsView ? MIN_COLUMNS : 1);
  // Rough heights in card widths (cards) or rows (list), heading included; only their ratio matters.
  const heightOf = (g: StackGroup) => (rest.cardsView ? 1.65 + (g.cards.length - 1) * 0.17 : 1 + g.cards.length);
  const columns = intoColumns(groups, count, heightOf);
  return (
    <div ref={ref} className={s.grid} style={{ gridTemplateColumns: `repeat(${count}, minmax(0, 1fr))` }}>
      {columns.map((column, ci) => (
        <div key={ci} className={s.gridCol}>
          {column.map((group) => (
            <Stack key={group.key} group={group} first={group === groups[0]} {...rest} />
          ))}
        </div>
      ))}
    </div>
  );
}

function Stack({
  group,
  first,
  cardsView,
  selectedId,
  onSelect,
  level,
  idPrefix,
  isOpen,
  onToggle,
}: StackProps & { group: StackGroup; first: boolean }) {
  const open = isOpen(group);
  const Heading = level === 3 ? "h3" : "h4";
  return (
    <div id={`${idPrefix}${group.key}`} className={s.stack}>
      <div className={s.stackHead}>
        <Heading className={s.stackName}>
          <button type="button" className={s.stackToggle} aria-expanded={open} onClick={() => onToggle(group)}>
            <span className={s.chevron} aria-hidden="true" />
            {group.name}
          </button>
        </Heading>
        <span className={s.stackCount}>{qtyOf(group.cards)}</span>
      </div>
      {open ? (
        <ul className={cardsView ? s.pile : s.stackList}>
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
                <CardRow card={card} selected={card.oracle_id === selectedId} onSelect={onSelect} />
              )}
            </li>
          ))}
        </ul>
      ) : null}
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
  const art = artImage(card.image_uris) ?? smallCardImage(card.image_uris);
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
