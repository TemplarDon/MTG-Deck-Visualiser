"use client";
/**
 * A small "i" button next to a keyword. Hover, focus or click opens a popup explaining what the keyword means,
 * what an enabler of it is and what a payoff of it is (from config/rules/keywords.yaml via the API).
 * Missing descriptions fall back to a plain generic sentence, so the popup works before every keyword has them.
 *
 *   <KeywordInfo keyword={def} />
 *
 * The popup is position: fixed, so it is never clipped by a scrolling panel or a graph canvas.
 */
import { useEffect, useId, useRef, useState } from "react";
import type { KeywordDef } from "@/api/client";
import s from "./KeywordInfo.module.css";
import { AiKeywordTag, isAiKeyword } from "./AiKeyword";

type Def = KeywordDef & { enabler_description?: string | null; payoff_description?: string | null };

const WIDTH = 300;

export function KeywordInfo({ keyword }: { keyword: KeywordDef }) {
  const k = keyword as Def;
  const [open, setOpen] = useState(false);
  const [pinned, setPinned] = useState(false); // opened by click: stays until clicked away
  const [pos, setPos] = useState<{ left: number; top: number; above: boolean }>({ left: 0, top: 0, above: false });
  const button = useRef<HTMLButtonElement>(null);
  const popup = useRef<HTMLDivElement>(null);
  const id = useId();

  function place() {
    const r = button.current?.getBoundingClientRect();
    if (!r) return;
    const left = Math.min(Math.max(8, r.left + r.width / 2 - WIDTH / 2), window.innerWidth - WIDTH - 8);
    const above = r.bottom + 220 > window.innerHeight && r.top > 240;
    setPos({ left, top: above ? r.top - 8 : r.bottom + 8, above });
  }

  function show() {
    place();
    setOpen(true);
  }

  useEffect(() => {
    if (!open) return;
    const close = () => {
      setOpen(false);
      setPinned(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        close();
        button.current?.focus();
      }
    };
    const onDown = (e: MouseEvent) => {
      const t = e.target as Node;
      if (!button.current?.contains(t) && !popup.current?.contains(t)) close();
    };
    window.addEventListener("keydown", onKey);
    window.addEventListener("mousedown", onDown);
    window.addEventListener("scroll", close, true);
    window.addEventListener("resize", close);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("mousedown", onDown);
      window.removeEventListener("scroll", close, true);
      window.removeEventListener("resize", close);
    };
  }, [open]);

  const name = k.name;
  const lower = name.toLowerCase();
  const meaning = k.definition || `${name} is one of the deck's keyword mechanics.`;
  const enabler = k.enabler_description || `Cards that make ${lower} happen or produce it.`;
  const payoff = k.payoff_description || `Cards that get better or trigger when ${lower} happens.`;

  return (
    <span className={s.wrap}>
      <button
        ref={button}
        type="button"
        className={`nodrag ${s.button}`}
        aria-label={`What ${name} means`}
        aria-expanded={open}
        aria-describedby={open ? id : undefined}
        onMouseEnter={() => !pinned && show()}
        onMouseLeave={() => !pinned && setOpen(false)}
        onFocus={() => !pinned && show()}
        onBlur={() => !pinned && setOpen(false)}
        onClick={(e) => {
          e.stopPropagation();
          if (pinned) {
            setPinned(false);
            setOpen(false);
          } else {
            show();
            setPinned(true);
          }
        }}
      >
        <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true">
          <circle cx="8" cy="8" r="6.6" />
          <path d="M8 7.2v4" strokeLinecap="round" />
          <circle cx="8" cy="4.9" r="0.6" fill="currentColor" stroke="none" />
        </svg>
      </button>
      {open ? (
        <div
          ref={popup}
          id={id}
          role="tooltip"
          className={s.popup}
          style={{
            left: pos.left,
            top: pos.top,
            width: WIDTH,
            transform: pos.above ? "translateY(-100%)" : undefined,
            borderTopColor: k.color,
          }}
        >
          <div className={s.head}>
            <span className={s.abbr} style={{ background: k.color }}>
              {k.abbr}
            </span>
            <span className={s.name}>{name}</span>
            {isAiKeyword(k) ? <AiKeywordTag /> : null}
            <span className={s.kind}>{k.engine ? "Theme keyword" : "Support keyword"}</span>
          </div>
          <p className={s.meaning}>{meaning}</p>
          <dl className={s.roles}>
            <dt>Enabler</dt>
            <dd>{enabler}</dd>
            <dt>Payoff</dt>
            <dd>{payoff}</dd>
          </dl>
        </div>
      ) : null}
    </span>
  );
}
