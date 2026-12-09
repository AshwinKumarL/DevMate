"""M05-D Phase D3 — Visual Studio Code adapter (Ashwin).

Reuses M05-A/B window, UIA, and screenshot primitives.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from backend.tools.computer.input_fallback import FallbackInputBackend, hotkey_fallback
from backend.tools.computer.uia_controls import click_ui_control, inspect_ui_elements
from backend.tools.computer.window_manager import focus_window
from backend.tools.screen.capture import capture_screenshot
from shared.contracts.tool_contract import ToolAdapterResult, ToolEvidence, ToolExecutionStatus


VSCODE_TITLE = "Visual Studio Code"


def focus_vscode(
    title_contains: str = VSCODE_TITLE,
    desktop: Any | None = None,
) -> ToolAdapterResult:
    """Locate and focus VS Code, reporting window_not_found/unsupported_session honestly."""
    res = focus_window(title_contains=title_contains, desktop=desktop, tool_name="vscode_focus")
    if res.evidence is not None:
        res.evidence.app_name = "Visual Studio Code"
    return res


def inspect_vscode_ui(
    title_contains: str = VSCODE_TITLE,
    max_controls: int = 80,
    desktop: Any | None = None,
) -> ToolAdapterResult:
    """Inspect accessible UIA controls in VS Code."""
    res = inspect_ui_elements(title_contains=title_contains, max_controls=max_controls, desktop=desktop)
    res.tool_name = "vscode_inspect_ui"
    if res.evidence is not None:
        res.evidence.app_name = "Visual Studio Code"
    return res


def collect_vscode_evidence(
    title_contains: str = VSCODE_TITLE,
    screenshot_path: str | Path | None = None,
    desktop: Any | None = None,
    mss_factory: Callable[[], Any] | None = None,
) -> ToolAdapterResult:
    """Focus VS Code, inspect its UIA tree, and capture a verification screenshot."""
    focused = focus_vscode(title_contains=title_contains, desktop=desktop)
    if focused.status != ToolExecutionStatus.SUCCESS:
        focused.tool_name = "vscode_collect_evidence"
        return focused

    inspected = inspect_vscode_ui(title_contains=title_contains, desktop=desktop)
    shot_kwargs: dict[str, Any] = {"output_path": screenshot_path}
    if mss_factory is not None:
        shot_kwargs["mss_factory"] = mss_factory
    shot = capture_screenshot(**shot_kwargs)

    controls = inspected.output.get("controls", []) if inspected.status == ToolExecutionStatus.SUCCESS else []
    shot_file = shot.output.get("path") if shot.status == ToolExecutionStatus.SUCCESS else None

    return ToolAdapterResult(
        tool_name="vscode_collect_evidence",
        status=ToolExecutionStatus.SUCCESS,
        output={
            "window": focused.output,
            "uia_status": inspected.status.value,
            "controls_count": len(controls),
            "screenshot": shot.output if shot.status == ToolExecutionStatus.SUCCESS else None,
        },
        evidence=ToolEvidence(
            method="uia",
            app_name="Visual Studio Code",
            window_title=focused.output.get("title"),
            screenshot_path=shot_file,
            accessible_controls=[c.get("name") or c.get("automation_id", "") for c in controls[:10]],
            details=f"Focused VS Code; UIA={inspected.status.value} ({len(controls)} controls).",
        ),
    )


def open_vscode_quick_open(
    title_contains: str = VSCODE_TITLE,
    desktop: Any | None = None,
    input_backend: FallbackInputBackend | None = None,
) -> ToolAdapterResult:
    """Open VS Code Quick Open via UIA button first, then Ctrl+P fallback."""
    focused = focus_vscode(title_contains=title_contains, desktop=desktop)
    if focused.status != ToolExecutionStatus.SUCCESS:
        focused.tool_name = "vscode_quick_open"
        return focused

    clicked = click_ui_control(title_contains=title_contains, control_name="Quick Open", desktop=desktop)
    if clicked.status == ToolExecutionStatus.SUCCESS:
        clicked.tool_name = "vscode_quick_open"
        if clicked.evidence is not None:
            clicked.evidence.app_name = "Visual Studio Code"
        return clicked

    def _verify_quick_open() -> bool:
        post = inspect_vscode_ui(title_contains=title_contains, desktop=desktop)
        if post.status != ToolExecutionStatus.SUCCESS:
            return False
        return any("quick" in (c.get("name") or "").lower() for c in post.output.get("controls", []))

    hk = hotkey_fallback(["ctrl", "p"], verify_fn=_verify_quick_open, backend=input_backend)
    if hk.status != ToolExecutionStatus.SUCCESS:
        return ToolAdapterResult(
            tool_name="vscode_quick_open",
            status=ToolExecutionStatus.UNSUPPORTED,
            error_code=hk.error_code or "quick_open_unavailable",
            error_message="Could not verify VS Code Quick Open via UIA or Ctrl+P fallback.",
        )

    return ToolAdapterResult(
        tool_name="vscode_quick_open",
        status=ToolExecutionStatus.SUCCESS,
        output={"method": "hotkey_fallback"},
        evidence=ToolEvidence(
            method="coordinate_fallback",
            app_name="Visual Studio Code",
            window_title=focused.output.get("title"),
            details="Opened Quick Open via Ctrl+P and verified via UIA.",
        ),
    )
