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
  runtime_session_id?: string | null;
}

export type SchemaVersionV2 = "2.0";

export interface V2RequestEnvelope {
  schema_version?: SchemaVersionV2;
}

export interface V2ResponseEnvelope {
  schema_version: SchemaVersionV2;
}

export interface TaskSubmitV2 extends V2RequestEnvelope {
  request_id: string;
  message: string;
  conversation_id?: string | null;
  source?: InputSource;
}

export interface TaskAcceptanceV2 extends V2ResponseEnvelope {
  runtime_session_id: string;
  request_id: string;
  task_id: string;
  conversation_id: string;
  status: TaskStatus;
  revision: number;
}

export interface ApprovalChallengeV2 extends V2ResponseEnvelope {
  approval_id: string;
  approval_summary: string;
  expires_at: string;
}

export type TaskResultKindV2 = "conversation" | "verified_tool";

export interface TaskSnapshotV2 extends V2ResponseEnvelope {
  runtime_session_id: string;
  request_id: string;
  task_id: string;
  conversation_id: string;
  status: TaskStatus;
  revision: number;
  current_step?: string | null;
  reply?: string | null;
  error_code?: string | null;
  approval?: ApprovalChallengeV2 | null;
  result_kind?: TaskResultKindV2 | null;
}

export interface TaskEventV2 extends V2ResponseEnvelope {
  runtime_session_id: string;
  task_id: string;
  revision: number;
  event_type: string;
  timestamp: string;
  message: string;
  payload: Record<string, unknown>;
}

export type CancelV2 = V2RequestEnvelope;

export interface CancelResponseV2 extends V2ResponseEnvelope {
  runtime_session_id: string;
  task_id: string;
  status: TaskStatus;
  revision: number;
  message: string;
}

export interface ApprovalDecisionV2 extends V2RequestEnvelope {
  revision: number;
  approved: boolean;
}

export type WsTicketRequestV2 = V2RequestEnvelope;

export interface WsTicketResponseV2 extends V2ResponseEnvelope {
  runtime_session_id: string;
  ticket: string;
  expires_at: string;
}

export interface RuntimeErrorV2 extends V2ResponseEnvelope {
  code: string;
  message: string;
}

export interface AgentEvent {
  schema_version: string;
  event_type: AgentEventType;
  task_id: string;
  timestamp: string;
  message: string;
  payload: Record<string, unknown>;
}
