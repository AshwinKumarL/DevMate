import { useEffect, useState } from "react";
import type { AgentEvent, ConversationMessage } from "@shared/contracts/api_types";
import { apiClient } from "../services/apiClient";

export function MainChatView() {
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState<ConversationMessage[]>([]);
  const [statusText, setStatusText] = useState<string>("idle");
  const [lastEvent, setLastEvent] = useState<AgentEvent | null>(null);

  useEffect(() => {
    const unsubscribe = apiClient.subscribeEvents((event) => {
      setLastEvent(event);
    });
    return unsubscribe;
  }, []);

  async function handleSend(e: React.FormEvent) {
    e.preventDefault();
    const trimmed = input.trim();
    if (!trimmed) return;

    setInput("");
    setStatusText("planning");

    try {
      const res = await apiClient.sendMessage({
        message: trimmed,
        source: "main_app",
      });
      const history = await apiClient.getHistory(res.conversation_id);
      setMessages(history.messages);
      setStatusText(res.status);
    } catch (err) {
      setStatusText(`error: ${err instanceof Error ? err.message : "unknown"}`);
    }
  }

  return (
    <div style={{ fontFamily: "system-ui, sans-serif", padding: 20, maxWidth: 820, margin: "0 auto" }}>
      <header style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 16 }}>
        <h1 style={{ margin: 0, fontSize: 20 }}>DevMate</h1>
        <span style={{ fontSize: 12, color: "#555" }}>Status: {statusText}</span>
      </header>

      {lastEvent && (
        <div style={{ fontSize: 12, padding: 8, background: "#f5f5f5", marginBottom: 12 }}>
          Event: {lastEvent.event_type} — {lastEvent.message}
        </div>
      )}

      <div style={{ border: "1px solid #ddd", borderRadius: 8, padding: 12, minHeight: 320, marginBottom: 12 }}>
        {messages.length === 0 ? (
          <p style={{ color: "#777" }}>Ask DevMate to open an app, inspect your screen, or run a workflow.</p>
        ) : (
          messages.map((m) => (
            <div key={m.id} style={{ marginBottom: 10 }}>
              <strong>{m.role === "user" ? "You" : "DevMate"}:</strong> {m.content}
            </div>
          ))
        )}
      </div>

      <form onSubmit={handleSend} style={{ display: "flex", gap: 8 }}>
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Type an instruction..."
          style={{ flex: 1, padding: 10, borderRadius: 6, border: "1px solid #ccc" }}
        />
        <button type="submit" style={{ padding: "10px 16px" }}>
          Send
        </button>
      </form>
    </div>
  );
}
