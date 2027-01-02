"use client";
/**
 * Chat: conversations with the AI about this deck. The AI sees this deck only and can't change it. Opening the page asks
 * the AI nothing. Cards it recommends can go on the same trial list as on the Suggestions tab.
 */
import { useEffect, useRef, useState } from "react";
import type { KeyboardEvent } from "react";
import { useParams } from "next/navigation";
import { api } from "@/api/client";
import type { ChatList, DeckDetail } from "@/api/client";
import { Button, ErrorState, useAsync } from "@/components/ui";
import { registerCards } from "@/components/ui/cardRegistry";
import { useTrial } from "@/components/suggestions/useTrial";
import { ChatSide } from "./ChatSide";
import { DeleteChat } from "./DeleteChat";
import { Message, type TrialControls } from "./Message";
import { useChat } from "./useChat";
import { countText, dayText, starterQuestions } from "./words";
import s from "./chat.module.css";
import { useRememberPips } from "@/components/ui/deckTint";

const LONGEST_QUESTION = 2000;
const MOST_TRIAL_CARDS = 100;

export function ChatPage() {
  const { id } = useParams<{ id: string }>();
  const deckId = Number(id);
  const deck = useAsync(() => api.getDeck(deckId), `deck-${deckId}`);
  useRememberPips(deckId, deck.data?.analysis.stats.pips);
  const chat = useChat(deckId);
  const { list } = chat;

  const error = deck.error ?? (list.data ? undefined : list.error);
  if (error) {
    return (
      <div className="page-wide">
        <ErrorState error={error} title="Couldn't load the chat" onRetry={() => { deck.reload(); list.reload(); }} />
      </div>
    );
  }
  if (!deck.data || !list.data) {
    return (
      <div className="page-wide" aria-busy="true" aria-label="Loading the chat">
        <div className="skel" style={{ height: 420 }} />
      </div>
    );
  }
  return <Loaded key={deck.data.version_id} deckId={deckId} deck={deck.data} list={list.data} chat={chat} />;
}

function Loaded({ deckId, deck, list, chat: c }: { deckId: number; deck: DeckDetail; list: ChatList; chat: ReturnType<typeof useChat> }) {
  const cards = deck.analysis.cards;
  const state = useTrial(deckId, cards);
  const [draft, setDraft] = useState("");
  const box = useRef<HTMLTextAreaElement>(null);
  const { chat, chatId, busy } = c;

  registerCards(cards);
  if (chat) registerCards(chat.messages.flatMap((m) => m.cards.flatMap((card) => (card.oracle_id ? [{ ...card, oracle_id: card.oracle_id }] : []))));

  const boards = new Map(cards.map((card) => [card.oracle_id, card.board]));
  const trial: TrialControls = {
    deckId,
    has: state.has,
    can: (side, id) => (side === "add" ? (boards.get(id) ?? "maybe") === "maybe" : boards.get(id) === "main"),
    toggle: state.toggle,
  };

  const off = list.status === "off";
  const blocked = off || list.left === 0;
  const last = chat?.messages.at(-1);
  const title = chat?.title ?? c.chats.find((x) => x.id === chatId)?.title ?? "New conversation";
  const onTrial = countText(state.trial.add.length, state.trial.cut.length);

  async function ask(question: string): Promise<boolean> {
    const ids = (side: "add" | "cut") => state.trial[side].slice(0, MOST_TRIAL_CARDS).map((card) => card.oracle_id);
    return c.send({ question, trial_add: ids("add"), trial_cut: ids("cut") });
  }
  const canSend = !blocked && !busy && !c.sending && !c.elsewhere && (chatId === null || chat !== null);
  async function submit() {
    const question = draft.trim();
    if (question && canSend && (await ask(question))) setDraft("");
  }
  function onKey(e: KeyboardEvent) {
    if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing) return;
    e.preventDefault();
    void submit();
  }

  return (
    <div className={s.layout}>
      <h1 className="visually-hidden">Chat</h1>
      <nav className={s.list} aria-label="Conversations">
        <button type="button" className={s.new} onClick={() => { c.open("new"); box.current?.focus(); }}>New conversation</button>
        {c.chats.length ? <h2 className={s.listTitle}>This deck&apos;s conversations</h2> : null}
        <ul>
          {c.chats.map((x) => (
            <li key={x.id}>
              <button type="button" className={x.id === chatId ? `${s.item} ${s.itemOn}` : s.item} aria-current={x.id === chatId ? "true" : undefined} onClick={() => c.open(x.id)}>
                <span className={s.itemTitle}>{x.title}</span>
                <span className={s.small}>{x.in_progress ? "Answering…" : dayText(x.updated_at)}</span>
              </button>
            </li>
          ))}
        </ul>
      </nav>

      <section className={s.chat} aria-label="Conversation">
        <div className={s.head}>
          <h2 className={s.title}>{title}</h2>
          <span className={s.small}>Sees this deck only. It can&apos;t change it.</span>
          {chat ? <DeleteChat key={chat.id} title={chat.title} onDelete={() => c.remove(chat.id)} /> : null}
        </div>

        <Messages key={chatId ?? "new"} last={last ? `${last.id}-${last.status}` : ""}>
          {chatId === null ? (
            <Welcome deckId={deckId} deck={deck} disabled={blocked} onPick={(q) => { setDraft(q); box.current?.focus(); }} />
          ) : null}
          {chatId !== null && !chat ? (
            c.loadError ? (
              <div className={s.notice} role="alert"><p>{c.loadError}</p><Button onClick={c.retry}>Try again</Button></div>
            ) : (
              <div className="skel" style={{ height: 160 }} aria-label="Loading the conversation" />
            )
          ) : null}
          {chat?.messages.map((m) => (
            <Message key={m.id} message={m} trial={trial} stopping={m === last && c.stopping} onAskAgain={m === last && canSend ? () => void ask(m.question) : undefined} />
          ))}
          {last && !busy && last.deck_version_id !== deck.version_id ? (
            <p className={s.rule}><span>The deck has changed since this answer. New answers use the new list.</span></p>
          ) : null}
        </Messages>
        <p className="visually-hidden" role="status">
          {busy ? "The AI is working on an answer." : last?.status === "done" ? "The answer is ready." : ""}
        </p>

        <form className={s.foot} onSubmit={(e) => { e.preventDefault(); void submit(); }}>
          {list.message ? (
            <div className={s.notice}><p>{list.message}{c.chats.length ? " You can still read the conversations." : ""}</p></div>
          ) : null}
          {c.problem && c.problem !== list.message ? <p className={s.problem} role="alert">{c.problem}</p> : null}
          {chat && c.loadError ? <p className={s.problem} role="alert">{c.loadError} Trying again…</p> : null}
          {c.elsewhere ? (
            <p className={s.small}>
              Another conversation on this deck is being answered.{" "}
              <button type="button" className={s.link} onClick={() => c.open(c.elsewhere!.id)}>Open it</button>
            </p>
          ) : null}
          <div className={s.box}>
            <textarea
              ref={box}
              rows={1}
              aria-label="Message"
              value={draft}
              maxLength={LONGEST_QUESTION}
              disabled={blocked}
              placeholder={off ? "The chat is off" : blocked ? "No messages left" : "Ask about this deck"}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={onKey}
            />
            {busy ? (
              <Button size="large" disabled={c.stopping} onClick={() => void c.stop()}>{c.stopping ? "Stopping…" : "Stop"}</Button>
            ) : (
              <Button size="large" variant="primary" type="submit" disabled={!canSend || !draft.trim()}>{c.sending ? "Sending…" : "Send"}</Button>
            )}
          </div>
          <p className={s.small}>
            AI answers can be wrong, most of all about rulings.
            {off ? "" : ` ${list.left} of ${list.daily_limit} messages left today, shared by everyone.`}
            {onTrial && !blocked ? ` Your trial list (${onTrial}) goes along with your question.` : ""}
          </p>
        </form>
      </section>

      <ChatSide chat={chat} versionId={deck.version_id} trial={trial} state={state} />
    </div>
  );
}

/** The scrolling part. Shows the newest question from its start, and follows its answer unless the reader has scrolled up. */
function Messages({ last, children }: { last: string; children: React.ReactNode }) {
  const area = useRef<HTMLDivElement>(null);
  const follow = useRef(true);
  const seen = useRef("");
  useEffect(() => {
    const el = area.current;
    const id = last.split("-")[0];
    if (!el || !last) return;
    if (id !== seen.current || follow.current) {
      const turn = [...el.querySelectorAll("article")].at(-1);
      if (turn) el.scrollTop = turn.offsetTop - 18;
    }
    seen.current = id;
  }, [last]);
  return (
    <div
      ref={area}
      className={s.messages}
      tabIndex={0}
      role="group"
      aria-label="Messages"
      onScroll={(e) => {
        const el = e.currentTarget;
        follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
      }}
    >
      {children}
    </div>
  );
}

function Welcome({ deckId, deck, disabled, onPick }: { deckId: number; deck: DeckDetail; disabled: boolean; onPick: (question: string) => void }) {
  // Only for the questions below: without it there is one question less.
  const suggestions = useAsync(() => api.getSuggestions(deckId), `suggestions-${deckId}`);
  if (suggestions.loading) return <div className="skel" style={{ height: 160 }} aria-label="Loading questions to start with" />;
  return (
    <div className={s.welcome}>
      <p>Ask anything about this deck, or about cards that could go in it.</p>
      {disabled ? null : (
        <ul aria-label="Questions to start with">
          {starterQuestions(deck, suggestions.data).map((q) => (
            <li key={q}><button type="button" className={s.starter} onClick={() => onPick(q)}>{q}</button></li>
          ))}
        </ul>
      )}
    </div>
  );
}
