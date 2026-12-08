"""M01 Tool Adapter & Observation Evidence Contract (Draft for BAL M04/M03 integration)."""

from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


class ToolExecutionStatus(str, Enum):
    SUCCESS = "success"
    UNSUPPORTED = "unsupported"
    ERROR = "error"


class ToolEvidence(BaseModel):
    """Structured observation/verification evidence produced by M05 adapters."""

    method: str = Field(..., description="e.g., 'uia', 'window_title', 'ocr', 'playwright'")
    window_title: Optional[str] = None
    app_name: Optional[str] = None
    observed_text: Optional[str] = None
    screenshot_path: Optional[str] = None
    accessible_controls: list[str] = Field(default_factory=list)
    details: Optional[str] = None


class ToolAdapterResult(BaseModel):
    """Structured result returned by M05 computer/app adapters."""

    tool_name: str
    status: ToolExecutionStatus
    output: dict[str, Any] = Field(default_factory=dict)
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    evidence: Optional[ToolEvidence] = None
