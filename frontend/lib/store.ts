"use client";

import { create } from "zustand";
import type { ChatMessage, Conversation } from "./types";
import { streamAnalyze } from "./api";

function uid(): string {
  return Math.random().toString(36).slice(2) + Date.now().toString(36);
}

function titleFrom(text: string): string {
  const t = text.trim().replace(/\s+/g, " ");
  return t.length > 42 ? t.slice(0, 42) + "…" : t || "New analysis";
}

interface AppState {
  conversations: Conversation[];
  activeId: string | null;
  isStreaming: boolean;
  error: string | null;
  draft: string;

  activeConversation: () => Conversation | null;
  newConversation: () => void;
  selectConversation: (id: string) => void;
  setDraft: (v: string) => void;
  send: (content: string) => Promise<void>;
  stop: () => void;
}

let abortController: AbortController | null = null;

export const useStore = create<AppState>((set, get) => ({
  conversations: [],
  activeId: null,
  isStreaming: false,
  error: null,
  draft: "",

  activeConversation: () => {
    const { conversations, activeId } = get();
    return conversations.find((c) => c.id === activeId) ?? null;
  },

  setDraft: (v) => set({ draft: v }),

  newConversation: () => {
    if (get().isStreaming) return;
    set({ activeId: null, error: null, draft: "" });
  },

  selectConversation: (id) => {
    if (get().isStreaming) return;
    set({ activeId: id, error: null });
  },

  stop: () => {
    abortController?.abort();
    abortController = null;
    set({ isStreaming: false });
  },

  send: async (content) => {
    const text = content.trim();
    if (!text || get().isStreaming) return;

    let convo = get().activeConversation();

    // Create a conversation on first message.
    if (!convo) {
      convo = {
        id: uid(),
        title: titleFrom(text),
        messages: [],
        createdAt: Date.now(),
      };
      set((s) => ({
        conversations: [convo!, ...s.conversations],
        activeId: convo!.id,
      }));
    }

    const convoId = convo.id;
    const userMsg: ChatMessage = { role: "user", content: text };
    const assistantMsg: ChatMessage = { role: "assistant", content: "" };

    // Optimistically append user + empty assistant message; clear the draft.
    set((s) => ({
      error: null,
      isStreaming: true,
      draft: "",
      conversations: s.conversations.map((c) =>
        c.id === convoId
          ? { ...c, messages: [...c.messages, userMsg, assistantMsg] }
          : c,
      ),
    }));

    // Send the full conversation (user + assistant turns) so DeepSeek-R1 has
    // complete multi-turn context. The trailing empty assistant turn we just
    // added is excluded.
    const history: ChatMessage[] = (
      get().conversations.find((c) => c.id === convoId)?.messages ?? []
    )
      .filter((m, i, arr) => !(i === arr.length - 1 && m.role === "assistant"))
      .map((m) => ({ role: m.role, content: m.content }));

    abortController = new AbortController();

    // Mutate the trailing assistant message of this conversation.
    const patchAssistant = (fn: (m: ChatMessage) => ChatMessage) => {
      set((s) => ({
        conversations: s.conversations.map((c) => {
          if (c.id !== convoId) return c;
          const msgs = [...c.messages];
          const last = msgs[msgs.length - 1];
          if (last?.role === "assistant") msgs[msgs.length - 1] = fn(last);
          return { ...c, messages: msgs };
        }),
      }));
    };

    try {
      for await (const evt of streamAnalyze(history, abortController.signal)) {
        if (evt.type === "token") {
          patchAssistant((m) => ({ ...m, content: m.content + evt.content }));
        } else if (evt.type === "error") {
          patchAssistant((m) => ({ ...m, error: evt.content }));
          set({ error: evt.content });
        } else if (evt.type === "done") {
          break;
        }
        // "meta" is a lifecycle marker only — nothing to store.
      }
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        set({ error: (err as Error).message || "Streaming failed." });
      }
    } finally {
      abortController = null;
      set({ isStreaming: false });
    }
  },
}));
