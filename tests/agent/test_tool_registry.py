"""Foundation tests for ToolRegistry and BaseTool contract."""

import pytest
from pydantic import BaseModel, Field

from backend.agent.tool_registry import ToolNotRegisteredError, ToolRegistry
from shared.contracts.tool_contract import (
    BaseTool,
    ToolCategory,
    ToolExecutionStatus,
    ToolResult,
)


class _DummyInput(BaseModel):
    text: str = Field(..., min_length=1)


class _DummyTool(BaseTool):
    name = "dummy_echo"
    description = "Echoes text for contract testing."
    category = ToolCategory.COMPUTER
    requires_approval = False
    input_schema = _DummyInput

    def execute(self, params: BaseModel) -> ToolResult:
        validated = _DummyInput.model_validate(params)
        return ToolResult(
            tool_name=self.name,
            status=ToolExecutionStatus.SUCCESS,
            output={"echo": validated.text},
        )


def test_tool_registry_executes_valid_tool() -> None:
    registry = ToolRegistry()
    registry.register(_DummyTool())

    result = registry.execute_tool("dummy_echo", {"text": "hello"})
    assert result.status == ToolExecutionStatus.SUCCESS
    assert result.output == {"echo": "hello"}
    assert result.verification is not None
    assert result.verification.verified is True


def test_tool_registry_rejects_invalid_arguments() -> None:
    registry = ToolRegistry()
    registry.register(_DummyTool())

    result = registry.execute_tool("dummy_echo", {"text": ""})
    assert result.status == ToolExecutionStatus.ERROR
    assert result.error is not None


def test_tool_registry_rejects_unregistered_tool() -> None:
    registry = ToolRegistry()
    with pytest.raises(ToolNotRegisteredError):
        registry.execute_tool("unregistered_tool", {})
