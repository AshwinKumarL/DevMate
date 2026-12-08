"""Agent orchestrator skeleton (owned by Bal).

Execution model:
UNDERSTAND -> PLAN -> SELECT TOOL -> VALIDATE -> EXECUTE -> OBSERVE -> VERIFY -> RESPOND

Both the Main Desktop App and Floating Mini-Chat share this single orchestrator instance.
"""

from collections import defaultdict
from datetime import datetime, timezone
from typing import Awaitable, Callable
from uuid import uuid4

from backend.agent.tool_registry import ToolRegistry
from backend.security.approval import ApprovalManager
from shared.contracts.api_models import (
    AgentConfirmResponse,
    AgentEvent,
    AgentEventType,
    AgentHistoryResponse,
    AgentMessageRequest,
    AgentMessageResponse,
    AgentStatusResponse,
    ConversationMessage,
    TaskStatus,
)


EventListener = Callable[[AgentEvent], Awaitable[None]]


class AgentOrchestrator:
    """Single shared agent runtime and conversation state manager."""

    def __init__(self, registry: ToolRegistry | None = None) -> None:
        self.registry = registry or ToolRegistry()
        self.approval_manager = ApprovalManager()
        self.status: TaskStatus = TaskStatus.IDLE
        self.current_task_id: str | None = None
        self.active_conversation_id: str = "default"
        self.pending_approval_id: str | None = None
        self.current_step: str | None = None
        self._conversations: dict[str, list[ConversationMessage]] = defaultdict(list)
        self._listeners: set[EventListener] = set()

    def add_listener(self, listener: EventListener) -> None:
        self._listeners.add(listener)

    def remove_listener(self, listener: EventListener) -> None:
        self._listeners.discard(listener)

    async def _emit(self, event_type: AgentEventType, task_id: str, message: str = "", **payload: object) -> None:
        event = AgentEvent(
            event_type=event_type,
            task_id=task_id,
            message=message,
            payload=dict(payload),
        )
        for listener in list(self._listeners):
            await listener(event)

    async def handle_message(self, request: AgentMessageRequest) -> AgentMessageResponse:
        """Process a user instruction from either the Main App or Floating Mini-Chat."""
        conversation_id = request.conversation_id or self.active_conversation_id
        self.active_conversation_id = conversation_id
        task_id = str(uuid4())
        self.current_task_id = task_id
        self.status = TaskStatus.PLANNING
        self.current_step = "Understanding instruction"

        user_msg = ConversationMessage(
            id=str(uuid4()),
            conversation_id=conversation_id,
            role="user",
            content=request.message,
            source=request.source,
            created_at=datetime.now(timezone.utc),
        )
        self._conversations[conversation_id].append(user_msg)

        await self._emit(AgentEventType.TASK_STARTED, task_id, message=f"Started task from {request.source}")

        # Foundation stub: planner/LLM loop will be wired in by Bal.
        reply = (
            f"DevMate foundation received your instruction: '{request.message}'. "
            "Agent planning and tool execution will be connected in the next phase."
        )
        assistant_msg = ConversationMessage(
            id=str(uuid4()),
            conversation_id=conversation_id,
            role="assistant",
            content=reply,
            source="backend",
            created_at=datetime.now(timezone.utc),
        )
        self._conversations[conversation_id].append(assistant_msg)

        self.status = TaskStatus.COMPLETED
        self.current_step = None
        await self._emit(AgentEventType.TASK_COMPLETED, task_id, message="Task completed")

        return AgentMessageResponse(
            task_id=task_id,
            conversation_id=conversation_id,
            status=self.status,
            reply=reply,
            requires_approval=False,
            approval_id=None,
        )

    def get_status(self) -> AgentStatusResponse:
        """Return current agent execution status."""
        return AgentStatusResponse(
            status=self.status,
            current_task_id=self.current_task_id,
            active_conversation_id=self.active_conversation_id,
            pending_approval_id=self.pending_approval_id,
            current_step=self.current_step,
        )

    async def confirm(self, approval_id: str, approved: bool, reason: str | None = None) -> AgentConfirmResponse:
        """Resolve a pending approval request."""
        resolved = self.approval_manager.resolve(approval_id, approved)
        if resolved is None:
            return AgentConfirmResponse(
                approval_id=approval_id,
                approved=approved,
                status=self.status,
                message=f"No pending approval found for '{approval_id}'.",
            )

        self.pending_approval_id = None
        self.status = TaskStatus.EXECUTING if approved else TaskStatus.IDLE
        return AgentConfirmResponse(
            approval_id=approval_id,
            approved=approved,
            status=self.status,
            message=f"Approval '{approval_id}' {'granted' if approved else 'denied'}."
            + (f" Reason: {reason}" if reason else ""),
        )

    def get_history(self, conversation_id: str | None = None) -> AgentHistoryResponse:
        """Return conversation history for the given or active conversation."""
        target_id = conversation_id or self.active_conversation_id
        return AgentHistoryResponse(
            conversation_id=target_id,
            messages=list(self._conversations.get(target_id, [])),
        )
