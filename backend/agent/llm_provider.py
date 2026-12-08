"""Abstract LLM provider interface (owned by Bal).

All LLM integrations must implement this interface so providers remain swappable
and API keys stay strictly inside the Python backend.
"""

from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel


class LLMToolCall(BaseModel):
    """Structured tool call returned by an LLM provider."""

    tool_name: str
    arguments: dict[str, Any]


class LLMResponse(BaseModel):
    """Normalized response from an LLM provider."""

    text: str = ""
    tool_calls: list[LLMToolCall] = []


class LLMProvider(ABC):
    """Interface for LLM providers supporting structured tool calling."""

    @abstractmethod
    async def complete_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMResponse:
        """Send conversation messages and tool schemas to the LLM and return a structured response."""
