/**
 * M01 Shared TypeScript Contracts for DevMate Desktop (M02).
 * Aligned with shared/contracts/api_models.py (BAL maintains canonical backend schemas).
 */

export type TaskStatus =
  | "idle"
  | "planning"
  | "executing"
  | "awaiting_approval"
  | "cancelled"
  | "completed"
  | "failed";

export type AgentEventType =
  | "task_started"
  | "plan_created"
  | "tool_started"
  | "tool_completed"
  | "approval_required"
  | "task_cancelled"
  | "task_completed"
  | "task_failed";

export type InputSource = "main_chat" | "floating_chat" | "voice";

export interface AgentMessageRequest {
  request_id: string;
  message: string;
  conversation_id?: string | null;
  source: InputSource;
}

export interface AgentMessageResponse {
  request_id: string;
  task_id: string;
  conversation_id: string;
  status: TaskStatus;
  reply: string;
  requires_approval: boolean;
  approval_id?: string | null;
  approval_summary?: string | null;
}

export interface AgentStatusResponse {
  status: TaskStatus;
  current_task_id?: string | null;
  current_step?: string | null;
  pending_approval_id?: string | null;
}

export interface AgentConfirmRequest {
  approval_id: string;
  task_id: string;
  approved: boolean;
  reason?: string | null;
}

export interface AgentConfirmResponse {
  approval_id: string;
  task_id: string;
  approved: boolean;
  status: TaskStatus;
  message: string;
}

export interface AgentCancelRequest {
  task_id: string;
}

export interface AgentCancelResponse {
  task_id: string;
  status: TaskStatus;
  message: string;
}

export interface HealthResponse {
  status: "ok";
  service: string;
  version: string;
}

export interface AgentEvent {
  schema_version: string;
  event_type: AgentEventType;
  task_id: string;
  timestamp: string;
  message: string;
  payload: Record<string, unknown>;
}
