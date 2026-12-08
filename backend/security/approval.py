"""Approval policy and security foundation (owned by Bal)."""

from dataclasses import dataclass, field
from typing import Optional


# Actions that always require explicit user confirmation before execution.
APPROVAL_REQUIRED_ACTIONS = frozenset(
    {
        "whatsapp_send_message",
        "gmail_send_email",
        "destructive_file_operation",
    }
)


@dataclass
class PendingApproval:
    """Represents a paused action waiting for explicit user confirmation."""

    approval_id: str
    task_id: str
    action_name: str
    summary: str
    resolved: bool = False
    approved: Optional[bool] = None


@dataclass
class ApprovalManager:
    """Tracks pending approval requests for sensitive operations."""

    pending: dict[str, PendingApproval] = field(default_factory=dict)

    def requires_approval(self, action_name: str) -> bool:
        """Return True if the given action requires explicit user confirmation."""
        return action_name in APPROVAL_REQUIRED_ACTIONS

    def create_request(self, approval_id: str, task_id: str, action_name: str, summary: str) -> PendingApproval:
        """Register a new pending approval request."""
        item = PendingApproval(
            approval_id=approval_id,
            task_id=task_id,
            action_name=action_name,
            summary=summary,
        )
        self.pending[approval_id] = item
        return item

    def resolve(self, approval_id: str, approved: bool) -> Optional[PendingApproval]:
        """Resolve a pending approval request if it exists."""
        item = self.pending.get(approval_id)
        if item is None:
            return None
        item.resolved = True
        item.approved = approved
        return item
