import { useCallback, useEffect, useRef, useState } from "react";
import type {
  AgentEvent,
  HealthResponse,
  TaskSnapshotV2,
  TaskStatus,
} from "@shared/contracts/api_types";
import { ApiClientError, apiClient, createRequestId, type V2EventStream } from "./services/apiClient";
import {
  DEFAULT_PET_PROFILE,
  PetSettingsDrawer,
  type LocalPetProfile,
} from "./components/PetSettingsDrawer";
import { ChatHistory, readHistory, saveHistory } from "./components/ChatHistory";
import { HomePage } from "./components/HomePage";
import {
  TerminalBadge,
  TerminalButton,
  TerminalPanel,
  TerminalPrompt,
  TerminalStatus,
  TerminalWindow,
  type ConnectionTone,
  type TerminalPage,
} from "./components/terminal/TerminalPrimitives";

type VoiceState = "idle" | "listening" | "processing" | "speaking" | "error";

interface SpeechRecognitionAlternativeLike {
  transcript: string;
}

interface SpeechRecognitionResultLike {
  0: SpeechRecognitionAlternativeLike;
}

interface SpeechRecognitionEventLike {
  results: ArrayLike<SpeechRecognitionResultLike>;
}

interface SpeechRecognitionLike {
  lang: string;
  interimResults: boolean;
  maxAlternatives: number;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: { error?: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

export interface ChatEntry {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  createdAt: string;
}

interface PendingApproval {
  approvalId: string;
  summary: string;
  expiresAt: string;
}

interface PersistedTask {
  runtimeSessionId: string;
  taskId: string;
  requestId: string;
}

type ApiMode = "v1" | "v2";
const TASK_STORAGE_KEY = "devmate.activeTask.v2";
const newConversationId = () => `chat-${createRequestId()}`;

export function App() {
  const [view, setView] = useState<TerminalPage>("home");
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState<ChatEntry[]>([]);
  const [conversationId, setConversationId] = useState(newConversationId);
  const [privateChat, setPrivateChat] = useState(false);
  const [history, setHistory] = useState(readHistory);
  const [historyError, setHistoryError] = useState(false);
  const privateChatRef = useRef(false);
  useEffect(() => {
    if (privateChat || !messages.some((entry) => entry.role === "user")) return;
    const updated = saveHistory(conversationId, messages);
    if (updated) setHistory(updated);
    setHistoryError(!updated);
  }, [conversationId, messages, privateChat]);
  const [status, setStatus] = useState<TaskStatus>("idle");
  const [activeTaskId, setActiveTaskId] = useState<string | null>(null);
  const [activeRevision, setActiveRevision] = useState(0);
  const [currentStep, setCurrentStep] = useState<string | null>(null);
  const [pendingApproval, setPendingApproval] = useState<PendingApproval | null>(null);
  const [lastEvent, setLastEvent] = useState<AgentEvent | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [apiConnected, setApiConnected] = useState<boolean | null>(null);
  const [v2Connection, setV2Connection] = useState<string>("disconnected");
  const [notification, setNotification] = useState<string | null>(null);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [apiMode, setApiMode] = useState<ApiMode>("v1");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isCancelling, setIsCancelling] = useState(false);
  const [approvalBusy, setApprovalBusy] = useState(false);
  const [petProfile, setPetProfile] = useState<LocalPetProfile>(DEFAULT_PET_PROFILE);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [voiceState, setVoiceState] = useState<VoiceState>("idle");
  const [speakReplies, setSpeakReplies] = useState(false);
  const [miniMode, setMiniMode] = useState(false);
  const [miniCollapsed, setMiniCollapsed] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const streamRef = useRef<V2EventStream | null>(null);
  const activeTaskRef = useRef<string | null>(null);
  const activeRevisionRef = useRef(0);
  const runtimeSessionRef = useRef<string | null>(null);
  const apiModeRef = useRef<ApiMode>("v1");

  const persistTask = useCallback((task: PersistedTask | null) => {
    if (!task || privateChatRef.current) {
      localStorage.removeItem(TASK_STORAGE_KEY);
      return;
    }
    localStorage.setItem(TASK_STORAGE_KEY, JSON.stringify(task));
  }, []);

  const appendTerminalMessage = useCallback((taskId: string, role: ChatEntry["role"], content: string) => {
    const id = `${taskId}-${role}-result`;
    setMessages((previous) => previous.some((message) => message.id === id)
      ? previous
      : [...previous, { id, role, content, createdAt: new Date().toISOString() }]);
  }, []);

  const applySnapshot = useCallback((snapshot: TaskSnapshotV2) => {
    runtimeSessionRef.current = snapshot.runtime_session_id;
    activeTaskRef.current = snapshot.task_id;
    activeRevisionRef.current = snapshot.revision;
    setActiveTaskId(snapshot.task_id);
    setActiveRevision(snapshot.revision);
    setCurrentStep(snapshot.current_step ?? null);
    setStatus(snapshot.status);
    setApiConnected(true);
    setPendingApproval(snapshot.approval ? {
      approvalId: snapshot.approval.approval_id,
      summary: snapshot.approval.approval_summary,
      expiresAt: snapshot.approval.expires_at,
    } : null);
    persistTask({
      runtimeSessionId: snapshot.runtime_session_id,
      taskId: snapshot.task_id,
      requestId: snapshot.request_id,
    });
    if (snapshot.status === "completed" && snapshot.reply) {
      appendTerminalMessage(snapshot.task_id, "assistant", snapshot.reply);
      setNotification("Task completed after verification.");
    } else if (snapshot.status === "failed" && snapshot.error_code) {
      appendTerminalMessage(snapshot.task_id, "system", `Task failed: ${snapshot.error_code}`);
      setErrorMsg(`Task failed: ${snapshot.error_code}`);
    } else if (snapshot.status === "cancelled") {
      appendTerminalMessage(snapshot.task_id, "system", "Task cancelled.");
    }
  }, [appendTerminalMessage, persistTask]);

  const applyV2Event = useCallback((event: {
    task_id: string;
    revision: number;
    event_type: string;
    message: string;
    payload: Record<string, unknown>;
  }) => {
    if (event.task_id !== activeTaskRef.current || event.revision <= activeRevisionRef.current) return;
    activeRevisionRef.current = event.revision;
    setActiveRevision(event.revision);
    setCurrentStep(event.message || event.event_type.replaceAll("_", " "));
    const statusByEvent: Record<string, TaskStatus> = {
      task_started: "executing",
      approval_required: "awaiting_approval",
      approval_accepted: "executing",
      task_completed: "completed",
      task_failed: "failed",
      task_cancelled: "cancelled",
    };
    const next = statusByEvent[event.event_type];
    if (next) setStatus(next);
    if (event.event_type === "approval_required") {
      const approvalId = typeof event.payload.approval_id === "string" ? event.payload.approval_id : "";
      const summary = typeof event.payload.approval_summary === "string"
        ? event.payload.approval_summary
        : event.message || "Review the action before approving.";
      const expiresAt = typeof event.payload.expires_at === "string" ? event.payload.expires_at : "";
      if (approvalId) {
        setPendingApproval({ approvalId, summary, expiresAt });
        setNotification("Action requires your approval.");
      }
    } else if (event.event_type === "approval_accepted") {
      setPendingApproval(null);
    } else if (event.event_type === "task_completed") {
      appendTerminalMessage(event.task_id, "assistant", event.message);
      setPendingApproval(null);
      setNotification("Task completed after verification.");
      if (speakReplies && typeof window !== "undefined" && "speechSynthesis" in window && event.message) {
        try {
          window.speechSynthesis.cancel();
          const utterance = new SpeechSynthesisUtterance(event.message);
          setVoiceState("speaking");
          utterance.onend = () => setVoiceState("idle");
          utterance.onerror = () => setVoiceState("idle");
          window.speechSynthesis.speak(utterance);
        } catch {
          setVoiceState("idle");
        }
      }
    } else if (event.event_type === "task_failed") {
      const code = typeof event.payload.code === "string" ? event.payload.code : "runtime_error";
      appendTerminalMessage(event.task_id, "system", `Task failed: ${code}`);
      setPendingApproval(null);
      setErrorMsg(`Task failed: ${code}`);
    } else if (event.event_type === "task_cancelled") {
      appendTerminalMessage(event.task_id, "system", "Task cancelled.");
      setPendingApproval(null);
    }
  }, [appendTerminalMessage]);

  const handleV1Event = useCallback((event: AgentEvent) => {
    setLastEvent(event);
    const statusByEvent: Partial<Record<AgentEvent["event_type"], TaskStatus>> = {
      task_started: "executing",
      plan_created: "planning",
      tool_started: "executing",
      approval_required: "awaiting_approval",
      task_completed: "completed",
      task_failed: "failed",
      task_cancelled: "cancelled",
    };
    const next = statusByEvent[event.event_type];
    if (next) setStatus(next);
    setCurrentStep(event.message || event.event_type.replaceAll("_", " "));
    if (event.event_type === "approval_required") setNotification("Action requires your approval.");
    if (event.event_type === "task_completed") {
      appendTerminalMessage(event.task_id, "assistant", event.message);
      setNotification("Task completed after verification.");
    }
    if (event.event_type === "task_failed") {
      appendTerminalMessage(event.task_id, "system", event.message);
      setErrorMsg(event.message);
    }
    if (event.event_type === "task_cancelled") appendTerminalMessage(event.task_id, "system", event.message);
  }, [appendTerminalMessage]);

  useEffect(() => {
    let mounted = true;
    let legacyUnsubscribe: (() => void) | null = null;
    let currentStream: V2EventStream | null = null;

    const connectV2 = (sessionId: string) => {
      currentStream?.close();
      const stream = apiClient.subscribeV2Events(sessionId, {
        onEvent: applyV2Event,
        onSnapshot: applySnapshot,
        onConnection: (connection) => {
          if (mounted) setV2Connection(connection);
        },
        onError: (error) => {
          if (mounted && !(error instanceof ApiClientError && error.status === 404)) {
            setErrorMsg(error.message);
          }
        },
        onRuntimeRestart: (newHealth) => {
          if (!mounted) return;
          currentStream?.close();
          currentStream = null;
          streamRef.current = null;
          runtimeSessionRef.current = newHealth.runtime_session_id ?? null;
          activeTaskRef.current = null;
          activeRevisionRef.current = 0;
          setHealth(newHealth);
          setActiveTaskId(null);
          setActiveRevision(0);
          setStatus("idle");
          setCurrentStep(null);
          setPendingApproval(null);
          persistTask(null);
          setNotification("The local agent restarted. Tasks from the previous session are no longer available.");
          if (newHealth.runtime_session_id) {
            window.setTimeout(() => {
              if (mounted) connectV2(newHealth.runtime_session_id!);
            }, 0);
          }
        },
      });
      currentStream = stream;
      streamRef.current = stream;
      return stream;
    };

    const bootstrap = async () => {
      try {
        const discovered = await apiClient.health();
        if (!mounted) return;
        setHealth(discovered);
        setApiConnected(true);
        const mode: ApiMode = discovered.service === "devmate-local-agent" && discovered.runtime_session_id
          ? "v2"
          : "v1";
        apiModeRef.current = mode;
        setApiMode(mode);

        if (mode === "v2" && discovered.runtime_session_id) {
          const stored = readPersistedTask();
          const sameSession = stored?.runtimeSessionId === discovered.runtime_session_id;
          if (stored && !sameSession) {
            persistTask(null);
            setNotification("The local agent restarted. The previous session task cannot be recovered.");
          }
          const stream = connectV2(discovered.runtime_session_id);
          if (stored && sameSession) {
            activeTaskRef.current = stored.taskId;
            runtimeSessionRef.current = stored.runtimeSessionId;
            setActiveTaskId(stored.taskId);
            try {
              await stream.recover(stored.taskId);
            } catch (error) {
              persistTask(null);
              setActiveTaskId(null);
              activeTaskRef.current = null;
              if (!(error instanceof ApiClientError && error.status === 404)) throw error;
              setNotification("The previous task is no longer retained by this runtime.");
            }
          } else {
            const snapshot = await apiClient.getStatus();
            if (mounted) setStatus(snapshot.status);
          }
        } else {
          legacyUnsubscribe = apiClient.subscribeEvents(handleV1Event);
          const snapshot = await apiClient.getStatus();
          if (!mounted) return;
          setStatus(snapshot.status);
          setCurrentStep(snapshot.current_step ?? null);
          setActiveTaskId(snapshot.current_task_id ?? null);
          activeTaskRef.current = snapshot.current_task_id ?? null;
          if (snapshot.pending_approval_id && snapshot.current_task_id) {
            setPendingApproval({
              approvalId: snapshot.pending_approval_id,
              summary: "Approval is pending. Review the action in the Dashboard.",
              expiresAt: "",
            });
          }
        }
      } catch (error) {
        if (mounted) {
          setApiConnected(false);
          setErrorMsg(error instanceof Error ? error.message : "Failed to reach the local agent.");
        }
      }
    };

    void bootstrap();
    return () => {
      mounted = false;
      currentStream?.close();
      streamRef.current = null;
      legacyUnsubscribe?.();
    };
  }, [applySnapshot, applyV2Event, handleV1Event, persistTask]);

  async function ensureMode(): Promise<ApiMode> {
    if (apiConnected && health) return apiModeRef.current;
    const discovered = await apiClient.health();
    setHealth(discovered);
    setApiConnected(true);
    const mode: ApiMode = discovered.service === "devmate-local-agent" && discovered.runtime_session_id
      ? "v2"
      : "v1";
    apiModeRef.current = mode;
    setApiMode(mode);
    if (mode === "v2" && discovered.runtime_session_id && !streamRef.current) {
      runtimeSessionRef.current = discovered.runtime_session_id;
      streamRef.current = apiClient.subscribeV2Events(discovered.runtime_session_id, {
        onEvent: applyV2Event,
        onSnapshot: applySnapshot,
        onConnection: setV2Connection,
        onRuntimeRestart: (nextHealth) => {
          setHealth(nextHealth);
          setApiConnected(true);
          setActiveTaskId(null);
          activeTaskRef.current = null;
          setStatus("idle");
          persistTask(null);
          setNotification("The local agent restarted. Tasks from the previous session are no longer available.");
        },
        onError: (error) => setErrorMsg(error.message),
      });
    }
    return mode;
  }

  async function submitRequest(trimmed: string, source: "main_chat" | "voice" = "main_chat") {
    if (!trimmed || isSubmitting) return;

    setErrorMsg(null);
    setNotification(null);
    setInput("");
    setView("dashboard");
    setStatus("planning");
    setIsSubmitting(true);
    const requestId = createRequestId();
    setMessages((previous) => [...previous, {
      id: requestId,
      role: "user",
      content: trimmed,
      createdAt: new Date().toISOString(),
    }]);

    try {
      const mode = await ensureMode();
      if (mode === "v2") {
        const receipt = await apiClient.submitTask({
          request_id: requestId,
          message: trimmed,
          conversation_id: conversationId,
          source,
        });
        runtimeSessionRef.current = receipt.runtime_session_id;
        activeTaskRef.current = receipt.task_id;
        activeRevisionRef.current = receipt.revision;
        setActiveTaskId(receipt.task_id);
        setActiveRevision(receipt.revision);
        setStatus(receipt.status);
        setCurrentStep("Request accepted; waiting for the local planner");
        persistTask({ runtimeSessionId: receipt.runtime_session_id, taskId: receipt.task_id, requestId });
        const stream = streamRef.current;
        if (stream) await stream.recover(receipt.task_id);
        else applySnapshot(await apiClient.getTaskSnapshot(receipt.task_id));
      } else {
        const response = await apiClient.sendMessage({
          request_id: requestId,
          message: trimmed,
          conversation_id: conversationId,
          source,
        });
        setApiConnected(true);
        activeTaskRef.current = response.task_id;
        setActiveTaskId(response.task_id);
        setStatus(response.status);
        setCurrentStep(response.status === "completed"
          ? "Verified result is shown in the conversation."
          : response.requires_approval
            ? "Waiting for an explicit user decision."
            : response.reply);
        setMessages((previous) => [...previous, {
          id: `${response.task_id}-assistant-result`,
          role: "assistant",
          content: response.reply,
          createdAt: new Date().toISOString(),
        }]);
        if (response.requires_approval && response.approval_id) {
          setPendingApproval({
            approvalId: response.approval_id,
            summary: response.approval_summary || "Review the action before approving.",
            expiresAt: "",
          });
          setNotification("Action requires your approval.");
        } else if (response.status === "completed") {
          setNotification("Task completed.");
        }
      }
    } catch (error) {
      setApiConnected(false);
      setStatus("failed");
      setErrorMsg(error instanceof Error ? error.message : "Failed to reach the local agent API.");
    } finally {
      setIsSubmitting(false);
    }
  }

  async function handleSend(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await submitRequest(input.trim(), "main_chat");
  }

  function handleVoiceToggle() {
    if (voiceState === "listening") {
      recognitionRef.current?.stop();
      setVoiceState("idle");
      return;
    }
    if (voiceState === "speaking" && typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
      setVoiceState("idle");
      return;
    }
    const win = window as unknown as {
      SpeechRecognition?: new () => SpeechRecognitionLike;
      webkitSpeechRecognition?: new () => SpeechRecognitionLike;
    };
    const RecognitionCtor = win.SpeechRecognition ?? win.webkitSpeechRecognition;
    if (!RecognitionCtor) {
      setVoiceState("error");
      setErrorMsg("Voice recognition is unavailable in this runtime.");
      return;
    }
    try {
      const rec = new RecognitionCtor();
      recognitionRef.current = rec;
      rec.lang = "en-US";
      rec.interimResults = false;
      rec.maxAlternatives = 1;
      setErrorMsg(null);
      setVoiceState("listening");
      rec.onresult = (event) => {
        const transcript = event.results?.[0]?.[0]?.transcript?.trim() ?? "";
        if (!transcript) {
          setVoiceState("error");
          setErrorMsg("No speech was recognized.");
          return;
        }
        setVoiceState("processing");
        void submitRequest(transcript, "voice").finally(() => setVoiceState("idle"));
      };
      rec.onerror = (event) => {
        setVoiceState("error");
        setErrorMsg(`Voice input failed: ${event.error || "microphone_unavailable"}`);
      };
      rec.onend = () => {
        setVoiceState((current) => (current === "listening" ? "idle" : current));
      };
      rec.start();
    } catch {
      setVoiceState("error");
      setErrorMsg("Could not start microphone voice capture.");
    }
  }

  async function handleDecision(approved: boolean) {
    if (!pendingApproval || !activeTaskId || approvalBusy) return;
    setApprovalBusy(true);
    setErrorMsg(null);
    try {
      if (apiModeRef.current === "v2") {
        const result = await apiClient.decideApproval(activeTaskId, pendingApproval.approvalId, {
          revision: activeRevisionRef.current,
          approved,
        });
        applySnapshot(result);
        setNotification(approved ? "Approval accepted; execution is continuing." : "Action denied.");
      } else {
        const result = await apiClient.confirm({
          approval_id: pendingApproval.approvalId,
          task_id: activeTaskId,
          approved,
        });
        setStatus(result.status);
        setPendingApproval(null);
        setNotification(result.message);
        appendTerminalMessage(`${activeTaskId}-${approved ? "approved" : "denied"}`, "system", result.message);
      }
    } catch (error) {
      if (apiModeRef.current === "v2" && activeTaskId) {
        try {
          applySnapshot(await apiClient.getTaskSnapshot(activeTaskId));
          setNotification("Task status refreshed. Review the current approval state.");
        } catch (refreshError) {
          setErrorMsg(refreshError instanceof Error ? refreshError.message : "Could not refresh task state.");
        }
      } else {
        setErrorMsg(error instanceof Error ? error.message : "Failed to send approval decision.");
      }
    } finally {
      setApprovalBusy(false);
    }
  }

  async function handleCancel() {
    if (!activeTaskId || isCancelling) return;
    setErrorMsg(null);
    setIsCancelling(true);
    setNotification("Cancellation requested. Waiting for the local worker to stop.");
    try {
      if (apiModeRef.current === "v2") {
        await apiClient.cancelTask(activeTaskId);
        applySnapshot(await apiClient.getTaskSnapshot(activeTaskId));
      } else {
        const result = await apiClient.cancel({ task_id: activeTaskId });
        setStatus(result.status);
        setCurrentStep(result.message);
        setPendingApproval(null);
        setNotification(result.message);
      }
    } catch (error) {
      if (apiModeRef.current === "v2") {
        try {
          applySnapshot(await apiClient.getTaskSnapshot(activeTaskId));
        } catch (refreshError) {
          setErrorMsg(refreshError instanceof Error ? refreshError.message : "Failed to recover task state.");
        }
      } else {
        setErrorMsg(error instanceof Error ? error.message : "Failed to cancel task.");
      }
    } finally {
      setIsCancelling(false);
    }
  }

  function startConversation() {
    setView("dashboard");
    window.setTimeout(() => inputRef.current?.focus(), 0);
  }

  function openSettings() {
    setSettingsOpen(true);
    setView("dashboard");
  }

  const connectionTone: ConnectionTone = apiConnected === true ? "online" : apiConnected === false ? "offline" : "unknown";
  const connectionLabel = apiConnected === true ? "AGENT ONLINE" : apiConnected === false ? "AGENT OFFLINE" : "CONNECTING";
  const canCancel = Boolean(activeTaskId && ["planning", "executing", "awaiting_approval"].includes(status));

  const canSwitchThread = !isSubmitting && !["planning", "executing", "awaiting_approval"].includes(status);

  function switchThread(id: string, entries: ChatEntry[], isPrivate: boolean) {
    if (!canSwitchThread) return;
    persistTask(null);
    activeTaskRef.current = null;
    activeRevisionRef.current = 0;
    setActiveTaskId(null);
    setActiveRevision(0);
    setStatus("idle");
    setCurrentStep(null);
    setPendingApproval(null);
    setLastEvent(null);
    setErrorMsg(null);
    setNotification(null);
    setInput("");
    setConversationId(id);
    setMessages(entries);
    privateChatRef.current = isPrivate;
    setPrivateChat(isPrivate);
  }

  function handleMiniModeToggle(enabled: boolean) {
    setMiniMode(enabled);
    setMiniCollapsed(false);
    const bridge = (window as unknown as {
      devmateBridge?: { setMiniMode?: (flag: boolean) => Promise<boolean> };
    }).devmateBridge;
    void bridge?.setMiniMode?.(enabled);
  }

  return (
    <div className="app-root">
      {miniMode ? (
        <section className="mini-chat-shell" aria-label="DevMate mini-chat" style={{ padding: "12px", maxWidth: "420px", margin: "0 auto" }}>
          <TerminalPanel title="DevMate Mini">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px", marginBottom: miniCollapsed ? 0 : "8px" }}>
              <TerminalBadge tone={status === "awaiting_approval" || status === "failed" ? "amber" : "green"}>
                {formatStatus(status)}
              </TerminalBadge>
              <div style={{ display: "flex", gap: "6px" }}>
                <TerminalButton variant="quiet" onClick={() => setMiniCollapsed((c) => !c)}>
                  {miniCollapsed ? "Expand" : "Collapse"}
                </TerminalButton>
                <TerminalButton variant="quiet" onClick={() => handleMiniModeToggle(false)}>
                  Full UI
                </TerminalButton>
              </div>
            </div>
            {!miniCollapsed && (
              <>
                {errorMsg && <div role="alert" className="dashboard-alert dashboard-alert--error">{errorMsg}</div>}
                {pendingApproval && (
                  <div className="approval-panel" style={{ marginBottom: "8px" }}>
                    <div className="approval-summary">{pendingApproval.summary}</div>
                    <div className="approval-actions">
                      <TerminalButton onClick={() => handleDecision(true)} disabled={approvalBusy || isCancelling}>Approve</TerminalButton>
                      <TerminalButton variant="danger" onClick={() => handleDecision(false)} disabled={approvalBusy || isCancelling}>Deny</TerminalButton>
                    </div>
                  </div>
                )}
                <div className="chat-log" style={{ maxHeight: "220px", overflowY: "auto", marginBottom: "8px" }}>
                  {messages.slice(-6).map((message) => (
                    <div key={message.id} className={`chat-entry chat-entry--${message.role}`}>
                      <span className="chat-entry-label">{message.role === "user" ? "you" : message.role === "assistant" ? petProfile.name : "system"}</span>
                      <span className="chat-entry-content">{message.content}</span>
                    </div>
                  ))}
                </div>
                <form onSubmit={handleSend} className="composer" aria-label="Mini message composer">
                  <input
                    ref={inputRef}
                    value={input}
                    onChange={(event) => setInput(event.target.value)}
                    placeholder="Ask DevMate..."
                    aria-label="Ask DevMate in mini mode"
                    className="terminal-input"
                    disabled={isSubmitting}
                  />
                  <TerminalButton type="button" variant="quiet" aria-label="Voice input" onClick={handleVoiceToggle} disabled={isSubmitting}>
                    {voiceState === "listening" ? "Listening…" : "Voice"}
                  </TerminalButton>
                  <TerminalButton type="submit" disabled={!input.trim() || isSubmitting}>Send</TerminalButton>
                </form>
              </>
            )}
          </TerminalPanel>
        </section>
      ) : (
      <TerminalWindow
        currentPage={view}
        connectionTone={connectionTone}
        connectionLabel={connectionLabel}
        onNavigate={setView}
      >
        {view === "home" ? (
          <HomePage
            health={health}
            connected={apiConnected}
            status={status}
            activeTaskId={activeTaskId}
            pendingApproval={Boolean(pendingApproval)}
            onOpenDashboard={() => setView("dashboard")}
            onStartConversation={startConversation}
            onOpenSettings={openSettings}
          />
        ) : (
          <>
          <ChatHistory
            threads={history}
            activeId={conversationId}
            privateChat={privateChat}
            canSwitch={canSwitchThread}
            storageError={historyError}
            onNew={(isPrivate) => switchThread(newConversationId(), [], isPrivate)}
            onOpen={(thread) => switchThread(thread.id, thread.messages, false)}
            onDelete={(id) => {
              if (!canSwitchThread) return;
              const updated = saveHistory(id, []);
              setHistoryError(!updated);
              if (!updated) return;
              setHistory(updated);
              if (id === conversationId) switchThread(newConversationId(), [], false);
            }}
          />
          <Dashboard
            input={input}
            inputRef={inputRef}
            messages={messages}
            status={status}
            activeTaskId={activeTaskId}
            currentStep={currentStep}
            activeRevision={activeRevision}
            pendingApproval={pendingApproval}
            lastEvent={lastEvent}
            errorMsg={errorMsg}
            apiConnected={apiConnected}
            v2Connection={v2Connection}
            notification={notification}
            isSubmitting={isSubmitting}
            isCancelling={isCancelling}
            approvalBusy={approvalBusy}
            canCancel={canCancel}
            petProfile={petProfile}
            settingsOpen={settingsOpen}
            apiMode={apiMode}
            voiceState={voiceState}
            speakReplies={speakReplies}
            onInput={setInput}
            onSend={handleSend}
            onVoiceToggle={handleVoiceToggle}
            onToggleSpeakReplies={() => setSpeakReplies((prev) => !prev)}
            onMiniMode={() => handleMiniModeToggle(true)}
            onCancel={handleCancel}
            onDecision={handleDecision}
            onDismiss={() => setNotification(null)}
            onToggleSettings={() => setSettingsOpen((open) => !open)}
            onCloseSettings={() => setSettingsOpen(false)}
            onSavePet={(profile) => {
              setPetProfile(profile);
              setNotification(`Pet preview updated to ${profile.name}.`);
            }}
          />
          </>
        )}
      </TerminalWindow>
      )}
    </div>
  );
}

interface DashboardProps {
  input: string;
  inputRef: React.RefObject<HTMLInputElement>;
  messages: ChatEntry[];
  status: TaskStatus;
  activeTaskId: string | null;
  currentStep: string | null;
  activeRevision: number;
  pendingApproval: PendingApproval | null;
  lastEvent: AgentEvent | null;
  errorMsg: string | null;
  apiConnected: boolean | null;
  v2Connection: string;
  notification: string | null;
  isSubmitting: boolean;
  isCancelling: boolean;
  approvalBusy: boolean;
  canCancel: boolean;
  petProfile: LocalPetProfile;
  settingsOpen: boolean;
  apiMode: ApiMode;
  voiceState: VoiceState;
  speakReplies: boolean;
  onInput: (value: string) => void;
  onSend: (event: React.FormEvent<HTMLFormElement>) => void;
  onVoiceToggle: () => void;
  onToggleSpeakReplies: () => void;
  onMiniMode: () => void;
  onCancel: () => void;
  onDecision: (approved: boolean) => void;
  onDismiss: () => void;
  onToggleSettings: () => void;
  onCloseSettings: () => void;
  onSavePet: (profile: LocalPetProfile) => void;
}

function Dashboard(props: DashboardProps) {
  const {
    input, inputRef, messages, status, activeTaskId, currentStep, activeRevision,
    pendingApproval, lastEvent, errorMsg, apiConnected, v2Connection, notification,
    isSubmitting, isCancelling, approvalBusy, canCancel, petProfile, settingsOpen,
    apiMode, voiceState, speakReplies, onInput, onSend, onVoiceToggle, onToggleSpeakReplies,
    onMiniMode, onCancel, onDecision, onDismiss, onToggleSettings, onCloseSettings, onSavePet,
  } = props;
  const connectionTone: ConnectionTone = apiConnected === true ? "online" : apiConnected === false ? "offline" : "unknown";
  const lifecycle: Array<{ status: TaskStatus; label: string }> = [
    { status: "planning", label: "Accepted" },
    { status: "executing", label: "Executing" },
    { status: "awaiting_approval", label: "Approval" },
    { status: "completed", label: "Verified" },
    { status: "failed", label: "Failed" },
    { status: "cancelled", label: "Cancelled" },
  ];
  const approvalExpiry = pendingApproval?.expiresAt
    ? new Date(pendingApproval.expiresAt).toLocaleTimeString()
    : null;

  return (
    <main className="terminal-page dashboard-layout">
      <aside className="dashboard-sidebar" aria-label="Dashboard sidebar">
        <TerminalPanel className="sidebar-panel">
          <div className="pet-mark" aria-hidden="true">{petProfile.name.slice(0, 2).toUpperCase()}</div>
          <div className="pet-name">{petProfile.name}</div>
          <div className="pet-detail">{petProfile.tone} · {petProfile.personality}</div>
        </TerminalPanel>
        <TerminalPanel className="sidebar-panel sidebar-nav" title="Commands">
          <button type="button" className="sidebar-command" onClick={() => inputRef.current?.focus()}>new conversation</button>
          <button type="button" className="sidebar-command" onClick={onToggleSettings}>pet settings</button>
        </TerminalPanel>
        <TerminalPanel className="sidebar-panel">
          <div className="runtime-label">Runtime</div>
          <TerminalStatus tone={connectionTone} label={apiConnected ? "ONLINE" : apiConnected === false ? "OFFLINE" : "CHECKING"} />
          {apiMode === "v2" && <div className="pet-detail">events: {v2Connection}</div>}
        </TerminalPanel>
      </aside>

      <section className="dashboard-main" aria-label="DevMate dashboard">
        <div className="dashboard-toolbar">
          <div>
            <p className="home-kicker"><TerminalPrompt>devmate@local $</TerminalPrompt> dashboard</p>
            <h1 className="dashboard-title">LOCAL ASSISTANT SESSION</h1>
          </div>
          <div className="dashboard-tools">
            <TerminalButton variant="quiet" onClick={onMiniMode}>Mini mode</TerminalButton>
            {activeTaskId && <TerminalBadge tone="dim">rev {activeRevision}</TerminalBadge>}
            <TerminalBadge tone={status === "awaiting_approval" ? "amber" : status === "failed" ? "amber" : "green"}>
              {formatStatus(status)}
            </TerminalBadge>
            {canCancel && (
              <TerminalButton variant="danger" onClick={onCancel} disabled={isCancelling}>
                {isCancelling ? "Waiting for stop…" : "Cancel task"}
              </TerminalButton>
            )}
          </div>
        </div>

        {activeTaskId && (
          <TerminalPanel className="sidebar-panel" title="Task lifecycle">
            <div className="task-progress">
              {lifecycle.map((step) => {
                const current = step.status === status;
                const terminal = ["completed", "failed", "cancelled"].includes(status) && current;
                return <span key={step.status} className={`progress-step ${current ? "is-current" : ""} ${terminal ? "is-terminal" : ""}`}>{step.label}</span>;
              })}
            </div>
            {isCancelling && <p className="dashboard-alert dashboard-alert--amber">Cancellation requested; waiting until the worker stops.</p>}
            {currentStep && <p className="pet-detail">{currentStep}</p>}
            <p className="pet-detail">Task ID: {activeTaskId}</p>
          </TerminalPanel>
        )}

        {apiConnected === false && (
          <div role="alert" className="dashboard-alert dashboard-alert--amber">
            Local agent API is unreachable at 127.0.0.1:8000. The Dashboard remains available for history and settings.
          </div>
        )}
        {notification && (
          <div role="status" className="dashboard-alert">
            <span>{notification}</span>
            <TerminalButton variant="quiet" onClick={onDismiss}>Dismiss</TerminalButton>
          </div>
        )}
        {errorMsg && <div role="alert" className="dashboard-alert dashboard-alert--error">{errorMsg}</div>}
        {lastEvent && apiMode === "v1" && (
          <div className="dashboard-alert"><TerminalPrompt>{lastEvent.event_type}</TerminalPrompt>: {lastEvent.message}</div>
        )}

        {pendingApproval && (
          <TerminalPanel className="approval-panel" title="Approval / user decision required">
            <div className="approval-heading">Review before execution</div>
            <div className="approval-summary">{pendingApproval.summary}</div>
            {approvalExpiry && <div className="pet-detail">Expires at {approvalExpiry}</div>}
            <div className="pet-detail">Approval is bound to this task and expires automatically.</div>
            <div className="approval-actions">
              <TerminalButton onClick={() => onDecision(true)} disabled={approvalBusy || isCancelling}>
                {approvalBusy ? "Submitting…" : "Approve"}
              </TerminalButton>
              <TerminalButton variant="danger" onClick={() => onDecision(false)} disabled={approvalBusy || isCancelling}>
                Deny
              </TerminalButton>
            </div>
          </TerminalPanel>
        )}

        {settingsOpen && (
          <PetSettingsDrawer
            profile={petProfile}
            open={settingsOpen}
            onClose={onCloseSettings}
            onSave={onSavePet}
          />
        )}

        <TerminalPanel className="chat-log" title="Conversation / local runtime">
          {messages.length === 0 ? (
            <p className="chat-empty">No messages yet. Submit a task below. The current local agent accepts “Python version” and “confirm Python version”.</p>
          ) : messages.map((message) => (
            <div key={message.id} className={`chat-entry chat-entry--${message.role}`}>
              <span className="chat-entry-label">{message.role === "user" ? "you" : message.role === "assistant" ? petProfile.name : "system"}</span>
              <span className="chat-entry-content">
                {message.content}<span className="chat-entry-time">{new Date(message.createdAt).toLocaleTimeString()}</span>
              </span>
            </div>
          ))}
        </TerminalPanel>

        <TerminalPanel>
          <form onSubmit={onSend} className="composer" aria-label="Message composer">
            <span className="composer-prompt" aria-hidden="true">$</span>
            <div className="terminal-input-wrap">
              <input
                ref={inputRef}
                value={input}
                onChange={(event) => onInput(event.target.value)}
                placeholder="Type a request for DevMate..."
                aria-label="Type a request for DevMate"
                className="terminal-input"
                disabled={isSubmitting}
              />
              {!input && <span className="terminal-cursor" aria-hidden="true">▋</span>}
            </div>
            <TerminalButton
              type="button"
              variant="quiet"
              aria-label="Voice input"
              onClick={onVoiceToggle}
              disabled={isSubmitting}
            >
              {voiceState === "listening" ? "Listening…" : voiceState === "processing" ? "Processing…" : "Voice"}
            </TerminalButton>
            <TerminalButton
              type="button"
              variant="quiet"
              aria-label="Toggle spoken replies"
              onClick={onToggleSpeakReplies}
            >
              {speakReplies ? "TTS: ON" : "TTS: OFF"}
            </TerminalButton>
            <TerminalButton type="submit" disabled={!input.trim() || isSubmitting}>
              {isSubmitting ? "Submitting…" : "Send"}
            </TerminalButton>
          </form>
        </TerminalPanel>
      </section>
    </main>
  );
}

function readPersistedTask(): PersistedTask | null {
  try {
    const stored = localStorage.getItem(TASK_STORAGE_KEY);
    if (!stored) return null;
    const parsed = JSON.parse(stored) as Partial<PersistedTask>;
    if (typeof parsed.runtimeSessionId !== "string" || typeof parsed.taskId !== "string" || typeof parsed.requestId !== "string") return null;
    return parsed as PersistedTask;
  } catch {
    return null;
  }
}

function formatStatus(status: TaskStatus): string {
  const labels: Record<TaskStatus, string> = {
    idle: "IDLE",
    planning: "ACCEPTED / PLANNING",
    executing: "EXECUTING",
    awaiting_approval: "AWAITING APPROVAL",
    cancelled: "CANCELLED",
    completed: "COMPLETED · VERIFIED",
    failed: "FAILED",
  };
  return labels[status];
}
