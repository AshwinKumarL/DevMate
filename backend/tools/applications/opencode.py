"""M05-D Phase D4 — OpenCode adapter (Ashwin).

Reuses M05-A/B window, UIA, keyboard fallback, and screenshot primitives.
Does not assume a fixed UI structure across OpenCode versions.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from backend.tools.computer.input_fallback import FallbackInputBackend, hotkey_fallback
from backend.tools.computer.uia_controls import click_ui_control, inspect_ui_elements
from backend.tools.computer.window_manager import focus_window
from backend.tools.screen.capture import capture_screenshot
from shared.contracts.tool_contract import ToolAdapterResult, ToolEvidence, ToolExecutionStatus


OPENCODE_TITLE = "OpenCode"


def focus_opencode(
    title_contains: str = OPENCODE_TITLE,
    desktop: Any | None = None,
) -> ToolAdapterResult:
    """Locate and focus OpenCode window."""
    res = focus_window(title_contains=title_contains, desktop=desktop, tool_name="opencode_focus")
    if res.evidence is not None:
        res.evidence.app_name = "OpenCode"
    return res


def inspect_opencode_ui(
    title_contains: str = OPENCODE_TITLE,
    max_controls: int = 80,
    desktop: Any | None = None,
) -> ToolAdapterResult:
    """Inspect OpenCode accessible UIA controls, reporting unsupported UI trees honestly."""
    res = inspect_ui_elements(title_contains=title_contains, max_controls=max_controls, desktop=desktop)
    res.tool_name = "opencode_inspect_ui"
    if res.evidence is not None:
        res.evidence.app_name = "OpenCode"
    return res


def collect_opencode_evidence(
    title_contains: str = OPENCODE_TITLE,
    screenshot_path: str | Path | None = None,
    desktop: Any | None = None,
    mss_factory: Callable[[], Any] | None = None,
) -> ToolAdapterResult:
    """Focus OpenCode, inspect UIA controls if available, and capture screenshot evidence."""
    focused = focus_opencode(title_contains=title_contains, desktop=desktop)
    if focused.status != ToolExecutionStatus.SUCCESS:
        focused.tool_name = "opencode_collect_evidence"
        return focused

    inspected = inspect_opencode_ui(title_contains=title_contains, desktop=desktop)
    shot_kwargs: dict[str, Any] = {"output_path": screenshot_path}
    if mss_factory is not None:
        shot_kwargs["mss_factory"] = mss_factory
    shot = capture_screenshot(**shot_kwargs)

    controls = inspected.output.get("controls", []) if inspected.status == ToolExecutionStatus.SUCCESS else []
    shot_file = shot.output.get("path") if shot.status == ToolExecutionStatus.SUCCESS else None

    return ToolAdapterResult(
        tool_name="opencode_collect_evidence",
        status=ToolExecutionStatus.SUCCESS,
        output={
            "window": focused.output,
            "uia_status": inspected.status.value,
            "controls_count": len(controls),
            "screenshot": shot.output if shot.status == ToolExecutionStatus.SUCCESS else None,
        },
        evidence=ToolEvidence(
            method="uia" if controls else "screenshot",
            app_name="OpenCode",
            window_title=focused.output.get("title"),
            screenshot_path=shot_file,
            accessible_controls=[c.get("name") or c.get("automation_id", "") for c in controls[:10]],
            details=f"Focused OpenCode; UIA={inspected.status.value} ({len(controls)} controls).",
        ),
    )


def trigger_opencode_action(
    control_name: str | None = None,
    fallback_hotkey: list[str] | None = None,
    verify_fn: Callable[[], bool] | None = None,
    title_contains: str = OPENCODE_TITLE,
    desktop: Any | None = None,
    input_backend: FallbackInputBackend | None = None,
) -> ToolAdapterResult:
    """Invoke a named OpenCode UIA control or fall back to a verified keyboard shortcut."""
    focused = focus_opencode(title_contains=title_contains, desktop=desktop)
    if focused.status != ToolExecutionStatus.SUCCESS:
        focused.tool_name = "opencode_trigger_action"
        return focused

    if control_name:
        clicked = click_ui_control(title_contains=title_contains, control_name=control_name, desktop=desktop)
        if clicked.status == ToolExecutionStatus.SUCCESS:
            clicked.tool_name = "opencode_trigger_action"
            if clicked.evidence is not None:
                clicked.evidence.app_name = "OpenCode"
            return clicked

    if not fallback_hotkey:
        return ToolAdapterResult(
            tool_name="opencode_trigger_action",
            status=ToolExecutionStatus.UNSUPPORTED,
            error_code="control_not_found",
            error_message="UIA control not found and no fallback hotkey provided.",
        )

    if verify_fn is None:
        return ToolAdapterResult(
            tool_name="opencode_trigger_action",
            status=ToolExecutionStatus.ERROR,
            error_code="verification_required",
            error_message="Keyboard fallback requires a post-action verifier.",
        )

    hk = hotkey_fallback(fallback_hotkey, verify_fn=verify_fn, backend=input_backend)
    if hk.status != ToolExecutionStatus.SUCCESS:
        hk.tool_name = "opencode_trigger_action"
        return hk

    if hk.evidence is not None:
        hk.evidence.app_name = "OpenCode"
    hk.tool_name = "opencode_trigger_action"
    return hk
