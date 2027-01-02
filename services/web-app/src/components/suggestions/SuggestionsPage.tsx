"use client";
/**
 * Suggestions: cards to add (by gap in the deck's engine, or by category) and, as a separate list, cards to
 * consider cutting. Either can go on the trial list, which shows the deck before and after. The engine picks every
 * card; the AI only explains one when its button is pressed.
 */
import Link from "next/link";
import { useState } from "react";
import type { ReactNode } from "react";
import { useParams } from "next/navigation";
import { api } from "@/api/client";
import type { DeckDetail, SuggestedCard, Suggestions } from "@/api/client";
import { Badge, ErrorState, useAsync } from "@/components/ui";
import { registerCards } from "@/components/ui/cardRegistry";
import { cardsById } from "@/components/deck/model";
import { Reason } from "./Reason";
import { TrialPanel } from "./TrialPanel";
import { useReasons } from "./useReasons";
import { useTrial } from "./useTrial";
import s from "./suggestions.module.css";
import { fullCardImage } from "@/components/ui/cardImage";
import { useRememberPips } from "@/components/ui/deckTint";

const ROLE_IDS = new Set(["ramp", "card_advantage", "removal", "board_wipes", "counterspells", "protection", "tutors"]);

const GAPS = "gaps";

export function SuggestionsPage() {
  const { id } = useParams<{ id: string }>();
  const deckId = Number(id);
  const deck = useAsync(() => api.getDeck(deckId), `deck-${deckId}`);
  useRememberPips(deckId, deck.data?.analysis.stats.pips);
  const suggestions = useAsync(() => api.getSuggestions(deckId), `suggestions-${deckId}`);

  const error = deck.error ?? suggestions.error;
  if (error) {
    return (
      <div className="page-wide">
        <ErrorState
          error={error}
          title="Couldn't load the suggestions"
          onRetry={() => {
            deck.reload();
            suggestions.reload();
          }}
        />
      </div>
    );
  }
  if (!deck.data || !suggestions.data) {
    return (
      <div className="page-wide" aria-busy="true" aria-label="Loading suggestions">
        <h1 className={s.title}>Suggestions</h1>
        <div className="skel" style={{ height: 40, marginTop: 20 }} />
        <div className="skel" style={{ height: 420, marginTop: 16 }} />
      </div>
    );
  }
  return <Loaded key={deck.data.version_id} deckId={deckId} deck={deck.data} data={suggestions.data} />;
}

function Loaded({ deckId, deck, data }: { deckId: number; deck: DeckDetail; data: Suggestions }) {
  const cards = deck.analysis.cards;
  const byId = cardsById(cards);
  const state = useTrial(deckId, cards);
  const reasons = useReasons(deckId);
  const [list, setList] = useState<"add" | "cut">("add");
  const [group, setGroup] = useState(data.gaps.length ? GAPS : (data.categories[0]?.id ?? GAPS));
  registerCards(cards);
  registerCards([...data.gaps, ...data.categories].flatMap((g) => g.cards));

  const category = data.categories.find((c) => c.id === group);
  // Card types stay as chips; the jobs a card does (config/rules/suggestions.yaml) go in one Role menu (finding B5).
  const groups = [{ id: GAPS, name: "Engine gaps" }, ...data.categories.filter((c) => !ROLE_IDS.has(c.id))];
  const roles = data.categories.filter((c) => ROLE_IDS.has(c.id));
  const commanders = cards.filter((c) => c.board === "commander");
  const trialCount = state.trial.add.length + state.trial.cut.length;
  const target = deck.intent.target_bracket;

  const addTile = (card: SuggestedCard) => (
    <Tile
      key={card.oracle_id}
      id={card.oracle_id}
      name={card.name}
      image={fullCardImage(card.image_uris)}
      href={`https://scryfall.com/search?q=oracleid%3A${card.oracle_id}`}
      on={state.has("add", card.oracle_id)}
      side="add"
      onToggle={() => state.toggle("add", card)}
    >
      <span className={s.meta}>
        {card.price_usd != null ? <span>about ${card.price_usd.toFixed(2)}</span> : null}
        {card.game_changer ? <Badge kind="GC" /> : null}
      </span>
      <span className={s.themes}>{card.themes.length ? card.themes.join(" · ") : "Doesn't support a main theme"}</span>
      <Reason reasons={reasons} side="add" id={card.oracle_id} name={card.name} />
    </Tile>
  );

  return (
    <div className="page-wide">
      <div className={s.header}>
        <div>
          <h1 className={s.title}>Suggestions</h1>
          <p className={s.sub}>
            Main themes: {data.main_themes.map((t) => `${t.name} ${t.percent}%`).join(" · ") || "none found yet"}. Cards to
            add keep the deck in Bracket {target ?? deck.analysis.bracket.estimate}.
          </p>
        </div>
        <div className={s.edhrec}>
          {commanders.map((c) => (
            <a key={c.oracle_id} href={`https://edhrec.com/route/?cc=${encodeURIComponent(c.name.split(" // ")[0])}`} target="_blank" rel="noreferrer">
              {commanders.length > 1 ? `${c.name} on EDHREC` : "Popular picks on EDHREC"} ↗
            </a>
          ))}
        </div>
      </div>

      <div className={s.layout}>
        <div className={s.main}>
          <div className={s.top}>
            <div role="group" aria-label="List" className={s.lists}>
              {(["add", "cut"] as const).map((l) => (
                <button key={l} type="button" className={list === l ? `${s.list} ${s.listOn}` : s.list} aria-pressed={list === l} onClick={() => setList(l)}>
                  {l === "add" ? "Cards to add" : "Cards to cut"}
                </button>
              ))}
            </div>
            {reasons.on ? (
              <p className={s.aiLeft}>{reasons.message ?? `AI explanations left today: ${reasons.left} of ${reasons.limit}, shared by everyone`}</p>
            ) : null}
          </div>

          {list === "add" ? (
            <>
              <div role="group" aria-label="Show" className={s.chips}>
                {groups.map((g) => (
                  <button key={g.id} type="button" className={group === g.id ? `${s.chip} ${s.chipOn}` : s.chip} aria-pressed={group === g.id} onClick={() => setGroup(g.id)}>
                    {g.name}
                  </button>
                ))}
                {roles.length ? (
                  <label className={roles.some((r) => r.id === group) ? `${s.roleMenu} ${s.chipOn}` : s.roleMenu}>
                    <span>Role</span>
                    <select value={roles.some((r) => r.id === group) ? group : ""} onChange={(e) => setGroup(e.target.value || GAPS)}>
                      <option value="">Any</option>
                      {roles.map((r) => (
                        <option key={r.id} value={r.id}>
                          {r.name}
                        </option>
                      ))}
                    </select>
                  </label>
                ) : null}
              </div>
              {category ? (
                <section aria-label={category.name}>
                  <p className={s.note}>Cards that support the main themes come first.</p>
                  <div className={s.grid}>{category.cards.map(addTile)}</div>
                </section>
              ) : data.gaps.length ? (
                data.gaps.map((gap) => (
                  <section key={gap.keyword} aria-label={gap.title} className={s.gap}>
                    <h2 className={s.gapTitle}>{gap.title}</h2>
                    <p className={s.note}>{gap.reason}</p>
                    <div className={s.grid}>{gap.cards.map(addTile)}</div>
                  </section>
                ))
              ) : (
                <p className={s.note}>The payoffs and enablers of the main themes are in balance. Pick a category to see cards that fit them.</p>
              )}
            </>
          ) : (
            <section aria-label="Cards to cut">
              <p className={s.note}>
                These do the least for the deck&apos;s themes, jobs and commander, weakest first. A good card can still be
                listed when it doesn&apos;t fit the themes.
              </p>
              {data.cuts.length ? (
                <div className={s.grid}>
                  {data.cuts.map((c) => (
                    <Tile
                      key={c.oracle_id}
                      id={c.oracle_id}
                      name={c.name}
                      image={fullCardImage(byId.get(c.oracle_id)?.image_uris)}
                      href={`/decks/${deckId}/cards/${encodeURIComponent(c.oracle_id)}`}
                      on={state.has("cut", c.oracle_id)}
                      side="cut"
                      onToggle={() => state.toggle("cut", c)}
                    >
                      <span className={s.reason}>{c.reason}</span>
                      <Reason reasons={reasons} side="cut" id={c.oracle_id} name={c.name} />
                    </Tile>
                  ))}
                </div>
              ) : (
                <p className={s.note}>No card stands out as one to cut.</p>
              )}
            </section>
          )}
        </div>
        <TrialPanel deckId={deckId} cards={cards} state={state} />
      </div>
      {trialCount ? <a href="#trial-list" className={s.jump}>Trial list ({trialCount})</a> : null}
    </div>
  );
}

/** One card: its picture, what there is to know, and the button that puts it on the trial list. */
function Tile({
  id,
  name,
  image,
  href,
  on,
  side,
  onToggle,
  children,
}: {
  id: string;
  name: string;
  image?: string;
  href: string;
  on: boolean;
  side: "add" | "cut";
  onToggle: () => void;
  children: ReactNode;
}) {
  const picture = image ? (
    // eslint-disable-next-line @next/next/no-img-element
    <img className={`cardback ${s.art}`} src={image} alt="" width={488} height={680} loading="lazy" />
  ) : (
    <span className={`cardback ${s.art}`} />
  );
  const external = href.startsWith("http");
  return (
    <article className={on ? `${s.tile} ${s.tileOn}` : s.tile} aria-label={name}>
      {external ? (
        <a href={href} target="_blank" rel="noreferrer" data-card={id} aria-label={`${name} on Scryfall`} className={s.artLink}>{picture}</a>
      ) : (
        <Link href={href} data-card={id} aria-label={`${name} in this deck`} className={s.artLink}>{picture}</Link>
      )}
      <span className={s.name}>{name}</span>
      {children}
      <button
        type="button"
        className={on ? `${s.toggle} ${s.toggleOn}` : s.toggle}
        aria-pressed={on}
        aria-label={`${side === "add" ? "Add" : "Cut"} ${name} on the trial list`}
        onClick={onToggle}
      >
        {on ? "✓ On trial" : side === "add" ? "Try adding" : "Try cutting"}
      </button>
    </article>
  );
}
