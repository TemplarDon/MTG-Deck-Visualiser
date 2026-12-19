import type { CardInsight, KeywordDef } from "@/api/client";
import s from "./breakdown.module.css";

export type PairLink = NonNullable<CardInsight["partners"][number]["links"]>[number];

const num = (n: number) => String(Math.round(n * 100) / 100);

/** Why a pair scores what it does: each keyword link with its factors. Every "a" figure is this card's. */
export function LinkBreakdown({
  links,
  combo,
  keywords,
  self,
  partner,
}: {
  links: PairLink[];
  combo?: boolean;
  keywords: Map<string, KeywordDef>;
  self: string;
  partner: string;
}) {
  const name = (id: string) => keywords.get(id)?.name ?? id;
  const engine = (factor: number) => (factor === 1 ? "engine" : "one-shot");
  return (
    <div className={s.box}>
      {combo ? <p className={s.note}>A Commander Spellbook combo, so the pair is set to 100.</p> : null}
      <ul className={s.links}>
        {links.map((l) => {
          const b = l.breakdown;
          return (
            <li key={`${l.keyword}-${l.partner_keyword}`} className={s.link}>
              <p className={s.title}>
                {name(l.keyword)} + {name(l.partner_keyword)}
                {b ? <span className={s.value}>{num(b.value)}</span> : null}
              </p>
              {b ? (
                <dl className={s.factors}>
                  <dt>Keyword relation</dt>
                  <dd>weight {b.relation_weight} of 3</dd>
                  <dt>Roles</dt>
                  <dd>
                    {num(b.role_fit)} · {b.role_fit === 1 ? "one enables, one pays off" : "no clear enabler and payoff"}
                  </dd>
                  <dt>{self}</dt>
                  <dd>
                    {num(b.engine_a)} {engine(b.engine_a)} · {num(b.cost_a)} cost
                  </dd>
                  <dt>{partner}</dt>
                  <dd>
                    {num(b.engine_b)} {engine(b.engine_b)} · {num(b.cost_b)} cost
                  </dd>
                </dl>
              ) : null}
            </li>
          );
        })}
      </ul>
      <p className={s.note}>
        A link is weight ÷ 3 × roles × both engine figures × the average cost figure. Links add up strongest first, each
        counting half as much as the one before, and the total is scaled to 0 to 90.
      </p>
    </div>
  );
}
