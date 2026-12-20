"use client";
/**
 * The input card at the top of the Import page: two tabs, "Link" and "Paste or file",
 * and the problem box both tabs share.
 */
import { useRef } from "react";
import type { KeyboardEvent } from "react";
import { Button } from "@/components/ui";
import { LinkBox } from "./LinkBox";
import type { ImportIssue } from "./format";
import { TextBox } from "./TextBox";
import s from "./import.module.css";

export type InputTab = "link" | "paste";

const TABS: { id: InputTab; label: string }[] = [
  { id: "link", label: "Link" },
  { id: "paste", label: "Paste or file" },
];

type Props = {
  tab: InputTab;
  onTab: (tab: InputTab) => void;
  link: { url: string; onUrlChange: (value: string) => void; onFetch: () => void; fetching: boolean };
  paste: {
    name: string;
    onNameChange: (value: string) => void;
    text: string;
    onTextChange: (value: string) => void;
    onRead: () => void;
    onIssue: (issue: ImportIssue) => void;
    fetching: boolean;
  };
  issue: ImportIssue | null;
  onRetry: () => void;
};

export function InputCard({ tab, onTab, link, paste, issue, onRetry }: Props) {
  const tabRefs = useRef<Record<InputTab, HTMLButtonElement | null>>({ link: null, paste: null });

  /** Arrow keys move between tabs, as the ARIA tabs pattern asks. */
  function onKeyDown(e: KeyboardEvent, index: number) {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    e.preventDefault();
    const next = TABS[(index + (e.key === "ArrowRight" ? 1 : TABS.length - 1)) % TABS.length];
    onTab(next.id);
    tabRefs.current[next.id]?.focus();
  }

  return (
    <section className={s.card} aria-label="Bring in a deck">
      <div role="tablist" aria-label="How to bring in the deck" className={s.tabs}>
        {TABS.map((t, i) => {
          const selected = tab === t.id;
          return (
            <button
              key={t.id}
              ref={(el) => {
                tabRefs.current[t.id] = el;
              }}
              type="button"
              role="tab"
              id={`tab-${t.id}`}
              aria-selected={selected}
              aria-controls={`panel-${t.id}`}
              tabIndex={selected ? 0 : -1}
              className={selected ? `${s.tab} ${s.tabOn}` : s.tab}
              onClick={() => onTab(t.id)}
              onKeyDown={(e) => onKeyDown(e, i)}
            >
              {t.label}
            </button>
          );
        })}
      </div>

      <div role="tabpanel" id="panel-link" aria-labelledby="tab-link" hidden={tab !== "link"}>
        {tab === "link" ? (
          <LinkBox
            url={link.url}
            onUrlChange={link.onUrlChange}
            onFetch={link.onFetch}
            fetching={link.fetching}
            hasIssue={issue !== null}
          />
        ) : null}
      </div>

      <div role="tabpanel" id="panel-paste" aria-labelledby="tab-paste" hidden={tab !== "paste"}>
        {tab === "paste" ? (
          <TextBox
            name={paste.name}
            onNameChange={paste.onNameChange}
            text={paste.text}
            onTextChange={paste.onTextChange}
            onRead={paste.onRead}
            onIssue={paste.onIssue}
            fetching={paste.fetching}
            hasIssue={issue !== null}
          />
        ) : null}
      </div>

      {issue ? (
        <div id="import-issue" role="alert" className={s.issue}>
          {issue.title ? <span className={s.issueTitle}>{issue.title}</span> : null}
          <span>{issue.message}</span>
          {issue.retry ? <Button onClick={onRetry}>Try again</Button> : null}
        </div>
      ) : null}
    </section>
  );
}
