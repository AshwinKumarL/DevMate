"""M01 Shared API Models (Draft — BAL maintains canonical backend definitions)."""

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, StrictBool


class TaskStatus(str, Enum):
    IDLE = "idle"
    PLANNING = "planning"
    EXECUTING = "executing"
    AWAITING_APPROVAL = "awaiting_approval"
    CANCELLED = "cancelled"
    COMPLETED = "completed"
    FAILED = "failed"


class AgentEventType(str, Enum):
    TASK_STARTED = "task_started"
    PLAN_CREATED = "plan_created"
    TOOL_STARTED = "tool_started"
    TOOL_COMPLETED = "tool_completed"
    APPROVAL_REQUIRED = "approval_required"
    TASK_CANCELLED = "task_cancelled"
    TASK_COMPLETED = "task_completed"
    TASK_FAILED = "task_failed"


class AgentMessageRequest(BaseModel):
    request_id: str = Field(..., min_length=1)
    message: str = Field(..., min_length=1)
    conversation_id: Optional[str] = None
    source: Literal["main_chat", "floating_chat", "voice"] = "main_chat"


class AgentMessageResponse(BaseModel):
    request_id: str
    task_id: str
    conversation_id: str
    status: TaskStatus
    reply: str
    requires_approval: bool = False
    approval_id: Optional[str] = None
    approval_summary: Optional[str] = None


class AgentStatusResponse(BaseModel):
    status: TaskStatus
    current_task_id: Optional[str] = None
    current_step: Optional[str] = None
    pending_approval_id: Optional[str] = None


class AgentConfirmRequest(BaseModel):
    approval_id: str = Field(..., min_length=1)
    task_id: str = Field(..., min_length=1)
    approved: bool
    reason: Optional[str] = None


class AgentConfirmResponse(BaseModel):
    approval_id: str
    task_id: str
    approved: bool
    status: TaskStatus
    message: str


class LocalMessage(AgentMessageRequest):
    """Proposed v1 validation profile for the authenticated local runtime."""
    model_config = ConfigDict(extra="forbid")
    request_id: str = Field(min_length=1, max_length=128)
    message: str = Field(min_length=1, max_length=4096)
    conversation_id: str | None = Field(default=None, max_length=128)


class LocalDecision(AgentConfirmRequest):
    """Only an explicit JSON boolean is accepted at the live approval boundary."""
    model_config = ConfigDict(extra="forbid")
    approved: StrictBool


class AgentCancelRequest(BaseModel):
    task_id: str = Field(..., min_length=1)


class AgentCancelResponse(BaseModel):
    task_id: str
    status: TaskStatus
    message: str


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service: str = "devmate-mock-api"
    version: str = "0.1.0"
    runtime_session_id: str | None = None


class V2Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    schema_version: Literal["2.0"] = "2.0"


class TaskSubmitV2(V2Model):
    request_id: str = Field(min_length=1, max_length=128)
    message: str = Field(min_length=1, max_length=4096)
    conversation_id: str | None = Field(default=None, max_length=128)
    source: Literal["main_chat", "floating_chat", "voice"] = "main_chat"


class TaskAcceptanceV2(V2Model):
    runtime_session_id: str
    request_id: str
    task_id: str
    conversation_id: str
    status: TaskStatus
    revision: int = Field(ge=0)


class ApprovalChallengeV2(V2Model):
    approval_id: str
    approval_summary: str
    expires_at: datetime


class TaskSnapshotV2(V2Model):
    runtime_session_id: str
    request_id: str
    task_id: str
    conversation_id: str
    status: TaskStatus
    revision: int = Field(ge=0)
    current_step: str | None = None
    reply: str | None = None
    error_code: str | None = None
    approval: ApprovalChallengeV2 | None = None
    result_kind: Literal["conversation", "verified_tool"] | None = None


class TaskEventV2(V2Model):
    runtime_session_id: str
    task_id: str
    revision: int = Field(ge=0)
    event_type: str = Field(min_length=1, max_length=64)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    message: str = Field(default="", max_length=2048)
    payload: dict[str, Any] = Field(default_factory=dict)


class CancelV2(V2Model):
    pass


class CancelResponseV2(V2Model):
    runtime_session_id: str
    task_id: str
    status: TaskStatus
    revision: int
    message: str


class ApprovalDecisionV2(V2Model):
    revision: int = Field(ge=0)
    approved: StrictBool


class WsTicketRequestV2(V2Model):
    pass


class WsTicketResponseV2(V2Model):
    runtime_session_id: str
    ticket: str
    expires_at: datetime


class RuntimeErrorV2(V2Model):
    code: str
    message: str


class AgentEvent(BaseModel):
    schema_version: str = "1.0"
    event_type: AgentEventType
    task_id: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    message: str = ""
    payload: dict[str, Any] = Field(default_factory=dict)
