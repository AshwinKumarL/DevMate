"""Single-event-loop task ownership and bounded execution of validated P1 plans."""
import asyncio
import json
import logging
import secrets
from collections import OrderedDict
from dataclasses import dataclass, field
from time import monotonic
from typing import TypedDict
from uuid import uuid4

from fastapi import HTTPException
from langgraph.graph import END, START, StateGraph
from shared.contracts.api_models import AgentEvent, AgentEventType, AgentMessageRequest, AgentMessageResponse, TaskStatus
from shared.contracts.tool_contract import ToolAdapterResult, ToolEvidence, ToolExecutionStatus
from backend.runtime_tools import Action, DeterministicPlanner, EmptyArgs, Provider, RegisteredTool, VERSION_TOOL, VersionResult

log = logging.getLogger("uvicorn.error")
TERMINAL = {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED}


@dataclass
class Task:
    request: AgentMessageRequest
    id: str = field(default_factory=lambda: str(uuid4()))
    status: TaskStatus = TaskStatus.PLANNING
    reply: str = "Planning"
    action: Action | None = None
    approval: str | None = None
    expires: float = 0
    worker: asyncio.Task | None = None

    def response(self):
        return AgentMessageResponse(request_id=self.request.request_id, task_id=self.id,
            conversation_id=self.request.conversation_id or "default", status=self.status,
            reply=self.reply, requires_approval=self.approval is not None,
            approval_id=self.approval, approval_summary=self.reply if self.approval else None)


class Steps(TypedDict, total=False):
    args: dict
    output: str
    evidence: str


def workflow(tool: RegisteredTool):
    async def execute(state):
        args = EmptyArgs.model_validate(state["args"])
        envelope = ToolAdapterResult.model_validate(await tool.execute(args))
        if envelope.tool_name != tool.name or envelope.status != ToolExecutionStatus.SUCCESS:
            raise ValueError("tool_failed")
        result = VersionResult.model_validate(envelope.output)
        return {"output": result.version}

    async def observe(state):
        evidence = ToolEvidence.model_validate(await tool.observe())
        return {"evidence": evidence.observed_text or ""}

    def verify(state):
        if not state["evidence"] or state["output"] != state["evidence"]:
            raise ValueError("verification_failed")
        return {"output": state["output"]}

    graph = StateGraph(Steps)
    graph.add_node("execute", execute)
    graph.add_node("observe", observe)
    graph.add_node("verify", verify)
    graph.add_edge(START, "execute")
    graph.add_edge("execute", "observe")
    graph.add_edge("observe", "verify")
    graph.add_edge("verify", END)
    return graph.compile()


class Runtime:
    def __init__(self, provider: Provider | None = None, tool: RegisteredTool = VERSION_TOOL):
        self.provider = provider or DeterministicPlanner()
        self.registry = {tool.name: tool}
        self.graphs = {tool.name: workflow(tool)}
        self.history: OrderedDict[str, Task] = OrderedDict()
        self.current: Task | None = None
        self.listeners: set[asyncio.Queue] = set()
        self._v2_reservation: str | None = None

    def reserve_v2(self, owner: str):
        if self._v2_reservation or (self.current and self.current.status not in TERMINAL):
            raise HTTPException(409, "task_active")
        self._v2_reservation = owner

    def release_v2(self, owner: str):
        if self._v2_reservation == owner:
            self._v2_reservation = None

    def event(self, task, kind, **payload):
        event = AgentEvent(event_type=kind, task_id=task.id, message=task.reply, payload=payload)
        log.info(json.dumps({"task_id": task.id, "event": event.event_type.value, "status": task.status.value,
                             "code": payload.get("code"), "tool": payload.get("tool")}))
        for queue in self.listeners:
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(event)

    def fail(self, task, code):
        task.status = TaskStatus.FAILED
        task.reply = code
        task.approval = None
        self.event(task, AgentEventType.TASK_FAILED, code=code)

    def expire(self):
        task = self.current
        if task and task.approval and monotonic() >= task.expires:
            self.fail(task, "approval_expired")

    async def submit(self, request, *, reservation_owner: str | None = None):
        self.expire()
        prior = self.history.get(request.request_id)
        if prior:
            if prior.request != request:
                raise HTTPException(409, "request_id_conflict")
            if prior.worker and not prior.worker.done():
                await asyncio.shield(prior.worker)
            return prior.response()
        if self._v2_reservation and self._v2_reservation != reservation_owner:
            raise HTTPException(409, "task_active")
        if reservation_owner and self._v2_reservation != reservation_owner:
            raise HTTPException(409, "task_unavailable")
        if self.current and self.current.status not in TERMINAL:
            raise HTTPException(409, "task_active")
        task = self.current = Task(request)
        if reservation_owner:
            self.release_v2(reservation_owner)
        self.history[request.request_id] = task
        if len(self.history) > 128:
            self.history.popitem(last=False)
        self.event(task, "task_started")
        try:
            action = Action.model_validate(self.provider.plan(request.message))
            tool = self.registry[action.name]
        except (ValueError, KeyError):
            self.fail(task, "unsupported_plan")
            return task.response()
        except Exception:
            self.fail(task, "planner_failed")
            return task.response()
        task.action = action
        self.event(task, "plan_created", tool=action.name)
        if tool.needs_approval(action):
            task.status = TaskStatus.AWAITING_APPROVAL
            task.approval = secrets.token_urlsafe(32)
            task.expires = monotonic() + 120
            task.reply = f"Allow {tool.name}?"
            self.event(task, "approval_required")
        else:
            await self.run(task)
        return task.response()

    async def run(self, task):
        tool = self.registry[task.action.name]
        task.status = TaskStatus.EXECUTING
        task.reply = f"Executing {tool.name}"
        self.event(task, "tool_started", tool=tool.name)

        async def work():
            try:
                async with asyncio.timeout(tool.timeout_seconds):
                    async for update in self.graphs[tool.name].astream(
                        {"args": task.action.arguments.model_dump()}, stream_mode="updates"
                    ):
                        if "execute" in update:
                            self.event(task, "tool_completed", tool=tool.name)
                        if "verify" in update:
                            version = update["verify"]["output"]
                task.reply = f"Verified Python {version}"
                task.status = TaskStatus.COMPLETED
                self.event(task, "task_completed", tool=tool.name, observed_version=version)
            except asyncio.CancelledError:
                if task.status != TaskStatus.CANCELLED:
                    raise
            except TimeoutError:
                self.fail(task, "tool_timeout")
            except Exception as exc:
                self.fail(task, "verification_failed" if str(exc) == "verification_failed" else "tool_failed")

        task.worker = asyncio.create_task(work())
        try:
            await asyncio.shield(task.worker)
        except asyncio.CancelledError:
            if task.status != TaskStatus.CANCELLED:
                raise

    def active(self, task_id):
        self.expire()
        if not self.current or self.current.id != task_id or self.current.status in TERMINAL:
            raise HTTPException(409, "stale_task")
        return self.current

    def cancel(self, task):
        task.approval = None
        task.status = TaskStatus.CANCELLED
        task.reply = "Cancelled"
        if task.worker:
            task.worker.cancel()
        self.event(task, "task_cancelled")

    async def decide(self, request):
        task = self.active(request.task_id)
        if not task.approval or not secrets.compare_digest(task.approval.encode(), request.approval_id.encode()):
            raise HTTPException(409, "stale_approval")
        task.approval = None
        if request.approved:
            await self.run(task)
        else:
            self.cancel(task)
        return task
