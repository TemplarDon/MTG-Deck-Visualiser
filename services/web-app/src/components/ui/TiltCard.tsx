"use client";
/** A card picture that lifts and tilts under the mouse, with a foil shimmer that follows the pointer. */
import type { PointerEvent, ReactNode } from "react";
import s from "./TiltCard.module.css";

const MAX_DEG = 9;

function onMove(e: PointerEvent<HTMLSpanElement>) {
  if (e.pointerType === "touch" || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const el = e.currentTarget;
  // The wrapper never moves, so the pointer maths does not chase the tilted face.
  const r = el.getBoundingClientRect();
  const x = Math.min(1, Math.max(0, (e.clientX - r.left) / r.width));
  const y = Math.min(1, Math.max(0, (e.clientY - r.top) / r.height));
  el.style.setProperty("--mx", `${(x * 100).toFixed(1)}%`);
  el.style.setProperty("--my", `${(y * 100).toFixed(1)}%`);
  el.style.setProperty("--rx", `${((0.5 - y) * 2 * MAX_DEG).toFixed(2)}deg`);
  el.style.setProperty("--ry", `${((x - 0.5) * 2 * MAX_DEG).toFixed(2)}deg`);
  el.dataset.tilt = "on";
}

function onLeave(e: PointerEvent<HTMLSpanElement>) {
  delete e.currentTarget.dataset.tilt;
}

export function TiltCard({
  className = "",
  faceClassName = "",
  overlay,
  children,
  testId,
}: {
  className?: string;
  faceClassName?: string;
  /** Drawn above the shimmer, so chips and counts keep their colours. */
  overlay?: ReactNode;
  children: ReactNode;
  testId?: string;
}) {
  return (
    <span className={`${s.tilt} ${className}`} onPointerMove={onMove} onPointerLeave={onLeave}>
      <span className={`${s.face} ${faceClassName}`} data-testid={testId}>
        {children}
        <span className={s.foil} aria-hidden="true" />
        {overlay}
      </span>
    </span>
  );
}
