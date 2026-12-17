"""M06 Email Drafting and Approval-Gated Sending Workflows (Ashwin)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import re
import sqlite3
from typing import Callable

from backend.tools.productivity.tasks_store import default_productivity_db
from shared.contracts.tool_contract import ToolAdapterResult, ToolEvidence, ToolExecutionStatus

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _connect(db_path: str | Path | None = None) -> sqlite3.Connection:
    path = Path(db_path) if db_path is not None else default_productivity_db()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS email_drafts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            recipient TEXT NOT NULL,
            subject TEXT NOT NULL,
            body TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft',
            created_at TEXT NOT NULL,
            sent_at TEXT
        )
        """
    )
    conn.commit()
    return conn


def draft_email(
    recipient: str,
    subject: str,
    body: str,
    db_path: str | Path | None = None,
) -> ToolAdapterResult:
    """Create a local email draft in SQLite and verify readback."""
    to_addr = (recipient or "").strip()
    if not _EMAIL_RE.match(to_addr):
        return ToolAdapterResult(
            tool_name="draft_email",
            status=ToolExecutionStatus.ERROR,
            error_code="invalid_recipient",
            error_message=f"Invalid recipient email address: '{recipient}'.",
        )

    clean_subject = (subject or "").strip()
    if not clean_subject:
        return ToolAdapterResult(
            tool_name="draft_email",
            status=ToolExecutionStatus.ERROR,
            error_code="invalid_subject",
            error_message="Email subject must be non-empty.",
        )

    now = datetime.now(timezone.utc).isoformat()
    with _connect(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO email_drafts (recipient, subject, body, status, created_at) VALUES (?, ?, ?, 'draft', ?)",
            (to_addr, clean_subject, body or "", now),
        )
        draft_id = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM email_drafts WHERE id = ?", (draft_id,)).fetchone()

    if row is None:
        return ToolAdapterResult(
            tool_name="draft_email",
            status=ToolExecutionStatus.ERROR,
            error_code="verification_failed",
            error_message="Email draft could not be verified in SQLite.",
        )

    return ToolAdapterResult(
        tool_name="draft_email",
        status=ToolExecutionStatus.SUCCESS,
        output={"draft": dict(row)},
        evidence=ToolEvidence(
            method="sqlite",
            observed_text=clean_subject,
            details=f"Saved email draft #{draft_id} to {to_addr}.",
        ),
    )


def list_email_drafts(db_path: str | Path | None = None) -> ToolAdapterResult:
    """List locally stored email drafts."""
    with _connect(db_path) as conn:
        rows = conn.execute("SELECT * FROM email_drafts ORDER BY id DESC").fetchall()

    drafts = [dict(r) for r in rows]
    return ToolAdapterResult(
        tool_name="list_email_drafts",
        status=ToolExecutionStatus.SUCCESS,
        output={"drafts": drafts, "count": len(drafts)},
        evidence=ToolEvidence(
            method="sqlite",
            details=f"Listed {len(drafts)} local email draft(s).",
        ),
    )


def send_email_draft(
    draft_id: int,
    transport_fn: Callable[[str, str, str], bool] | None = None,
    db_path: str | Path | None = None,
) -> ToolAdapterResult:
    """Send a previously saved email draft (approval-gated; requires configured transport)."""
    with _connect(db_path) as conn:
        row = conn.execute("SELECT * FROM email_drafts WHERE id = ?", (draft_id,)).fetchone()
        if row is None:
            return ToolAdapterResult(
                tool_name="send_email_draft",
                status=ToolExecutionStatus.ERROR,
                error_code="draft_not_found",
                error_message=f"No email draft found with id={draft_id}.",
            )

        if transport_fn is None:
            return ToolAdapterResult(
                tool_name="send_email_draft",
                status=ToolExecutionStatus.UNSUPPORTED,
                error_code="email_provider_not_configured",
                error_message="No connected email transport is configured; draft remains saved locally.",
                evidence=ToolEvidence(
                    method="sqlite",
                    details=f"Draft #{draft_id} preserved unsent (no email transport configured).",
                ),
            )

        sent = bool(transport_fn(row["recipient"], row["subject"], row["body"]))
        if not sent:
            return ToolAdapterResult(
                tool_name="send_email_draft",
                status=ToolExecutionStatus.ERROR,
                error_code="send_failed",
                error_message="Email transport did not confirm delivery.",
            )

        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            "UPDATE email_drafts SET status = 'sent', sent_at = ? WHERE id = ?",
            (now, draft_id),
        )
        updated = conn.execute("SELECT * FROM email_drafts WHERE id = ?", (draft_id,)).fetchone()

    return ToolAdapterResult(
        tool_name="send_email_draft",
        status=ToolExecutionStatus.SUCCESS,
        output={"draft": dict(updated) if updated else {}},
        evidence=ToolEvidence(
            method="email_transport",
            observed_text=row["subject"],
            details=f"Sent and verified draft #{draft_id} to {row['recipient']}.",
        ),
    )
