import { useState } from "react";
import type { ChatEntry } from "../App";

const KEY = "devmate.chatHistory.v1";
type Thread = { id: string; messages: ChatEntry[] };

export function readHistory(): Thread[] {
  try {
    const data: Thread[] = JSON.parse(localStorage.getItem(KEY) ?? "[]");
    return Array.isArray(data) ? data : [];
  } catch {
    return [];
  }
}

export function saveHistory(id: string, messages: ChatEntry[]): Thread[] | null {
  try {
    const remaining = readHistory().filter((thread) => thread.id !== id);
    const next = messages.length ? [{ id, messages }, ...remaining] : remaining;
    localStorage.setItem(KEY, JSON.stringify(next));
    return next;
  } catch {
    return null;
  }
}

interface Props {
  threads: Thread[];
  activeId: string;
  privateChat: boolean;
  canSwitch: boolean;
  storageError: boolean;
  onNew: (isPrivate: boolean) => void;
  onOpen: (thread: Thread) => void;
  onDelete: (id: string) => void;
}

export function ChatHistory({ threads, activeId, privateChat, canSwitch, storageError, onNew, onOpen, onDelete }: Props) {
  const [query, setQuery] = useState("");
  const needle = query.trim().toLocaleLowerCase();
  const matches = threads.filter((thread) => thread.messages.some(
    (entry) => entry.content.toLocaleLowerCase().includes(needle),
  ));

  return (
    <details className="companion-history" open>
      <summary>{privateChat ? "Chat history · Private chat active" : "Chat history"}</summary>
      <div className="companion-history-controls">
        <button type="button" disabled={!canSwitch} onClick={() => onNew(false)}>Start new chat</button>
        <button type="button" disabled={!canSwitch} onClick={() => onNew(true)}>Start private chat</button>
        <input aria-label="Search chat history" placeholder="Search chat history" value={query}
          onChange={(event) => setQuery(event.target.value)} />
      </div>
      {privateChat && <p>This chat stays out of desktop history. Your configured model still receives the conversation.</p>}
      {storageError && <p role="alert">Chat history could not be updated in local storage.</p>}
      {!canSwitch && <p>Finish or cancel the current task to switch chats.</p>}
      {!matches.length && <p>{needle ? "No matching chats." : "No saved chats yet."}</p>}
      <ul>
        {matches.map((thread) => (
          <li key={thread.id}>
            <button type="button" aria-current={thread.id === activeId ? "true" : undefined}
              disabled={!canSwitch} onClick={() => onOpen(thread)}>
              {thread.messages.find((entry) => entry.role === "user")?.content.slice(0, 100) ?? "Saved chat"}
            </button>
            <button type="button" disabled={!canSwitch}
              onClick={() => { if (window.confirm("Delete this saved chat?")) onDelete(thread.id); }}>Delete</button>
          </li>
        ))}
      </ul>
    </details>
  );
}
