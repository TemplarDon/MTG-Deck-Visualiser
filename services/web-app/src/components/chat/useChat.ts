"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "@/api/client";
import type { Chat, ChatQuestion } from "@/api/client";
import { useAsync } from "@/components/ui";

const POLL_MS = 1000;
const RETRY_MS = 4000;

const words = (e: unknown) => (e instanceof ApiError ? e.message : "Something went wrong. Try again.");
const inProgress = (chat: Chat | null) => ["queued", "running"].includes(chat?.messages.at(-1)?.status ?? "");

/**
 * A deck's conversations and the open one. The answer is written on the server, so leaving the page loses nothing: this
 * only asks for news while a question is in progress. Nothing goes to the AI until `send`.
 */
export function useChat(deckId: number) {
  const list = useAsync(() => api.listChats(deckId), `chats-${deckId}`);
  // null: the latest conversation. "new": a conversation that has no question yet.
  const [picked, setPicked] = useState<number | "new" | null>(null);
  const [stored, setStored] = useState<Chat | null>(null);
  const [loadError, setLoadError] = useState<{ chatId: number; text: string; at: number } | null>(null);
  const [problem, setProblem] = useState("");
  const [sending, setSending] = useState(false);
  const [stopAsked, setStopAsked] = useState<number | null>(null); // the question Stop was pressed for
  const latest = useRef(0); // replies to older requests are dropped

  const chats = list.data?.chats ?? [];
  const chatId = picked === "new" ? null : (picked ?? chats[0]?.id ?? null);
  const chat = stored?.id === chatId ? stored : null;
  const busy = inProgress(chat);
  const elsewhere = chats.find((c) => c.in_progress && c.id !== chatId) ?? null;

  const load = useCallback(async (id: number) => {
    const n = ++latest.current;
    try {
      const found = await api.getChat(deckId, id);
      if (n !== latest.current) return;
      setStored(found);
      setLoadError(null);
    } catch (e) {
      if (n === latest.current) setLoadError({ chatId: id, text: words(e), at: Date.now() });
    }
  }, [deckId]);

  function show(found: Chat) {
    latest.current++;
    setStored(found);
    setLoadError(null);
    setPicked(found.id);
    list.reload();
  }

  // Load the open conversation, and while a question is in progress ask again, less often after a failed try.
  const loaded = chat !== null;
  const failed = loadError !== null && loadError.chatId === chatId;
  useEffect(() => {
    if (chatId === null || (loaded ? !busy : failed)) return;
    const t = window.setTimeout(() => void load(chatId), !loaded ? 0 : failed ? RETRY_MS : POLL_MS);
    return () => window.clearTimeout(t);
  }, [chatId, loaded, busy, failed, stored, loadError, load]);

  // The list says how many messages are left and whether another conversation is busy.
  const wasBusy = useRef(false);
  const { reload: reloadList } = list;
  useEffect(() => {
    if (wasBusy.current && !busy) reloadList();
    wasBusy.current = busy;
    // reload is remade every render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [busy]);
  const waiting = elsewhere !== null && !list.loading;
  useEffect(() => {
    if (!waiting) return;
    const t = window.setTimeout(reloadList, RETRY_MS);
    return () => window.clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [waiting]);

  /** Runs one action. Its error is shown by the message box. */
  async function run(action: () => Promise<Chat>): Promise<boolean> {
    setProblem("");
    try {
      show(await action());
      return true;
    } catch (e) {
      setProblem(words(e));
      list.reload(); // the limit or another person's question may be why
      return false;
    }
  }

  return {
    list,
    chats,
    chatId,
    chat,
    busy,
    elsewhere,
    sending,
    /** Stop was pressed, but the step in progress has to end first. */
    stopping: busy && stopAsked === chat?.messages.at(-1)?.id,
    problem,
    loadError: failed ? loadError.text : "",
    retry: () => chatId !== null && void load(chatId),
    open(id: number | "new") {
      setProblem("");
      setPicked(id);
    },
    /** False when it was refused, so the box can keep the text. */
    async send(body: ChatQuestion): Promise<boolean> {
      if (sending) return false;
      setSending(true);
      const ok = await run(() => (chatId === null ? api.startChat(deckId, body) : api.sendChatMessage(deckId, chatId, body)));
      setSending(false);
      return ok;
    },
    async stop() {
      const last = chat?.messages.at(-1);
      if (chatId === null || !last) return;
      setStopAsked(last.id);
      if (!(await run(() => api.stopChat(deckId, chatId)))) setStopAsked(null);
    },
    /** Throws when it fails: the dialog shows why. */
    async remove(id: number) {
      await api.deleteChat(deckId, id);
      latest.current++;
      setStored(null);
      setPicked(chats.find((c) => c.id !== id)?.id ?? "new");
      list.reload();
    },
  };
}
