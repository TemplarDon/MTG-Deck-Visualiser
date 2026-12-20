/**
 * Marks a keyword the AI proposed (KeywordDef.ai_generated). Curated keywords get nothing extra.
 *
 *   {isAiKeyword(def) ? <AiKeywordTag /> : null}
 *
 * Deck themes carry no flag, so they are matched to the deck's keyword definitions by name (see aiThemeNames).
 */
import type { KeywordDef } from "@/api/client";
import s from "./AiKeyword.module.css";

export const AI_KEYWORD_TITLE = "AI-generated keyword";

export function isAiKeyword(keyword: Pick<KeywordDef, "ai_generated"> | null | undefined): boolean {
  return keyword?.ai_generated === true;
}

/** Names of the deck themes that are AI-proposed keywords, matched case-insensitively by keyword name. */
export function aiThemeNames(themes: { name: string }[] | undefined, keywords: KeywordDef[] | undefined): Set<string> {
  const ai = new Set((keywords ?? []).filter(isAiKeyword).map((k) => k.name.toLowerCase()));
  return new Set((themes ?? []).filter((t) => ai.has(t.name.toLowerCase())).map((t) => t.name));
}

export function AiKeywordTag({ className }: { className?: string }) {
  return (
    <span className={[s.tag, className ?? ""].join(" ")} title={AI_KEYWORD_TITLE}>
      <span aria-hidden="true">AI</span>
      <span className="visually-hidden">{AI_KEYWORD_TITLE}</span>
    </span>
  );
}
