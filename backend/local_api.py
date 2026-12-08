"""Authenticated local transport using the existing desktop wire contracts."""
import asyncio
import secrets
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, WebSocket
from fastapi.staticfiles import StaticFiles
from starlette.requests import HTTPConnection
from starlette.middleware.trustedhost import TrustedHostMiddleware
from shared.contracts.api_models import (
    AgentCancelRequest, AgentCancelResponse, AgentConfirmResponse, AgentMessageResponse,
    AgentStatusResponse, HealthResponse, LocalDecision, LocalMessage, TaskStatus,
)
from backend.runtime import Runtime


def create_app(token: str, runtime: Runtime | None = None):
    if len(token) < 32:
        raise ValueError("A per-session credential is required")
    expected = ("Bearer " + token).encode()

    def authorized(connection: HTTPConnection) -> bool:
        header = connection.headers.get("authorization", "").encode()
        return secrets.compare_digest(header, expected)

    async def authenticate(connection: HTTPConnection):
        if not authorized(connection):
            raise HTTPException(401, "unauthorized")

    runtime = runtime or Runtime()
    app = FastAPI(openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])
    guarded = [Depends(authenticate)]

    @app.get("/api/health", dependencies=guarded)
    async def health() -> HealthResponse:
        return HealthResponse(service="devmate-local-agent")

    @app.get("/api/agent/status", dependencies=guarded)
    async def status() -> AgentStatusResponse:
        runtime.expire()
        task = runtime.current
        return AgentStatusResponse(status=task.status if task else TaskStatus.IDLE,
            current_task_id=task.id if task else None, current_step=task.reply if task else None,
            pending_approval_id=task.approval if task else None)

    @app.post("/api/agent/message", dependencies=guarded)
    async def submit(req: LocalMessage) -> AgentMessageResponse:
        return await runtime.submit(req)

    @app.post("/api/agent/confirm", dependencies=guarded)
    async def confirm(req: LocalDecision) -> AgentConfirmResponse:
        task = await runtime.decide(req)
        return AgentConfirmResponse(approval_id=req.approval_id, task_id=task.id,
            approved=req.approved, status=task.status, message=task.reply)

    @app.post("/api/agent/cancel", dependencies=guarded)
    async def cancel(req: AgentCancelRequest) -> AgentCancelResponse:
        task = runtime.active(req.task_id)
        runtime.cancel(task)
        return AgentCancelResponse(task_id=task.id, status=task.status, message=task.reply)

    @app.websocket("/api/agent/events")
    async def events(ws: WebSocket):
        if not authorized(ws):
            await ws.close(code=1008)
            return
        queue = asyncio.Queue(maxsize=64)
        runtime.listeners.add(queue)
        await ws.accept()

        async def send():
            while True:
                event = await queue.get()
                await ws.send_json(event.model_dump(mode="json"))

        async def receive():
            while True:
                await ws.receive_text()

        workers = [asyncio.create_task(send()), asyncio.create_task(receive())]
        try:
            await asyncio.wait(workers, return_when=asyncio.FIRST_COMPLETED)
        finally:
            runtime.listeners.discard(queue)
            for worker in workers:
                worker.cancel()
            await asyncio.gather(*workers, return_exceptions=True)

    dist = Path(__file__).resolve().parents[1] / "desktop/dist"
    if dist.is_dir():
        app.mount("/ui", StaticFiles(directory=dist, html=True))
    return app
