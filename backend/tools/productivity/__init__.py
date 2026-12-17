"""M06 Productivity Tools and System Awareness (Ashwin)."""

from backend.tools.productivity.browser_workflows import (
    browser_open_and_summarize,
    browser_search_and_read,
)
from backend.tools.productivity.email_workflows import (
    draft_email,
    list_email_drafts,
    send_email_draft,
)
from backend.tools.productivity.notes_files import (
    create_note_or_file,
    create_word_document,
)
from backend.tools.productivity.system_monitor import get_system_metrics
from backend.tools.productivity.tasks_store import (
    complete_local_task,
    create_local_task,
    get_productivity_summary,
    list_local_tasks,
    list_scheduled_items,
    schedule_reminder_or_timer,
)

__all__ = [
    "browser_open_and_summarize",
    "browser_search_and_read",
    "complete_local_task",
    "create_local_task",
    "create_note_or_file",
    "create_word_document",
    "draft_email",
    "get_productivity_summary",
    "get_system_metrics",
    "list_email_drafts",
    "list_local_tasks",
    "list_scheduled_items",
    "schedule_reminder_or_timer",
    "send_email_draft",
]
