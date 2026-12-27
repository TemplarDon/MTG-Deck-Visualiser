import type { components } from "@/api/schema";

type Images = { [K in keyof components["schemas"]["ImageUris"]]?: string | null } | null | undefined;

/**
 * Which picture of a card to load, and from where. Every page must use these, so the same card is the same URL and
 * comes from the browser cache. The built app asks its own /card-images, which keeps copies (app/card-images). The dev
 * server keeps none and is slow to answer a deck's worth of requests, which holds up page changes, so it goes direct.
 */
const KEEPS_COPIES = process.env.NODE_ENV === "production";
const SCRYFALL = "https://cards.scryfall.io/";
const OURS = "/card-images/";

/** Where to get a picture we turned out to have no copy of. Null when the address is not one of ours. */
function withoutCopy(src: string): string | null {
  const at = src.indexOf(OURS);
  return at < 0 ? null : SCRYFALL + src.slice(at + OURS.length);
}

// For every <img> in the app: no copy, so load it from Scryfall. Caught on the way down, so the component's own onError
// only hears of it when Scryfall fails too. Pictures made with new Image() are not in the page: use newPicture().
if (typeof document !== "undefined") {
  document.addEventListener(
    "error",
    (e) => {
      if (!(e.target instanceof HTMLImageElement)) return;
      const url = withoutCopy(e.target.src);
      if (!url) return;
      e.stopImmediatePropagation();
      e.target.src = url;
    },
    true,
  );
}

function kept(url: string | null | undefined): string | undefined {
  if (!url) return undefined;
  return KEEPS_COPIES ? url.replace(SCRYFALL, OURS) : url;
}

/** A picture outside the page, for drawing on a canvas or loading ahead. */
export function newPicture(src: string): HTMLImageElement {
  const img = new Image();
  img.decoding = "async";
  img.onerror = () => {
    const url = withoutCopy(img.src);
    if (url) img.src = url;
  };
  img.src = src;
  return img;
}

/** WebP first: same picture and size as the JPEG, about 40% fewer bytes. Older card data may lack it. */
export function fullCardImage(u: Images): string | undefined {
  return kept(u?.grid ?? u?.normal ?? u?.large ?? u?.small);
}

/** For the one big picture on a page. */
export function largeCardImage(u: Images): string | undefined {
  return kept(u?.large) ?? fullCardImage(u);
}

/** 146px wide, for thumbnails. */
export function smallCardImage(u: Images): string | undefined {
  return kept(u?.small);
}

/** The painting alone, without the card frame. */
export function artImage(u: Images): string | undefined {
  return kept(u?.art_crop);
}
