import { randomUUID } from "node:crypto";
import { mkdir, readFile, rename, writeFile } from "node:fs/promises";
import path from "node:path";
import type { NextRequest } from "next/server";

/**
 * Card pictures from a copy on this computer. Scryfall's image server is a quarter of a second away from here, so a
 * deck of them takes seconds; from disk it takes well under one. For a picture not kept yet the answer is empty: the
 * page then loads it from Scryfall itself (components/ui/cardImage.ts), and the copy is made shortly after, out of the
 * way. Not a redirect: the browser would keep those in the same queue of 6 as the app's own requests, and page changes
 * would wait for the pictures. CARD_IMAGE_DIR says where the copies go. Without it (local dev, tests) nothing is kept.
 */
const DIR = process.env.CARD_IMAGE_DIR;
const SCRYFALL = "https://cards.scryfall.io";
// The only shape accepted: it becomes both a file name and a Scryfall URL.
const PICTURE = /^(grid|small|normal|large|art_crop)\/(front|back)\/[0-9a-f]\/[0-9a-f]\/([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})\.(webp|jpg)$/;
const VERSION = /^\?(\d{1,12})=?$/; // Next hands "?123" over as "?123="

const COPY_DELAY_MS = 8000;
const COPIES_AT_ONCE = 4;
const waiting = new Map<string, string>(); // file name -> Scryfall URL
const copying = new Set<string>();
let timer: NodeJS.Timeout | undefined;

export async function GET(request: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  const picture = (await params).path.join("/");
  const match = PICTURE.exec(picture);
  const query = request.nextUrl.search;
  const version = VERSION.exec(query)?.[1];
  if (!match || (query && !version)) return new Response("Not found.", { status: 404 });
  const [, kind, side, id, ext] = match;
  const url = `${SCRYFALL}/${picture}${version ? `?${version}` : ""}`;

  if (DIR) {
    const name = `${kind}-${side}-${id}-${version ?? "0"}.${ext}`;
    try {
      return new Response(new Uint8Array(await readFile(path.join(DIR, name))), {
        headers: {
          "Content-Type": ext === "webp" ? "image/webp" : "image/jpeg",
          // The version is part of the URL, so a picture never changes under its address.
          "Cache-Control": "public, max-age=31536000, immutable",
        },
      });
    } catch {
      copyLater(name, url);
    }
  }
  return new Response(null, { status: 204, headers: { "Cache-Control": "no-store" } });
}

/** Waits for a quiet moment, so the copies don't compete with the page that is loading. */
function copyLater(name: string, url: string) {
  if (copying.has(name)) return;
  waiting.set(name, url);
  clearTimeout(timer);
  timer = setTimeout(copyNext, COPY_DELAY_MS);
}

function copyNext() {
  for (const [name, url] of waiting) {
    if (copying.size >= COPIES_AT_ONCE) return;
    waiting.delete(name);
    copying.add(name);
    copy(name, url)
      .catch((e) => console.warn(`card picture not kept: ${name}: ${e}`)) // asked for again on the next view
      .finally(() => {
        copying.delete(name);
        copyNext();
      });
  }
}

async function copy(name: string, url: string) {
  const res = await fetch(url, {
    headers: { "User-Agent": "mtg-deck-visualiser/1.0", Accept: "image/*" },
    signal: AbortSignal.timeout(30_000),
    cache: "no-store",
  });
  if (!res.ok || !res.headers.get("content-type")?.startsWith("image/")) throw new Error(`answer ${res.status}`);
  const bytes = new Uint8Array(await res.arrayBuffer());
  await mkdir(DIR!, { recursive: true });
  // Written under another name first, so a half-written file is never served.
  const part = path.join(DIR!, `${randomUUID()}.part`);
  await writeFile(part, bytes);
  await rename(part, path.join(DIR!, name));
}
