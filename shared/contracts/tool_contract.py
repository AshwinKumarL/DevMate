"""Common tool contract for all DevMate computer, screen, window, app, and browser tools."""

from abc import ABC, abstractmethod
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


class ToolCategory(str, Enum):
    """Approved MVP tool categories."""

    COMPUTER = "computer"
    SCREEN = "screen"
    WINDOW = "window"
    APPLICATIONS = "applications"
    BROWSER = "browser"


class ToolExecutionStatus(str, Enum):
    """Outcome status of a tool invocation."""

    SUCCESS = "success"
    ERROR = "error"
    DENIED = "denied"
    REQUIRES_APPROVAL = "requires_approval"


class VerificationResult(BaseModel):
    """Post-execution verification result."""

    verified: bool
    method: str = Field(..., description="How verification was performed, e.g. 'ui_automation' or 'window_title'.")
    details: Optional[str] = None


class ToolResult(BaseModel):
    """Predictable output structure returned by every DevMate tool."""

    tool_name: str
    status: ToolExecutionStatus
    output: dict[str, Any] = Field(default_factory=dict)
    error: Optional[str] = None
    verification: Optional[VerificationResult] = None


class BaseTool(ABC):
    """Abstract base class that every registered DevMate tool must implement."""

    name: str
    description: str
    category: ToolCategory
    requires_approval: bool = False
    input_schema: type[BaseModel]

    @abstractmethod
    def execute(self, params: BaseModel) -> ToolResult:
        """Execute the tool with validated Pydantic parameters."""

    def verify(self, params: BaseModel, result: ToolResult) -> VerificationResult:
        """Verify execution outcome where applicable. Subclasses may override."""
        return VerificationResult(
            verified=result.status == ToolExecutionStatus.SUCCESS,
            method="default_status_check",
            details=result.error,
        )
