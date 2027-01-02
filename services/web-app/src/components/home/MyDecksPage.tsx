"use client";
/** My decks (`/`): the saved decks as a shelf or a table, the import button and the card-data footer. */
import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/api/client";
import type { SystemStatus } from "@/api/client";
import { ErrorState, useAsync } from "@/components/ui";
import { DeckShelf } from "./DeckShelf";
import { DecksTable } from "./DecksTable";
import { formatDay } from "./format";
import s from "./home.module.css";

/** "1 Commander deck saved on this computer" / "3 Commander decks saved ...". */
function countLine(n: number): string {
  return `${n} Commander ${n === 1 ? "deck" : "decks"} saved on this computer`;
}

/** The newest load time across the card data sources, or null when there are none. */
function newestLoad(sources: SystemStatus["sources"]): Date | null {
  let newest: Date | null = null;
  for (const src of sources) {
    const at = new Date(src.loaded_at);
    if (!newest || at > newest) newest = at;
  }
  return newest;
}

function ImportButton({ label = "Import a deck" }: { label?: string }) {
  return (
    <Link href="/import" className={s.importBtn}>
      <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
        <path d="M8 2v12M2 8h12" />
      </svg>
      {label}
    </Link>
  );
}

type Layout = "shelf" | "table";
const LAYOUT_KEY = "my-decks-layout";

/** Shelf or Table, remembered on this computer. */
function useLayout(): [Layout, (l: Layout) => void] {
  const [layout, setLayout] = useState<Layout>("shelf");
  useEffect(() => {
    // Read after mount so the server and first client render match.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (localStorage.getItem(LAYOUT_KEY) === "table") setLayout("table");
  }, []);
  return [
    layout,
    (l) => {
      setLayout(l);
      localStorage.setItem(LAYOUT_KEY, l);
    },
  ];
}

export function MyDecksPage() {
  const [layout, setLayout] = useLayout();
  const list = useAsync(() => api.listDecks(), "decks");
  const status = useAsync(() => api.getSystemStatus(), "system-status");

  const decks = list.data?.decks ?? [];
  const pending = list.data?.pending_imports ?? [];
  const refreshed = status.data ? newestLoad(status.data.sources) : null;
  const removeDeck = (id: number) => list.data && list.setData({ ...list.data, decks: decks.filter((d) => d.id !== id) });
  const removeImport = (id: number) =>
    list.data && list.setData({ ...list.data, pending_imports: pending.filter((p) => p.id !== id) });

  return (
    <div className="page">
      <div className={s.head}>
        <div>
          <h1 className={s.title}>My decks</h1>
          {list.data ? <p className={s.sub}>{countLine(decks.length)}</p> : null}
        </div>
        <div className={s.headActions}>
          <div role="group" aria-label="Layout" className={s.segGroup}>
            {(["shelf", "table"] as const).map((l) => (
              <button
                key={l}
                type="button"
                aria-pressed={layout === l}
                className={`${s.seg} ${layout === l ? s.segOn : ""}`}
                onClick={() => setLayout(l)}
              >
                {l === "shelf" ? "Shelf" : "Table"}
              </button>
            ))}
          </div>
          <ImportButton />
        </div>
      </div>

      {list.loading ? (
        <div className={s.skelBox} role="status">
          <span className="visually-hidden">Loading your decks</span>
          <div className={`skel ${s.skelRow}`} />
          <div className={`skel ${s.skelRow}`} />
        </div>
      ) : list.error ? (
        <div className={s.skelBox}>
          <ErrorState error={list.error} onRetry={list.reload} />
        </div>
      ) : decks.length === 0 && pending.length === 0 ? (
        <div className={s.empty}>
          <p>No decks yet. Import a Commander deck from an Archidekt link to see its bracket and power.</p>
          <ImportButton label="Import a deck" />
        </div>
      ) : layout === "shelf" ? (
        <DeckShelf decks={decks} pending={pending} onDeleted={removeDeck} onImportRemoved={removeImport} />
      ) : (
        <div className={s.tableWrap}>
          <DecksTable decks={decks} pending={pending} onDeleted={removeDeck} onImportRemoved={removeImport} />
        </div>
      )}

      {refreshed ? (
        <div className={s.footer}>
          <span>Card data refreshed {formatDay(refreshed)}.</span>
        </div>
      ) : null}
    </div>
  );
}
