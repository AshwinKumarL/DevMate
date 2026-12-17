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
from backend.runtime_m05 import build_m05_tools
from backend.runtime_tools import Action, DeterministicPlanner, EmptyArgs, Provider, RegisteredTool, VERSION_TOOL, VersionResult

log = logging.getLogger("uvicorn.error")
TERMINAL = {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED}


@dataclass
class Task:
    request: AgentMessageRequest
    id: str = field(default_factory=lambda: str(uuid4()))
    status: TaskStatus = TaskStatus.PLANNING
    reply: str = "Planning"
    result_kind: str | None = None
    action: Action | None = None
    actions: tuple[Action, ...] = ()
    approval_binding: str | None = None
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
    output: object
    evidence: object


def workflow(tool: RegisteredTool):
    async def execute(state):
        args = tool.input_schema.model_validate(state["args"])
        envelope = ToolAdapterResult.model_validate(await tool.execute(args))
        if envelope.tool_name != tool.name or envelope.status != ToolExecutionStatus.SUCCESS:
            raise ValueError("tool_failed")
        if tool.name == "runtime.python_version":
            result = VersionResult.model_validate(envelope.output)
            return {"output": result.version}
        ev = envelope.evidence.model_dump() if envelope.evidence else {}
        return {"output": envelope.output, "evidence": ev}

    async def observe(state):
        if tool.name == "runtime.python_version":
            evidence = ToolEvidence.model_validate(await tool.observe())
            return {"evidence": evidence.observed_text or ""}
        return {"evidence": state.get("evidence") or {}}

    def verify(state):
        if tool.name == "runtime.python_version":
            if not state["evidence"] or state["output"] != state["evidence"]:
                raise ValueError("verification_failed")
            return {"output": state["output"]}
        ev = state.get("evidence") or {}
        if not ev or not ev.get("method"):
            raise ValueError("verification_failed")
        return {"output": state["output"], "evidence": ev}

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
    def __init__(self, provider: Provider | None = None, tool: RegisteredTool = VERSION_TOOL,
                 conversation_provider=None):
        self.conversation_provider = conversation_provider
        self.audit = []
        self.provider = provider or DeterministicPlanner()
        tools = [tool]
        if tool is VERSION_TOOL:
            tools.extend(build_m05_tools())
        self.registry = {t.name: t for t in tools}
        self.graphs = {t.name: workflow(t) for t in tools}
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
        self.audit.append({"task_id": task.id, "event": event.event_type.value,
                           "tool": payload.get("tool"), "code": payload.get("code")})
        self.audit[:] = self.audit[-4096:]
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
            if self.conversation_provider is not None and reservation_owner is not None:
                # Explicit P1 compatibility capability, never used to answer arbitrary questions.
                import os
                p1 = request.message.strip().casefold().rstrip("?.")
                if not os.environ.get("DEVMATE_LLM_MODEL") and p1 in {"python version", "confirm python version"}:
                    actions = [self.provider.plan(request.message)]
                else:
                    async with asyncio.timeout(32):
                        task.worker = asyncio.create_task(self.conversation_provider.interpret(
                            request.message, request.conversation_id or "default", self.registry))
                        turn = await task.worker
                    if not turn.actions:
                        task.reply = turn.reply
                        task.result_kind = "conversation"
                        task.status = TaskStatus.COMPLETED
                        self.event(task, "task_completed", result_kind="conversation")
                        self.remember(task)
                        return task.response()
                    actions = turn.actions
            else:
                actions = [self.provider.plan(request.message)]
            if not 1 <= len(actions) <= 4:
                raise ValueError("plan_limit")
            validated = []
            for proposal in actions:
                action = Action.model_validate(proposal)
                tool = self.registry[action.name]
                if not tool.enabled:
                    raise ValueError("tool_disabled")
                tool.input_schema.model_validate(action.arguments.model_dump(exclude_none=True))
                validated.append(action)
            task.actions = tuple(validated)
            task.action = task.actions[0]
        except asyncio.CancelledError:
            self.cancel(task)
            raise
        except TimeoutError:
            self.fail(task, "llm_timeout")
            return task.response()
        except (ValueError, KeyError) as exc:
            code = str(exc)
            self.fail(task, code if code.startswith("llm_") else "unsupported_plan")
            return task.response()
        except Exception:
            self.fail(task, "planner_failed")
            return task.response()
        self.event(task, "plan_created", tool=task.action.name)
        if any(self.registry[a.name].needs_approval(a) for a in task.actions):
            task.status = TaskStatus.AWAITING_APPROVAL
            task.approval = secrets.token_urlsafe(32)
            task.approval_binding = self.binding(task)
            task.expires = monotonic() + 120
            task.reply = "Allow " + "; ".join(a.name + " " + a.arguments.model_dump_json() for a in task.actions) + "?"
            self.event(task, "approval_required")
        else:
            await self.run(task)
        return task.response()

    @staticmethod
    def binding(task):
        return json.dumps([a.model_dump() for a in task.actions], sort_keys=True)

    def remember(self, task):
        if self.conversation_provider and hasattr(self.conversation_provider, "remember"):
            self.conversation_provider.remember(task.request.conversation_id or "default",
                                                task.request.message, task.reply)


    async def run(self, task):
        tool = self.registry[task.action.name]
        task.status = TaskStatus.EXECUTING
        task.reply = f"Executing {tool.name}"

        async def work():
            try:
                async with asyncio.timeout(sum(self.registry[a.name].timeout_seconds for a in (task.actions or (task.action,)))):
                    results = []
                    for action in task.actions or (task.action,):
                        tool = self.registry[action.name]
                        if not tool.enabled:
                            raise ValueError("tool_disabled")
                        self.event(task, "tool_started", tool=tool.name)
                        verified_out = None
                        verified_ev = {}
                        async with asyncio.timeout(tool.timeout_seconds):
                            async for update in self.graphs[tool.name].astream(
                                {"args": action.arguments.model_dump(exclude_none=True)}, stream_mode="updates"
                            ):
                                if "execute" in update:
                                    self.event(task, "tool_completed", tool=tool.name)
                                if "verify" in update:
                                    verified_out = update["verify"]["output"]
                                    verified_ev = update["verify"].get("evidence") or {}
                        if tool.name == "runtime.python_version":
                            results.append(f"Verified Python {verified_out}")
                        else:
                            detail = verified_ev.get("details") or json.dumps(verified_out)
                            results.append(f"{tool.name}: {detail}")
                task.reply = "; ".join(results)
                task.result_kind = "verified_tool"
                task.status = TaskStatus.COMPLETED
                self.event(task, "task_completed", tool=tool.name,
                           observed_version=verified_out if tool.name == "runtime.python_version" else None)
                self.remember(task)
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
        if task.approval_binding != self.binding(task):
            self.fail(task, "approval_action_changed")
            raise HTTPException(409, "approval_action_changed")
        task.approval = None
        if request.approved:
            await self.run(task)
        else:
            self.cancel(task)
        return task
