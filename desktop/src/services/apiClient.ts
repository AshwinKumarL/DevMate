import type {
  AgentConfirmRequest,
  AgentConfirmResponse,
  AgentEvent,
  AgentHistoryResponse,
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

  getHistory: (conversationId?: string): Promise<AgentHistoryResponse> => {
    const query = conversationId ? `?conversation_id=${encodeURIComponent(conversationId)}` : "";
    return requestJson<AgentHistoryResponse>(`/agent/history${query}`);
  },

  subscribeEvents: (onEvent: (event: AgentEvent) => void): (() => void) => {
    const socket = new WebSocket(WS_URL);
    socket.onmessage = (msg) => {
      try {
        onEvent(JSON.parse(msg.data) as AgentEvent);
      } catch {
        // Ignore malformed event payloads
      }
    };
    return () => socket.close();
  },
};
