"use client";
/**
 * The whole import flow: link box, preview, choices, bracket aim and the Visualise button.
 * It starts empty, or from a saved import when the owner comes back via `?resume=<id>`.
 */
import { useRouter } from "next/navigation";
import { useState } from "react";
import { api } from "@/api/client";
import type { Import, ImportAnswers, Intent } from "@/api/client";
import { Button } from "@/components/ui";
import { ChoicesPanel } from "./ChoicesPanel";
import type { Picks } from "./ChoicesPanel";
import { FAILED_TEXT, NO_ANSWERS, importIssue, initialTarget } from "./format";
import type { Answers, ImportIssue } from "./format";
import { InputCard } from "./InputCard";
import type { InputTab } from "./InputCard";
import { PreviewPanel } from "./PreviewPanel";
import { TargetSection } from "./TargetSection";
import s from "./import.module.css";

type Props = { initialImport: Import | null; initialIssue: ImportIssue | null };

/** True when every choice the server asked for has an answer. */
function choicesDone(imp: Import, commander: string | null, picks: Picks): boolean {
  if (imp.status === "ready") return true;
  if (imp.status !== "needs_input") return false;
  const pending = imp.pending_choices;
  if (!pending) return true;
  if (pending.needs_commander && !commander) return false;
  return pending.unresolved.every((u) => u.index in picks);
}

export function ImportFlow({ initialImport, initialIssue }: Props) {
  const router = useRouter();
  const [tab, setTab] = useState<InputTab>("link");
  const [url, setUrl] = useState(initialImport?.url ?? "");
  const [listName, setListName] = useState("");
  const [listText, setListText] = useState("");
  const [fetching, setFetching] = useState(false);
  const [issue, setIssue] = useState<ImportIssue | null>(initialIssue);
  const [imp, setImp] = useState<Import | null>(initialImport);
  const [aim, setAim] = useState(() => initialTarget(initialImport?.preview));
  const [answers, setAnswers] = useState<Answers>(NO_ANSWERS);
  const [commander, setCommander] = useState<string | null>(null);
  const [picks, setPicks] = useState<Picks>({});
  const [submitting, setSubmitting] = useState(false);
  const [submitIssue, setSubmitIssue] = useState<string | null>(null);

  /** Shows the deck the server read, and sets the bracket aim from the Archidekt setting. */
  function acceptImport(next: Import) {
    if (next.status === "failed") {
      setIssue({ message: next.error?.message ?? FAILED_TEXT });
      return;
    }
    if (next.status === "done" && next.deck_id != null) {
      router.push(`/decks/${next.deck_id}`);
      return;
    }
    setImp(next);
    setAim(initialTarget(next.preview));
  }

  /** Runs one import (a link or a pasted list) and then shows its result, or its problem, in the shared issue box. */
  async function runImport(start: () => Promise<Import>) {
    setFetching(true);
    setIssue(null);
    setImp(null);
    setSubmitIssue(null);
    setAnswers(NO_ANSWERS);
    setCommander(null);
    setPicks({});
    try {
      acceptImport(await start());
    } catch (e) {
      setIssue(importIssue(e));
    } finally {
      setFetching(false);
    }
  }

  function fetchDeck(link: string) {
    return runImport(() => api.createImport(link));
  }

  /** Sends the pasted or chosen list. The deck name is optional. */
  function readList() {
    return runImport(() => api.createTextImport(listText, listName.trim() || undefined));
  }

  /** Switches tab. The problem box is for the tab that made it, so it is cleared. */
  function chooseTab(next: InputTab) {
    if (next === tab) return;
    setTab(next);
    setIssue(null);
  }

  function chooseTarget(value: string) {
    setAim({ target: value, prefilled: false });
  }

  function pickAnswer(key: keyof Answers, value: string | boolean) {
    setAnswers((prev) => ({ ...prev, [key]: prev[key] === value ? null : value }));
  }

  /** The intent sent with the answers. The questions are hidden while the aim is "Not sure", so they are not sent then. */
  function intentPayload(): Intent {
    const open = aim.target !== "?";
    return {
      target_bracket: aim.target === "?" ? null : Number(aim.target),
      win_turn: open ? (answers.win_turn as Intent["win_turn"]) : null,
      is_cedh: open ? answers.is_cedh : null,
      combo_timing: open ? (answers.combo_timing as Intent["combo_timing"]) : null,
    };
  }

  async function visualise() {
    if (!imp || submitting) return;
    const pending = imp.pending_choices;
    const body: ImportAnswers = {
      picks: (pending?.unresolved ?? []).map((u) => ({ index: u.index, oracle_id: picks[u.index] ?? null })),
      intent: intentPayload(),
    };
    if (pending?.needs_commander && commander) body.commander_oracle_ids = [commander];

    setSubmitting(true);
    setSubmitIssue(null);
    try {
      const next = await api.answerImport(imp.id, body);
      if (next.status === "done" && next.deck_id != null) {
        router.push(`/decks/${next.deck_id}`);
        return;
      }
      if (next.status === "failed") {
        setSubmitIssue(next.error?.message ?? FAILED_TEXT);
        return;
      }
      // Still needs input: show whatever the server now asks for. Earlier picks are kept.
      setImp(next);
    } catch (e) {
      setSubmitIssue(importIssue(e).message);
    } finally {
      setSubmitting(false);
    }
  }

  const pendingLeft =
    imp?.status === "needs_input" && imp.pending_choices
      ? (imp.pending_choices.needs_commander && !commander ? 1 : 0) +
        imp.pending_choices.unresolved.filter((u) => !(u.index in picks)).length
      : 0;
  const choicesOk = imp !== null && choicesDone(imp, commander, picks);
  const canVisualise = choicesOk && !submitting;
  const ctaNote = fetching
    ? "Waiting for the deck"
    : !imp
      ? "Add a deck to continue"
      : !choicesOk
        ? `${pendingLeft || 1} to sort out`
        : "";

  return (
    <div className={s.page}>
      <h1 className={s.h1}>Bring in a Commander deck</h1>
      <p className={s.intro}>
        Paste a link to a public or unlisted Archidekt deck, or paste a decklist or choose a .txt or .csv file. Cards
        are matched against your local card database.
      </p>

      <div className={s.columns}>
        <div className={s.left}>
          <InputCard
            tab={tab}
            onTab={chooseTab}
            link={{ url, onUrlChange: setUrl, onFetch: () => fetchDeck(url.trim()), fetching }}
            paste={{
              name: listName,
              onNameChange: setListName,
              text: listText,
              onTextChange: setListText,
              onRead: readList,
              onIssue: setIssue,
              fetching,
            }}
            issue={issue}
            onRetry={() => (tab === "link" ? fetchDeck(url.trim()) : readList())}
          />

          {imp?.status === "needs_input" && imp.pending_choices ? (
            <ChoicesPanel
              pending={imp.pending_choices}
              commander={commander}
              onCommander={setCommander}
              picks={picks}
              onPick={(index, oracleId) => setPicks((prev) => ({ ...prev, [index]: oracleId }))}
            />
          ) : null}

          {imp?.preview ? (
            <TargetSection
              preview={imp.preview}
              target={aim.target}
              prefilled={aim.prefilled}
              onTarget={chooseTarget}
              answers={answers}
              onAnswer={pickAnswer}
            />
          ) : null}
        </div>

        {/* "Visualise deck" closes the preview box, where the eye ends up (finding B7, canvas v6 Import board). */}
        <div className={s.right}>
          <PreviewPanel fetching={fetching} imp={imp}>
            <div className={s.cta}>
              {submitIssue ? (
                <div role="alert" className={`${s.issue} ${s.ctaIssue}`}>
                  {submitIssue}
                </div>
              ) : null}
              <span className={s.ctaNote}>{ctaNote}</span>
              <Button variant="primary" size="large" disabled={!canVisualise} onClick={visualise}>
                Visualise deck →
              </Button>
            </div>
          </PreviewPanel>
        </div>
      </div>
    </div>
  );
}
