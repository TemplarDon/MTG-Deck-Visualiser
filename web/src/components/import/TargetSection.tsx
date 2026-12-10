"use client";
/** Optional bracket aim: the six-way picker, the Bracket 4 warning and the intent questions. */
import { BRACKET_NAMES } from "@/api/client";
import type { ImportPreview } from "@/api/client";
import { bracketWarning } from "./format";
import type { Answers } from "./format";
import s from "./import.module.css";

const TARGETS: { value: string; num: string; name: string }[] = [
  ...[1, 2, 3, 4, 5].map((n) => ({ value: String(n), num: String(n), name: BRACKET_NAMES[n] })),
  { value: "?", num: "?", name: "Not sure" },
];

type Question = {
  key: keyof Answers;
  label: string;
  options: { label: string; value: string | boolean }[];
};

/** The intent questions for this preview. The combo question only appears when there is a combo. */
function questionsFor(preview: ImportPreview): Question[] {
  const questions: Question[] = [
    {
      key: "win_turn",
      label: "On a good draw, which turn does it win or take over?",
      options: [
        { label: "By turn 4", value: "by_4" },
        { label: "Turns 5–6", value: "5_6" },
        { label: "Turns 7–8", value: "7_8" },
        { label: "Turn 9+", value: "9_plus" },
      ],
    },
    {
      key: "is_cedh",
      label: "Is it built for competitive (cEDH) play?",
      options: [
        { label: "Yes", value: true },
        { label: "No", value: false },
      ],
    },
  ];
  if (preview.two_card_combos > 0) {
    questions.push({
      key: "combo_timing",
      label: "When do you go for the combo?",
      options: [
        { label: "Early", value: "early" },
        { label: "Late", value: "late" },
        { label: "Not a plan", value: "none" },
      ],
    });
  }
  return questions;
}

type Props = {
  preview: ImportPreview;
  target: string;
  prefilled: boolean;
  onTarget: (value: string) => void;
  answers: Answers;
  onAnswer: (key: keyof Answers, value: string | boolean) => void;
};

export function TargetSection({ preview, target, prefilled, onTarget, answers, onAnswer }: Props) {
  const warning = bracketWarning(target, preview);

  return (
    <section aria-labelledby="intent-h" className={s.card}>
      <div>
        <div className={s.titleRow}>
          <h2 id="intent-h" className={s.h2}>
            What bracket are you aiming for?
          </h2>
          <span className={s.optional}>Optional · change it later in Bracket check</span>
        </div>
        <p className={s.lead}>
          The app estimates a bracket from the cards. Your answers can raise the estimate, never lower it, and let it
          flag cards that don&apos;t fit your aim.
        </p>
      </div>

      <div role="radiogroup" aria-label="Target bracket" className={s.targets}>
        {TARGETS.map((t) => {
          const on = t.value === target;
          return (
            <button
              key={t.value}
              type="button"
              role="radio"
              aria-checked={on}
              onClick={() => onTarget(t.value)}
              className={on ? `${s.target} ${s.targetOn}` : s.target}
            >
              <span className={s.targetNum}>{t.num}</span>
              <span className={s.targetName}>{t.name}</span>
            </button>
          );
        })}
      </div>

      {prefilled ? <div className={s.prefill}>Pre-filled from the bracket set on the Archidekt deck.</div> : null}

      {warning ? (
        <div className={s.warnBox}>
          <span className={s.warnMark} aria-hidden="true">
            !
          </span>
          <span>{`${warning} You can still import. Bracket check will show what to cut.`}</span>
        </div>
      ) : null}

      {target !== "?" ? (
        <div className={s.more}>
          {questionsFor(preview).map((q) => (
            <div key={q.key}>
              <div className={s.question}>{q.label}</div>
              <div role="radiogroup" aria-label={q.label} className={s.options}>
                {q.options.map((o) => {
                  const on = answers[q.key] === o.value;
                  return (
                    <button
                      key={String(o.value)}
                      type="button"
                      role="radio"
                      aria-checked={on}
                      onClick={() => onAnswer(q.key, o.value)}
                      className={on ? `${s.option} ${s.optionOn}` : s.option}
                    >
                      {o.label}
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      ) : null}
    </section>
  );
}
