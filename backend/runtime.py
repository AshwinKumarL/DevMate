"""Single-event-loop task ownership and bounded execution of validated P1 plans."""
import asyncio
import json
import logging
import math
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
from backend.runtime_tools import Action, DeterministicPlanner, Provider, RegisteredTool, VERSION_TOOL, VersionResult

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
    output: dict
    evidence: dict
    verified_reply: str


def workflow(tool: RegisteredTool):
    async def execute(state):
        args = tool.input_schema.model_validate_json(json.dumps(state["args"]))
        envelope = ToolAdapterResult.model_validate(await tool.execute(args))
        if envelope.tool_name != tool.name or envelope.status != ToolExecutionStatus.SUCCESS:
            raise ValueError("tool_failed")
        result = tool.output_schema.model_validate(envelope.output)
        evidence = envelope.evidence if tool.observe is None else None
        return {"output": result.model_dump(), "evidence": evidence.model_dump() if evidence else {}}

    async def observe(state):
        if tool.observe is None:
            if not state["evidence"]:
                raise ValueError("verification_failed")
            return {"evidence": state["evidence"]}
        evidence = ToolEvidence.model_validate(await tool.observe())
        return {"evidence": evidence.model_dump()}

    def verify(state):
        output = tool.output_schema.model_validate(state["output"])
        evidence = ToolEvidence.model_validate(state["evidence"])
        if tool.verify:
            reply = tool.verify(output, evidence)
            if tool.observe is None:
                reply = f"{tool.name}: {reply}"
            return {"verified_reply": reply[:1800]}
        if not isinstance(output, VersionResult) or output.version != evidence.observed_text:
            raise ValueError("verification_failed")
        return {"verified_reply": f"Verified Python {output.version}"}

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
                 conversation_provider=None, *, additional_tools: tuple[RegisteredTool, ...] = ()):
        self.conversation_provider = conversation_provider
        self.audit = []
        self.provider = provider or DeterministicPlanner()
        tools = (tool, *additional_tools)
        if tool is VERSION_TOOL:
            from backend.runtime_m05 import build_m05_tools
            tools += tuple(build_m05_tools())
        self.registry = {entry.name: entry for entry in tools}
        if len(self.registry) != len(tools):
            raise ValueError("duplicate_tool_name")
        for entry in tools:
            if not math.isfinite(entry.timeout_seconds) or entry.timeout_seconds <= 0:
                raise ValueError("invalid_tool_timeout")
            if entry.verify is None and (entry.name != VERSION_TOOL.name or entry.output_schema is not VersionResult):
                raise ValueError("tool_verifier_required")
        self.graphs = {entry.name: workflow(entry) for entry in tools}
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
                args = tool.input_schema.model_validate_json(json.dumps(action.arguments))
                validated.append(Action(name=action.name, ask_first=action.ask_first,
                                        arguments=args.model_dump(mode="json")))
            task.actions = tuple(validated)
            if len(self.binding(task)) > 1400:
                raise ValueError("plan_too_large")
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
            task.reply = "Allow " + "; ".join(
                a.name + " " + json.dumps(a.arguments, ensure_ascii=True) for a in task.actions) + "?"
            self.event(task, "approval_required")
        else:
            await self.run(task)
        return task.response()

    @staticmethod
    def binding(task):
        return json.dumps([a.model_dump() for a in task.actions], sort_keys=True)

    def remember(self, task):
        if any(self.registry[action.name].observe is None for action in task.actions):
            # Keep local file, window and email observations out of hosted context.
            return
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
                    payload = {}
                    for action in task.actions or (task.action,):
                        tool = self.registry[action.name]
                        if not tool.enabled:
                            raise ValueError("tool_disabled")
                        self.event(task, "tool_started", tool=tool.name)
                        async with asyncio.timeout(tool.timeout_seconds):
                            async for update in self.graphs[tool.name].astream(
                                {"args": action.arguments}, stream_mode="updates"
                            ):
                                if "execute" in update:
                                    self.event(task, "tool_completed", tool=tool.name)
                                if "verify" in update:
                                    reply = update["verify"]["verified_reply"]
                                    results.append(reply)
                                    if tool.name == VERSION_TOOL.name:
                                        payload["observed_version"] = reply.removeprefix("Verified Python ")
                                    else:
                                        payload.pop("observed_version", None)
                if len(results) != len(task.actions or (task.action,)):
                    raise ValueError("verification_failed")
                task.reply = "; ".join(results)[:1800]
                task.result_kind = "verified_tool"
                task.status = TaskStatus.COMPLETED
                self.event(task, "task_completed", tool=tool.name, **payload)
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
