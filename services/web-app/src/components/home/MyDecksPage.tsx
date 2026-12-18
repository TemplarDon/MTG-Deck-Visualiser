"use client";
/** My decks (`/`): the saved decks table, the import button and the card-data footer. */
import Link from "next/link";
import { api } from "@/api/client";
import type { SystemStatus } from "@/api/client";
import { ErrorState, useAsync } from "@/components/ui";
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

export function MyDecksPage() {
  const list = useAsync(() => api.listDecks(), "decks");
  const status = useAsync(() => api.getSystemStatus(), "system-status");

  const decks = list.data?.decks ?? [];
  const pending = list.data?.pending_imports ?? [];
  const refreshed = status.data ? newestLoad(status.data.sources) : null;

  return (
    <div className="page">
      <div className={s.head}>
        <div>
          <h1 className={s.title}>My decks</h1>
          {list.data ? <p className={s.sub}>{countLine(decks.length)}</p> : null}
        </div>
        <ImportButton />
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
      ) : (
        <div className={s.tableWrap}>
          <DecksTable
            decks={decks}
            pending={pending}
            onDeleted={(id) => list.data && list.setData({ ...list.data, decks: decks.filter((d) => d.id !== id) })}
            onImportRemoved={(id) =>
              list.data && list.setData({ ...list.data, pending_imports: pending.filter((p) => p.id !== id) })
            }
          />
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
