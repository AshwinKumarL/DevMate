import { useState } from "react";
import { apiClient } from "../services/apiClient";

export function FloatingMiniChat() {
  const [collapsed, setCollapsed] = useState(false);
  const [input, setInput] = useState("");
  const [lastReply, setLastReply] = useState("Ready.");

  async function handleSend(e: React.FormEvent) {
    e.preventDefault();
    const trimmed = input.trim();
    if (!trimmed) return;

    setInput("");
    try {
      const res = await apiClient.sendMessage({
        message: trimmed,
        source: "mini_chat",
      });
      setLastReply(res.reply);
    } catch (err) {
      setLastReply(err instanceof Error ? err.message : "Backend unavailable");
    }
  }

  return (
    <div style={{ fontFamily: "system-ui, sans-serif", padding: 10, border: "1px solid #ccc", borderRadius: 10, background: "#fff" }}>
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          WebkitAppRegion: "drag",
          marginBottom: collapsed ? 0 : 8,
        } as React.CSSProperties}
      >
        <span style={{ fontWeight: 600, fontSize: 13 }}>[Mascot] DevMate Mini</span>
        <button
          type="button"
          onClick={() => setCollapsed((c) => !c)}
          style={{ WebkitAppRegion: "no-drag", fontSize: 11 } as React.CSSProperties}
        >
          {collapsed ? "Expand" : "Collapse"}
        </button>
      </div>

      {!collapsed && (
        <>
          <div style={{ fontSize: 12, color: "#333", minHeight: 48, marginBottom: 8 }}>{lastReply}</div>
          <form onSubmit={handleSend} style={{ display: "flex", gap: 6 }}>
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Quick command..."
              style={{ flex: 1, padding: 6, fontSize: 12 }}
            />
            <button type="submit" style={{ fontSize: 12 }}>
              Go
            </button>
          </form>
        </>
      )}
    </div>
  );
}
