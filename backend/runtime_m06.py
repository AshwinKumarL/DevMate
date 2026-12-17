"""Bridge registering Ashwin's M06 productivity & system-awareness tools."""

from __future__ import annotations

import asyncio
from typing import Any

from backend.runtime_tools import RegisteredTool, StrictModel
from backend.tools.productivity import (
    browser_open_and_summarize,
    browser_search_and_read,
    complete_local_task,
    create_local_task,
    create_note_or_file,
    create_word_document,
    draft_email,
    get_productivity_summary,
    get_system_metrics,
    list_email_drafts,
    list_local_tasks,
    list_scheduled_items,
    schedule_reminder_or_timer,
    send_email_draft,
)
from shared.contracts.tool_contract import ToolAdapterResult, ToolEvidence


class NoteFileArgs(StrictModel):
    target: str
    text: str


class WordDocArgs(StrictModel):
    target: str
    text: str


class TaskCreateArgs(StrictModel):
    target: str
    text: str | None = None


class TaskIdArgs(StrictModel):
    clicks: int


class ScheduleArgs(StrictModel):
    target: str
    text: str
    clicks: int | None = None


class QueryArgs(StrictModel):
    target: str


class DraftEmailArgs(StrictModel):
    target: str
    text: str


class GenericResult(StrictModel):
    pass


def _wrap_sync(tool_name: str, fn: Any):
    async def _exec(args: Any) -> ToolAdapterResult:
        raw = args.model_dump(exclude_none=True)
        res: ToolAdapterResult = await asyncio.to_thread(fn, **raw)
        return res.model_copy(update={"tool_name": tool_name})

    async def _observe() -> ToolEvidence:
        return ToolEvidence(method="m06_adapter", details=f"Observed {tool_name} execution.")

    return _exec, _observe


def build_m06_tools() -> list[RegisteredTool]:
    """Return RegisteredTool wrappers for Ashwin's M06 capabilities."""
    specs: list[tuple[str, str, type[StrictModel], Any, float]] = [
        ("m06.create_note", "read_only", NoteFileArgs, lambda target, text: create_note_or_file(destination=target, content=text), 5.0),
        ("m06.create_word_doc", "read_only", WordDocArgs, lambda target, text: create_word_document(destination=target, title=target, paragraphs=[text]), 6.0),
        ("m06.create_task", "read_only", TaskCreateArgs, lambda target, text=None: create_local_task(title=target, notes=text or ""), 5.0),
        ("m06.complete_task", "read_only", TaskIdArgs, lambda clicks: complete_local_task(task_id=clicks), 5.0),
        ("m06.list_tasks", "read_only", StrictModel, list_local_tasks, 5.0),
        ("m06.schedule_item", "read_only", ScheduleArgs, lambda target, text, clicks=None: schedule_reminder_or_timer(kind=target, label=text, duration_seconds=clicks), 5.0),
        ("m06.list_scheduled", "read_only", StrictModel, list_scheduled_items, 5.0),
        ("m06.productivity_summary", "read_only", StrictModel, get_productivity_summary, 5.0),
        ("m06.system_metrics", "read_only", StrictModel, get_system_metrics, 5.0),
        ("m06.browser_search", "read_only", QueryArgs, lambda target: browser_search_and_read(query=target), 12.0),
        ("m06.browser_summarize", "read_only", QueryArgs, lambda target: browser_open_and_summarize(url=target), 12.0),
        ("m06.draft_email", "read_only", DraftEmailArgs, lambda target, text: draft_email(recipient=target, subject="Draft from DevMate", body=text), 5.0),
        ("m06.list_email_drafts", "read_only", StrictModel, list_email_drafts, 5.0),
        ("m06.send_email_draft", "approval_required", TaskIdArgs, lambda clicks: send_email_draft(draft_id=clicks), 8.0),
    ]

    registered: list[RegisteredTool] = []
    for name, risk, schema, fn, timeout in specs:
        exec_fn, obs_fn = _wrap_sync(name, fn)
        registered.append(
            RegisteredTool(
                name=name,
                risk=risk,  # type: ignore[arg-type]
                execute=exec_fn,
                observe=obs_fn,
                timeout_seconds=timeout,
                input_schema=schema,
                output_schema=GenericResult,
            )
        )
    return registered
