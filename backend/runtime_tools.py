"""The P1 allowlist, typed plans, adapter and independent observation."""
import platform
import sys
from dataclasses import dataclass
from typing import Awaitable, Callable, Literal, Protocol

from pydantic import BaseModel, ConfigDict
from shared.contracts.tool_contract import ToolAdapterResult, ToolEvidence, ToolExecutionStatus


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class EmptyArgs(StrictModel):
    pass


class Action(StrictModel):
    name: str
    arguments: EmptyArgs
    ask_first: bool = False


class Provider(Protocol):
    def plan(self, message: str) -> Action: ...


class DeterministicPlanner:
    def plan(self, message: str) -> Action:
        text = message.strip().casefold().rstrip("?.")
        if text not in {"python version", "confirm python version"}:
            raise ValueError("unsupported_request")
        return Action(name="runtime.python_version", arguments=EmptyArgs(),
                      ask_first=text.startswith("confirm "))


class VersionResult(StrictModel):
    version: str


async def read_version(args: EmptyArgs) -> ToolAdapterResult:
    return ToolAdapterResult(tool_name="runtime.python_version", status=ToolExecutionStatus.SUCCESS,
                             output=VersionResult(version=platform.python_version()).model_dump())


async def observe_version() -> ToolEvidence:
    return ToolEvidence(method="sys.version", observed_text=sys.version.split()[0])


@dataclass(frozen=True)
class RegisteredTool:
    name: str
    risk: Literal["read_only", "approval_required"]
    execute: Callable[[EmptyArgs], Awaitable[ToolAdapterResult]]
    observe: Callable[[], Awaitable[ToolEvidence]]
    timeout_seconds: float = 3
    input_schema: type[StrictModel] = EmptyArgs
    output_schema: type[StrictModel] = VersionResult
    enabled: bool = True

    def needs_approval(self, action: Action) -> bool:
        return self.risk != "read_only" or action.ask_first


VERSION_TOOL = RegisteredTool("runtime.python_version", "read_only", read_version, observe_version)
