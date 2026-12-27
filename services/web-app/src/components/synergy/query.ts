/**
 * URL state for the Synergy workspace: ?view=balance|themes|focus|lab&kw=<keyword id>&card=<oracle id>.
 * Plain functions so the page and the views agree on one shape.
 */

export const VIEWS = ["balance", "themes", "focus", "lab"] as const;
export type View = (typeof VIEWS)[number];

export type SynergyQuery = {
  view: View;
  kw: string | null;
  card: string | null;
};

/** Reads the query from anything with a `get` method (URLSearchParams or Next's read-only copy). */
export function readQuery(params: { get(name: string): string | null }): SynergyQuery {
  const view = params.get("view") ?? "";
  return {
    view: (VIEWS as readonly string[]).includes(view) ? (view as View) : "balance",
    kw: params.get("kw"),
    card: params.get("card"),
  };
}

/** The href for a query on the given path. Empty kw or card are left out of the URL. */
export function queryHref(pathname: string, q: SynergyQuery): string {
  const params = new URLSearchParams();
  params.set("view", q.view);
  if (q.kw) params.set("kw", q.kw);
  if (q.card) params.set("card", q.card);
  return `${pathname}?${params.toString()}`;
}
