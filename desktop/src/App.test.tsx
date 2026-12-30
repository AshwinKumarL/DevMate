import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { apiClient } from "./services/apiClient";

vi.mock("./services/apiClient", () => ({
  createRequestId: () => "req-test-1",
  apiClient: {
    health: vi.fn(),
    sendMessage: vi.fn(),
    getStatus: vi.fn(),
    submitTask: vi.fn(),
    getTaskSnapshot: vi.fn(),
    cancelTask: vi.fn(),
    decideApproval: vi.fn(),
    subscribeV2Events: vi.fn(),
    confirm: vi.fn(),
    cancel: vi.fn(),
    subscribeEvents: vi.fn(),
  },
}));

const mockedClient = vi.mocked(apiClient);

describe("App", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    mockedClient.health.mockResolvedValue({
      status: "ok",
      service: "devmate-mock-api",
      version: "0.1.0",
    });
    mockedClient.getStatus.mockResolvedValue({ status: "idle" });
    mockedClient.subscribeEvents.mockReturnValue(() => {});
  });

  afterEach(() => {
    cleanup();
  });

  it("submits a message and renders the assistant reply", async () => {
    mockedClient.sendMessage.mockResolvedValue({
      request_id: "req-test-1",
      task_id: "task-1",
      conversation_id: "default",
      status: "completed",
      reply: "[Mock Agent] Completed request: 'Check Antigravity'",
      requires_approval: false,
    });

    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "DASHBOARD" }));
    const input = screen.getByPlaceholderText("Type a request for DevMate...");
    fireEvent.change(input, { target: { value: "Check Antigravity" } });
    fireEvent.submit(input.closest("form")!);

    await waitFor(() => {
      expect(screen.getByText("[Mock Agent] Completed request: 'Check Antigravity'", { selector: ".chat-entry-content" })).toBeInTheDocument();
    });
    expect(screen.getByText("COMPLETED")).toBeInTheDocument();
  });

  it("displays approval prompt and handles Approve / Deny", async () => {
    mockedClient.sendMessage.mockResolvedValue({
      request_id: "req-test-1",
      task_id: "task-2",
      conversation_id: "default",
      status: "awaiting_approval",
      reply: "This action requires your explicit approval before proceeding.",
      requires_approval: true,
      approval_id: "app-1",
      approval_summary: "Confirm action for: Send email",
    });
    mockedClient.confirm.mockResolvedValue({
      approval_id: "app-1",
      task_id: "task-2",
      approved: true,
      status: "completed",
      message: "Action approved (mock).",
    });

    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "DASHBOARD" }));
    const input = screen.getByPlaceholderText("Type a request for DevMate...");
    fireEvent.change(input, { target: { value: "Send email" } });
    fireEvent.submit(input.closest("form")!);

    await waitFor(() => {
      expect(screen.getByText("Confirm action for: Send email")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Approve" }));

    await waitFor(() => {
      expect(mockedClient.confirm).toHaveBeenCalledWith({
        approval_id: "app-1",
        task_id: "task-2",
        approved: true,
      });
      expect(screen.getByText("COMPLETED")).toBeInTheDocument();
    });
  });

  it("handles Cancel button while awaiting approval", async () => {
    mockedClient.sendMessage.mockResolvedValue({
      request_id: "req-test-1",
      task_id: "task-3",
      conversation_id: "default",
      status: "awaiting_approval",
      reply: "Approval needed",
      requires_approval: true,
      approval_id: "app-2",
      approval_summary: "Confirm delete",
    });
    mockedClient.cancel.mockResolvedValue({
      task_id: "task-3",
      status: "cancelled",
      message: "Cancelled (mock).",
    });

    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "DASHBOARD" }));
    const input = screen.getByPlaceholderText("Type a request for DevMate...");
    fireEvent.change(input, { target: { value: "Delete temp" } });
    fireEvent.submit(input.closest("form")!);

    const cancelBtn = await screen.findByRole("button", { name: "Cancel task" });
    fireEvent.click(cancelBtn);

    await waitFor(() => {
      expect(mockedClient.cancel).toHaveBeenCalledWith({ task_id: "task-3" });
      expect(screen.getByText("CANCELLED")).toBeInTheDocument();
    });
  });

  it("updates pet presentation preview via Pet Settings drawer", () => {
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "Pet settings" }));
    const nameInput = screen.getByLabelText("Pet Name");
    fireEvent.change(nameInput, { target: { value: "Ash" } });
    fireEvent.click(screen.getByRole("button", { name: "Save Preview" }));

    expect(screen.getByText("Ash")).toBeInTheDocument();
  });

  it("shows home with the live API details and navigates to the dashboard", async () => {
    mockedClient.health.mockResolvedValue({
      status: "ok",
      service: "devmate-mock-api",
      version: "0.1.0",
      runtime_session_id: "mock-session",
    });
    render(<App />);
    expect(screen.getByRole("heading", { name: /DevMate/ })).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText("devmate-mock-api")).toBeInTheDocument());
    expect(screen.getByText("mock-session")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "DASHBOARD" }));
    expect(screen.getByRole("heading", { name: "LOCAL ASSISTANT SESSION" })).toBeInTheDocument();
  });

  it.each([
    ["conversation", "RESPONSE READY"],
    ["verified_tool", "COMPLETED · VERIFIED"],
    [undefined, "COMPLETED"],
  ] as const)("labels a recovered v2 result of kind %s", async (result_kind, label) => {
    const base = {
      schema_version: "2.0" as const, runtime_session_id: "session-v2",
      request_id: "req-test-1", task_id: "task-result", conversation_id: "default",
    };
    mockedClient.health.mockResolvedValue({
      status: "ok", service: "devmate-local-agent", version: "0.1.0", runtime_session_id: "session-v2",
    });
    mockedClient.submitTask.mockResolvedValue({ ...base, status: "planning", revision: 0 });
    mockedClient.subscribeV2Events.mockImplementation((_session, callbacks) => ({
      recover: async () => {
        const snapshot = { ...base, status: "completed" as const, revision: 1, reply: "Result text", result_kind };
        callbacks.onSnapshot(snapshot);
        return snapshot;
      },
      close: vi.fn(),
    }));
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "DASHBOARD" }));
    const input = screen.getByPlaceholderText("Type a request for DevMate...");
    fireEvent.change(input, { target: { value: "Hello DevMate" } });
    fireEvent.submit(input.closest("form")!);
    expect(await screen.findByText(label)).toBeInTheDocument();
  });

  it("submits a v2 task and cancels it through the desktop API lifecycle", async () => {
    const base = {
      schema_version: "2.0" as const,
      runtime_session_id: "session-v2",
      request_id: "req-test-1",
      task_id: "task-v2-1",
      conversation_id: "default",
    };
    mockedClient.health.mockResolvedValue({
      status: "ok", service: "devmate-local-agent", version: "0.1.0", runtime_session_id: "session-v2",
    });
    mockedClient.submitTask.mockResolvedValue({ ...base, status: "planning", revision: 0 });
    const running = {
      ...base, status: "executing" as const, revision: 1, current_step: "Running registered tool", approval: null,
    };
    const cancelled = {
      ...base, status: "cancelled" as const, revision: 2, current_step: "Cancelled", approval: null,
    };
    const recover = vi.fn(async (_taskId: string) => running);
    mockedClient.subscribeV2Events.mockImplementation((_session, callbacks) => ({
      recover: async (taskId) => {
        const recovered = await recover(taskId);
        callbacks.onSnapshot(recovered);
        return recovered;
      },
      close: vi.fn(),
    }));
    mockedClient.cancelTask.mockResolvedValue({
      schema_version: "2.0", runtime_session_id: "session-v2", task_id: "task-v2-1",
      status: "cancelled", revision: 2, message: "Cancelled",
    });
    mockedClient.getTaskSnapshot.mockResolvedValue(cancelled);

    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "DASHBOARD" }));
    const input = screen.getByPlaceholderText("Type a request for DevMate...");
    fireEvent.change(input, { target: { value: "Check the Python runtime" } });
    fireEvent.submit(input.closest("form")!);

    await waitFor(() => expect(recover).toHaveBeenCalledWith("task-v2-1"));
    expect(mockedClient.submitTask).toHaveBeenCalledWith({
      request_id: "req-test-1", message: "Check the Python runtime", source: "main_chat",
      conversation_id: expect.stringMatching(/^chat-/),
    });
    expect(screen.getByText("Running registered tool")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Cancel task" }));

    await waitFor(() => expect(mockedClient.cancelTask).toHaveBeenCalledWith("task-v2-1"));
    expect(mockedClient.getTaskSnapshot).toHaveBeenCalledWith("task-v2-1");
    expect(screen.getByText("CANCELLED")).toBeInTheDocument();
  });

  it("renders Approve and Deny when v2 approval_required arrives over WebSocket", async () => {
    const base = {
      schema_version: "2.0" as const,
      runtime_session_id: "session-v2",
      request_id: "req-test-1",
      task_id: "task-v2-appr",
      conversation_id: "chat-1",
      error_code: null,
      reply: null,
      result_kind: null,
    };
    mockedClient.health.mockResolvedValue({
      status: "ok", service: "devmate-local-agent", version: "0.1.0", runtime_session_id: "session-v2",
    });
    mockedClient.submitTask.mockResolvedValue({ ...base, status: "planning", revision: 0 });
    const executing = {
      ...base, status: "executing" as const, revision: 1, current_step: "Planning request", approval: null,
    };
    let emitEvent: ((event: any) => void) | undefined;
    mockedClient.subscribeV2Events.mockImplementation((_session, callbacks) => {
      emitEvent = callbacks.onEvent;
      return {
        recover: async () => {
          callbacks.onSnapshot(executing);
          return executing;
        },
        close: vi.fn(),
      };
    });

    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "DASHBOARD" }));
    const input = screen.getByPlaceholderText("Type a request for DevMate...");
    fireEvent.change(input, { target: { value: "Open notepad" } });
    fireEvent.submit(input.closest("form")!);

    await waitFor(() => expect(screen.getByText("Planning request")).toBeInTheDocument());
    emitEvent?.({
      schema_version: "2.0",
      runtime_session_id: "session-v2",
      task_id: "task-v2-appr",
      revision: 3,
      event_type: "approval_required",
      timestamp: "2026-12-15T16:57:17.660417Z",
      message: 'Allow m05.launch_application {"target":"notepad"}?',
      payload: {
        approval_id: "appr-123",
        expires_at: "2026-12-15T16:59:17.660417+00:00",
      },
    });

    await waitFor(() => expect(screen.getByRole("button", { name: "Approve" })).toBeInTheDocument());
    expect(screen.getByRole("button", { name: "Deny" })).toBeInTheDocument();
  });

  it("handles voice unavailability cleanly and routes voice transcripts via submitTask", async () => {
    mockedClient.health.mockResolvedValue({
      status: "ok", service: "devmate-local-agent", version: "0.1.0", runtime_session_id: "session-v2",
    });
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "DASHBOARD" }));

    fireEvent.click(screen.getByRole("button", { name: "Listen" }));
    expect(screen.getByText("Voice recognition is unavailable in this runtime.")).toBeInTheDocument();

    let recInstance: any;
    class FakeSpeechRecognition {
      lang = "en-US";
      interimResults = false;
      maxAlternatives = 1;
      onresult: ((event: any) => void) | null = null;
      onerror: ((event: any) => void) | null = null;
      onend: (() => void) | null = null;
      start = vi.fn(() => {
        recInstance = this;
      });
      stop = vi.fn();
      abort = vi.fn();
    }
    (window as any).SpeechRecognition = FakeSpeechRecognition;

    mockedClient.submitTask.mockResolvedValue({
      schema_version: "2.0", runtime_session_id: "session-v2", request_id: "req-test-1",
      task_id: "task-voice-1", conversation_id: "chat-1", status: "planning", revision: 0,
    });
    mockedClient.subscribeV2Events.mockReturnValue({
      recover: async () => ({
        schema_version: "2.0", runtime_session_id: "session-v2", request_id: "req-test-1",
        task_id: "task-voice-1", conversation_id: "chat-1", status: "completed", revision: 1,
        current_step: "Done", reply: "Verified Python 3.11.9", error_code: null, approval: null, result_kind: "verified_tool",
      }),
      close: vi.fn(),
    });

    fireEvent.click(screen.getByRole("button", { name: "Listen" }));
    const cancelled = recInstance;
    fireEvent.click(screen.getByRole("button", { name: "Cancel voice capture" }));
    expect(cancelled.abort).toHaveBeenCalledOnce();
    fireEvent.click(screen.getByRole("button", { name: "Listen" }));
    cancelled.onerror({ error: "aborted" });
    cancelled.onresult({ results: [{ 0: { transcript: "old command" }, isFinal: true }] });
    cancelled.onend();
    expect(mockedClient.submitTask).not.toHaveBeenCalled();
    recInstance.onerror({ error: "not-allowed" });
    recInstance.onend();
    expect(await screen.findByText(/Microphone permission was denied/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Retry voice input" }));
    expect(recInstance.interimResults).toBe(true);
    recInstance.onresult({ results: [{ 0: { transcript: "Check Python" }, isFinal: false }] });
    await waitFor(() => expect(screen.getByText("Check Python")).toBeInTheDocument());
    recInstance.onresult({ results: [{ 0: { transcript: "Check Python version" }, isFinal: true }] });
    recInstance.onend();

    await waitFor(() => expect(mockedClient.submitTask).toHaveBeenCalledWith({
      request_id: "req-test-1",
      message: "Check Python version",
      source: "voice",
      conversation_id: expect.stringMatching(/^chat-/),
    }));
    delete (window as any).SpeechRecognition;
  });

  it("switches to collapsible floating mini-chat mode sharing the same backend state", async () => {
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "DASHBOARD" }));
    fireEvent.click(screen.getByRole("button", { name: "Mini mode" }));

    expect(screen.getByLabelText("DevMate voice assistant")).toBeInTheDocument();
    expect(screen.getByPlaceholderText("Listen or type a request…")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Collapse conversation" }));
    expect(screen.queryByPlaceholderText("Listen or type a request…")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Expand conversation" }));
    expect(screen.getByPlaceholderText("Listen or type a request…")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Open full DevMate interface" }));
    expect(screen.getByPlaceholderText("Type a request for DevMate...")).toBeInTheDocument();
  });

  it("opens the floating listen bar by default in the Electron desktop", async () => {
    const setMiniMode = vi.fn().mockResolvedValue(true);
    const setMiniCollapsed = vi.fn().mockResolvedValue(true);
    (window as any).devmateBridge = { setMiniMode, setMiniCollapsed };
    render(<App />);

    expect(screen.getByLabelText("DevMate voice assistant")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Listen" })).toBeInTheDocument();
    await waitFor(() => expect(setMiniMode).toHaveBeenCalledWith(true));
    delete (window as any).devmateBridge;
  });

  it("executes an in-app settings navigation request and shows the result", async () => {
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "DASHBOARD" }));
    const input = screen.getByPlaceholderText("Type a request for DevMate...");
    fireEvent.change(input, { target: { value: "open settings" } });
    fireEvent.submit(input.closest("form")!);

    expect(await screen.findByRole("dialog", { name: "Pet Identity Settings" })).toBeInTheDocument();
    expect(screen.getByText("Settings are open.", { selector: ".chat-entry-content" })).toBeInTheDocument();
    expect(mockedClient.submitTask).not.toHaveBeenCalled();
  });
});
