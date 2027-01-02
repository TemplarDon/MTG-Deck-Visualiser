"use client";
/** The "Link" tab: the deck link form and the supported-sites list. The problem box is shared (see InputCard). */
import { api } from "@/api/client";
import { Button, useAsync } from "@/components/ui";
import s from "./import.module.css";

type Props = {
  url: string;
  onUrlChange: (value: string) => void;
  onFetch: () => void;
  fetching: boolean;
  hasIssue: boolean;
};

export function LinkBox({ url, onUrlChange, onFetch, fetching, hasIssue }: Props) {
  const sources = useAsync(() => api.listImportSources(), "import-sources");

  return (
    <div className={s.form}>
      <form
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          if (!fetching) onFetch();
        }}
        className={s.form}
      >
        <label htmlFor="decklink" className="visually-hidden">
          Deck link
        </label>
        <div className={s.linkRow}>
          <input
            id="decklink"
            type="url"
            value={url}
            onChange={(e) => onUrlChange(e.target.value)}
            placeholder="https://archidekt.com/decks/…"
            className={hasIssue ? `${s.input} ${s.inputWarn}` : s.input}
            aria-invalid={hasIssue ? true : undefined}
            aria-describedby={hasIssue ? "import-issue" : undefined}
          />
          <Button variant="primary" size="large" type="submit" disabled={fetching}>
            {fetching ? "Fetching…" : "Fetch deck"}
          </Button>
        </div>
      </form>

      {sources.data ? (
        // One line instead of a pill per site (finding B7): the sites that work now, then those that come later.
        <p className={s.sites} aria-label="Supported sites">
          <span className={s.siteOn}>
            <span aria-hidden="true">✓ </span>
            {sources.data.sources.filter((x) => x.status === "supported").map((x) => x.name).join(", ")} now
          </span>
          {sources.data.sources.some((x) => x.status !== "supported") ? (
            <span className={s.siteLater}>
              {" · "}
              {sources.data.sources.filter((x) => x.status !== "supported").map((x) => x.name).join(", ")} later
            </span>
          ) : null}
        </p>
      ) : null}
    </div>
  );
}
