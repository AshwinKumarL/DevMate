"""Bridge registering Ashwin's M05 tools into BAL's M04 RegisteredTool registry."""

from __future__ import annotations

import asyncio
from typing import Any

from backend.runtime_tools import AdapterOutput, RegisteredTool, StrictModel, verify_adapter_observation
from backend.tools.applications.antigravity import inspect_antigravity_ui
from backend.tools.computer.filesystem_readonly import list_project_files, read_project_file
from backend.tools.computer.input_fallback import (
    click_mouse,
    hotkey_fallback,
    move_mouse,
    press_key_fallback,
    scroll_mouse,
)
from backend.tools.computer.uia_controls import click_ui_control, inspect_ui_elements, set_ui_text
from backend.tools.computer.window_manager import (
    focus_window,
    get_active_window,
    launch_application,
    launch_named_notepad,
    list_open_windows,
    maximize_window,
    minimize_window,
)
from backend.tools.screen.capture import capture_screenshot
from shared.contracts.tool_contract import ToolAdapterResult


class TargetArgs(StrictModel):
    target: str | None = None


class LaunchArgs(StrictModel):
    target: str
    text: str | None = None


class PointArgs(StrictModel):
    x: int
    y: int


class ScrollArgs(StrictModel):
    clicks: int
    horizontal: bool = False


class HotkeyArgs(StrictModel):
    keys: list[str]


class UIAControlArgs(StrictModel):
    target: str | None = None
    text: str | None = None


class UIATextArgs(StrictModel):
    target: str | None = None
    text: str


class FilesystemArgs(StrictModel):
    root_dir: str = "."
    target: str = "."


def _wrap_sync(tool_name: str, fn: Any):
    async def _exec(args: Any) -> ToolAdapterResult:
        raw = args.model_dump(exclude_none=True)
        res: ToolAdapterResult = await asyncio.to_thread(fn, **raw)
        return res.model_copy(update={"tool_name": tool_name, "output": {"data": res.output}})

    return _exec


def _launch_m05_app(target: str, text: str | None = None) -> ToolAdapterResult:
    alias = target.strip().casefold().removesuffix(".exe")
    if alias not in {"notepad", "calc", "mspaint", "explorer", "chrome", "google chrome",
                     "google-chrome", "vscode", "vs code", "visual studio code", "code"}:
        raise ValueError("unsupported_application")
    if alias == "notepad" and text and text.strip():
        return launch_named_notepad(document_name=text.strip())
    return launch_application(executable=target, expected_title=text)


def build_m05_tools() -> list[RegisteredTool]:
    """Return RegisteredTool wrappers for Ashwin's M05 capabilities."""
    specs: list[tuple[str, str, type[StrictModel], Any, float]] = [
        ("m05.list_open_windows", "read_only", StrictModel, list_open_windows, 5.0),
        ("m05.get_active_window", "read_only", StrictModel, get_active_window, 5.0),
        ("m05.focus_window", "approval_required", TargetArgs, lambda target=None: focus_window(title_contains=target), 5.0),
        ("m05.minimize_window", "approval_required", TargetArgs, lambda target=None: minimize_window(title_contains=target), 5.0),
        ("m05.maximize_window", "approval_required", TargetArgs, lambda target=None: maximize_window(title_contains=target), 5.0),
        ("m05.launch_application", "approval_required", LaunchArgs, _launch_m05_app, 8.0),
        ("m05.capture_screenshot", "read_only", StrictModel, capture_screenshot, 5.0),
        ("m05.inspect_ui_elements", "read_only", TargetArgs, lambda target=None: inspect_ui_elements(title_contains=target), 6.0),
        ("m05.click_ui_control", "approval_required", UIAControlArgs, lambda target=None, text=None: click_ui_control(title_contains=target, control_name=text), 6.0),
        ("m05.set_ui_text", "approval_required", UIATextArgs, lambda text, target=None: set_ui_text(text=text, title_contains=target, control_name=target), 6.0),
        ("m05.move_mouse", "approval_required", PointArgs, move_mouse, 4.0),
        ("m05.click_mouse", "approval_required", PointArgs, click_mouse, 4.0),
        ("m05.scroll_mouse", "approval_required", ScrollArgs, scroll_mouse, 4.0),
        ("m05.press_key", "approval_required", TargetArgs, lambda target="enter": press_key_fallback(key=target or "enter"), 4.0),
        ("m05.hotkey", "approval_required", HotkeyArgs, hotkey_fallback, 4.0),
        ("m05.antigravity_inspect", "read_only", TargetArgs, lambda target=None: inspect_antigravity_ui(title_contains=target or "Antigravity"), 6.0),
        ("m05.list_project_files", "read_only", FilesystemArgs, lambda root_dir=".", target=".": list_project_files(root_dir, target), 5.0),
        ("m05.read_project_file", "approval_required", FilesystemArgs, lambda root_dir=".", target="README.md": read_project_file(root_dir, target), 5.0),
    ]

    registered: list[RegisteredTool] = []
    for name, risk, schema, fn, timeout in specs:
        registered.append(
            RegisteredTool(
                name=name,
                risk=risk,  # type: ignore[arg-type]
                execute=_wrap_sync(name, fn),
                observe=None,
                timeout_seconds=timeout,
                input_schema=schema,
                output_schema=AdapterOutput,
                verify=verify_adapter_observation,
            )
        )
    from backend.runtime_m06 import build_m06_tools

    registered.extend(build_m06_tools())
    return registered
