import { useEffect, useState } from "react";
import type { AgentEvent, TaskStatus } from "@shared/contracts/api_types";
import { apiClient, createRequestId } from "./services/apiClient";
import {
  DEFAULT_PET_PROFILE,
  PetSettingsDrawer,
  type LocalPetProfile,
} from "./components/PetSettingsDrawer";

interface ChatEntry {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
}

export function App() {
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState<ChatEntry[]>([]);
  const [status, setStatus] = useState<TaskStatus>("idle");
  const [activeTaskId, setActiveTaskId] = useState<string | null>(null);
  const [pendingApproval, setPendingApproval] = useState<{
    approvalId: string;
    taskId: string;
    summary: string;
  } | null>(null);
  const [lastEvent, setLastEvent] = useState<AgentEvent | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [apiConnected, setApiConnected] = useState<boolean | null>(null);
  const [notification, setNotification] = useState<string | null>(null);
  const [petProfile, setPetProfile] = useState<LocalPetProfile>(DEFAULT_PET_PROFILE);
  const [settingsOpen, setSettingsOpen] = useState(false);

  useEffect(() => {
    let active = true;
    apiClient
      .health()
      .then(() => {
        if (active) setApiConnected(true);
      })
      .catch(() => {
        if (active) setApiConnected(false);
      });

    const unsubscribe = apiClient.subscribeEvents((event) => {
      setLastEvent(event);
      if (event.event_type === "task_completed" || event.event_type === "task_failed") {
        setNotification(event.message || `Task ${event.event_type}`);
      }
    });
    return () => {
      active = false;
      unsubscribe();
    };
  }, []);

  async function handleSend(e: React.FormEvent) {
    e.preventDefault();
    const trimmed = input.trim();
    if (!trimmed) return;

    setErrorMsg(null);
    setNotification(null);
    setInput("");
    setStatus("planning");
    setMessages((prev) => [...prev, { id: createRequestId(), role: "user", content: trimmed }]);

    try {
      const res = await apiClient.sendMessage({
        request_id: createRequestId(),
        message: trimmed,
        source: "main_chat",
      });
      setApiConnected(true);
      setStatus(res.status);
      setActiveTaskId(res.task_id);
      setMessages((prev) => [
        ...prev,
        { id: res.task_id, role: "assistant", content: res.reply },
      ]);
      if (res.requires_approval && res.approval_id) {
        setPendingApproval({
          approvalId: res.approval_id,
          taskId: res.task_id,
          summary: res.approval_summary || "Approve sensitive action?",
        });
        setNotification("Action requires your approval.");
      } else if (res.status === "completed") {
        setNotification("Task completed.");
      }
    } catch (err) {
      setApiConnected(false);
      setStatus("failed");
      setErrorMsg(err instanceof Error ? err.message : "Failed to reach local agent API.");
    }
  }

  async function handleDecision(approved: boolean) {
    if (!pendingApproval) return;
    try {
      const res = await apiClient.confirm({
        approval_id: pendingApproval.approvalId,
        task_id: pendingApproval.taskId,
        approved,
      });
      setStatus(res.status);
      setPendingApproval(null);
      setNotification(res.message);
      setMessages((prev) => [
        ...prev,
        { id: createRequestId(), role: "system", content: res.message },
      ]);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to send confirmation.");
    }
  }

  async function handleCancel() {
    if (!activeTaskId) return;
    try {
      const res = await apiClient.cancel({ task_id: activeTaskId });
      setStatus(res.status);
      setPendingApproval(null);
      setNotification(res.message);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to cancel task.");
    }
  }

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col max-w-4xl mx-auto p-6">
      <header className="flex items-center justify-between border-b border-slate-800 pb-4 mb-4">
        <div className="flex items-center gap-3">
          <div className="h-9 w-9 rounded-lg bg-indigo-600 flex items-center justify-center font-bold text-sm">
            {petProfile.name.slice(0, 2).toUpperCase()}
          </div>
          <div>
            <h1 className="text-lg font-semibold leading-tight">{petProfile.name}</h1>
            <p className="text-xs text-slate-400">
              Tone: {petProfile.tone} • {petProfile.personality}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setSettingsOpen((prev) => !prev)}
            className="text-xs px-2.5 py-1 rounded border border-slate-700 bg-slate-900 hover:bg-slate-800 text-slate-200"
          >
            Pet Settings
          </button>
          <span className="text-xs px-2.5 py-1 rounded-full bg-slate-800 text-slate-300">
            Status: {status}
          </span>
          {(status === "awaiting_approval" || status === "planning" || status === "executing") &&
            activeTaskId && (
              <button
                type="button"
                onClick={handleCancel}
                className="text-xs px-2.5 py-1 rounded bg-rose-700 hover:bg-rose-600"
              >
                Cancel
              </button>
            )}
        </div>
      </header>

      {apiConnected === false && (
        <div
          role="alert"
          className="mb-3 rounded border border-amber-500/40 bg-amber-950/40 px-3 py-2 text-xs text-amber-200"
        >
          Local agent API is unreachable at 127.0.0.1:8000. Start the backend server to run tasks.
        </div>
      )}

      <PetSettingsDrawer
        profile={petProfile}
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        onSave={(updated) => {
          setPetProfile(updated);
          setNotification(`Updated pet preview to "${updated.name}" (${updated.tone}).`);
        }}
      />

      {notification && (
        <div
          role="status"
          className="mb-3 rounded border border-indigo-500/30 bg-indigo-950/30 px-3 py-2 text-xs text-indigo-200 flex items-center justify-between"
        >
          <span>{notification}</span>
          <button
            type="button"
            onClick={() => setNotification(null)}
            className="text-indigo-300 hover:text-indigo-100 ml-3"
          >
            Dismiss
          </button>
        </div>
      )}

      {lastEvent && (
        <div className="mb-3 rounded border border-slate-800 bg-slate-900 px-3 py-2 text-xs text-slate-300">
          <span className="font-mono text-indigo-400">{lastEvent.event_type}</span>: {lastEvent.message}
        </div>
      )}

      {pendingApproval && (
        <div className="mb-3 rounded-lg border border-amber-500/40 bg-amber-950/40 p-3 flex items-center justify-between gap-4">
          <div className="text-sm text-amber-200">{pendingApproval.summary}</div>
          <div className="flex gap-2 shrink-0">
            <button
              type="button"
              onClick={() => handleDecision(true)}
              className="px-3 py-1 rounded bg-emerald-600 hover:bg-emerald-500 text-xs font-medium"
            >
              Approve
            </button>
            <button
              type="button"
              onClick={() => handleDecision(false)}
              className="px-3 py-1 rounded bg-slate-700 hover:bg-slate-600 text-xs font-medium"
            >
              Deny
            </button>
          </div>
        </div>
      )}

      {errorMsg && (
        <div className="mb-3 rounded border border-rose-500/40 bg-rose-950/40 px-3 py-2 text-xs text-rose-200">
          {errorMsg}
        </div>
      )}

      <main className="flex-1 overflow-y-auto rounded-lg border border-slate-800 bg-slate-900/60 p-4 space-y-3 mb-4">
        {messages.length === 0 ? (
          <p className="text-sm text-slate-400">
            Ask DevMate to inspect Antigravity, open VS Code, or run a local task.
          </p>
        ) : (
          messages.map((m) => (
            <div key={m.id} className="text-sm">
              <span className="font-semibold text-indigo-300 mr-2">
                {m.role === "user" ? "You" : m.role === "assistant" ? petProfile.name : "System"}:
              </span>
              <span className="text-slate-200">{m.content}</span>
            </div>
          ))
        )}
      </main>

      <form onSubmit={handleSend} className="flex gap-2">
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Type a request for DevMate..."
          className="flex-1 rounded-lg border border-slate-700 bg-slate-900 px-3.5 py-2.5 text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:border-indigo-500"
        />
        <button
          type="submit"
          className="rounded-lg bg-indigo-600 hover:bg-indigo-500 px-4 py-2.5 text-sm font-medium"
        >
          Send
        </button>
      </form>
    </div>
  );
}
