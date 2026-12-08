"""Shared Pydantic models for the DevMate REST and WebSocket API."""

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class TaskStatus(str, Enum):
    """Lifecycle states of an agent task."""

    IDLE = "idle"
    PLANNING = "planning"
    EXECUTING = "executing"
    AWAITING_APPROVAL = "awaiting_approval"
    COMPLETED = "completed"
    FAILED = "failed"


class AgentEventType(str, Enum):
    """Supported WebSocket event types emitted on WS /api/agent/events."""

    TASK_STARTED = "task_started"
    PLAN_CREATED = "plan_created"
    TOOL_STARTED = "tool_started"
    TOOL_COMPLETED = "tool_completed"
    APPROVAL_REQUIRED = "approval_required"
    TASK_COMPLETED = "task_completed"
    TASK_FAILED = "task_failed"


class AgentMessageRequest(BaseModel):
    """Request payload for POST /api/agent/message."""

    message: str = Field(..., min_length=1, description="Natural-language user instruction.")
    conversation_id: Optional[str] = Field(
        default=None,
        description="Existing conversation ID, or omitted to use/create the active conversation.",
    )
    source: Literal["main_app", "mini_chat"] = Field(
        default="main_app",
        description="Originating UI surface; both share the same backend agent and state.",
    )


class AgentMessageResponse(BaseModel):
    """Response payload for POST /api/agent/message."""

    task_id: str
    conversation_id: str
    status: TaskStatus
    reply: str
    requires_approval: bool = False
    approval_id: Optional[str] = None


class AgentStatusResponse(BaseModel):
    """Response payload for GET /api/agent/status."""

    status: TaskStatus
    current_task_id: Optional[str] = None
    active_conversation_id: Optional[str] = None
    pending_approval_id: Optional[str] = None
    current_step: Optional[str] = None


class AgentConfirmRequest(BaseModel):
    """Request payload for POST /api/agent/confirm."""

    approval_id: str = Field(..., min_length=1)
    approved: bool
    reason: Optional[str] = None


class AgentConfirmResponse(BaseModel):
    """Response payload for POST /api/agent/confirm."""

    approval_id: str
    approved: bool
    status: TaskStatus
    message: str


class ConversationMessage(BaseModel):
    """Single message entry returned in conversation history."""

    id: str
    conversation_id: str
    role: Literal["user", "assistant", "system"]
    content: str
    source: Literal["main_app", "mini_chat", "backend"] = "backend"
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class AgentHistoryResponse(BaseModel):
    """Response payload for GET /api/agent/history."""

    conversation_id: str
    messages: list[ConversationMessage] = Field(default_factory=list)


class HealthResponse(BaseModel):
    """Response payload for GET /api/health."""

    status: Literal["ok"] = "ok"
    service: str = "devmate-backend"
    version: str = "0.1.0"


class AgentEvent(BaseModel):
    """WebSocket event envelope broadcast on WS /api/agent/events."""

    event_type: AgentEventType
    task_id: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    message: str = ""
    payload: dict[str, Any] = Field(default_factory=dict)
