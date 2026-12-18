"use client";
import { useEffect, useRef, useState } from "react";

function reducedMotion(): boolean {
  return typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}

/**
 * The number to show while counting up from `from` to `target`, easing out. A later change of target
 * counts on from what is shown. Shows the target at once when `animate` is false or motion is reduced.
 */
export function useCountUp(target: number, { from = 0, animate = true, duration = 900 } = {}): number {
  const [value, setValue] = useState(() => (animate && !reducedMotion() ? from : target));
  const shown = useRef(value);

  useEffect(() => {
    const start = shown.current;
    if (start === target) return;
    const ms = reducedMotion() ? 0 : duration;
    let began: number | null = null;
    let frame = window.requestAnimationFrame(function tick(now) {
      began ??= now;
      const p = ms === 0 ? 1 : Math.min(1, (now - began) / ms);
      shown.current = p === 1 ? target : start + (target - start) * (1 - (1 - p) ** 3);
      setValue(shown.current);
      if (p < 1) frame = window.requestAnimationFrame(tick);
    });
    return () => window.cancelAnimationFrame(frame);
  }, [target, duration]);

  return value;
}
