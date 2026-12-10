"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import styles from "./AppHeader.module.css";

/**
 * Top bar from the mockups. Shared by every page (rendered in app/layout.tsx).
 * Inside a deck (/decks/[id]...) it also shows the Deck and Synergy tabs for that deck.
 */
export function AppHeader() {
  const pathname = usePathname() ?? "/";
  const deckMatch = pathname.match(/^\/decks\/(\d+)/);
  const deckId = deckMatch?.[1];

  const links: { href: string; label: string; active: boolean }[] = [
    { href: "/", label: "My decks", active: pathname === "/" },
    { href: "/import", label: "Import", active: pathname.startsWith("/import") },
  ];
  if (deckId) {
    links.push(
      { href: `/decks/${deckId}`, label: "Deck", active: pathname === `/decks/${deckId}` },
      { href: `/decks/${deckId}/synergy`, label: "Synergy", active: pathname.startsWith(`/decks/${deckId}/synergy`) },
    );
  }

  return (
    <header className={styles.header}>
      <Link href="/" className={styles.brand}>
        <svg width="26" height="26" viewBox="0 0 26 26" fill="none" stroke="var(--accent)" strokeWidth="2" aria-hidden="true">
          <rect x="3" y="6" width="12" height="17" rx="2" />
          <rect x="9" y="3" width="12" height="17" rx="2" fill="var(--bg-header)" />
        </svg>
        <span>Deck Visualiser</span>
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
    </header>
  );
}
