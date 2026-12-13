"use client";
/** The deck link form, the supported-sites list and the problem box under it. */
import { api } from "@/api/client";
import { Button, useAsync } from "@/components/ui";
import type { ImportIssue } from "./format";
import s from "./import.module.css";

type Props = {
  url: string;
  onUrlChange: (value: string) => void;
  onFetch: () => void;
  fetching: boolean;
  issue: ImportIssue | null;
};

export function LinkBox({ url, onUrlChange, onFetch, fetching, issue }: Props) {
  const sources = useAsync(() => api.listImportSources(), "import-sources");

  return (
    <section className={s.card} aria-label="Deck link">
      <form
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          if (!fetching) onFetch();
        }}
        className={s.form}
      >
        <label htmlFor="decklink" className={s.cardTitle}>
          Deck link
        </label>
        <div className={s.linkRow}>
          <input
            id="decklink"
            type="url"
            value={url}
            onChange={(e) => onUrlChange(e.target.value)}
            placeholder="https://archidekt.com/decks/…"
            className={issue ? `${s.input} ${s.inputWarn}` : s.input}
            aria-invalid={issue ? true : undefined}
            aria-describedby={issue ? "decklink-issue" : undefined}
          />
          <Button variant="primary" size="large" type="submit" disabled={fetching}>
            {fetching ? "Fetching…" : "Fetch deck"}
          </Button>
        </div>
      </form>

      {sources.data ? (
        <ul className={s.sites} aria-label="Supported sites">
          {sources.data.sources.map((site) =>
            site.status === "supported" ? (
              <li key={site.id} className={`${s.site} ${s.siteOn}`}>
                <span aria-hidden="true">✓</span>
                {site.name}
              </li>
            ) : (
              <li key={site.id} className={`${s.site} ${s.siteLater}`}>
                {`${site.name} · ${site.note}`}
              </li>
            ),
          )}
        </ul>
      ) : null}

      {issue ? (
        <div id="decklink-issue" role="alert" className={s.issue}>
          {issue.title ? <span className={s.issueTitle}>{issue.title}</span> : null}
          <span>{issue.message}</span>
          {issue.retry ? <Button onClick={onFetch}>Try again</Button> : null}
        </div>
      ) : null}
    </section>
  );
}
