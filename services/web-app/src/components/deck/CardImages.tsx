"use client";
import { useEffect, useRef, useState } from "react";
import type { AnalysedCard } from "@/api/client";
import { Badge } from "@/components/ui";
import { CARD_SIZES, type CardSize } from "./useDeckView";
import s from "./deck.module.css";
import { TiltCard } from "@/components/ui/TiltCard";

/** Image URLs already requested (by the grid or the prefetcher), so nothing is fetched twice. */
const requested = new Set<string>();

/** Full card image: normal, then large, then small. Null when the card has no image_uris (e.g. double-faced). */
export function cardImageUrl(card: AnalysedCard): string | null {
  const u = card.image_uris;
  return u?.normal ?? u?.large ?? u?.small ?? null;
}

// One shared observer: when a tile comes within ~1.5 screens it is fetched in an idle moment.
let observer: IntersectionObserver | null = null;
const urlOf = new WeakMap<Element, string>();

function prefetch(url: string) {
  if (requested.has(url)) return;
  requested.add(url);
  const img = new Image();
  img.decoding = "async";
  img.src = url;
}

function prefetchObserver(): IntersectionObserver | null {
  if (observer || typeof IntersectionObserver === "undefined") return observer;
  const idle: (cb: () => void) => void =
    "requestIdleCallback" in window ? (cb) => window.requestIdleCallback(cb) : (cb) => window.setTimeout(cb, 200);
  observer = new IntersectionObserver(
    (entries) => {
      for (const e of entries) {
        if (!e.isIntersecting) continue;
        const url = urlOf.get(e.target);
        observer?.unobserve(e.target);
        if (url) idle(() => prefetch(url));
      }
    },
    { rootMargin: "1500px 0px" },
  );
  return observer;
}

/** One card as a full image in a button. `priority` marks the first visible row. */
export function CardTile({
  card,
  selected,
  dim,
  priority,
  onSelect,
}: {
  card: AnalysedCard;
  selected: boolean;
  dim: boolean;
  priority: boolean;
  onSelect: (oracleId: string) => void;
}) {
  const url = cardImageUrl(card);
  const [failed, setFailed] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const btn = useRef<HTMLButtonElement>(null);
  const img = useRef<HTMLImageElement>(null);

  // Prefetch the image when the tile is about to scroll into range.
  useEffect(() => {
    const el = btn.current;
    if (!el || !url || priority || requested.has(url)) return;
    const o = prefetchObserver();
    if (!o) return;
    urlOf.set(el, url);
    o.observe(el);
    return () => o.unobserve(el);
  }, [url, priority]);

  // An image already in the cache can finish before React attaches onLoad.
  useEffect(() => {
    if (url) requested.add(url);
    const el = img.current;
    // Syncing with the DOM image state, which React cannot observe.
    if (el?.complete && el.naturalWidth > 0) setLoaded(true);
  }, [url]);

  const showImage = url && !failed;
  return (
    <button
      ref={btn}
      type="button"
      className={`${s.tile} ${selected ? s.tileOn : ""} ${dim ? s.rowDim : ""}`}
      aria-pressed={selected}
      onClick={() => onSelect(card.oracle_id)}
    >
      <TiltCard
        faceClassName={s.tileFace}
        testId="card-face"
        overlay={
          <>
            {card.qty > 1 ? <span className={`${s.tileQty} mono`}>×{card.qty}</span> : null}
            {card.badges.length > 0 ? (
              <span className={s.tileBadges}>
                {card.badges.map((b) => (
                  <Badge key={b} kind={b} />
                ))}
              </span>
            ) : null}
          </>
        }
      >
        {showImage ? (
          <>
            {!loaded ? <span className={`skel ${s.tileSkel}`} aria-hidden="true" /> : null}
            {/* Scryfall serves these with long cache headers, so the URL is used as-is (see CardImages notes). */}
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              ref={img}
              className={s.tileImg}
              src={url}
              alt={card.name}
              width={488}
              height={680}
              loading={priority ? "eager" : "lazy"}
              decoding="async"
              fetchPriority={priority ? "high" : "low"}
              onLoad={() => setLoaded(true)}
              onError={() => setFailed(true)}
            />
          </>
        ) : (
          <span className={s.tileFallback} data-testid="card-fallback">
            <span className={s.tileFallbackName}>{card.name}</span>
            <span className={s.tileFallbackType}>{card.type_line}</span>
          </span>
        )}
      </TiltCard>
    </button>
  );
}

export function sizeWidth(size: CardSize): number {
  return CARD_SIZES.find((x) => x.id === size)?.width ?? 220;
}
