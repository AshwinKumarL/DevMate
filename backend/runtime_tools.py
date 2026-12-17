"""The P1 allowlist, typed plans, adapter and independent observation."""
import json
import platform
import sys
from dataclasses import dataclass
from typing import Awaitable, Callable, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, JsonValue
from shared.contracts.tool_contract import ToolAdapterResult, ToolEvidence, ToolExecutionStatus


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class EmptyArgs(StrictModel):
    pass


class Action(StrictModel):
    name: str = Field(min_length=1, max_length=128)
    arguments: dict[str, JsonValue]
    ask_first: bool = False


class Provider(Protocol):
    def plan(self, message: str) -> Action: ...


class DeterministicPlanner:
    def plan(self, message: str) -> Action:
        text = message.strip().casefold().rstrip("?.")
        if text not in {"python version", "confirm python version"}:
            raise ValueError("unsupported_request")
        return Action(name="runtime.python_version", arguments={},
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
    execute: Callable[[StrictModel], Awaitable[ToolAdapterResult]]
    observe: Callable[[], Awaitable[ToolEvidence]] | None
    timeout_seconds: float = 3
    input_schema: type[StrictModel] = EmptyArgs
    output_schema: type[StrictModel] = VersionResult
    enabled: bool = True
    verify: Callable[[StrictModel, ToolEvidence], str] | None = None

    def needs_approval(self, action: Action) -> bool:
        return self.risk != "read_only" or action.ask_first


VERSION_TOOL = RegisteredTool("runtime.python_version", "read_only", read_version, observe_version)


class OperatingSystemResult(StrictModel):
    system: str


async def read_operating_system(_: EmptyArgs) -> ToolAdapterResult:
    return ToolAdapterResult(tool_name="runtime.operating_system", status=ToolExecutionStatus.SUCCESS,
                             output=OperatingSystemResult(system=platform.system()).model_dump())


async def observe_operating_system() -> ToolEvidence:
    return ToolEvidence(method="sys.platform", observed_text=sys.platform)


def verify_operating_system(output: OperatingSystemResult, evidence: ToolEvidence) -> str:
    expected = {"win32": "Windows", "linux": "Linux", "darwin": "Darwin"}
    if evidence.method != "sys.platform" or expected.get(evidence.observed_text) != output.system:
        raise ValueError("verification_failed")
    return f"Verified operating system: {output.system}"


OPERATING_SYSTEM_TOOL = RegisteredTool(
    "runtime.operating_system", "read_only", read_operating_system, observe_operating_system,
    output_schema=OperatingSystemResult, verify=verify_operating_system,
)


class AdapterOutput(StrictModel):
    data: dict[str, JsonValue]


def verify_adapter_observation(output: AdapterOutput, evidence: ToolEvidence) -> str:
    if not evidence.method.strip() or not (
        evidence.details or evidence.observed_text or evidence.window_title
        or evidence.screenshot_path or evidence.accessible_controls
    ):
        raise ValueError("verification_failed")
    return evidence.details or evidence.observed_text or json.dumps(output.data, ensure_ascii=False)
