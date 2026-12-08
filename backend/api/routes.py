"""FastAPI REST and WebSocket endpoints for DevMate (owned by Bal)."""

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from backend.agent.orchestrator import AgentOrchestrator
from shared.contracts.api_models import (
    AgentConfirmRequest,
    AgentConfirmResponse,
    AgentEvent,
    AgentHistoryResponse,
    AgentMessageRequest,
    AgentMessageResponse,
    AgentStatusResponse,
    HealthResponse,
)


router = APIRouter()

# Single shared orchestrator instance used by both Main App and Floating Mini-Chat.
orchestrator = AgentOrchestrator()


@router.get("/health", response_model=HealthResponse, tags=["system"])
async def health_check() -> HealthResponse:
    """Verify backend health."""
    return HealthResponse()


@router.post("/agent/message", response_model=AgentMessageResponse, tags=["agent"])
async def post_agent_message(request: AgentMessageRequest) -> AgentMessageResponse:
    """Submit a natural-language instruction to the shared DevMate agent."""
    return await orchestrator.handle_message(request)


@router.get("/agent/status", response_model=AgentStatusResponse, tags=["agent"])
async def get_agent_status() -> AgentStatusResponse:
    """Get current agent status and active task information."""
    return orchestrator.get_status()


@router.post("/agent/confirm", response_model=AgentConfirmResponse, tags=["agent"])
async def post_agent_confirm(request: AgentConfirmRequest) -> AgentConfirmResponse:
    """Approve or deny a pending sensitive action."""
    return await orchestrator.confirm(
        approval_id=request.approval_id,
        approved=request.approved,
        reason=request.reason,
    )


@router.get("/agent/history", response_model=AgentHistoryResponse, tags=["agent"])
async def get_agent_history(
    conversation_id: str | None = Query(default=None, description="Optional conversation ID."),
) -> AgentHistoryResponse:
    """Retrieve conversation message history."""
    return orchestrator.get_history(conversation_id=conversation_id)


@router.websocket("/agent/events")
async def websocket_agent_events(websocket: WebSocket) -> None:
    """Stream live AgentEvent updates to connected desktop UI clients."""
    await websocket.accept()

    async def forward_event(event: AgentEvent) -> None:
        await websocket.send_json(event.model_dump(mode="json"))

    orchestrator.add_listener(forward_event)
    try:
        while True:
            # Keep connection open; client may send pings or keepalive text.
            await websocket.receive_text()
    except WebSocketDisconnect:
        orchestrator.remove_listener(forward_event)
