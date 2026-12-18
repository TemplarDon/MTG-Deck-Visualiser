"use client";
/** The one full-card pop-up of the app. It listens for hover and keyboard focus on any [data-card] element. */
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { CARD_HOVER_EVENT, cardPicture, type CardHover } from "./cardRegistry";
import s from "./CardPreview.module.css";

const WIDTH = 250;
const HEIGHT = 349;
const NOTE_HEIGHT = 58;
const GAP = 14;
const DELAY_MS = 90;
/** Wider than this, the pop-up sits beside the pointer instead of beside the whole element. */
const WIDE = 360;

type Shown = { id: string; url: string; name: string; note?: string; left: number; top: number; path: string };

function place(left: number, right: number, middle: number, height: number) {
  const fitsRight = right + GAP + WIDTH <= window.innerWidth - 8;
  const x = fitsRight ? right + GAP : left - GAP - WIDTH;
  const clamp = (v: number, max: number) => Math.max(8, Math.min(v, max));
  return { left: clamp(x, window.innerWidth - WIDTH - 8), top: clamp(middle - height / 2, window.innerHeight - height - 8) };
}

export function CardPreview() {
  const pathname = usePathname();
  const [shown, setShown] = useState<Shown | null>(null);

  useEffect(() => {
    const pointer = { x: 0, y: 0 };
    let timer: number | undefined;
    let source: Element | "canvas" | null = null;

    function hide() {
      window.clearTimeout(timer);
      source = null;
      setShown(null);
    }

    function show(id: string, note: string | undefined, anchor: Element | "canvas") {
      window.clearTimeout(timer);
      source = anchor;
      const card = cardPicture(id);
      if (!card) return setShown(null);
      timer = window.setTimeout(() => {
        let box = { left: pointer.x, right: pointer.x, middle: pointer.y };
        if (anchor !== "canvas") {
          if (!anchor.isConnected) return;
          const r = anchor.getBoundingClientRect();
          if (r.width <= WIDE) box = { left: r.left, right: r.right, middle: r.top + r.height / 2 };
          else if (!anchor.matches(":hover")) box = { left: r.left, right: r.left + WIDE, middle: r.top + r.height / 2 };
        }
        setShown({ id, note, ...card, ...place(box.left, box.right, box.middle, note ? HEIGHT + NOTE_HEIGHT : HEIGHT), path: window.location.pathname });
      }, DELAY_MS);
    }

    function fromElement(target: EventTarget | null) {
      return target instanceof Element ? target.closest<HTMLElement>("[data-card]") : null;
    }

    function onOver(e: PointerEvent) {
      if (e.pointerType === "touch") return;
      pointer.x = e.clientX;
      pointer.y = e.clientY;
      const el = fromElement(e.target);
      if (el) {
        if (el !== source) show(el.dataset.card!, el.dataset.cardNote, el);
      } else if (source !== "canvas" || !(e.target instanceof HTMLCanvasElement)) {
        hide();
      }
    }
    function onMove(e: PointerEvent) {
      pointer.x = e.clientX;
      pointer.y = e.clientY;
    }
    function onFocus(e: FocusEvent) {
      const t = e.target;
      if (!(t instanceof Element) || !t.matches(":focus-visible")) return;
      // The name may be the focused control itself, or a span inside it.
      const el = fromElement(t) ?? t.querySelector<HTMLElement>("[data-card]");
      if (el) show(el.dataset.card!, el.dataset.cardNote, el);
      else hide();
    }
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") hide();
    }
    function onCanvas(e: Event) {
      const hover = (e as CustomEvent<CardHover>).detail;
      if (hover) show(hover.id, hover.note, "canvas");
      else if (source === "canvas") hide();
    }

    document.addEventListener("pointerover", onOver);
    document.addEventListener("pointermove", onMove, { passive: true });
    document.addEventListener("focusin", onFocus);
    document.addEventListener("focusout", hide);
    document.addEventListener("keydown", onKey);
    document.addEventListener("scroll", hide, { capture: true, passive: true });
    document.documentElement.addEventListener("pointerleave", hide);
    window.addEventListener(CARD_HOVER_EVENT, onCanvas);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("pointerover", onOver);
      document.removeEventListener("pointermove", onMove);
      document.removeEventListener("focusin", onFocus);
      document.removeEventListener("focusout", hide);
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("scroll", hide, { capture: true });
      document.documentElement.removeEventListener("pointerleave", hide);
      window.removeEventListener(CARD_HOVER_EVENT, onCanvas);
    };
  }, []);

  // A pop-up left over from the page before is not drawn.
  if (!shown || shown.path !== pathname) return null;
  return (
    <div className={s.preview} style={{ left: shown.left, top: shown.top, width: WIDTH }} data-testid="card-preview" aria-hidden="true">
      <div className={s.face}>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img key={shown.url} className={`cardback ${s.img}`} src={shown.url} alt={shown.name} width={WIDTH} height={HEIGHT} />
      </div>
      {shown.note ? <div className={s.note}>{shown.note}</div> : null}
    </div>
  );
}
