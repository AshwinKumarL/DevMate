"""M05-D Phase D5 — Codex adapter (Ashwin).

Reuses M05-A/B window, UIA, and screenshot primitives.
Reports inaccessible controls and unsupported operations honestly.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from backend.tools.computer.uia_controls import inspect_ui_elements
from backend.tools.computer.window_manager import focus_window
from backend.tools.screen.capture import capture_screenshot
from shared.contracts.tool_contract import ToolAdapterResult, ToolEvidence, ToolExecutionStatus


CODEX_TITLE = "Codex"


def focus_codex(
    title_contains: str = CODEX_TITLE,
    desktop: Any | None = None,
) -> ToolAdapterResult:
    """Locate and focus the Codex window."""
    res = focus_window(title_contains=title_contains, desktop=desktop, tool_name="codex_focus")
    if res.evidence is not None:
        res.evidence.app_name = "Codex"
    return res


def inspect_codex_ui(
    title_contains: str = CODEX_TITLE,
    max_controls: int = 80,
    desktop: Any | None = None,
) -> ToolAdapterResult:
    """Inspect Codex accessible UIA controls, reporting inaccessible UI trees honestly."""
    res = inspect_ui_elements(title_contains=title_contains, max_controls=max_controls, desktop=desktop)
    res.tool_name = "codex_inspect_ui"
    if res.evidence is not None:
        res.evidence.app_name = "Codex"
    return res


def collect_codex_evidence(
    title_contains: str = CODEX_TITLE,
    screenshot_path: str | Path | None = None,
    desktop: Any | None = None,
    mss_factory: Callable[[], Any] | None = None,
) -> ToolAdapterResult:
    """Focus Codex, inspect its UIA tree, and capture screenshot evidence."""
    focused = focus_codex(title_contains=title_contains, desktop=desktop)
    if focused.status != ToolExecutionStatus.SUCCESS:
        focused.tool_name = "codex_collect_evidence"
        return focused

    inspected = inspect_codex_ui(title_contains=title_contains, desktop=desktop)
    shot_kwargs: dict[str, Any] = {"output_path": screenshot_path}
    if mss_factory is not None:
        shot_kwargs["mss_factory"] = mss_factory
    shot = capture_screenshot(**shot_kwargs)

    controls = inspected.output.get("controls", []) if inspected.status == ToolExecutionStatus.SUCCESS else []
    shot_file = shot.output.get("path") if shot.status == ToolExecutionStatus.SUCCESS else None

    return ToolAdapterResult(
        tool_name="codex_collect_evidence",
        status=ToolExecutionStatus.SUCCESS,
        output={
            "window": focused.output,
            "uia_status": inspected.status.value,
            "controls_count": len(controls),
            "screenshot": shot.output if shot.status == ToolExecutionStatus.SUCCESS else None,
        },
        evidence=ToolEvidence(
            method="uia" if controls else "screenshot",
            app_name="Codex",
            window_title=focused.output.get("title"),
            screenshot_path=shot_file,
            accessible_controls=[c.get("name") or c.get("automation_id", "") for c in controls[:10]],
            details=f"Focused Codex; UIA={inspected.status.value} ({len(controls)} controls).",
        ),
    )
