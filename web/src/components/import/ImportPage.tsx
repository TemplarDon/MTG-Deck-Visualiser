"use client";
/**
 * `/import`. With `?resume=<id>` it loads that import first and continues from its state;
 * otherwise it starts with an empty link box.
 */
import { useEffect } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { api } from "@/api/client";
import type { Import } from "@/api/client";
import { useAsync } from "@/components/ui";
import { FAILED_TEXT, importIssue } from "./format";
import { ImportFlow } from "./ImportFlow";
import s from "./import.module.css";

function LoadingState() {
  return (
    <div className={s.page} role="status">
      <span className="visually-hidden">Loading the import</span>
      <div className={`skel ${s.skelBlock}`} style={{ height: 240 }} />
    </div>
  );
}

export function ImportPage() {
  const router = useRouter();
  const resume = useSearchParams().get("resume");
  const resumed = useAsync<Import | null>(
    () => (resume ? api.getImport(Number(resume)) : Promise.resolve(null)),
    `import-${resume ?? "new"}`,
  );
  const saved = resume ? resumed.data ?? null : null;

  // An import that already became a deck goes straight to that deck.
  useEffect(() => {
    if (saved?.status === "done" && saved.deck_id != null) router.replace(`/decks/${saved.deck_id}`);
  }, [saved, router]);

  if (resume && (resumed.loading || saved?.status === "done")) return <LoadingState />;

  const initialIssue = resume && resumed.error
    ? importIssue(resumed.error)
    : saved?.status === "failed"
      ? { message: saved.error?.message ?? FAILED_TEXT }
      : null;
  const initialImport = saved && saved.status !== "failed" ? saved : null;

  return <ImportFlow key={resume ?? "new"} initialImport={initialImport} initialIssue={initialIssue} />;
}
