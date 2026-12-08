import type {
  AgentCancelRequest,
  AgentCancelResponse,
  AgentConfirmRequest,
  AgentConfirmResponse,
  AgentEvent,
  AgentMessageRequest,
  AgentMessageResponse,
  AgentStatusResponse,
  HealthResponse,
} from "@shared/contracts/api_types";

const BASE_URL = "http://127.0.0.1:8000/api";
const WS_URL = "ws://127.0.0.1:8000/api/agent/events";

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE_URL}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!response.ok) {
    throw new Error(`API error ${response.status}: ${await response.text()}`);
  }
  return (await response.json()) as T;
}

export function createRequestId(): string {
  return typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : `req-${Date.now()}`;
}

export const apiClient = {
  health: (): Promise<HealthResponse> => requestJson<HealthResponse>("/health"),

  sendMessage: (payload: AgentMessageRequest): Promise<AgentMessageResponse> =>
    requestJson<AgentMessageResponse>("/agent/message", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getStatus: (): Promise<AgentStatusResponse> =>
    requestJson<AgentStatusResponse>("/agent/status"),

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

  subscribeEvents: (onEvent: (event: AgentEvent) => void): (() => void) => {
    const socket = new WebSocket(WS_URL);
    socket.onmessage = (msg) => {
      try {
        onEvent(JSON.parse(msg.data) as AgentEvent);
      } catch {
        // Ignore malformed event payloads
      }
    };
    socket.onerror = () => {
      // Backend may be offline; health() banner handles offline state.
    };
    return () => {
      if (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING) {
        socket.close();
      }
    };
  },
};
