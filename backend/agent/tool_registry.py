"""Restricted tool registry and argument validation (owned by Bal)."""

from typing import Any

from pydantic import ValidationError

from shared.contracts.tool_contract import BaseTool, ToolExecutionStatus, ToolResult


class ToolNotRegisteredError(KeyError):
    """Raised when attempting to invoke an unregistered tool."""


class ToolRegistry:
    """Central registry for validated, deterministic DevMate tools.

    Unrestricted shell or arbitrary code execution tools must never be registered here.
    """

    def __init__(self) -> None:
        self._tools: dict[str, BaseTool] = {}

    def register(self, tool: BaseTool) -> None:
        """Register a tool by its unique name."""
        if not tool.name:
            raise ValueError("Tool name must be non-empty.")
        if tool.name in self._tools:
            raise ValueError(f"Tool '{tool.name}' is already registered.")
        self._tools[tool.name] = tool

    def get(self, name: str) -> BaseTool:
        """Retrieve a registered tool or raise ToolNotRegisteredError."""
        if name not in self._tools:
            raise ToolNotRegisteredError(f"Tool '{name}' is not registered.")
        return self._tools[name]

    def list_tools(self) -> list[dict[str, Any]]:
        """Return metadata and JSON schemas for all registered tools."""
        return [
            {
                "name": tool.name,
                "description": tool.description,
                "category": tool.category.value,
                "requires_approval": tool.requires_approval,
                "parameters": tool.input_schema.model_json_schema(),
            }
            for tool in self._tools.values()
        ]

    def execute_tool(self, name: str, raw_args: dict[str, Any]) -> ToolResult:
        """Validate arguments against the tool's Pydantic schema and execute it."""
        tool = self.get(name)
        try:
            validated_params = tool.input_schema.model_validate(raw_args)
        except ValidationError as exc:
            return ToolResult(
                tool_name=name,
                status=ToolExecutionStatus.ERROR,
                error=f"Invalid arguments for '{name}': {exc}",
            )

        result = tool.execute(validated_params)
        if result.verification is None:
            result.verification = tool.verify(validated_params, result)
        return result
