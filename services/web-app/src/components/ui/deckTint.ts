/** The deck tint: one chart colour per deck, from its commander's colour identity (build plan step 3).
 *  One colour uses that mana colour. Two or more blend, with black counted at half weight so the
 *  blend keeps some colour. Colourless decks are silver. Values match the --mana-*-bg tokens. */

const MANA: Record<string, [number, number, number]> = {
  W: [0xf3, 0xe7, 0xb8],
  U: [0x9c, 0xc3, 0xec],
  B: [0xc7, 0xbf, 0xb5],
  R: [0xf2, 0xa1, 0x84],
  G: [0x9e, 0xd3, 0xae],
  C: [0xd5, 0xd1, 0xc8],
};

export function deckTint(colors: string[]): string {
  const known = colors.map((c) => c.toUpperCase()).filter((c) => c in MANA && c !== "C");
  if (known.length === 0) return hex(MANA.C);
  if (known.length === 1) return hex(MANA[known[0]]);
  let total = 0;
  const sum = [0, 0, 0];
  for (const c of known) {
    const w = c === "B" ? 0.5 : 1;
    total += w;
    MANA[c].forEach((v, i) => (sum[i] += v * w));
  }
  return hex(sum.map((v) => v / total) as [number, number, number]);
}

function hex(rgb: [number, number, number] | number[]): string {
  return "#" + rgb.map((v) => Math.round(v).toString(16).padStart(2, "0")).join("");
}
