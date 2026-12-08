import { afterEach, describe, expect, it, vi } from "vitest";
import type {
  CancelResponseV2,
  HealthResponse,
  TaskAcceptanceV2,
  TaskEventV2,
  TaskSnapshotV2,
  WsTicketResponseV2,
} from "@shared/contracts/api_types";
import { apiClient, createRequestId } from "./apiClient";

const health: HealthResponse = {
  status: "ok", service: "devmate-local-agent", version: "0.1.0", runtime_session_id: "session-a",
};
const accepted: TaskAcceptanceV2 = {
  schema_version: "2.0", runtime_session_id: "session-a", request_id: "req-1", task_id: "task-1",
  conversation_id: "default", status: "planning", revision: 0,
};
const snapshot: TaskSnapshotV2 = {
  schema_version: "2.0", runtime_session_id: "session-a", request_id: "req-1", task_id: "task-1",
  conversation_id: "default", status: "executing", revision: 1, current_step: "Running tool",
};

function jsonResponse<T>(payload: T, ok = true, status = 200) {
  return { ok, status, json: async () => payload, text: async () => JSON.stringify(payload) };
}

class FakeWebSocket {
  static OPEN = 1;
  static CONNECTING = 0;
  readyState = FakeWebSocket.CONNECTING;
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  onerror: (() => void) | null = null;
  onclose: (() => void) | null = null;
  url: string;
  close = vi.fn(() => { this.readyState = 3; });
  constructor(url: string) { this.url = url; FakeWebSocket.instances.push(this); }
  open() { this.readyState = FakeWebSocket.OPEN; this.onopen?.(); }
  sendEvent(event: TaskEventV2) { this.onmessage?.({ data: JSON.stringify(event) }); }
  static instances: FakeWebSocket[] = [];
}

afterEach(() => {
  vi.unstubAllGlobals();
  FakeWebSocket.instances = [];
});

describe("apiClient", () => {
  it("generates non-empty request IDs", () => {
    expect(createRequestId().length).toBeGreaterThan(0);
  });

  it("returns runtime session identity from health", async () => {
    const mockFetch = vi.fn().mockResolvedValue(jsonResponse(health));
    vi.stubGlobal("fetch", mockFetch);
    await expect(apiClient.health()).resolves.toMatchObject({ runtime_session_id: "session-a" });
    expect(mockFetch).toHaveBeenCalledWith("http://127.0.0.1:8000/api/health", expect.any(Object));
  });

  it("submits v2 with canonical schema version and retrieves snapshots", async () => {
    const mockFetch = vi.fn()
      .mockResolvedValueOnce(jsonResponse(accepted))
      .mockResolvedValueOnce(jsonResponse(snapshot));
    vi.stubGlobal("fetch", mockFetch);
    await apiClient.submitTask({ schema_version: "2.0", request_id: "req-1", message: "Python version" });
    await apiClient.getTaskSnapshot("task/1");
    expect(mockFetch.mock.calls[0][0]).toBe("http://127.0.0.1:8000/api/v2/agent/tasks");
    expect(JSON.parse(mockFetch.mock.calls[0][1].body)).toEqual({
      schema_version: "2.0", request_id: "req-1", message: "Python version",
    });
    expect(mockFetch.mock.calls[1][0]).toContain("/v2/agent/tasks/task%2F1");
  });

  it("sends cancellation and revision-bound approval decisions", async () => {
    const cancelled: CancelResponseV2 = {
      schema_version: "2.0", runtime_session_id: "session-a", task_id: "task-1",
      status: "cancelled", revision: 2, message: "Cancelled",
    };
    const mockFetch = vi.fn()
      .mockResolvedValueOnce(jsonResponse(cancelled))
      .mockResolvedValueOnce(jsonResponse(snapshot));
    vi.stubGlobal("fetch", mockFetch);
    await apiClient.cancelTask("task-1");
    await apiClient.decideApproval("task-1", "approval-1", { revision: 3, approved: false });
    expect(JSON.parse(mockFetch.mock.calls[0][1].body)).toEqual({});
    expect(mockFetch.mock.calls[1][0]).toContain("/approvals/approval-1/decision");
    expect(JSON.parse(mockFetch.mock.calls[1][1].body)).toEqual({ revision: 3, approved: false });
  });

  it("surfaces structured API errors", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({
      schema_version: "2.0", code: "task_terminal", message: "Task already completed",
    }, false, 409)));
    await expect(apiClient.cancelTask("task-1")).rejects.toMatchObject({
      status: 409, code: "task_terminal", message: "Task already completed",
    });
  });

  it("uses a short-lived ticket, recovers from a snapshot, and drops stale events", async () => {
    const ticket: WsTicketResponseV2 = {
      schema_version: "2.0", runtime_session_id: "session-a", ticket: "one-use-ticket", expires_at: "2026-12-08T00:00:00Z",
    };
    const mockFetch = vi.fn()
      .mockResolvedValueOnce(jsonResponse(health))
      .mockResolvedValueOnce(jsonResponse(ticket))
      .mockResolvedValueOnce(jsonResponse(snapshot));
    vi.stubGlobal("fetch", mockFetch);
    vi.stubGlobal("WebSocket", FakeWebSocket);
    const onEvent = vi.fn();
    const onSnapshot = vi.fn();
    const stream = apiClient.subscribeV2Events("session-a", {
      onEvent, onSnapshot, onConnection: vi.fn(), onRuntimeRestart: vi.fn(),
    });
    await vi.waitFor(() => expect(FakeWebSocket.instances).toHaveLength(1));
    const socket = FakeWebSocket.instances[0];
    expect(socket.url).toBe("ws://127.0.0.1:8000/api/v2/agent/events?ticket=one-use-ticket");
    expect(socket.url).not.toContain("Bearer");
    socket.open();
    await stream.recover("task-1");
    expect(onSnapshot).toHaveBeenCalledWith(snapshot);
    const event: TaskEventV2 = {
      schema_version: "2.0", runtime_session_id: "session-a", task_id: "task-1", revision: 2,
      event_type: "task_completed", timestamp: "2026-12-08T00:00:00Z", message: "Verified", payload: {},
    };
    socket.sendEvent(event);
    socket.sendEvent({ ...event, revision: 1, message: "stale" });
    expect(onEvent).toHaveBeenCalledTimes(1);
    expect(onEvent).toHaveBeenCalledWith(event);
    stream.close();
  });

  it("detects runtime restart before opening a WebSocket", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({ ...health, runtime_session_id: "session-b" })));
    vi.stubGlobal("WebSocket", FakeWebSocket);
    const onRuntimeRestart = vi.fn();
    const onConnection = vi.fn();
    const stream = apiClient.subscribeV2Events("session-a", {
      onEvent: vi.fn(), onSnapshot: vi.fn(), onConnection, onRuntimeRestart,
    });
    await vi.waitFor(() => expect(onRuntimeRestart).toHaveBeenCalledOnce());
    expect(FakeWebSocket.instances).toHaveLength(0);
    expect(onRuntimeRestart).toHaveBeenCalledWith(expect.objectContaining({ runtime_session_id: "session-b" }));
    stream.close();
  });

  it("reconnects with a newly issued one-use WebSocket ticket", async () => {
    vi.useFakeTimers();
    const firstTicket: WsTicketResponseV2 = {
      schema_version: "2.0", runtime_session_id: "session-a", ticket: "ticket-1", expires_at: "2026-12-08T00:00:00Z",
    };
    const secondTicket: WsTicketResponseV2 = { ...firstTicket, ticket: "ticket-2" };
    const mockFetch = vi.fn()
      .mockResolvedValueOnce(jsonResponse(health))
      .mockResolvedValueOnce(jsonResponse(firstTicket))
      .mockResolvedValueOnce(jsonResponse(health))
      .mockResolvedValueOnce(jsonResponse(secondTicket));
    vi.stubGlobal("fetch", mockFetch);
    vi.stubGlobal("WebSocket", FakeWebSocket);
    const stream = apiClient.subscribeV2Events("session-a", {
      onEvent: vi.fn(), onSnapshot: vi.fn(), onConnection: vi.fn(), onRuntimeRestart: vi.fn(),
    });
    await vi.waitFor(() => expect(FakeWebSocket.instances).toHaveLength(1));
    FakeWebSocket.instances[0].onclose?.();
    await vi.advanceTimersByTimeAsync(1000);
    await Promise.resolve();
    expect(FakeWebSocket.instances).toHaveLength(2);
    expect(FakeWebSocket.instances[0].url).toContain("ticket=ticket-1");
    expect(FakeWebSocket.instances[1].url).toContain("ticket=ticket-2");
    stream.close();
    vi.useRealTimers();
  });

  it("accepts canonical JSON fixtures as the shared TypeScript contract", async () => {
    const [submitJson, snapshotJson, eventJson, approvalJson] = await Promise.all([
      import("../../../shared/contracts/examples/v2-submit.json"),
      import("../../../shared/contracts/examples/v2-snapshot-awaiting-approval.json"),
      import("../../../shared/contracts/examples/v2-event.json"),
      import("../../../shared/contracts/examples/v2-approval-decision.json"),
    ]);
    const submit: import("@shared/contracts/api_types").TaskSubmitV2 = JSON.parse(JSON.stringify(submitJson.default));
    const approvalTask: TaskSnapshotV2 = JSON.parse(JSON.stringify(snapshotJson.default));
    const event: TaskEventV2 = JSON.parse(JSON.stringify(eventJson.default));
    const decision: import("@shared/contracts/api_types").ApprovalDecisionV2 = JSON.parse(JSON.stringify(approvalJson.default));
    expect(submit.request_id).toBe("req-v2-1");
    expect(approvalTask.approval?.approval_id).toBe("approval-example");
    expect(event.runtime_session_id).toBe("session-example");
    expect(decision.approved).toBe(true);
  });
});
