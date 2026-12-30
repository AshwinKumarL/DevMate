"""M06 Local SQLite Persistence for Tasks, Reminders, Timers, and Alarms (Ashwin).

All productivity records remain strictly local by default and are never part of
portable cloud identity backup.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3

from shared.contracts.tool_contract import ToolAdapterResult, ToolEvidence, ToolExecutionStatus


def default_productivity_db() -> Path:
    db_dir = Path.home() / ".devmate"
    db_dir.mkdir(parents=True, exist_ok=True)
    return db_dir / "productivity.db"


def _connect(db_path: str | Path | None = None) -> sqlite3.Connection:
    path = Path(db_path) if db_path is not None else default_productivity_db()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS local_tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            due_at TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            completed_at TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS scheduled_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT NOT NULL,
            label TEXT NOT NULL,
            trigger_at TEXT NOT NULL,
            duration_seconds INTEGER,
            status TEXT NOT NULL DEFAULT 'scheduled',
            created_at TEXT NOT NULL
        )
        """
    )
    conn.commit()
    return conn


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def create_local_task(
    title: str,
    due_at: str | None = None,
    notes: str = "",
    db_path: str | Path | None = None,
) -> ToolAdapterResult:
    clean_title = (title or "").strip()
    if not clean_title:
        return ToolAdapterResult(
            tool_name="create_local_task",
            status=ToolExecutionStatus.ERROR,
            error_code="invalid_title",
            error_message="Task title must be non-empty.",
        )

    now = _utc_now_iso()
    with _connect(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO local_tasks (title, status, due_at, notes, created_at) VALUES (?, 'pending', ?, ?, ?)",
            (clean_title, due_at, notes, now),
        )
        task_id = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM local_tasks WHERE id = ?", (task_id,)).fetchone()

    if row is None:
        return ToolAdapterResult(
            tool_name="create_local_task",
            status=ToolExecutionStatus.ERROR,
            error_code="verification_failed",
            error_message="Task insert could not be verified in SQLite.",
        )

    item = dict(row)
    return ToolAdapterResult(
        tool_name="create_local_task",
        status=ToolExecutionStatus.SUCCESS,
        output={"task": item},
        evidence=ToolEvidence(
            method="sqlite",
            observed_text=clean_title,
            details=f"Created and verified local task #{task_id}.",
        ),
    )


def complete_local_task(task_id: int, db_path: str | Path | None = None) -> ToolAdapterResult:
    now = _utc_now_iso()
    with _connect(db_path) as conn:
        cur = conn.execute(
            "UPDATE local_tasks SET status = 'completed', completed_at = ? WHERE id = ?",
            (now, task_id),
        )
        if cur.rowcount == 0:
            return ToolAdapterResult(
                tool_name="complete_local_task",
                status=ToolExecutionStatus.ERROR,
                error_code="task_not_found",
                error_message=f"No local task found with id={task_id}.",
            )
        row = conn.execute("SELECT * FROM local_tasks WHERE id = ?", (task_id,)).fetchone()

    if row is None or row["status"] != "completed":
        return ToolAdapterResult(
            tool_name="complete_local_task",
            status=ToolExecutionStatus.ERROR,
            error_code="verification_failed",
            error_message="Task completion state could not be verified.",
        )

    return ToolAdapterResult(
        tool_name="complete_local_task",
        status=ToolExecutionStatus.SUCCESS,
        output={"task": dict(row)},
        evidence=ToolEvidence(
            method="sqlite",
            observed_text=row["title"],
            details=f"Marked local task #{task_id} completed.",
        ),
    )


def list_local_tasks(
    status: str | None = None,
    db_path: str | Path | None = None,
) -> ToolAdapterResult:
    with _connect(db_path) as conn:
        if status in {"pending", "completed"}:
            rows = conn.execute(
                "SELECT * FROM local_tasks WHERE status = ? ORDER BY id DESC", (status,)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM local_tasks ORDER BY id DESC").fetchall()

    tasks = [dict(r) for r in rows]
    return ToolAdapterResult(
        tool_name="list_local_tasks",
        status=ToolExecutionStatus.SUCCESS,
        output={"tasks": tasks, "count": len(tasks)},
        evidence=ToolEvidence(
            method="sqlite",
            details=f"Listed {len(tasks)} local task(s).",
        ),
    )


def schedule_reminder_or_timer(
    kind: str,
    label: str,
    trigger_at: str | None = None,
    duration_seconds: int | None = None,
    db_path: str | Path | None = None,
) -> ToolAdapterResult:
    normalized = (kind or "").strip().lower()
    if normalized not in {"reminder", "timer", "alarm"}:
        return ToolAdapterResult(
            tool_name="schedule_reminder_or_timer",
            status=ToolExecutionStatus.ERROR,
            error_code="invalid_schedule_kind",
            error_message="Kind must be 'reminder', 'timer', or 'alarm'.",
        )

    clean_label = (label or "").strip()
    if not clean_label:
        return ToolAdapterResult(
            tool_name="schedule_reminder_or_timer",
            status=ToolExecutionStatus.ERROR,
            error_code="invalid_label",
            error_message="Label must be non-empty.",
        )

    if duration_seconds is not None:
        if isinstance(duration_seconds, bool) or duration_seconds <= 0:
            return ToolAdapterResult(
                tool_name="schedule_reminder_or_timer",
                status=ToolExecutionStatus.ERROR,
                error_code="invalid_duration",
                error_message="duration_seconds must be a positive integer.",
            )
        resolved_trigger = (datetime.now(timezone.utc) + timedelta(seconds=duration_seconds)).isoformat()
    elif trigger_at and trigger_at.strip():
        resolved_trigger = trigger_at.strip()
    else:
        return ToolAdapterResult(
            tool_name="schedule_reminder_or_timer",
            status=ToolExecutionStatus.ERROR,
            error_code="missing_trigger",
            error_message="Provide either duration_seconds or trigger_at.",
        )

    now = _utc_now_iso()
    with _connect(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO scheduled_items (kind, label, trigger_at, duration_seconds, status, created_at)
            VALUES (?, ?, ?, ?, 'scheduled', ?)
            """,
            (normalized, clean_label, resolved_trigger, duration_seconds, now),
        )
        item_id = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM scheduled_items WHERE id = ?", (item_id,)).fetchone()

    if row is None:
        return ToolAdapterResult(
            tool_name="schedule_reminder_or_timer",
            status=ToolExecutionStatus.ERROR,
            error_code="verification_failed",
            error_message="Scheduled item could not be verified in SQLite.",
        )

    return ToolAdapterResult(
        tool_name="schedule_reminder_or_timer",
        status=ToolExecutionStatus.SUCCESS,
        output={"item": dict(row)},
        evidence=ToolEvidence(
            method="sqlite",
            observed_text=clean_label,
            details=f"Scheduled {normalized} #{item_id} for {resolved_trigger}.",
        ),
    )


def list_scheduled_items(
    kind: str | None = None,
    status: str | None = None,
    db_path: str | Path | None = None,
) -> ToolAdapterResult:
    clauses: list[str] = []
    params: list[str] = []
    if kind:
        clauses.append("kind = ?")
        params.append(kind.strip().lower())
    if status:
        clauses.append("status = ?")
        params.append(status.strip().lower())

    sql = "SELECT * FROM scheduled_items"
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY id DESC"

    with _connect(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()

    items = [dict(r) for r in rows]
    return ToolAdapterResult(
        tool_name="list_scheduled_items",
        status=ToolExecutionStatus.SUCCESS,
        output={"items": items, "count": len(items)},
        evidence=ToolEvidence(
            method="sqlite",
            details=f"Listed {len(items)} scheduled item(s).",
        ),
    )


def get_productivity_summary(db_path: str | Path | None = None) -> ToolAdapterResult:
    """Return pending-task follow-ups, completed-work summary, and scheduled reminders/timers."""
    with _connect(db_path) as conn:
        pending = [dict(r) for r in conn.execute("SELECT * FROM local_tasks WHERE status = 'pending' ORDER BY id ASC").fetchall()]
        completed = [dict(r) for r in conn.execute("SELECT * FROM local_tasks WHERE status = 'completed' ORDER BY completed_at DESC LIMIT 10").fetchall()]
        scheduled = [dict(r) for r in conn.execute("SELECT * FROM scheduled_items WHERE status = 'scheduled' ORDER BY trigger_at ASC").fetchall()]

    return ToolAdapterResult(
        tool_name="get_productivity_summary",
        status=ToolExecutionStatus.SUCCESS,
        output={
            "pending_count": len(pending),
            "completed_count": len(completed),
            "scheduled_count": len(scheduled),
            "pending_tasks": pending,
            "recent_completed_tasks": completed,
            "scheduled_items": scheduled,
        },
        evidence=ToolEvidence(
            method="sqlite",
            details=(
                f"Summary: {len(pending)} pending, {len(completed)} recent completed, "
                f"{len(scheduled)} scheduled."
            ),
        ),
    )
