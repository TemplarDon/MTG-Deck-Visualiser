import type { CardInsight, KeywordDef } from "@/api/client";
import { KeywordBadge } from "@/components/ui";
import { roleLabel, sourceLabel } from "./labels";
import s from "./insight.module.css";

type Tag = CardInsight["tags"][number];
type Removed = NonNullable<CardInsight["removed_by_ai"]>[number];

/** Keyword badge for an id, or the bare id when the deck's keyword list doesn't have it. */
function KeywordLabel({ id, keywords }: { id: string; keywords: Map<string, KeywordDef> }) {
  const kw = keywords.get(id);
  return kw ? <KeywordBadge keyword={kw} /> : <span>{id}</span>;
}

/** Keyword tags with their source, then the tags the AI removed, then a legend. */
export function InsightTags({
  tags,
  removed,
  keywords,
}: {
  tags: Tag[];
  removed: Removed[];
  keywords: Map<string, KeywordDef>;
}) {
  return (
    <>
      {tags.length === 0 ? (
        <p className={s.muted}>No keyword tags on this card.</p>
      ) : (
        <ul className={s.tagList}>
          {tags.map((tag) => (
            <li key={`${tag.keyword}-${tag.source}`} className={s.tagRow}>
              <KeywordLabel id={tag.keyword} keywords={keywords} />
              <span className={s.tagMeta}>
                <span className={s.role}>{roleLabel(tag.role)}</span>
                <span className={s.source}>{sourceLabel(tag.source)}</span>
              </span>
              {tag.source === "ai" && tag.reason ? <q className={s.reason}>{tag.reason}</q> : null}
            </li>
          ))}
        </ul>
      )}

      {removed.length > 0 ? (
        <>
          <h3 className={s.subhead}>Removed by the AI</h3>
          <ul className={s.tagList}>
            {removed.map((r) => (
              <li key={r.keyword} className={`${s.tagRow} ${s.struck}`}>
                <KeywordLabel id={r.keyword} keywords={keywords} />
                <q className={s.reason}>{r.reason}</q>
              </li>
            ))}
          </ul>
        </>
      ) : null}

      <p className={s.legend}>
        Rules text, Scryfall tag and Card type come from fixed rules. AI tags come from the card pass.
      </p>
    </>
  );
}
