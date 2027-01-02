"use client";

import { useCallback, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { api, ApiError } from "@/api/client";
import type { DeckReview } from "@/api/client";
import { Button } from "@/components/ui";
import s from "./ai.module.css";
import { CardText } from "@/components/ui/CardText";

type Level = "summary" | "deep";
type Section = NonNullable<DeckReview["sections"]>[number];

const POLL_MS = 5000;
const OPEN_KEY = "ai-summary-open";

function messageOf(e: unknown): string {
  return e instanceof ApiError ? e.message : "Something went wrong.";
}

function isBusy(review: DeckReview | null): boolean {
  return review?.status === "queued" || review?.status === "running";
}

/**
 * Loads one review level and polls it every 5 s while it is queued or running.
 * Polling pauses while the page is hidden and stops once the review is no longer busy.
 */
function useReview(deckId: number, level: Level) {
  const [review, setReview] = useState<DeckReview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const busy = isBusy(review);

  const load = useCallback(() => {
    api.getReview(deckId, level).then(
      (r) => {
        setReview(r);
        setError(null);
      },
      (e) => setError(messageOf(e)),
    );
  }, [deckId, level]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    if (!busy) return;
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") load();
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [busy, load]);

  return { review, error, busy, setReview };
}

type Block = { kind: "para"; text: string } | { kind: "list"; items: string[] };

/** Splits a section body into paragraphs and bullet lists. Lines starting with "- " are bullets. */
function parseBody(body: string): Block[] {
  const blocks: Block[] = [];
  for (const raw of body.split("\n")) {
    const line = raw.trim();
    if (!line) continue;
    const last = blocks[blocks.length - 1];
    if (line.startsWith("- ")) {
      if (last?.kind === "list") last.items.push(line.slice(2));
      else blocks.push({ kind: "list", items: [line.slice(2)] });
    } else {
      blocks.push({ kind: "para", text: line });
    }
  }
  return blocks;
}

function Blocks({ body }: { body: string }) {
  return (
    <>
      {parseBody(body).map((b, i) =>
        b.kind === "list" ? (
          <ul key={i} className={s.bullets}>
            {b.items.map((item, j) => (
              <li key={j}>
                <CardText text={item} />
              </li>
            ))}
          </ul>
        ) : (
          <p key={i} className={s.sectionBody}>
            <CardText text={b.text} />
          </p>
        ),
      )}
    </>
  );
}

/** The sections side by side, each under its heading. */
function Sections({ sections }: { sections: Section[] }) {
  return (
    <div className={s.sectionGrid}>
      {sections.map((sec) => (
        <div key={sec.heading} className={s.sectionItem}>
          <h3 className={s.sectionHead}>{sec.heading}</h3>
          <Blocks body={sec.body} />
        </div>
      ))}
    </div>
  );
}

/**
 * The summary as it opens (canvas v6 Deck board): the first section (Game plan) as one paragraph, with its heading
 * run in, and a link that opens the rest, named so the player knows what is behind it.
 */
function ShortSummary({ sections, onReadAll }: { sections: Section[]; onReadAll: () => void }) {
  const [first, ...rest] = sections;
  if (!first) return null;
  const text = parseBody(first.body)
    .map((b) => (b.kind === "list" ? b.items.join(" ") : b.text))
    .join(" ");
  const restNames = rest.map((r) => r.heading.toLowerCase().replace(/^how the /, "").replace(/^key /, ""));
  return (
    <p className={s.shortSummary}>
      <strong>{first.heading}.</strong> <CardText text={text} />
      {rest.length > 0 ? (
        <>
          {" "}
          <button type="button" className={s.readAll} aria-expanded={false} onClick={onReadAll}>
            Read all ({restNames.join(", ")})
          </button>
        </>
      ) : null}
    </p>
  );
}

/** One muted or warning line for a review that has no sections to show. */
function Note({ text, warn }: { text: ReactNode; warn?: boolean }) {
  return <p className={warn ? s.warnText : s.muted}>{text}</p>;
}

/**
 * AI summary panel above the card stacks, with an optional deep review.
 * The AI never asks the user to check or correct anything here.
 */
export function AIReview({ deckId }: { deckId: number }) {
  const summary = useReview(deckId, "summary");
  const deep = useReview(deckId, "deep");
  const [open, setOpen] = useState(readOpenChoice);
  // Open at the Game plan with the other sections cut short; "Read all" shows them in full (finding B3).
  const [readAll, setReadAll] = useState(false);
  const [requesting, setRequesting] = useState(false);
  const [deepError, setDeepError] = useState<string | null>(null);

  function toggle() {
    const next = !open;
    setOpen(next);
    try {
      window.localStorage.setItem(OPEN_KEY, next ? "open" : "closed");
    } catch {
      // Remembering the choice is optional.
    }
  }

  async function requestDeep() {
    setRequesting(true);
    setDeepError(null);
    try {
      deep.setReview(await api.requestReview(deckId, "deep"));
    } catch (e) {
      setDeepError(messageOf(e));
    } finally {
      setRequesting(false);
    }
  }

  const sum = summary.review;
  const summaryReady = sum?.status === "ready";
  const deepReady = deep.review?.status === "ready";
  const deepBusy = deep.busy || requesting;
  const modelLabel = sum?.model ? `AI · ${sum.model}` : "AI";

  return (
    <section className={s.panel} aria-labelledby="ai-summary-title">
      <div className={s.titleGroup}>
        <h2 id="ai-summary-title" className={s.title}>
          AI summary
        </h2>
        <span className={s.modelLabel}>{modelLabel}</span>
      </div>
      <Button className={s.toggle} aria-expanded={open} aria-controls="ai-summary-body" onClick={toggle}>
        {open ? "Hide" : "Show"}
      </Button>

      {open ? (
        <div id="ai-summary-body" className={s.body}>
          {readAll || !summaryReady ? (
            <p className={s.caveat}>Written by AI from the analysis above. Bracket and power are calculated by rules.</p>
          ) : null}

          {summary.review === null && !summary.error ? (
            <div aria-busy="true">
              <div className="skel" style={{ height: 14, margin: "6px 0" }} />
              <div className="skel" style={{ height: 14, margin: "6px 0", width: "70%" }} />
            </div>
          ) : null}

          {summary.error && !sum ? <Note warn text={summary.error} /> : null}

          {sum && (sum.status === "queued" || sum.status === "running") ? (
            <div aria-busy="true">
              <p className={s.muted}>Writing the summary…</p>
              <div className="skel" style={{ height: 14, margin: "6px 0" }} />
              <div className="skel" style={{ height: 14, margin: "6px 0", width: "70%" }} />
            </div>
          ) : null}

          {sum && summaryReady && !readAll ? (
            <ShortSummary sections={sum.sections ?? []} onReadAll={() => setReadAll(true)} />
          ) : null}
          {sum && summaryReady && readAll ? (
            <>
              <Sections sections={sum.sections ?? []} />
              <button type="button" className={s.readAll} aria-expanded={true} onClick={() => setReadAll(false)}>
                Show less
              </button>
            </>
          ) : null}

          {sum && (sum.status === "off" || sum.status === "failed") ? (
            <Note
              warn={sum.status !== "off"}
              text={sum.message ?? defaultSummaryMessage(sum.status)}
            />
          ) : null}

          {summaryReady && readAll ? (
            <div className={s.actions}>
              {deepReady ? null : (
                <Button onClick={requestDeep} disabled={deepBusy}>
                  Deep review (uses a larger model)
                </Button>
              )}
              {deepBusy ? <span className={s.muted}>Deep review is being written…</span> : null}
            </div>
          ) : null}
          {deepError ? <Note warn text={deepError} /> : null}

          {deepReady && deep.review ? (
            <div className={s.body}>
              <h2 className={s.title}>Deep review</h2>
              <Sections sections={deep.review.sections ?? []} />
            </div>
          ) : null}

          {!deepReady && deep.review && deep.review.status === "failed" ? (
            <Note warn text={deep.review.message ?? "The deep review could not be written."} />
          ) : null}
        </div>
      ) : null}
    </section>
  );
}

/** The remembered open/closed choice; open when nothing is saved or storage is blocked. */
function readOpenChoice(): boolean {
  try {
    return window.localStorage.getItem(OPEN_KEY) !== "closed";
  } catch {
    return true;
  }
}

function defaultSummaryMessage(status: DeckReview["status"]): string {
  if (status === "off") return "AI is off. Add an API key to .env to turn it on.";
  return "The summary could not be written.";
}
