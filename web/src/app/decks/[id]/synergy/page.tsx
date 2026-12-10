"use client";

import { Suspense } from "react";
import { SynergyPage } from "@/components/synergy/SynergyPage";
import styles from "@/components/synergy/synergy.module.css";

/** /decks/[id]/synergy: the Synergy workspace. The Suspense boundary is needed for useSearchParams. */
export default function Page() {
  return (
    <Suspense fallback={<div className={`skel ${styles.skeleton}`} />}>
      <SynergyPage />
    </Suspense>
  );
}
