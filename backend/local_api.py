"""Authenticated local transport using the existing desktop wire contracts."""
import asyncio
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from starlette.requests import HTTPConnection
from starlette.middleware.trustedhost import TrustedHostMiddleware
from shared.contracts.api_models import (
    AgentCancelRequest, AgentCancelResponse, AgentConfirmResponse, AgentMessageResponse,
    AgentStatusResponse, HealthResponse, LocalDecision, LocalMessage, TaskStatus,
    TaskSubmitV2, TaskAcceptanceV2, TaskSnapshotV2, CancelResponseV2, CancelV2,
    ApprovalDecisionV2, WsTicketRequestV2, WsTicketResponseV2, RuntimeErrorV2,
)
from backend.runtime import Runtime
from backend.runtime_v2 import RuntimeV2
from backend.runtime_tools import OPERATING_SYSTEM_TOOL
from backend.memory import MemoryStore
from backend.memory_api import memory_router
from backend.chat_archive import ChatArchive
from backend.provider_settings import ProviderSettings


def create_app(token: str, runtime: Runtime | None = None, *, memory: MemoryStore | None = None):
    from backend.log_safety import install_ticket_redaction
    install_ticket_redaction()
    if len(token) < 32:
        raise ValueError("A per-session credential is required")
    expected = ("Bearer " + token).encode()

    def authorized(connection: HTTPConnection) -> bool:
        header = connection.headers.get("authorization", "").encode()
        return secrets.compare_digest(header, expected)

    async def authenticate(connection: HTTPConnection):
        if not authorized(connection):
            raise HTTPException(401, "unauthorized")

    from backend.llm import ConversationProvider
    memory = memory or MemoryStore()
    runtime = runtime or Runtime(conversation_provider=ConversationProvider(memory=memory),
                                 additional_tools=(OPERATING_SYSTEM_TOOL,))
    runtime_v2 = RuntimeV2(runtime)
    app = FastAPI(openapi_url=None)
    app.state.runtime = runtime
    app.state.runtime_v2 = runtime_v2
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])
    app.add_middleware(CORSMiddleware, allow_origins=["null"], allow_methods=["GET", "POST", "PUT", "DELETE"],
                       allow_headers=["Content-Type", "Authorization"])

    @app.exception_handler(HTTPException)
    async def structured_v2_error(request: Request, exc: HTTPException):
        if not request.url.path.startswith("/api/v2/"):
            return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail},
                                headers=exc.headers)
        detail = exc.detail
        if isinstance(detail, dict):
            code = str(detail.get("code", "runtime_error"))
            status = detail.get("status")
            message = f"Task is already {status}" if status else code.replace("_", " ")
        else:
            code = str(detail)
            message = code.replace("_", " ")
        error = RuntimeErrorV2(code=code, message=message)
        return JSONResponse(status_code=exc.status_code,
                            content=error.model_dump(mode="json"), headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def structured_v2_validation_error(request: Request, exc: RequestValidationError):
        if request.url.path.startswith("/api/settings/providers"):
            return JSONResponse(status_code=422, content={"detail": "invalid_provider_settings"})
        if request.url.path.startswith("/api/v2/"):
            error = RuntimeErrorV2(code="validation_error", message="Request validation failed")
            return JSONResponse(status_code=422, content=error.model_dump(mode="json"))
        return JSONResponse(status_code=422, content={"detail": exc.errors()})
    guarded = [Depends(authenticate)]
    app.include_router(memory_router(memory, guarded))
    archive = ChatArchive(memory)
    providers = ProviderSettings(memory)

    class ProviderInput(BaseModel):
        provider: str = Field(pattern="^(openai|groq)$")
        model: str = Field(min_length=1, max_length=128)
        key: str = Field(min_length=8, max_length=4096)

    @app.get("/api/settings/providers", dependencies=guarded)
    async def list_providers():
        return await asyncio.to_thread(providers.list)

    @app.post("/api/settings/providers", dependencies=guarded)
    async def add_provider(body: ProviderInput):
        try:
            await asyncio.to_thread(providers.add, str(uuid.uuid4()), body.provider, body.model.strip(), body.key.strip())
        except (ValueError, RuntimeError):
            raise HTTPException(503, "credential_storage_unavailable")
        return {"saved": True}

    @app.delete("/api/settings/providers/{provider_id}", dependencies=guarded)
    async def remove_provider(provider_id: str):
        if not await asyncio.to_thread(providers.delete, provider_id):
            raise HTTPException(404, "provider_not_found")
        return {"deleted": True}

    class ArchivedMessage(BaseModel):
        id: str = Field(min_length=1, max_length=128)
        role: str = Field(pattern="^(user|assistant|system)$")
        content: str = Field(max_length=100000)
        createdAt: str = Field(max_length=64)

    class ArchivedThread(BaseModel):
        id: str = Field(min_length=1, max_length=128)
        messages: list[ArchivedMessage] = Field(max_length=10000)

    @app.get("/api/chats", dependencies=guarded)
    async def list_chats():
        return await asyncio.to_thread(archive.threads)

    @app.post("/api/chats", dependencies=guarded)
    async def save_chat(body: ArchivedThread):
        await asyncio.to_thread(archive.save, body.id, body.messages)
        return {"saved": True}

    @app.delete("/api/chats/{thread_id}", dependencies=guarded)
    async def delete_chat(thread_id: str):
        await asyncio.to_thread(archive.delete, thread_id)
        provider = runtime.conversation_provider
        if provider and hasattr(provider, "context"):
            provider.context.pop(thread_id, None)
        return {"deleted": True}

    class ContextMessage(BaseModel):
        role: str
        content: str = Field(max_length=2000)

    class RestoreContext(BaseModel):
        conversation_id: str = Field(min_length=1, max_length=128)
        messages: list[ContextMessage] = Field(max_length=12)

    @app.post("/api/voice/restore-context", dependencies=guarded)
    async def restore_context(body: RestoreContext):
        provider = runtime.conversation_provider
        if provider is None or not hasattr(provider, "context"):
            raise HTTPException(503, "context_unavailable")
        if any(message.role not in {"user", "assistant"} for message in body.messages):
            raise HTTPException(400, "invalid_context_role")
        provider.context.setdefault(body.conversation_id, [message.model_dump() for message in body.messages])
        return {"restored": True}

    class SpeechRequest(BaseModel):
        text: str = Field(min_length=1, max_length=2000)

    @app.post("/api/voice/synthesize", dependencies=guarded)
    async def synthesize(body: SpeechRequest):
        from backend.local_speech import synthesize_audio

        try:
            audio = await asyncio.to_thread(synthesize_audio, body.text)
        except Exception:
            raise HTTPException(503, "local_synthesis_failed")
        return Response(audio, media_type="audio/wav")

    @app.post("/api/voice/transcribe", dependencies=guarded)
    async def transcribe(request: Request):
        from backend.local_speech import transcribe_audio

        if not request.headers.get("content-type", "").startswith("audio/"):
            raise HTTPException(415, "audio_required")
        audio = bytearray()
        async for chunk in request.stream():
            audio.extend(chunk)
            if len(audio) > 8_000_000:
                raise HTTPException(413, "recording_too_large")
        if not audio:
            raise HTTPException(400, "empty_recording")
        try:
            text = await asyncio.to_thread(transcribe_audio, bytes(audio))
        except ImportError:
            raise HTTPException(503, "local_speech_unavailable")
        except Exception:
            raise HTTPException(503, "local_transcription_failed")
        return {"text": text}

    @app.get("/api/health", dependencies=guarded)
    async def health() -> HealthResponse:
        return HealthResponse(service="devmate-local-agent", runtime_session_id=runtime_v2.session_id)

    @app.post("/api/v2/agent/tasks", status_code=202, dependencies=guarded)
    async def submit_v2(req: TaskSubmitV2) -> TaskAcceptanceV2:
        task, _ = await runtime_v2.submit(req)
        return TaskAcceptanceV2(runtime_session_id=runtime_v2.session_id,
            request_id=req.request_id, task_id=task.task_id,
            conversation_id=req.conversation_id or "default", status=TaskStatus.PLANNING,
            revision=0)

    @app.get("/api/v2/agent/tasks/{task_id}", dependencies=guarded)
    async def snapshot_v2(task_id: str) -> TaskSnapshotV2:
        return runtime_v2.snapshot(runtime_v2.get(task_id))

    @app.post("/api/v2/agent/tasks/{task_id}/cancel", dependencies=guarded)
    async def cancel_v2(task_id: str, _: CancelV2) -> CancelResponseV2:
        task = await runtime_v2.cancel(task_id)
        return CancelResponseV2(runtime_session_id=runtime_v2.session_id, task_id=task_id,
            status=task.status, revision=task.revision, message=task.current_step)

    @app.post("/api/v2/agent/tasks/{task_id}/approvals/{approval_id}/decision",
              dependencies=guarded)
    async def decide_v2(task_id: str, approval_id: str, body: ApprovalDecisionV2) -> TaskSnapshotV2:
        task = await runtime_v2.decide(task_id, approval_id, body)
        return runtime_v2.snapshot(task)

    @app.post("/api/v2/auth/ws-ticket", dependencies=guarded)
    async def ws_ticket(_: WsTicketRequestV2) -> WsTicketResponseV2:
        now = datetime.now(timezone.utc)
        runtime_v2.tickets = {key: expiry for key, expiry in runtime_v2.tickets.items()
                              if expiry > now}
        if len(runtime_v2.tickets) >= 128:
            raise HTTPException(429, "ws_ticket_limit")
        ticket = secrets.token_urlsafe(32)
        expires = now + timedelta(seconds=30)
        runtime_v2.tickets[ticket] = expires
        return WsTicketResponseV2(runtime_session_id=runtime_v2.session_id,
                                  ticket=ticket, expires_at=expires)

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

    @app.websocket("/api/v2/agent/events")
    async def events_v2(ws: WebSocket):
        ticket = ws.query_params.get("ticket", "")
        expiry = runtime_v2.tickets.pop(ticket, None)
        if not expiry or expiry <= datetime.now(timezone.utc):
            await ws.close(code=1008)
            return
        queue = asyncio.Queue(maxsize=64)
        runtime_v2.listeners.add(queue)
        await ws.accept()
        async def sender():
            while True:
                await ws.send_json((await queue.get()).model_dump(mode="json"))
        async def receiver():
            while True:
                await ws.receive_text()
        workers = [asyncio.create_task(sender()), asyncio.create_task(receiver())]
        try:
            await asyncio.wait(workers, return_when=asyncio.FIRST_COMPLETED)
        finally:
            runtime_v2.listeners.discard(queue)
            for worker in workers:
                worker.cancel()
            await asyncio.gather(*workers, return_exceptions=True)

    dist = Path(__file__).resolve().parents[1] / "desktop/dist"
    if dist.is_dir():
        app.mount("/ui", StaticFiles(directory=dist, html=True))
    return app
