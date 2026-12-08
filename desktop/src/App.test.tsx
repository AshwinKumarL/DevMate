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
    confirm: vi.fn(),
    cancel: vi.fn(),
    subscribeEvents: vi.fn(),
  },
}));

const mockedClient = vi.mocked(apiClient);

describe("App", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockedClient.health.mockResolvedValue({
      status: "ok",
      service: "devmate-mock-api",
      version: "0.1.0",
    });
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
    const input = screen.getByPlaceholderText("Type a request for DevMate...");
    fireEvent.change(input, { target: { value: "Check Antigravity" } });
    fireEvent.submit(input.closest("form")!);

    await waitFor(() => {
      expect(screen.getByText("[Mock Agent] Completed request: 'Check Antigravity'")).toBeInTheDocument();
    });
    expect(screen.getByText("Status: completed")).toBeInTheDocument();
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
      expect(screen.getByText("Status: completed")).toBeInTheDocument();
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
    const input = screen.getByPlaceholderText("Type a request for DevMate...");
    fireEvent.change(input, { target: { value: "Delete temp" } });
    fireEvent.submit(input.closest("form")!);

    const cancelBtn = await screen.findByRole("button", { name: "Cancel" });
    fireEvent.click(cancelBtn);

    await waitFor(() => {
      expect(mockedClient.cancel).toHaveBeenCalledWith({ task_id: "task-3" });
      expect(screen.getByText("Status: cancelled")).toBeInTheDocument();
    });
  });

  it("updates pet presentation preview via Pet Settings drawer", () => {
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "Pet Settings" }));
    const nameInput = screen.getByLabelText("Pet Name");
    fireEvent.change(nameInput, { target: { value: "Ash" } });
    fireEvent.click(screen.getByRole("button", { name: "Save Preview" }));

    expect(screen.getByRole("heading", { name: "Ash" })).toBeInTheDocument();
  });
});
