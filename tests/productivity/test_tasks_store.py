"""Tests for M06 local SQLite tasks, reminders, timers, alarms, and summaries."""

from backend.tools.productivity.tasks_store import (
    complete_local_task,
    create_local_task,
    get_productivity_summary,
    list_local_tasks,
    list_scheduled_items,
    schedule_reminder_or_timer,
)
from shared.contracts.tool_contract import ToolExecutionStatus


def test_local_tasks_reminders_timers_and_summary(tmp_path) -> None:
    db = tmp_path / "prod.db"

    t1 = create_local_task("Finish M06 tests", notes="Use pytest", db_path=db)
    t2 = create_local_task("Start M09 voice", db_path=db)
    assert t1.status == ToolExecutionStatus.SUCCESS
    assert t2.status == ToolExecutionStatus.SUCCESS

    t1_id = t1.output["task"]["id"]
    done = complete_local_task(t1_id, db_path=db)
    assert done.status == ToolExecutionStatus.SUCCESS
    assert done.output["task"]["status"] == "completed"

    pending = list_local_tasks(status="pending", db_path=db)
    assert pending.output["count"] == 1
    assert pending.output["tasks"][0]["title"] == "Start M09 voice"

    rem = schedule_reminder_or_timer("reminder", "Drink water", duration_seconds=600, db_path=db)
    tmr = schedule_reminder_or_timer("timer", "Pomodoro", duration_seconds=1500, db_path=db)
    alm = schedule_reminder_or_timer("alarm", "Standup", trigger_at="2026-12-18T09:00:00+00:00", db_path=db)
    assert rem.status == ToolExecutionStatus.SUCCESS
    assert tmr.status == ToolExecutionStatus.SUCCESS
    assert alm.status == ToolExecutionStatus.SUCCESS

    bad_kind = schedule_reminder_or_timer("invalid", "x", duration_seconds=10, db_path=db)
    assert bad_kind.error_code == "invalid_schedule_kind"

    scheduled = list_scheduled_items(db_path=db)
    assert scheduled.output["count"] == 3

    summary = get_productivity_summary(db_path=db)
    assert summary.status == ToolExecutionStatus.SUCCESS
    assert summary.output["pending_count"] == 1
    assert summary.output["completed_count"] == 1
    assert summary.output["scheduled_count"] == 3
