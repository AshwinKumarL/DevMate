"""Mocked FastAPI endpoint for Ashwin's M02 thin vertical slice.

BAL owns the real M03/M04 local agent runtime. This mock server implements
the M01 draft contract so M02 desktop UI can be developed and tested independently.
"""

from uuid import uuid4

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from shared.contracts.api_models import (
    AgentCancelRequest,
    AgentCancelResponse,
    AgentConfirmRequest,
    AgentConfirmResponse,
    AgentEvent,
    AgentEventType,
    AgentMessageRequest,
    AgentMessageResponse,
    AgentStatusResponse,
    HealthResponse,
    TaskStatus,
)


class MockAgentState:
    def __init__(self) -> None:
        self.status: TaskStatus = TaskStatus.IDLE
        self.current_task_id: str | None = None
        self.current_step: str | None = None
        self.pending_approval_id: str | None = None
        self.listeners: set[WebSocket] = set()

    async def broadcast(self, event: AgentEvent) -> None:
        for ws in list(self.listeners):
            try:
                await ws.send_json(event.model_dump(mode="json"))
            except Exception:
                self.listeners.discard(ws)


state = MockAgentState()
app = FastAPI(title="DevMate Mock Local API (M02 Vertical Slice)", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "app://.",
        "null",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse()


@app.get("/api/agent/status", response_model=AgentStatusResponse)
async def get_status() -> AgentStatusResponse:
    return AgentStatusResponse(
        status=state.status,
        current_task_id=state.current_task_id,
        current_step=state.current_step,
        pending_approval_id=state.pending_approval_id,
    )


@app.post("/api/agent/message", response_model=AgentMessageResponse)
async def post_message(req: AgentMessageRequest) -> AgentMessageResponse:
    task_id = str(uuid4())
    conv_id = req.conversation_id or "default"
    state.current_task_id = task_id

    await state.broadcast(
        AgentEvent(
            event_type=AgentEventType.TASK_STARTED,
            task_id=task_id,
            message=f"Received: {req.message}",
        )
    )

    # Simulate an approval-gated request when user mentions "send" or "delete"
    lowered = req.message.lower()
    if "send" in lowered or "delete" in lowered:
        approval_id = str(uuid4())
        state.status = TaskStatus.AWAITING_APPROVAL
        state.pending_approval_id = approval_id
        state.current_step = "Waiting for user confirmation"
        await state.broadcast(
            AgentEvent(
                event_type=AgentEventType.APPROVAL_REQUIRED,
                task_id=task_id,
                message="Approval required before executing sensitive action.",
                payload={"approval_id": approval_id},
            )
        )
        return AgentMessageResponse(
            request_id=req.request_id,
            task_id=task_id,
            conversation_id=conv_id,
            status=state.status,
            reply="This action requires your explicit approval before proceeding.",
            requires_approval=True,
            approval_id=approval_id,
            approval_summary=f"Confirm action for: {req.message}",
        )

    state.status = TaskStatus.COMPLETED
    state.current_step = None
    state.pending_approval_id = None
    await state.broadcast(
        AgentEvent(
            event_type=AgentEventType.TASK_COMPLETED,
            task_id=task_id,
            message="Mock workflow completed with verified result.",
        )
    )
    return AgentMessageResponse(
        request_id=req.request_id,
        task_id=task_id,
        conversation_id=conv_id,
        status=state.status,
        reply=f"[Mock Agent] Completed request: '{req.message}'",
        requires_approval=False,
    )


@app.post("/api/agent/confirm", response_model=AgentConfirmResponse)
async def confirm(req: AgentConfirmRequest) -> AgentConfirmResponse:
    state.pending_approval_id = None
    state.status = TaskStatus.COMPLETED if req.approved else TaskStatus.CANCELLED
    state.current_step = None
    await state.broadcast(
        AgentEvent(
            event_type=AgentEventType.TASK_COMPLETED if req.approved else AgentEventType.TASK_CANCELLED,
            task_id=req.task_id,
            message="Approved and completed." if req.approved else "Denied by user.",
        )
    )
    return AgentConfirmResponse(
        approval_id=req.approval_id,
        task_id=req.task_id,
        approved=req.approved,
        status=state.status,
        message="Action approved (mock)." if req.approved else "Action denied (mock).",
    )


@app.post("/api/agent/cancel", response_model=AgentCancelResponse)
async def cancel(req: AgentCancelRequest) -> AgentCancelResponse:
    state.status = TaskStatus.CANCELLED
    state.current_step = None
    state.pending_approval_id = None
    await state.broadcast(
        AgentEvent(
            event_type=AgentEventType.TASK_CANCELLED,
            task_id=req.task_id,
            message="Task cancelled by user.",
        )
    )
    return AgentCancelResponse(
        task_id=req.task_id,
        status=state.status,
        message="Cancelled (mock).",
    )


@app.websocket("/api/agent/events")
async def events_ws(websocket: WebSocket) -> None:
    await websocket.accept()
    state.listeners.add(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        state.listeners.discard(websocket)
