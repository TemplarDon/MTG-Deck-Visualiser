"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import type { CSSProperties, ReactNode } from "react";
import { api } from "@/api/client";
import type { DeckSummary } from "@/api/client";
import { ManaPips, useAsync } from "@/components/ui";
import { BrandMark } from "@/components/ui/BrandMark";
import { deckTint, useDeckPips } from "@/components/ui/deckTint";
import styles from "./AppHeader.module.css";
import { registerCards } from "@/components/ui/cardRegistry";
import { CommanderReveal } from "./CommanderReveal";
import { fullCardImage, smallCardImage } from "@/components/ui/cardImage";

/** "Bracket 4 · Power 7.0 · 100 cards", with "Not rated" when the deck has no bracket yet. */
function deckMetaText(deck: DeckSummary): string {
  const bracket = deck.bracket != null ? `Bracket ${deck.bracket}` : "Not rated";
  const power = deck.power != null ? ` · Power ${deck.power.toFixed(1)}` : "";
  return `${bracket}${power} · ${deck.card_count} cards`;
}

/** Commander names joined with " & ". */
function commanderNames(deck: DeckSummary): string {
  return deck.commanders.map((c) => c.name).join(" & ");
}

/** "Card · Mayhem Devil" for the card tab; falls back to "Card" until the name loads. */
function CardTabLabel({ deckId, oracleId }: { deckId: number; oracleId: string }) {
  const { data } = useAsync(() => api.getCardInsight(deckId, oracleId), `header-card-${deckId}-${oracleId}`);
  if (!data) return <>Card</>;
  registerCards([data.card]);
  return (
    <>
      Card · <span data-card={data.card.oracle_id}>{data.card.name}</span>
    </>
  );
}

function commanderImage(deck?: DeckSummary): string | undefined {
  return deck?.commanders.map((c) => smallCardImage(c.image_uris) ?? fullCardImage(c.image_uris)).find(Boolean) ?? undefined;
}

/** The deck's colour identity as equal segments, one per colour (not a gradient), for the top stripe. */
function identityStripe(colors: string[]): string {
  const list = colors.length ? colors : ["C"];
  const step = 100 / list.length;
  const parts = list.map((c, i) => `var(--mana-${c.toLowerCase()}-bg) ${(i * step).toFixed(2)}% ${((i + 1) * step).toFixed(2)}%`);
  return `linear-gradient(90deg, ${parts.join(", ")})`;
}

/** Small card-shaped picture of the deck's commander; a plain swatch when no image is known. */
function DeckSwatch({ deck, large = false }: { deck?: DeckSummary; large?: boolean }) {
  const cls = large ? styles.swatchLarge : styles.swatch;
  const src = commanderImage(deck);
  if (!src) return <span aria-hidden="true" className={cls} />;
  // Plain img on purpose: Scryfall URLs are used as-is.
  // eslint-disable-next-line @next/next/no-img-element
  return <img aria-hidden="true" alt="" src={src} className={`${cls} ${styles.swatchImg}`} />;
}

/**
 * The deck being reviewed: its name (a button that opens the deck switcher), its commander and colours,
 * and the tabs that belong to that deck. Shown only on /decks/[id]... pages.
 */
function DeckBar({ deckId, pathname, oracleId }: { deckId: number; pathname: string; oracleId: string | null }) {
  const { data, error } = useAsync(() => api.listDecks(), `header-decks-${deckId}`);
  const decks = data?.decks ?? [];
  const current = decks.find((d) => d.id === deckId);
  const [open, setOpen] = useState(false);
  const wrapRef = useRef<HTMLDivElement>(null);
  // The colour glow lights up as the commander turns face up.
  const [flipped, setFlipped] = useState(false);
  const onReveal = useCallback(() => setFlipped(true), []);
  const commanderSrc = commanderImage(current);
  const glow = current !== undefined && (flipped || !commanderSrc);

  // The deck tint: every chart on this deck's pages reads --data, so set it page-wide while the deck is open.
  const pips = useDeckPips(deckId);
  const tint = current ? deckTint(current.color_identity, pips) : null;
  useEffect(() => {
    if (!tint) return;
    const root = document.documentElement;
    root.style.setProperty("--data", tint);
    return () => {
      root.style.removeProperty("--data");
    };
  }, [tint]);

  // Close the switcher on Escape or on a click outside it.
  useEffect(() => {
    if (!open) return;
    function onPointer(e: MouseEvent) {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) setOpen(false);
    }
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") setOpen(false);
    }
    document.addEventListener("mousedown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const tabs: { href: string; label: ReactNode; active: boolean }[] = [
    { href: `/decks/${deckId}`, label: "Deck", active: pathname === `/decks/${deckId}` },
    { href: `/decks/${deckId}/synergy`, label: "Synergy", active: pathname.startsWith(`/decks/${deckId}/synergy`) },
    { href: `/decks/${deckId}/suggestions`, label: "Suggestions", active: pathname.startsWith(`/decks/${deckId}/suggestions`) },
    { href: `/decks/${deckId}/chat`, label: "Chat", active: pathname.startsWith(`/decks/${deckId}/chat`) },
  ];
  if (oracleId) {
    // Only the card's own page has a card tab: the overview has no card to open.
    tabs.push({ href: `/decks/${deckId}/cards/${oracleId}`, label: <CardTabLabel deckId={deckId} oracleId={oracleId} />, active: true });
  }

  const name = current?.name ?? (error ? "Deck" : "Loading…");

  return (
    <div className={glow ? `${styles.deckBar} ${styles.glowOn}` : styles.deckBar}>
      {glow ? (
        <span
          aria-hidden="true"
          className={styles.identityGlow}
          data-testid="identity-glow"
          style={{ "--identity": identityStripe(current.color_identity) } as CSSProperties}
        />
      ) : null}
      <div className={styles.reviewing}>
        <span className={styles.reviewingLabel}>Reviewing</span>
        <div className={styles.switchWrap} ref={wrapRef}>
          <button
            type="button"
            className={styles.switchBtn}
            aria-expanded={open}
            aria-controls="deck-switcher"
            aria-label={`Deck being reviewed: ${name}. Switch deck`}
            onClick={() => setOpen((o) => !o)}
            disabled={!current}
          >
            {commanderSrc ? (
              <CommanderReveal src={commanderSrc} onReveal={onReveal} />
            ) : (
              <DeckSwatch deck={current} large />
            )}
            <span className={styles.switchText}>
              <span className={styles.switchName}>
                {name}
                <span aria-hidden="true" className={styles.caret}>▾</span>
              </span>
              {current ? (
                <span className={styles.switchMeta}>
                  {commanderNames(current)}
                  <ManaPips colors={current.color_identity} />
                  {deckMetaText(current)}
                </span>
              ) : null}
            </span>
          </button>

          {open && decks.length > 0 ? (
            <div id="deck-switcher" className={styles.popover}>
              <div className={styles.popoverHead}>Switch deck</div>
              {decks.map((d) => {
                const isCurrent = d.id === deckId;
                return (
                  <Link
                    key={d.id}
                    href={`/decks/${d.id}`}
                    className={isCurrent ? `${styles.option} ${styles.optionCurrent}` : styles.option}
                    aria-current={isCurrent ? "true" : undefined}
                    onClick={() => setOpen(false)}
                  >
                    <DeckSwatch deck={d} />
                    <span className={styles.optionText}>
                      <span className={styles.optionName}>{d.name}</span>
                      <span className={styles.optionMeta}>{deckMetaText(d)}</span>
                    </span>
                    <ManaPips colors={d.color_identity} />
                    <span aria-hidden="true" className={styles.tick}>{isCurrent ? "✓" : ""}</span>
                  </Link>
                );
              })}
              <Link href="/" className={styles.allDecks} onClick={() => setOpen(false)}>
                All decks
              </Link>
            </div>
          ) : null}
        </div>
      </div>

      <nav aria-label="This deck" className={styles.tabs}>
        {tabs.map((t) => (
          <Link
            key={t.href}
            href={t.href}
            className={t.active ? `${styles.tab} ${styles.tabActive}` : styles.tab}
            aria-current={t.active ? "page" : undefined}
          >
            {t.label}
          </Link>
        ))}
      </nav>
    </div>
  );
}

/**
 * Top bar from the mockups (V5). Shared by every page (rendered in app/layout.tsx).
 * Row 1: brand and the app links. Inside a deck (/decks/[id]...) row 2 names the deck being reviewed
 * and shows the tabs for that deck.
 */
export function AppHeader() {
  const pathname = usePathname() ?? "/";
  const deckMatch = pathname.match(/^\/decks\/(\d+)(?:\/|$)/);
  const deckId = deckMatch ? Number(deckMatch[1]) : null;
  const cardMatch = pathname.match(/^\/decks\/\d+\/cards\/([^/]+)/);
  const oracleId = cardMatch ? decodeURIComponent(cardMatch[1]) : null;

  const links: { href: string; label: string; active: boolean }[] = [
    { href: "/", label: "My decks", active: pathname === "/" },
    { href: "/import", label: "Import", active: pathname.startsWith("/import") },
  ];

  return (
    <header className={styles.header}>
      <div className={`${styles.top} starfield`}>
        <Link href="/" className={styles.brand}>
          <BrandMark size={30} />
          <span className={styles.brandName}>
            <span className={styles.brandLead}>Commander</span> Constellate
          </span>
        </Link>
        <nav aria-label="Main" className={styles.nav}>
          {links.map((l) => (
            <Link
              key={l.href}
              href={l.href}
              className={l.active ? `${styles.link} ${styles.active}` : styles.link}
              aria-current={l.active ? "page" : undefined}
            >
              {l.label}
            </Link>
          ))}
        </nav>
      </div>
      {deckId != null ? <DeckBar key={deckId} deckId={deckId} pathname={pathname} oracleId={oracleId} /> : null}
    </header>
  );
}
