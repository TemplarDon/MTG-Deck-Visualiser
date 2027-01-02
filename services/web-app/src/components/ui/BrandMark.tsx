/** The Commander Constellate mark ("Five colours"): the five mana colours, W U B R G clockwise from
 *  the top, each joined to the gold commander star at the centre. The favicon is app/icon.svg. */

const POINTS: [number, number][] = [
  [22.0, 8.0],
  [36.3, 18.4],
  [30.8, 35.1],
  [13.2, 35.1],
  [7.7, 18.4],
];
const COLOURS = ["var(--mana-w-bg)", "var(--mana-u-bg)", "var(--mana-b-bg)", "var(--mana-r-bg)", "var(--mana-g-bg)"];
const RING = "M22.0 8.0 L36.3 18.4 L30.8 35.1 L13.2 35.1 L7.7 18.4 Z";
const STAR = "M22 16 L24.0 21.0 L29 23 L24.0 25.0 L22 30 L20.0 25.0 L15 23 L20.0 21.0 Z";

export function BrandMark({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 44 44" aria-hidden="true">
      <path d={RING} fill="none" stroke="var(--star-line)" strokeWidth="1.2" />
      {POINTS.map(([x, y]) => (
        <path key={`s${x}`} d={`M${x} ${y} L22 23`} stroke="#9fb0ff" strokeOpacity="0.6" strokeWidth="1.2" />
      ))}
      {POINTS.map(([x, y], i) => (
        <circle key={`d${x}`} cx={x} cy={y} r="3" fill={COLOURS[i]} />
      ))}
      <path d={STAR} fill="var(--accent)" />
    </svg>
  );
}
