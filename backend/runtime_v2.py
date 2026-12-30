"""Session-scoped asynchronous task lifecycle for the additive v2 API."""
import asyncio
import logging
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from collections import OrderedDict
from uuid import uuid4

from fastapi import HTTPException
from shared.contracts.api_models import (
    AgentMessageRequest, ApprovalChallengeV2, TaskAcceptanceV2, TaskEventV2, TaskSnapshotV2,
    TaskStatus, TaskSubmitV2,
)
from shared.contracts.api_models import AgentConfirmRequest
from backend.runtime import Runtime

log = logging.getLogger("uvicorn.error")


@dataclass
class V2Task:
    request: TaskSubmitV2
    task_id: str = field(default_factory=lambda: str(uuid4()))
    status: TaskStatus = TaskStatus.PLANNING
    revision: int = 0
    current_step: str = "Accepted"
    reply: str | None = None
    result_kind: str | None = None
    error_code: str | None = None
    approval_id: str | None = None
    approval_summary: str | None = None
    expires_at: datetime | None = None
    worker: asyncio.Task | None = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    legacy_task: object | None = None
    cancel_requested: bool = False
    expiry_worker: asyncio.Task | None = None


class RuntimeV2:
    def __init__(self, executor: Runtime | None = None):
        self.session_id = str(uuid4())
        self.executor = executor or Runtime()
        self.tasks: OrderedDict[str, V2Task] = OrderedDict()
        self.requests: dict[str, tuple[TaskSubmitV2, str]] = {}
        self.tickets: dict[str, datetime] = {}
        self.listeners: set[asyncio.Queue] = set()
        self.audit_events: list[TaskEventV2] = []
        self.active_task: str | None = None
        self._guard = asyncio.Lock()

    def snapshot(self, task):
        approval = None
        if task.approval_id and task.expires_at:
            approval = ApprovalChallengeV2(approval_id=task.approval_id,
                approval_summary=task.approval_summary or "",
                expires_at=task.expires_at)
        return TaskSnapshotV2(runtime_session_id=self.session_id, request_id=task.request.request_id,
            task_id=task.task_id, conversation_id=task.request.conversation_id or "default",
            status=task.status, revision=task.revision, current_step=task.current_step,
            reply=task.reply, error_code=task.error_code, approval=approval,
            result_kind=task.result_kind)

    def emit(self, task, event_type, message="", *, increment=False, **payload):
        if increment:
            task.revision += 1
        event = TaskEventV2(runtime_session_id=self.session_id, task_id=task.task_id,
            revision=task.revision, event_type=event_type, message=message, payload=payload)
        for queue in tuple(self.listeners):
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(event)
        return event

    def transition(self, task, status, event, message="", **payload):
        if task.status in {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED}:
            return False
        task.status = status
        task.revision += 1
        task.current_step = message
        self.emit(task, event, message, **payload)
        return True

    async def submit(self, request):
        async with self._guard:
            prior = self.requests.get(request.request_id)
            if prior:
                if prior[0] != request:
                    raise HTTPException(409, "request_id_conflict")
                return self.tasks[prior[1]], False
            if self.active_task:
                current = self.tasks[self.active_task]
                if current.status not in {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED}:
                    raise HTTPException(409, "task_active")
            task = V2Task(request=request)
            self.executor.reserve_v2(task.task_id)
            self.tasks[task.task_id] = task
            self.requests[request.request_id] = (request, task.task_id)
            self.active_task = task.task_id
            worker = self._run(task)
            try:
                task.worker = asyncio.create_task(worker)
            except RuntimeError as exc:
                worker.close()
                self.executor.release_v2(task.task_id)
                self.tasks.pop(task.task_id, None)
                self.requests.pop(request.request_id, None)
                self.active_task = None
                raise HTTPException(503, "task_unavailable") from exc
            self._evict_terminal_tasks()
            return task, True

    def _evict_terminal_tasks(self):
        terminal = {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED}
        while len(self.tasks) > 128:
            old_id = next((key for key, value in self.tasks.items()
                           if value.status in terminal), None)
            if old_id is None:
                break
            old = self.tasks.pop(old_id)
            self.requests.pop(old.request.request_id, None)

    async def _run(self, task):
        event_queue = None
        relay = None
        submitter = None
        try:
            async with task.lock:
                if task.status != TaskStatus.PLANNING:
                    return
                self.transition(task, TaskStatus.EXECUTING, "task_started", "Planning request")
            legacy_request = AgentMessageRequest(request_id=task.request.request_id,
                message=task.request.message, conversation_id=task.request.conversation_id,
                source=task.request.source)
            event_queue = asyncio.Queue(maxsize=64)
            self.executor.listeners.add(event_queue)
            legacy_task_id = None

            async def relay_progress():
                while True:
                    event = await event_queue.get()
                    if legacy_task_id is None or event.task_id != legacy_task_id:
                        continue
                    kind = getattr(event.event_type, "value", event.event_type)
                    if kind in {"task_started", "approval_required", "task_completed",
                                "task_failed", "task_cancelled"}:
                        # v2 emits authoritative lifecycle and approval events itself.
                        continue
                    async with task.lock:
                        if task.status in {TaskStatus.COMPLETED, TaskStatus.FAILED,
                                           TaskStatus.CANCELLED} or task.cancel_requested:
                            continue
                        task.current_step = event.message or kind.replace("_", " ").title()
                        self.emit(task, kind, task.current_step, increment=True,
                                  legacy_payload=event.payload)

            relay = asyncio.create_task(relay_progress())
            submitter = asyncio.create_task(self.executor.submit(
                legacy_request, reservation_owner=task.task_id))
            await asyncio.sleep(0)
            task.legacy_task = self.executor.history.get(task.request.request_id)
            legacy_task_id = task.legacy_task.id if task.legacy_task else None
            legacy = await submitter
            async with task.lock:
                if task.status == TaskStatus.CANCELLED or task.cancel_requested:
                    return
                if legacy.status == TaskStatus.AWAITING_APPROVAL:
                    task.approval_id = legacy.approval_id
                    task.approval_summary = legacy.approval_summary or "Review requested action"
                    task.reply = None
                    task.expires_at = datetime.now(timezone.utc) + timedelta(seconds=120)
                    self.transition(task, TaskStatus.AWAITING_APPROVAL, "approval_required",
                                    task.approval_summary, approval_id=task.approval_id,
                                    expires_at=task.expires_at.isoformat())
                    task.expiry_worker = asyncio.create_task(self._expire(task, task.approval_id))
                elif legacy.status == TaskStatus.COMPLETED:
                    task.reply = legacy.reply
                    task.result_kind = task.legacy_task.result_kind if task.legacy_task else None
                    self.transition(task, TaskStatus.COMPLETED, "task_completed", legacy.reply or "Completed",
                                    result_kind=task.result_kind)
                elif legacy.status == TaskStatus.CANCELLED:
                    self.transition(task, TaskStatus.CANCELLED, "task_cancelled", "Cancelled")
                else:
                    task.error_code = legacy.reply or "task_failed"
                    self.transition(task, TaskStatus.FAILED, "task_failed", task.error_code,
                                    code=task.error_code)
        except asyncio.CancelledError:
            return
        except Exception:
            log.exception("v2 task worker failed", extra={"task_id": task.task_id})
            async with task.lock:
                if task.status in {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED}:
                    return
                task.error_code = "runtime_error"
                self.transition(task, TaskStatus.FAILED, "task_failed", "Task failed", code=task.error_code)
        finally:
            if submitter and not submitter.done():
                legacy_task = task.legacy_task or self.executor.history.get(task.request.request_id)
                if legacy_task and legacy_task.status not in {
                        TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED}:
                    self.executor.cancel(legacy_task)
                submitter.cancel()
            if submitter:
                await asyncio.gather(submitter, return_exceptions=True)
            if event_queue:
                self.executor.listeners.discard(event_queue)
            if relay:
                relay.cancel()
                await asyncio.gather(relay, return_exceptions=True)
            self.executor.release_v2(task.task_id)

    async def _expire(self, task, approval_id):
        await asyncio.sleep(120)
        async with task.lock:
            if task.status == TaskStatus.AWAITING_APPROVAL and task.approval_id == approval_id:
                self.audit(task, "approval_expired")
                task.approval_id = None
                task.error_code = "approval_expired"
                if task.legacy_task:
                    self.executor.cancel(task.legacy_task)
                self.transition(task, TaskStatus.FAILED, "task_failed", "Approval expired", code=task.error_code)

    def audit(self, task, event, **details):
        actions = task.legacy_task.actions if task.legacy_task else ()
        event_type = "audit_" + event
        payload = {"tools": [action.name for action in actions], **details}
        if task.status in {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED}:
            record = TaskEventV2(runtime_session_id=self.session_id, task_id=task.task_id,
                                 revision=task.revision, event_type=event_type, payload=payload)
        else:
            record = self.emit(task, event_type, increment=True, **payload)
        self.audit_events.append(record)
        if len(self.audit_events) > 4096:
            del self.audit_events[:len(self.audit_events) - 4096]

    async def _decide_legacy_with_progress(self, task, legacy_task):
        event_queue = asyncio.Queue(maxsize=64)
        self.executor.listeners.add(event_queue)

        async def relay():
            while True:
                event = await event_queue.get()
                if event.task_id != legacy_task.id:
                    continue
                kind = getattr(event.event_type, "value", event.event_type)
                if kind in {"task_started", "approval_required", "task_completed",
                            "task_failed", "task_cancelled"}:
                    continue
                async with task.lock:
                    if task.status in {TaskStatus.COMPLETED, TaskStatus.FAILED,
                                       TaskStatus.CANCELLED} or task.cancel_requested:
                        continue
                    task.current_step = event.message or kind.replace("_", " ").title()
                    self.emit(task, kind, task.current_step, increment=True,
                              legacy_payload=event.payload)

        relay_worker = asyncio.create_task(relay())
        try:
            return await self.executor.decide(AgentConfirmRequest(
                task_id=legacy_task.id, approval_id=legacy_task.approval, approved=True))
        finally:
            self.executor.listeners.discard(event_queue)
            relay_worker.cancel()
            await asyncio.gather(relay_worker, return_exceptions=True)

    def get(self, task_id):
        task = self.tasks.get(task_id)
        if not task:
            raise HTTPException(404, "task_not_found")
        return task

    async def cancel(self, task_id):
        task = self.get(task_id)
        worker = None
        async with task.lock:
            if task.status == TaskStatus.CANCELLED:
                return task
            if task.status in {TaskStatus.COMPLETED, TaskStatus.FAILED}:
                raise HTTPException(409, {"code": "task_terminal", "status": task.status.value})
            if task.approval_id:
                self.audit(task, "cancellation_invalidation")
            task.approval_id = None
            self.executor.release_v2(task.task_id)
            if task.expiry_worker:
                task.expiry_worker.cancel()
            task.cancel_requested = True
            legacy_task = task.legacy_task
            if legacy_task and legacy_task.status in {TaskStatus.COMPLETED, TaskStatus.FAILED}:
                task.cancel_requested = False
                raise HTTPException(409, {"code": "task_terminal", "status": legacy_task.status.value})
            if legacy_task and legacy_task.status != TaskStatus.CANCELLED:
                self.executor.cancel(legacy_task)
                worker = legacy_task.worker
            elif task.worker and task.worker is not asyncio.current_task():
                task.worker.cancel()
                worker = task.worker
        if worker:
            try:
                await worker
            except asyncio.CancelledError:
                pass
        async with task.lock:
            if task.status == TaskStatus.CANCELLED:
                return task
            if task.status in {TaskStatus.COMPLETED, TaskStatus.FAILED}:
                raise HTTPException(409, {"code": "task_terminal", "status": task.status.value})
            self.transition(task, TaskStatus.CANCELLED, "task_cancelled", "Cancelled")
        return task

    async def decide(self, task_id, approval_id, body):
        task = self.get(task_id)
        async with task.lock:
            approval_matches = bool(task.approval_id) and secrets.compare_digest(
                task.approval_id, approval_id)
            if task.status != TaskStatus.AWAITING_APPROVAL or not approval_matches:
                self.audit(task, "invalid_token_attempt")
                raise HTTPException(409, "invalid_approval")
            if body.revision != task.revision:
                self.audit(task, "stale_decision_attempt", submitted_revision=body.revision)
                raise HTTPException(409, "stale_revision")
            if not task.expires_at or datetime.now(timezone.utc) >= task.expires_at:
                self.audit(task, "approval_expired")
                task.approval_id = None
                task.error_code = "approval_expired"
                if task.expiry_worker:
                    task.expiry_worker.cancel()
                if task.legacy_task:
                    self.executor.cancel(task.legacy_task)
                self.transition(task, TaskStatus.FAILED, "task_failed", "Approval expired", code=task.error_code)
                raise HTTPException(409, "approval_expired")
            task.approval_id = None
            if task.expiry_worker:
                task.expiry_worker.cancel()
            if not body.approved:
                self.audit(task, "denied")
                if task.legacy_task:
                    self.executor.cancel(task.legacy_task)
                self.transition(task, TaskStatus.CANCELLED, "task_cancelled", "Denied")
            else:
                self.audit(task, "approved")
                self.transition(task, TaskStatus.EXECUTING, "approval_accepted", "Approved")
        if body.approved:
            legacy_task = task.legacy_task
            if not legacy_task:
                async with task.lock:
                    task.error_code = "approval_action_unavailable"
                    self.transition(task, TaskStatus.FAILED, "task_failed", task.error_code,
                                    code=task.error_code)
                raise HTTPException(409, "approval_action_unavailable")
            try:
                await self._decide_legacy_with_progress(task, legacy_task)
            except HTTPException as exc:
                async with task.lock:
                    if task.status not in {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED}:
                        task.error_code = str(exc.detail)
                        self.transition(task, TaskStatus.FAILED, "task_failed", task.error_code,
                                        code=task.error_code)
                raise
            except Exception:
                log.exception("v2 approval execution failed", extra={"task_id": task.task_id})
                async with task.lock:
                    if task.status in {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED}:
                        return task
                    task.error_code = "approval_execution_failed"
                    self.transition(task, TaskStatus.FAILED, "task_failed", task.error_code,
                                    code=task.error_code)
                raise HTTPException(502, "approval_execution_failed")
            async with task.lock:
                if task.status in {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED}:
                    return task
                if legacy_task.status == TaskStatus.COMPLETED:
                    task.reply = legacy_task.reply
                    task.result_kind = legacy_task.result_kind
                    self.transition(task, TaskStatus.COMPLETED, "task_completed", legacy_task.reply or "Completed",
                                    result_kind=task.result_kind)
                elif legacy_task.status == TaskStatus.FAILED:
                    task.reply = legacy_task.reply
                    task.error_code = legacy_task.reply
                    self.transition(task, TaskStatus.FAILED, "task_failed", legacy_task.reply, code=task.error_code)
                elif legacy_task.status == TaskStatus.CANCELLED:
                    self.transition(task, TaskStatus.CANCELLED, "task_cancelled", "Cancelled")
        return task
