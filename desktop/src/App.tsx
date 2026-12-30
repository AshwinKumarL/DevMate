import { useCallback, useEffect, useRef, useState } from "react";
import type {
  AgentEvent,
  HealthResponse,
  TaskSnapshotV2,
  TaskResultKindV2,
  TaskStatus,
} from "@shared/contracts/api_types";
import { ApiClientError, apiClient, createRequestId, type V2EventStream } from "./services/apiClient";
import {
  DEFAULT_PET_PROFILE,
  PetSettingsDrawer,
  type LocalPetProfile,
} from "./components/PetSettingsDrawer";
import { ChatHistory, readHistory, saveHistory } from "./components/ChatHistory";
import { ProviderSettings } from "./components/ProviderSettings";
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
  isFinal?: boolean;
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
  abort?: () => void;
}

interface DesktopBridgeLike {
  windowControl?: (action: "minimize" | "maximize" | "close") => Promise<boolean>;
  setMiniMode?: (flag: boolean) => Promise<boolean>;
  setMiniCollapsed?: (flag: boolean) => Promise<boolean>;
}

function desktopBridge(): DesktopBridgeLike | undefined {
  return typeof window === "undefined"
    ? undefined
    : (window as unknown as { devmateBridge?: DesktopBridgeLike }).devmateBridge;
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
  const [messages, setMessages] = useState<ChatEntry[]>(() => readHistory()[0]?.messages ?? []);
  const [conversationId, setConversationId] = useState(() => readHistory()[0]?.id ?? newConversationId());
  const [privateChat, setPrivateChat] = useState(false);
  const [history, setHistory] = useState(readHistory);
  const [historyError, setHistoryError] = useState(false);
  const privateChatRef = useRef(false);
  const archiveQueue = useRef<Promise<void>>(Promise.resolve());
  const queueArchive = (operation: () => Promise<Response>) => {
    archiveQueue.current = archiveQueue.current.catch(() => {}).then(async () => {
      const response = await operation();
      if (!response.ok) throw new Error("Local chat archive unavailable");
    }).catch(() => { setHistoryError(true); });
  };
  useEffect(() => {
    if (!desktopBridge()?.setMiniMode) return;
    let cancelled = false;
    void fetch("http://127.0.0.1:8000/api/chats").then(async (response) => {
      if (!response.ok) throw new Error("Local chat archive unavailable");
      const archived = await response.json() as ReturnType<typeof readHistory>;
      if (cancelled) return;
      const local = readHistory();
      for (const thread of archived) {
        const existing = local.find((item) => item.id === thread.id);
        const merged = new Map([...thread.messages, ...(existing?.messages ?? [])].map((message) => [message.id, message]));
        saveHistory(thread.id, [...merged.values()].sort((a, b) => a.createdAt.localeCompare(b.createdAt)));
      }
      const combined = readHistory();
      setHistory(combined);
      if (!local.length && combined[0]) {
        setConversationId(combined[0].id);
        setMessages(combined[0].messages);
      }
      for (const thread of combined) {
        queueArchive(() => fetch("http://127.0.0.1:8000/api/chats", {
          method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(thread),
        }));
      }
    }).catch(() => { if (!cancelled) setHistoryError(true); });
    return () => { cancelled = true; };
  }, []);
  useEffect(() => {
    if (privateChat || !messages.some((entry) => entry.role === "user")) return;
    const updated = saveHistory(conversationId, messages);
    if (updated) setHistory(updated);
    setHistoryError(!updated);
    if (desktopBridge()?.setMiniMode) {
      const body = JSON.stringify({ id: conversationId, messages });
      queueArchive(() => fetch("http://127.0.0.1:8000/api/chats", {
        method: "POST", headers: { "Content-Type": "application/json" }, body,
      }));
    }
  }, [conversationId, messages, privateChat]);
  const [status, setStatus] = useState<TaskStatus>("idle");
  const [resultKind, setResultKind] = useState<TaskResultKindV2 | null>(null);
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
  const [providerSettingsOpen, setProviderSettingsOpen] = useState(false);
  const [voiceState, setVoiceState] = useState<VoiceState>("idle");
  const [speakReplies, setSpeakReplies] = useState(false);
  const [miniMode, setMiniMode] = useState(() => Boolean(desktopBridge()?.setMiniMode));
  const [miniCollapsed, setMiniCollapsed] = useState(false);
  const [liveTranscript, setLiveTranscript] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const localCaptureRef = useRef<{ recorder: MediaRecorder; stream: MediaStream } | null>(null);
  const playbackRef = useRef<HTMLAudioElement | null>(null);
  const playbackGeneration = useRef(0);
  const continuousVoiceRef = useRef(false);
  const startCaptureRef = useRef<() => void>(() => {});
  const [continuousVoice, setContinuousVoice] = useState(false);
  const [callStarted, setCallStarted] = useState<number | null>(null);
  const [callSeconds, setCallSeconds] = useState(0);
  const [activityOpen, setActivityOpen] = useState(false);
  const restoredThreads = useRef(new Set<string>());
  const voiceCancelledRef = useRef(false);
  const voiceFailedRef = useRef(false);
  const voiceFinalTranscriptRef = useRef("");
  const lastVoiceTranscriptRef = useRef("");
  const voiceRequestFailedRef = useRef(false);
  const voiceTaskIdsRef = useRef(new Set<string>());
  const spokenTaskIdsRef = useRef(new Set<string>());
  const streamRef = useRef<V2EventStream | null>(null);
  const activeTaskRef = useRef<string | null>(null);
  const activeRevisionRef = useRef(0);
  const runtimeSessionRef = useRef<string | null>(null);
  const apiModeRef = useRef<ApiMode>("v1");

  useEffect(() => {
    if (callStarted === null) return;
    const timer = window.setInterval(() => setCallSeconds(Math.floor((Date.now() - callStarted) / 1000)), 1000);
    return () => window.clearInterval(timer);
  }, [callStarted]);

  function playTurnCue(ready: boolean) {
    try {
      const context = new AudioContext();
      const tone = context.createOscillator();
      const volume = context.createGain();
      tone.frequency.value = ready ? 740 : 480;
      volume.gain.setValueAtTime(0.06, context.currentTime);
      volume.gain.exponentialRampToValueAtTime(0.001, context.currentTime + 0.12);
      tone.connect(volume).connect(context.destination);
      tone.onended = () => { void context.close(); };
      tone.start();
      tone.stop(context.currentTime + 0.12);
    } catch {
      // Audio cues are optional when the host has no audio output.
    }
  }

  function readableSpeech(text: string) {
    return text.replace(/\x60{3}[\s\S]*?\x60{3}/g, " Code example omitted from speech. ")
      .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
      .replace(/^\s{0,3}#{1,6}\s+/gm, "")
      .replace(/^\s*[-*+]\s+/gm, "")
      .replace(/[*_\x60]/g, "")
      .replace(/\n+/g, ". ").trim();
  }

  useEffect(() => {
    const bridge = desktopBridge();
    if (miniMode) void bridge?.setMiniMode?.(true);
  }, []);

  useEffect(() => {
    if (!miniMode) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && voiceState === "listening") {
        event.preventDefault();
        handleVoiceCancel();
      } else if (event.ctrlKey && event.shiftKey && event.code === "Space") {
        event.preventDefault();
        handleVoiceToggle();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [miniMode, voiceState]);

  const speakAssistantReply = useCallback((taskId: string, text: string, force = false) => {
    if (!text || spokenTaskIdsRef.current.has(taskId) ||
        (!force && !speakReplies && !voiceTaskIdsRef.current.has(taskId))) return;
    if (desktopBridge()?.setMiniMode) {
      spokenTaskIdsRef.current.add(taskId);
      const generation = ++playbackGeneration.current;
      playbackRef.current?.pause();
      setVoiceState("speaking");
      void fetch("http://127.0.0.1:8000/api/voice/synthesize", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: readableSpeech(text).slice(0, 2000) }),
      }).then(async (response) => {
        if (!response.ok) throw new Error("Local voice generation failed. Check the Kokoro model files.");
        const url = URL.createObjectURL(await response.blob());
        if (generation !== playbackGeneration.current) {
          URL.revokeObjectURL(url);
          return;
        }
        const audio = new Audio(url);
        playbackRef.current = audio;
        const finish = () => {
          URL.revokeObjectURL(url);
          if (generation === playbackGeneration.current) {
            setVoiceState("idle");
            if (continuousVoiceRef.current) startCaptureRef.current();
          }
        };
        audio.onended = finish;
        audio.onerror = finish;
        await audio.play();
      }).catch((error: Error) => {
        if (generation !== playbackGeneration.current) return;
        setVoiceState("error");
        setErrorMsg(error.message);
      });
      return;
    }
    if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
    try {
      spokenTaskIdsRef.current.add(taskId);
      window.speechSynthesis.cancel();
      const utterance = new SpeechSynthesisUtterance(text);
      setVoiceState("speaking");
      utterance.onend = () => setVoiceState("idle");
      utterance.onerror = () => setVoiceState("idle");
      window.speechSynthesis.speak(utterance);
    } catch {
      setVoiceState("idle");
    }
  }, [speakReplies]);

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
    if (snapshot.runtime_session_id === runtimeSessionRef.current &&
        snapshot.task_id === activeTaskRef.current && snapshot.revision < activeRevisionRef.current) return;
    const kind = snapshot.status === "completed" ? readResultKind(snapshot.result_kind) : null;
    setResultKind(kind);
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
      setNotification(completionMessage(kind));
      speakAssistantReply(snapshot.task_id, snapshot.reply);
    } else if (snapshot.status === "failed" && snapshot.error_code) {
      appendTerminalMessage(snapshot.task_id, "system", `Task failed: ${snapshot.error_code}`);
      setErrorMsg(`Task failed: ${snapshot.error_code}`);
      if (voiceTaskIdsRef.current.has(snapshot.task_id)) {
        voiceRequestFailedRef.current = true;
        setVoiceState("error");
      }
    } else if (snapshot.status === "cancelled") {
      appendTerminalMessage(snapshot.task_id, "system", "Task cancelled.");
    }
  }, [appendTerminalMessage, persistTask, speakAssistantReply]);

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
    if (next) {
      setStatus(next);
      setResultKind(next === "completed" ? readResultKind(event.payload.result_kind) : null);
    }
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
      setNotification(completionMessage(readResultKind(event.payload.result_kind)));
      speakAssistantReply(event.task_id, event.message);
    } else if (event.event_type === "task_failed") {
      const code = typeof event.payload.code === "string" ? event.payload.code : "runtime_error";
      appendTerminalMessage(event.task_id, "system", `Task failed: ${code}`);
      setPendingApproval(null);
      setErrorMsg(`Task failed: ${code}`);
      if (voiceTaskIdsRef.current.has(event.task_id)) {
        voiceRequestFailedRef.current = true;
        setVoiceState("error");
      }
    } else if (event.event_type === "task_cancelled") {
      appendTerminalMessage(event.task_id, "system", "Task cancelled.");
      setPendingApproval(null);
    }
  }, [appendTerminalMessage, speakAssistantReply]);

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
      setResultKind(null);
      setNotification("Task completed.");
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

    const localAction = resolveLocalScreenAction(trimmed);
    if (localAction && (!['new-conversation', 'find-conversation'].includes(localAction.kind) || canSwitchThread)) {
      setErrorMsg(null);
      setNotification(null);
      setInput("");
      setView("dashboard");
      const requestId = createRequestId();
      let reply = "";

      if (localAction.kind === "dashboard") {
        handleMiniModeToggle(false);
        setSettingsOpen(false);
        setView("dashboard");
        reply = "Dashboard is open.";
      } else if (localAction.kind === "home") {
        handleMiniModeToggle(false);
        setSettingsOpen(false);
        setView("home");
        reply = "Home is open.";
      } else if (localAction.kind === "settings") {
        handleMiniModeToggle(false);
        openSettings();
        reply = "Settings are open.";
      } else if (localAction.kind === "new-conversation") {
        switchThread(newConversationId(), [], false);
        reply = "A new conversation is ready.";
      } else {
        const needle = localAction.query.toLocaleLowerCase();
        const matches = history.filter((thread) => thread.messages.some((entry) =>
          entry.content.toLocaleLowerCase().includes(needle)));
        if (matches.length === 1) {
          switchThread(matches[0].id, matches[0].messages, false);
          reply = `Opened the saved conversation that mentions “${localAction.query}”.`;
        } else if (matches.length > 1) {
          handleMiniModeToggle(false);
          reply = `I found ${matches.length} saved conversations that mention “${localAction.query}”. Open the full interface and choose one from Chat history.`;
        } else {
          reply = `I couldn’t find a saved conversation that mentions “${localAction.query}”.`;
        }
      }

      const now = new Date().toISOString();
      setMessages((previous) => [...previous,
        { id: requestId, role: "user", content: trimmed, createdAt: now },
        { id: `${requestId}-screen-action`, role: "assistant", content: reply, createdAt: new Date().toISOString() },
      ]);
      setStatus("completed");
      setResultKind(null);
      setCurrentStep(reply);
      setNotification(reply);
      if (source === "voice") speakAssistantReply(requestId, reply, true);
      return;
    }

    setErrorMsg(null);
    setNotification(null);
    setInput("");
    if (view !== "voice") setView("dashboard");
    setStatus("planning");
    setResultKind(null);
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
      if (mode === "v2" && !privateChat && !restoredThreads.current.has(conversationId)) {
        const context = messages
          .filter((entry) => entry.role === "user" || entry.role === "assistant")
          .slice(-12)
          .map((entry) => ({ role: entry.role, content: entry.content.slice(0, 2000) }));
        if (context.length) {
          const restored = await fetch("http://127.0.0.1:8000/api/voice/restore-context", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ conversation_id: conversationId, messages: context }),
          });
          if (!restored.ok) throw new Error("Saved conversation context could not be restored.");
        }
        restoredThreads.current.add(conversationId);
      }
      if (mode === "v2") {
        const receipt = await apiClient.submitTask({
          request_id: requestId,
          message: trimmed,
          conversation_id: conversationId,
          source,
        });
        runtimeSessionRef.current = receipt.runtime_session_id;
        activeTaskRef.current = receipt.task_id;
        if (source === "voice") voiceTaskIdsRef.current.add(receipt.task_id);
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
          ? "Result is shown in the conversation."
          : response.requires_approval
            ? "Waiting for an explicit user decision."
            : response.reply);
        setMessages((previous) => [...previous, {
          id: `${response.task_id}-assistant-result`,
          role: "assistant",
          content: response.reply,
          createdAt: new Date().toISOString(),
        }]);
        if (source === "voice") {
          voiceTaskIdsRef.current.add(response.task_id);
          speakAssistantReply(response.task_id, response.reply);
        } else {
          speakAssistantReply(response.task_id, response.reply);
        }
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
      if (source === "voice") {
        voiceRequestFailedRef.current = true;
        setVoiceState("error");
      }
      setErrorMsg(error instanceof Error ? error.message : "Failed to reach the local agent API.");
    } finally {
      setIsSubmitting(false);
    }
  }

  async function handleSend(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await submitRequest(input.trim(), "main_chat");
  }

  function resolveLocalScreenAction(message: string):
    | { kind: "dashboard" }
    | { kind: "home" }
    | { kind: "settings" }
    | { kind: "new-conversation" }
    | { kind: "find-conversation"; query: string }
    | null {
    const command = message.trim().replace(/[.!?]+$/, "").toLocaleLowerCase();
    if (/^(?:please )?(?:open|show|go to|switch to)(?: the)? dashboard(?: view)?$/.test(command)) return { kind: "dashboard" };
    if (/^(?:please )?(?:open|show|go to|switch to)(?: the)? home(?: page)?$/.test(command)) return { kind: "home" };
    if (/^(?:please )?(?:open|show)(?: the)? settings(?: panel)?$/.test(command)) return { kind: "settings" };
    if (/^(?:please )?(?:start|create|open)(?: a)? new (?:chat|conversation)$/.test(command)) return { kind: "new-conversation" };
    const find = command.match(/^(?:find|search) (?:a )?conversation (?:about|mentioning|containing) (.+)$/);
    if (find?.[1]?.trim()) return { kind: "find-conversation", query: find[1].trim() };
    const historySearch = command.match(/^search chat history for (.+)$/);
    if (historySearch?.[1]?.trim()) return { kind: "find-conversation", query: historySearch[1].trim() };
    return null;
  }

  function handleVoiceToggle() {
    if (voiceState === "listening") {
      if (localCaptureRef.current) {
        if (localCaptureRef.current.recorder.state !== "inactive") localCaptureRef.current.recorder.stop();
        setVoiceState("processing");
        return;
      }
      recognitionRef.current?.stop();
      setVoiceState("processing");
      return;
    }
    if (voiceState === "speaking") {
      playbackGeneration.current++;
      if (playbackRef.current) {
        playbackRef.current.pause();
        URL.revokeObjectURL(playbackRef.current.src);
        playbackRef.current = null;
      }
      if ("speechSynthesis" in window) window.speechSynthesis.cancel();
      setVoiceState("idle");
      return;
    }
    if (desktopBridge()?.setMiniMode && typeof navigator.mediaDevices?.getUserMedia === "function" && typeof MediaRecorder !== "undefined") {
      void startLocalCapture();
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
      rec.interimResults = true;
      rec.maxAlternatives = 1;
      voiceCancelledRef.current = false;
      voiceFailedRef.current = false;
      voiceFinalTranscriptRef.current = "";
      lastVoiceTranscriptRef.current = "";
      voiceRequestFailedRef.current = false;
      setLiveTranscript("");
      setErrorMsg(null);
      setVoiceState("listening");
      rec.onresult = (event) => {
        if (recognitionRef.current !== rec) return;
        const results = Array.from(event.results ?? []);
        const final = results.filter((result) => result.isFinal)
          .map((result) => result[0]?.transcript?.trim() ?? "").filter(Boolean).join(" ");
        const interim = results.filter((result) => !result.isFinal)
          .map((result) => result[0]?.transcript?.trim() ?? "").filter(Boolean).join(" ");
        voiceFinalTranscriptRef.current = final;
        setLiveTranscript([final, interim].filter(Boolean).join(" "));
      };
      rec.onerror = (event) => {
        if (recognitionRef.current !== rec) return;
        voiceFailedRef.current = true;
        setVoiceState("error");
        const reason = event.error || "microphone_unavailable";
        setErrorMsg(reason === "not-allowed" || reason === "service-not-allowed"
          ? "Microphone permission was denied. Allow microphone access for DevMate, then retry."
          : `Voice input failed: ${reason}`);
      };
      rec.onend = () => {
        if (recognitionRef.current !== rec) return;
        recognitionRef.current = null;
        if (voiceCancelledRef.current) {
          setLiveTranscript("");
          setVoiceState("idle");
          return;
        }
        if (voiceFailedRef.current) return;
        const transcript = voiceFinalTranscriptRef.current.trim();
        if (!transcript) {
          setVoiceState("error");
          setErrorMsg("No speech was recognized. Try again or type your request.");
          return;
        }
        setLiveTranscript(transcript);
        lastVoiceTranscriptRef.current = transcript;
        setVoiceState("processing");
        void submitRequest(transcript, "voice").finally(() => {
          setVoiceState((current) => current === "speaking" || current === "error" ? current : "idle");
          setLiveTranscript("");
        });
      };
      rec.start();
    } catch {
      setVoiceState("error");
      setErrorMsg("Could not start microphone voice capture.");
    }
  }

  async function startLocalCapture() {
    setErrorMsg(null);
    setVoiceState("processing");
    let stream: MediaStream | undefined;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream);
      const capture = { recorder, stream };
      localCaptureRef.current = capture;
      const chunks: Blob[] = [];
      let previewPending = false;
      const audioContext = new AudioContext();
      const analyser = audioContext.createAnalyser();
      audioContext.createMediaStreamSource(stream).connect(analyser);
      const samples = new Float32Array(analyser.fftSize);
      let heardSpeech = false;
      let lastSpeech = Date.now();
      const silenceCheck = window.setInterval(() => {
        analyser.getFloatTimeDomainData(samples);
        const volume = Math.max(...samples.map((sample) => Math.abs(sample)));
        if (volume > 0.015) {
          heardSpeech = true;
          lastSpeech = Date.now();
        } else if (heardSpeech && Date.now() - lastSpeech > 850 && recorder.state === "recording") {
          recorder.stop();
        }
      }, 100);
      recorder.ondataavailable = (event) => {
        if (event.data.size) chunks.push(event.data);
        if (recorder.state !== "recording" || previewPending || localCaptureRef.current !== capture) return;
        previewPending = true;
        void fetch("http://127.0.0.1:8000/api/voice/transcribe", {
          method: "POST",
          headers: { "Content-Type": recorder.mimeType || "audio/webm" },
          body: new Blob(chunks, { type: recorder.mimeType || "audio/webm" }),
        }).then(async (response) => {
          if (!response.ok) return;
          const result = await response.json() as { text: string };
          if (localCaptureRef.current === capture && recorder.state === "recording") setLiveTranscript(result.text);
        }).catch(() => {}).finally(() => { previewPending = false; });
      };
      const timeout = window.setTimeout(() => {
        if (recorder.state === "recording") recorder.stop();
      }, 30000);
      recorder.onstop = async () => {
        window.clearTimeout(timeout);
        window.clearInterval(silenceCheck);
        void audioContext.close();
        capture.stream.getTracks().forEach((track) => track.stop());
        if (localCaptureRef.current !== capture) return;
        localCaptureRef.current = null;
        if (!heardSpeech && continuousVoiceRef.current) {
          startCaptureRef.current();
          return;
        }
        if (heardSpeech && continuousVoiceRef.current) playTurnCue(false);
        setVoiceState("processing");
        try {
          const response = await fetch("http://127.0.0.1:8000/api/voice/transcribe", {
            method: "POST",
            headers: { "Content-Type": recorder.mimeType || "audio/webm" },
            body: new Blob(chunks, { type: recorder.mimeType || "audio/webm" }),
          });
          if (!response.ok) throw new Error("Local transcription failed. Check the backend speech model and try again.");
          const data = await response.json() as { text: string };
          const transcript = data.text.trim();
          if (!transcript) throw new Error("No speech was recognized. Try again.");
          setLiveTranscript(transcript);
          lastVoiceTranscriptRef.current = transcript;
          await submitRequest(transcript, "voice");
          setVoiceState((current) => current === "speaking" || current === "error" ? current : "idle");
          setLiveTranscript("");
        } catch (error) {
          setVoiceState("error");
          setErrorMsg(error instanceof Error ? error.message : "Local transcription failed.");
        }
      };
      if (continuousVoiceRef.current) {
        playTurnCue(true);
        await new Promise((resolve) => window.setTimeout(resolve, 180));
      }
      recorder.start(2000);
      voiceRequestFailedRef.current = false;
      lastVoiceTranscriptRef.current = "";
      setLiveTranscript("");
      setVoiceState("listening");
    } catch (error) {
      stream?.getTracks().forEach((track) => track.stop());
      setVoiceState("error");
      setErrorMsg(error instanceof DOMException && error.name === "NotAllowedError"
        ? "Microphone permission was denied. Allow microphone access for DevMate, then retry."
        : "Could not open the microphone. Check the input device and retry.");
    }
  }

  startCaptureRef.current = () => { void startLocalCapture(); };

  function handleVoiceCancel() {
    if (voiceState !== "listening") return;
    const capture = localCaptureRef.current;
    if (capture) {
      localCaptureRef.current = null;
      if (capture.recorder.state !== "inactive") capture.recorder.stop();
      capture.stream.getTracks().forEach((track) => track.stop());
      setLiveTranscript("");
      setVoiceState("idle");
      return;
    }
    voiceCancelledRef.current = true;
    try {
      const capture = recognitionRef.current;
      recognitionRef.current = null;
      if (capture?.abort) capture.abort();
      else capture?.stop();
    } finally {
      setLiveTranscript("");
      setVoiceState("idle");
    }
  }

  function handleVoiceRetry() {
    if (lastVoiceTranscriptRef.current && voiceRequestFailedRef.current) {
      const transcript = lastVoiceTranscriptRef.current;
      voiceRequestFailedRef.current = false;
      setErrorMsg(null);
      setVoiceState("processing");
      void submitRequest(transcript, "voice").finally(() => {
        setVoiceState((current) => current === "speaking" || current === "error" ? current : "idle");
      });
      return;
    }
    setErrorMsg(null);
    setLiveTranscript("");
    setVoiceState("idle");
    handleVoiceToggle();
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
    const bridge = desktopBridge();
    void bridge?.setMiniMode?.(enabled);
    if (enabled) void bridge?.setMiniCollapsed?.(false);
  }

  function handleMiniCollapseToggle() {
    const collapsed = !miniCollapsed;
    setMiniCollapsed(collapsed);
    void desktopBridge()?.setMiniCollapsed?.(collapsed);
  }

  function startNewConversation() {
    if (!canSwitchThread) {
      setNotification("Finish or cancel the current task before starting a new conversation.");
      return;
    }
    switchThread(newConversationId(), [], false);
    setView("dashboard");
    setNotification("A new conversation is ready.");
  }

  function endVoiceCall() {
    continuousVoiceRef.current = false;
    setContinuousVoice(false);
    setCallStarted(null);
    setCallSeconds(0);
    if (voiceState === "listening") handleVoiceCancel();
    if (voiceState === "speaking") handleVoiceToggle();
  }

  function startVoiceCall() {
    continuousVoiceRef.current = true;
    setContinuousVoice(true);
    setCallStarted(Date.now());
    setCallSeconds(0);
    void startLocalCapture();
  }

  const voiceBarStatus = errorMsg || status === "failed"
    ? "Error"
    : voiceState === "listening"
      ? "Listening"
      : status === "awaiting_approval"
        ? "Needs approval"
        : voiceState === "processing" || isSubmitting || status === "planning" || status === "executing"
          ? "Processing"
          : voiceState === "speaking"
            ? "Speaking"
            : "Ready";

  return (
    <div className={`app-root${miniMode ? " app-root--mini" : ""}`}>
      {desktopBridge()?.windowControl && (
        <header className="desktop-titlebar">
          <div className="desktop-titlebar-brand"><span aria-hidden="true">D</span> DevMate</div>
          <div className="desktop-window-actions">
            {!miniMode && <button type="button" aria-label="LLM provider settings" onClick={() => setProviderSettingsOpen(true)}>⚙</button>}
            <button type="button" aria-label="Minimize window" onClick={() => void desktopBridge()?.windowControl?.("minimize")}>−</button>
            {!miniMode && <button type="button" aria-label="Maximize or restore window" onClick={() => void desktopBridge()?.windowControl?.("maximize")}>□</button>}
            <button type="button" className="desktop-close" aria-label="Close window" onClick={() => void desktopBridge()?.windowControl?.("close")}>×</button>
          </div>
        </header>
      )}
      {providerSettingsOpen && <ProviderSettings onClose={() => setProviderSettingsOpen(false)} />}
      {miniMode ? (
        <section className={`voice-bar-shell${miniCollapsed ? " is-collapsed" : ""}`} aria-label="DevMate voice assistant">
          <div className="voice-bar-header">
            <div className="voice-bar-brand"><span className="voice-bar-mark" aria-hidden="true">D</span><span>DEVMATE</span></div>
            <span className={`voice-bar-state voice-bar-state--${voiceBarStatus.toLowerCase().replaceAll(" ", "-")}`} role="status" aria-live="polite">
              <span className="voice-bar-state-dot" aria-hidden="true" />{voiceBarStatus}
            </span>
            {voiceState === "listening" ? (
              <>
                <TerminalButton variant="quiet" aria-label="Stop listening and send transcript" onClick={handleVoiceToggle}>Stop</TerminalButton>
                <TerminalButton variant="quiet" aria-label="Cancel voice capture" onClick={handleVoiceCancel}>Cancel</TerminalButton>
              </>
            ) : voiceState === "error" || errorMsg ? (
              <TerminalButton variant="quiet" aria-label="Retry voice input" onClick={handleVoiceRetry}>Retry</TerminalButton>
            ) : voiceState === "speaking" ? (
              <TerminalButton variant="quiet" aria-label="Stop speaking" onClick={handleVoiceToggle}>Stop voice</TerminalButton>
            ) : canCancel ? (
              <TerminalButton variant="quiet" aria-label="Cancel current task" onClick={handleCancel} disabled={isCancelling}>Cancel task</TerminalButton>
            ) : (
              <TerminalButton variant="primary" aria-label="Listen" onClick={handleVoiceToggle} disabled={isSubmitting}>Listen</TerminalButton>
            )}
            <button className="voice-bar-icon-button" type="button" aria-label={miniCollapsed ? "Expand conversation" : "Collapse conversation"} onClick={handleMiniCollapseToggle}>
              {miniCollapsed ? "＋" : "−"}
            </button>
            <button className="voice-bar-icon-button" type="button" aria-label="Open full DevMate interface" onClick={() => handleMiniModeToggle(false)}>↗</button>
          </div>

          <div className="voice-bar-live" aria-live="polite" aria-atomic="true">
            {liveTranscript
              ? <><span className="voice-bar-speaker voice-bar-speaker--you">You</span><span>{liveTranscript}</span></>
              : currentStep && (voiceBarStatus === "Processing" || voiceBarStatus === "Needs approval")
                ? <><span className="voice-bar-speaker voice-bar-speaker--action">Now</span><span>{currentStep}</span></>
                : <span className="voice-bar-hint">{notification || "Speak, or type a request to DevMate."}</span>}
          </div>

          {errorMsg && <div role="alert" className="voice-bar-error">{errorMsg}</div>}
          {pendingApproval && (
            <div className="voice-bar-approval" role="group" aria-label="Action approval">
              <span>{pendingApproval.summary}</span>
              <TerminalButton onClick={() => handleDecision(true)} disabled={approvalBusy || isCancelling}>Approve</TerminalButton>
              <TerminalButton variant="danger" onClick={() => handleDecision(false)} disabled={approvalBusy || isCancelling}>Deny</TerminalButton>
            </div>
          )}

          {!miniCollapsed && (
            <>
              <div className="voice-bar-conversation" aria-label="Recent conversation">
                {messages.slice(-4).map((message) => (
                  <div key={message.id} className={`chat-entry chat-entry--${message.role}`}>
                    <span className="chat-entry-label">{message.role === "user" ? "you" : message.role === "assistant" ? petProfile.name : "status"}</span>
                    <span className="chat-entry-content">{message.content}</span>
                  </div>
                ))}
                {!messages.length && <p className="voice-bar-empty">Your conversation will appear here.</p>}
              </div>
              <form onSubmit={handleSend} className="voice-bar-composer" aria-label="Listen or type a request">
                <input ref={inputRef} value={input} onChange={(event) => setInput(event.target.value)}
                  placeholder="Listen or type a request…" aria-label="Listen or type a request for DevMate"
                  className="terminal-input" disabled={isSubmitting} />
                <TerminalButton type="button" variant="quiet" aria-label="Start a new conversation" onClick={startNewConversation} disabled={!canSwitchThread}>New chat</TerminalButton>
                <TerminalButton type="submit" aria-label="Send typed request" disabled={!input.trim() || isSubmitting}>{isSubmitting ? "Sending…" : "Send"}</TerminalButton>
              </form>
            </>
          )}
        </section>
      ) : (
      <TerminalWindow
        currentPage={view}
        connectionTone={connectionTone}
        connectionLabel={connectionLabel}
        onNavigate={setView}
        sidebar={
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
              if (desktopBridge()?.setMiniMode) {
                queueArchive(() => fetch(`http://127.0.0.1:8000/api/chats/${encodeURIComponent(id)}`, { method: "DELETE" }));
              }
              if (id === conversationId) switchThread(newConversationId(), [], false);
            }}
          />
        }
      >
        {view === "home" ? (
          <HomePage
            health={health}
            connected={apiConnected}
            status={status}
            activeTaskId={activeTaskId}
            pendingApproval={Boolean(pendingApproval)}
            assistantUpdate={notification}
            onOpenDashboard={() => setView("dashboard")}
            onStartConversation={startConversation}
            onOpenSettings={openSettings}
          />
        ) : view === "voice" ? (
          <section className="voice-workspace" aria-label="Voice conversation">
            <header>
              <div><p className="voice-workspace-kicker">DEVMATE / VOICE</p><h1>Voice conversation</h1></div>
              <span className="voice-bar-state" role="status">{voiceBarStatus}</span>
              <time aria-label="Voice chat duration">{String(Math.floor(callSeconds / 60)).padStart(2, "0")}:{String(callSeconds % 60).padStart(2, "0")}</time>
              <button className="voice-bar-icon-button" aria-label="Toggle model activity" aria-expanded={activityOpen}
                onClick={() => setActivityOpen(!activityOpen)}>ⓘ</button>
            </header>
            {activityOpen && (
              <aside className="voice-activity" aria-label="Model activity">
                <strong>Model activity</strong>
                <p>Local Ollama · {voiceBarStatus}</p>
                <p>{currentStep || "Waiting for your next turn."}</p>
                <p>Conversation history is saved on this device with regular chats.</p>
              </aside>
            )}
            <div className="voice-workspace-transcript" aria-live="polite">
              {!messages.length && !liveTranscript && <p>Start listening to begin a conversation.</p>}
              {messages.map((message) => (
                <div key={message.id} className={`chat-entry chat-entry--${message.role}`}>
                  <span className="chat-entry-label">{message.role === "user" ? "You" : message.role === "assistant" ? petProfile.name : "Status"}</span>
                  <span className="chat-entry-content">{message.role === "assistant"
                    ? message.content.replace(/^\s*#{1,6}\s+/gm, "").replace(/[*\x60]/g, "")
                    : message.content}</span>
                </div>
              ))}
              {voiceState === "listening" && <p>You · {liveTranscript || "Listening for speech…"}</p>}
              {currentStep && <p role="status">{currentStep}</p>}
              {errorMsg && <p role="alert">{errorMsg}</p>}
            </div>
            <form className="workspace-composer" onSubmit={handleSend}>
              <input ref={inputRef} value={input} onChange={(event) => setInput(event.target.value)}
                placeholder="Message DevMate…" aria-label="Message DevMate" disabled={isSubmitting} />
              <TerminalButton type="submit" disabled={!input.trim() || isSubmitting}>Send</TerminalButton>
            </form>
            <footer>
              {continuousVoice
                ? <TerminalButton variant="danger" onClick={endVoiceCall}>End voice chat</TerminalButton>
                : <TerminalButton onClick={startVoiceCall} disabled={isSubmitting}>Start voice chat</TerminalButton>}
              {voiceState === "error" && <TerminalButton variant="quiet" onClick={handleVoiceRetry}>Retry</TerminalButton>}
              <TerminalButton variant="quiet" onClick={startNewConversation} disabled={!canSwitchThread}>New chat</TerminalButton>
              {pendingApproval && <TerminalButton onClick={() => setView("dashboard")}>Review approval</TerminalButton>}
              <TerminalButton variant="quiet" onClick={() => setView("dashboard")}>Open Dashboard</TerminalButton>
            </footer>
          </section>
        ) : (
          <>
          <Dashboard
            input={input}
            inputRef={inputRef}
            messages={messages}
            status={status}
            activeTaskId={activeTaskId}
            currentStep={currentStep}
            resultKind={resultKind}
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
            liveTranscript={liveTranscript}
            speakReplies={speakReplies}
            onInput={setInput}
            onSend={handleSend}
            onVoiceToggle={handleVoiceToggle}
            onCancelVoice={handleVoiceCancel}
            onRetryVoice={handleVoiceRetry}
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
  resultKind: TaskResultKindV2 | null;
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
  liveTranscript: string;
  speakReplies: boolean;
  onInput: (value: string) => void;
  onSend: (event: React.FormEvent<HTMLFormElement>) => void;
  onVoiceToggle: () => void;
  onCancelVoice: () => void;
  onRetryVoice: () => void;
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
    input, inputRef, messages, status, activeTaskId, currentStep, activeRevision, resultKind,
    pendingApproval, lastEvent, errorMsg, apiConnected, v2Connection, notification,
    isSubmitting, isCancelling, approvalBusy, canCancel, petProfile, settingsOpen,
    apiMode, voiceState, liveTranscript, speakReplies, onInput, onSend, onVoiceToggle, onCancelVoice, onRetryVoice, onToggleSpeakReplies,
    onMiniMode, onCancel, onDecision, onDismiss, onToggleSettings, onCloseSettings, onSavePet,
  } = props;
  const connectionTone: ConnectionTone = apiConnected === true ? "online" : apiConnected === false ? "offline" : "unknown";
  const lifecycle: Array<{ status: TaskStatus; label: string }> = [
    { status: "planning", label: "Accepted" },
    { status: "executing", label: "Executing" },
    { status: "awaiting_approval", label: "Approval" },
    { status: "completed", label: status === "completed" && resultKind === "verified_tool" ? "Verified" : "Completed" },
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
              {formatStatus(status, resultKind)}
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

        {voiceState === "listening" && (
          <div className="voice-transcript-progress" role="status" aria-live="polite" aria-atomic="true">
            <span>You</span><p>{liveTranscript || "Listening… speak when ready."}</p>
          </div>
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
              aria-label={voiceState === "listening" ? "Stop listening and send transcript" : voiceState === "speaking" ? "Stop speaking" : "Listen"}
              onClick={onVoiceToggle}
              disabled={isSubmitting}
            >
              {voiceState === "listening" ? "Stop listening" : voiceState === "processing" ? "Processing…" : voiceState === "speaking" ? "Stop speaking" : "Listen"}
            </TerminalButton>
            {voiceState === "listening" && (
              <TerminalButton type="button" variant="quiet" aria-label="Cancel voice capture" onClick={onCancelVoice}>Cancel</TerminalButton>
            )}
            {voiceState === "error" && (
              <TerminalButton type="button" variant="quiet" aria-label="Retry voice input" onClick={onRetryVoice}>Retry</TerminalButton>
            )}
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

function readResultKind(value: unknown): TaskResultKindV2 | null {
  return value === "conversation" || value === "verified_tool" ? value : null;
}

function completionMessage(kind: TaskResultKindV2 | null): string {
  if (kind === "verified_tool") return "Task completed after verification.";
  if (kind === "conversation") return "Response ready.";
  return "Task completed.";
}

function formatStatus(status: TaskStatus, kind: TaskResultKindV2 | null): string {
  const labels: Record<TaskStatus, string> = {
    idle: "IDLE",
    planning: "ACCEPTED / PLANNING",
    executing: "EXECUTING",
    awaiting_approval: "AWAITING APPROVAL",
    cancelled: "CANCELLED",
    completed: kind === "verified_tool" ? "COMPLETED · VERIFIED"
      : kind === "conversation" ? "RESPONSE READY" : "COMPLETED",
    failed: "FAILED",
  };
  return labels[status];
}
