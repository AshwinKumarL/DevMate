import type {
  AgentCancelRequest,
  AgentCancelResponse,
  AgentConfirmRequest,
  AgentConfirmResponse,
  AgentEvent,
  AgentMessageRequest,
  AgentMessageResponse,
  AgentStatusResponse,
  ApprovalDecisionV2,
  CancelResponseV2,
  HealthResponse,
  RuntimeErrorV2,
  TaskAcceptanceV2,
  TaskEventV2,
  TaskSnapshotV2,
  TaskSubmitV2,
  WsTicketRequestV2,
  WsTicketResponseV2,
} from "@shared/contracts/api_types";

const BASE_URL = "http://127.0.0.1:8000/api";
const V1_WS_URL = "ws://127.0.0.1:8000/api/agent/events";
const V2_WS_URL = "ws://127.0.0.1:8000/api/v2/agent/events";

export class ApiClientError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code?: string,
  ) {
    super(message);
    this.name = "ApiClientError";
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${BASE_URL}${path}`, {
      headers: { "Content-Type": "application/json" },
      ...init,
    });
  } catch (error) {
    throw new ApiClientError(
      error instanceof Error ? error.message : "The local agent is unreachable.",
      0,
      "connection_error",
    );
  }
  if (!response.ok) {
    const text = await response.text();
    let message = text || `API error ${response.status}`;
    let code: string | undefined;
    try {
      const detail = JSON.parse(text) as RuntimeErrorV2 | { detail?: unknown };
      if ("code" in detail) {
        message = detail.message;
        code = detail.code;
      } else if (typeof detail.detail === "string") {
        message = detail.detail;
        code = detail.detail;
      }
    } catch {
      // Keep the server's plain-text error for compatible v1 and mock APIs.
    }
    throw new ApiClientError(message, response.status, code);
  }
  return (await response.json()) as T;
}

export function createRequestId(): string {
  return typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : `req-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

export type V2ConnectionState = "connecting" | "connected" | "reconnecting" | "disconnected" | "restarted";

export interface V2EventStreamCallbacks {
  onEvent: (event: TaskEventV2) => void;
  onSnapshot: (snapshot: TaskSnapshotV2) => void;
  onConnection: (state: V2ConnectionState) => void;
  onRuntimeRestart: (health: HealthResponse) => void;
  onError?: (error: Error) => void;
}

export interface V2EventStream {
  recover: (taskId: string) => Promise<TaskSnapshotV2>;
  close: () => void;
}

export function subscribeV2Events(
  expectedSessionId: string,
  callbacks: V2EventStreamCallbacks,
): V2EventStream {
  let stopped = false;
  let socket: WebSocket | null = null;
  let reconnectTimer: ReturnType<typeof setTimeout> | undefined;
  let retry = 0;
  let recovering = false;
  let activeTaskId: string | null = null;
  const lastRevision = new Map<string, number>();
  const buffered = new Map<string, TaskEventV2[]>();

  const reportError = (error: unknown) => {
    callbacks.onError?.(error instanceof Error ? error : new Error(String(error)));
  };

  const deliver = (event: TaskEventV2) => {
    const revision = lastRevision.get(event.task_id) ?? -1;
    if (event.revision <= revision) return;
    lastRevision.set(event.task_id, event.revision);
    callbacks.onEvent(event);
  };

  const bufferEvent = (event: TaskEventV2) => {
    const queue = buffered.get(event.task_id) ?? [];
    queue.push(event);
    if (queue.length > 128) queue.splice(0, queue.length - 128);
    buffered.set(event.task_id, queue);
  };

  const recover = async (taskId: string): Promise<TaskSnapshotV2> => {
    activeTaskId = taskId;
    recovering = true;
    try {
      const snapshot = await requestJson<TaskSnapshotV2>(`/v2/agent/tasks/${encodeURIComponent(taskId)}`);
      if (snapshot.runtime_session_id !== expectedSessionId) {
        throw new ApiClientError("The local agent restarted; this task belongs to an earlier session.", 409, "runtime_restarted");
      }
      lastRevision.set(taskId, snapshot.revision);
      callbacks.onSnapshot(snapshot);
      const pending = buffered.get(taskId) ?? [];
      buffered.delete(taskId);
      pending
        .filter((event) => event.runtime_session_id === expectedSessionId && event.revision > snapshot.revision)
        .sort((left, right) => left.revision - right.revision)
        .forEach(deliver);
      return snapshot;
    } finally {
      recovering = false;
    }
  };

  const connect = async () => {
    if (stopped) return;
    callbacks.onConnection(retry === 0 ? "connecting" : "reconnecting");
    try {
      const health = await requestJson<HealthResponse>("/health");
      if (health.runtime_session_id !== expectedSessionId) {
        callbacks.onRuntimeRestart(health);
        callbacks.onConnection("restarted");
        close();
        return;
      }
      const ticket = await requestJson<WsTicketResponseV2>("/v2/auth/ws-ticket", {
        method: "POST",
        body: JSON.stringify({} satisfies WsTicketRequestV2),
      });
      if (ticket.runtime_session_id !== expectedSessionId) {
        callbacks.onRuntimeRestart(health);
        callbacks.onConnection("restarted");
        close();
        return;
      }
      socket = new WebSocket(`${V2_WS_URL}?ticket=${encodeURIComponent(ticket.ticket)}`);
      socket.onopen = () => {
        retry = 0;
        callbacks.onConnection("connected");
        if (activeTaskId) void recover(activeTaskId).catch(reportError);
      };
      socket.onmessage = (message) => {
        try {
          const event = JSON.parse(message.data) as TaskEventV2;
          if (event.schema_version !== "2.0" || event.runtime_session_id !== expectedSessionId) return;
          if (recovering || event.task_id !== activeTaskId) bufferEvent(event);
          else deliver(event);
        } catch (error) {
          reportError(error);
        }
      };
      socket.onerror = () => callbacks.onConnection("reconnecting");
      socket.onclose = () => {
        socket = null;
        if (stopped) return;
        callbacks.onConnection("reconnecting");
        const delay = Math.min(1000 * 2 ** Math.min(retry, 4), 15000);
        retry += 1;
        reconnectTimer = setTimeout(() => void connect(), delay);
      };
    } catch (error) {
      reportError(error);
      if (stopped) return;
      callbacks.onConnection("reconnecting");
      const delay = Math.min(1000 * 2 ** Math.min(retry, 4), 15000);
      retry += 1;
      reconnectTimer = setTimeout(() => void connect(), delay);
    }
  };

  const close = () => {
    stopped = true;
    if (reconnectTimer) clearTimeout(reconnectTimer);
    socket?.close();
    socket = null;
    callbacks.onConnection("disconnected");
  };

  void connect();
  return { recover, close };
}

export const apiClient = {
  health: (): Promise<HealthResponse> => requestJson<HealthResponse>("/health"),

  sendMessage: (payload: AgentMessageRequest): Promise<AgentMessageResponse> =>
    requestJson<AgentMessageResponse>("/agent/message", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getStatus: (): Promise<AgentStatusResponse> => requestJson<AgentStatusResponse>("/agent/status"),

  confirm: (payload: AgentConfirmRequest): Promise<AgentConfirmResponse> =>
    requestJson<AgentConfirmResponse>("/agent/confirm", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  cancel: (payload: AgentCancelRequest): Promise<AgentCancelResponse> =>
    requestJson<AgentCancelResponse>("/agent/cancel", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  submitTask: (payload: TaskSubmitV2): Promise<TaskAcceptanceV2> =>
    requestJson<TaskAcceptanceV2>("/v2/agent/tasks", {
      method: "POST",
      body: JSON.stringify({ ...payload, schema_version: "2.0" }),
    }),

  getTaskSnapshot: (taskId: string): Promise<TaskSnapshotV2> =>
    requestJson<TaskSnapshotV2>(`/v2/agent/tasks/${encodeURIComponent(taskId)}`),

  cancelTask: (taskId: string): Promise<CancelResponseV2> =>
    requestJson<CancelResponseV2>(`/v2/agent/tasks/${encodeURIComponent(taskId)}/cancel`, {
      method: "POST",
      body: JSON.stringify({}),
    }),

  decideApproval: (taskId: string, approvalId: string, payload: ApprovalDecisionV2): Promise<TaskSnapshotV2> =>
    requestJson<TaskSnapshotV2>(
      `/v2/agent/tasks/${encodeURIComponent(taskId)}/approvals/${encodeURIComponent(approvalId)}/decision`,
      { method: "POST", body: JSON.stringify(payload) },
    ),

  subscribeV2Events,

  subscribeEvents: (onEvent: (event: AgentEvent) => void): (() => void) => {
    const socket = new WebSocket(V1_WS_URL);
    socket.onmessage = (msg) => {
      try {
        onEvent(JSON.parse(msg.data) as AgentEvent);
      } catch {
        // Ignore malformed events from the legacy v1 contract.
      }
    };
    socket.onerror = () => {
      // The health banner reports an unavailable local API.
    };
    return () => {
      if (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING) {
        socket.close();
      }
    };
  },
};
