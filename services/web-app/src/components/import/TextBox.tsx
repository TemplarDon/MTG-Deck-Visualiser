"use client";
/** The "Paste or file" tab: an optional deck name, a decklist box, a file picker that fills the box, and Read list. */
import type { ChangeEvent } from "react";
import { Button } from "@/components/ui";
import { LIST_TOO_BIG, listFits, MAX_LIST_BYTES } from "./format";
import type { ImportIssue } from "./format";
import s from "./import.module.css";

type Props = {
  name: string;
  onNameChange: (value: string) => void;
  text: string;
  onTextChange: (value: string) => void;
  onRead: () => void;
  onIssue: (issue: ImportIssue) => void;
  fetching: boolean;
  hasIssue: boolean;
};

export function TextBox({ name, onNameChange, text, onTextChange, onRead, onIssue, fetching, hasIssue }: Props) {
  /** Reads the chosen file into the box in the browser. Files over the limit are refused before reading. */
  async function onFile(e: ChangeEvent<HTMLInputElement>) {
    const input = e.target;
    const file = input.files?.[0];
    input.value = "";
    if (!file) return;
    if (file.size > MAX_LIST_BYTES) {
      onIssue({ message: LIST_TOO_BIG });
      return;
    }
    onTextChange(await file.text());
  }

  return (
    <form
      noValidate
      className={s.form}
      onSubmit={(e) => {
        e.preventDefault();
        if (fetching || !text.trim()) return;
        if (!listFits(text)) {
          onIssue({ message: LIST_TOO_BIG });
          return;
        }
        onRead();
      }}
    >
      <div className={s.field}>
        <label htmlFor="list-name" className={s.fieldLabel}>
          Deck name <span className={s.optional}>(optional)</span>
        </label>
        <input
          id="list-name"
          type="text"
          value={name}
          onChange={(e) => onNameChange(e.target.value)}
          className={s.input}
          autoComplete="off"
        />
      </div>

      <div className={s.field}>
        <label htmlFor="list-text" className={s.fieldLabel}>
          Decklist
        </label>
        <textarea
          id="list-text"
          value={text}
          onChange={(e) => onTextChange(e.target.value)}
          rows={8}
          spellCheck={false}
          className={hasIssue ? `${s.textarea} ${s.inputWarn}` : s.textarea}
          aria-invalid={hasIssue ? true : undefined}
          aria-describedby="list-format"
          placeholder={"Commander\n1x Korvold, Fae-Cursed King\n\nMainboard\n1x Sol Ring"}
        />
      </div>

      <p id="list-format" className={s.hint}>
        One card per line, like <code className={s.code}>1x Sol Ring</code>, under Commander and Mainboard headers.
        Or a CSV with lines like <code className={s.code}>{'1,"Sol Ring"'}</code>.
      </p>

      <div className={s.listRow}>
        <div className={s.fileRow}>
          <label htmlFor="list-file" className={s.fileLabel}>
            Choose file
          </label>
          <input
            id="list-file"
            type="file"
            accept=".txt,.csv,text/plain,text/csv"
            onChange={onFile}
            className={s.fileInput}
          />
          <span className={s.hint}>.txt or .csv, up to 100 KB</span>
        </div>
        <Button type="submit" disabled={fetching || !text.trim()}>
          {fetching ? "Reading…" : "Read list"}
        </Button>
      </div>
    </form>
  );
}
