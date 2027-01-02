/**
 * Token colours for drawing on a canvas, which can't read CSS variables. Read from tokens.css once, on first use in
 * the browser, so a theme change reaches the canvases too (build plan step 9, finding C3).
 */
export type CanvasColours = { strong: string; text: string; surface: string; neutral: string };

const FALLBACK: CanvasColours = { strong: "#f7f8ff", text: "#e9ebf5", surface: "#141a2e", neutral: "#8e94a2" };
let cached: CanvasColours | null = null;

export function canvasColours(): CanvasColours {
  if (cached) return cached;
  if (typeof document === "undefined") return FALLBACK;
  const css = getComputedStyle(document.documentElement);
  const read = (name: string, fallback: string) => css.getPropertyValue(name).trim() || fallback;
  cached = {
    strong: read("--text-strong", FALLBACK.strong),
    text: read("--text", FALLBACK.text),
    surface: read("--surface", FALLBACK.surface),
    neutral: FALLBACK.neutral,
  };
  return cached;
}

/** The neutral grey for a keyword or card with no colour of its own. */
export const NEUTRAL_COLOUR = FALLBACK.neutral;
