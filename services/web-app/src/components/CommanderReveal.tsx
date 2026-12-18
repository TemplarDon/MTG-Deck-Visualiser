"use client";
/** The top bar's commander picture: it starts as a Magic card back and flips over to reveal the commander. */
import { useCallback, useEffect, useState } from "react";
import styles from "./AppHeader.module.css";

/** Scryfall's copy of the Magic card back. */
const CARD_BACK = "https://backs.scryfall.io/small/0/a/0aeebaf5-8c7d-4636-9e82-8c27447861f7.jpg";

export function CommanderReveal({ src, onReveal }: { src: string; onReveal: () => void }) {
  // Flip only once both pictures have loaded (or failed), so it never turns over to a blank.
  const [done, setDone] = useState({ face: false, back: false });
  const [failed, setFailed] = useState(false);
  const revealed = done.face && done.back;

  useEffect(() => {
    if (revealed) onReveal();
  }, [revealed, onReveal]);

  const settle = useCallback((side: "face" | "back") => {
    setDone((d) => (d[side] ? d : { ...d, [side]: true }));
  }, []);
  // A cached image can finish before React attaches onLoad.
  const faceRef = useCallback((el: HTMLImageElement | null) => {
    if (el?.complete) settle("face");
  }, [settle]);
  const backRef = useCallback((el: HTMLImageElement | null) => {
    if (el?.complete) settle("back");
  }, [settle]);

  return (
    <span
      aria-hidden="true"
      className={styles.flip}
      data-testid="commander-reveal"
      data-revealed={revealed || undefined}
    >
      <span className={styles.flipInner}>
        {failed ? (
          <span className={`${styles.swatchLarge} ${styles.flipFace}`} />
        ) : (
          // Plain img on purpose: Scryfall URLs are used as-is.
          // eslint-disable-next-line @next/next/no-img-element
          <img
            ref={faceRef}
            alt=""
            src={src}
            className={`${styles.swatchLarge} ${styles.swatchImg} ${styles.flipFace}`}
            onLoad={() => settle("face")}
            onError={() => {
              setFailed(true);
              settle("face");
            }}
          />
        )}
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          ref={backRef}
          alt=""
          src={CARD_BACK}
          className={`${styles.swatchLarge} ${styles.swatchImg} ${styles.flipBack}`}
          onLoad={() => settle("back")}
          onError={() => settle("back")}
        />
      </span>
    </span>
  );
}
