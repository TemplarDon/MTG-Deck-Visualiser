/**
 * Sizes and widths for the keyword map. Plain numbers only, so the layout and the nodes agree.
 * The text width is an estimate (14 px semibold, about 7.8 px a character); the browser lays out the real text.
 */

/** Keyword pills never get narrower or wider than these (before the card-count scale). */
const MIN_WIDTH = 120;
const MAX_WIDTH = 232;
/** Rough width of one character of the 14 px name, and the room for the colour bar, code tag and count badge. */
const CHAR_PX = 7.8;
const CHROME_PX = 84;
const LINE_PX = 20;
const PAD_PX = 14;

export type KeywordSize = {
  width: number;
  height: number;
  /** 1.0 for the fewest cards, 1.3 for the most. Scales the font and padding a little. */
  scale: number;
};

/** Smallest and largest card count among the keywords on the map. */
export function countRange(counts: number[]): { min: number; max: number } {
  return { min: Math.min(...counts), max: Math.max(...counts) };
}

/** Size of one keyword pill: wider with a longer name, a little bigger with more cards. */
export function keywordSize(name: string, count: number, range: { min: number; max: number }): KeywordSize {
  const spread = range.max - range.min;
  const scale = 1 + (spread > 0 ? (0.3 * (count - range.min)) / spread : 0);
  const natural = (name.length * CHAR_PX + CHROME_PX) * scale;
  const twoLines = natural > MAX_WIDTH;
  const width = Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, natural));
  const height = ((twoLines ? 2 : 1) * LINE_PX + PAD_PX) * scale;
  return { width, height, scale };
}

/**
 * Collision radius for the force layout. The layout only knows circles, so a pill counts as a circle
 * that reaches its corners, shrunk a little so the pills can sit close together.
 */
export function collisionRadius(size: KeywordSize): number {
  return Math.hypot(size.width / 2, size.height / 2) * 0.62;
}

/** Line width for a pair, from 1 px (weight 1) to 8 px (the heaviest pair), on a log scale. */
export function edgeStrokeWidth(weight: number, maxWeight: number): number {
  if (maxWeight <= 1 || weight <= 1) return 1;
  return 1 + (7 * Math.log(weight)) / Math.log(maxWeight);
}
