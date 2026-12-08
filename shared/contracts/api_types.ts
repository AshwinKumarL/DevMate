/**
 * Shared TypeScript API contracts for DevMate Desktop (Main App & Floating Mini-Chat).
 * Must stay in sync with shared/contracts/api_models.py.
 */

export type TaskStatus =
  | "idle"
  | "planning"
  | "executing"
  | "awaiting_approval"
  | "completed"
  | "failed";

export type AgentEventType =
  | "task_started"
  | "plan_created"
  | "tool_started"
  | "tool_completed"
  | "approval_required"
  | "task_completed"
  | "task_failed";

export type UISource = "main_app" | "mini_chat";

export interface AgentMessageRequest {
  message: string;
  conversation_id?: string | null;
  source: UISource;
}

export interface AgentMessageResponse {
  task_id: string;
  conversation_id: string;
  status: TaskStatus;
  reply: string;
  requires_approval: boolean;
  approval_id?: string | null;
}

export interface AgentStatusResponse {
  status: TaskStatus;
  current_task_id?: string | null;
  active_conversation_id?: string | null;
  pending_approval_id?: string | null;
  current_step?: string | null;
}

export interface AgentConfirmRequest {
  approval_id: string;
  approved: boolean;
  reason?: string | null;
}

export interface AgentConfirmResponse {
  approval_id: string;
  approved: boolean;
  status: TaskStatus;
  message: string;
}

export interface ConversationMessage {
  id: string;
  conversation_id: string;
  role: "user" | "assistant" | "system";
  content: string;
  source: UISource | "backend";
  created_at: string;
}

export interface AgentHistoryResponse {
  conversation_id: string;
  messages: ConversationMessage[];
}

export interface HealthResponse {
  status: "ok";
  service: string;
  version: string;
}

export interface AgentEvent {
  event_type: AgentEventType;
  task_id: string;
  timestamp: string;
  message: string;
  payload: Record<string, unknown>;
}
