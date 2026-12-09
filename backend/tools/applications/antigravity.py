"""M05-D Phase D1 — Antigravity IDE adapter (Ashwin).

Reuses M05-A/B window, UIA, keyboard fallback, and screenshot primitives.
Does not submit prompts or trigger agent actions without explicit allow_submit=True.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from backend.tools.computer.input_fallback import FallbackInputBackend, hotkey_fallback, press_key_fallback
from backend.tools.computer.uia_controls import click_ui_control, inspect_ui_elements, set_ui_text
from backend.tools.computer.window_manager import focus_window
from backend.tools.screen.capture import capture_screenshot, read_screen_text
from shared.contracts.tool_contract import ToolAdapterResult, ToolEvidence, ToolExecutionStatus


ANTIGRAVITY_TITLE = "Antigravity"


def find_and_focus_antigravity(
    title_contains: str = ANTIGRAVITY_TITLE,
    desktop: Any | None = None,
) -> ToolAdapterResult:
    """Locate and focus the Antigravity IDE window, verifying foreground state."""
    res = focus_window(title_contains=title_contains, desktop=desktop, tool_name="antigravity_focus")
    if res.evidence is not None:
        res.evidence.app_name = "Antigravity IDE"
    return res


def inspect_antigravity_ui(
    title_contains: str = ANTIGRAVITY_TITLE,
    max_controls: int = 80,
    desktop: Any | None = None,
) -> ToolAdapterResult:
    """Inspect Antigravity's accessible UIA controls."""
    res = inspect_ui_elements(
        title_contains=title_contains,
        max_controls=max_controls,
        desktop=desktop,
    )
    res.tool_name = "antigravity_inspect_ui"
    if res.evidence is not None:
        res.evidence.app_name = "Antigravity IDE"
    return res


def _find_agent_toggle_control(controls: list[dict[str, str]]) -> dict[str, str] | None:
    for ctrl in controls:
        name = (ctrl.get("name") or "").lower()
        auto_id = (ctrl.get("automation_id") or "").lower()
        if "toggle agent" in name or "agent" in auto_id:
            return ctrl
    return None


def _find_chat_input_control(controls: list[dict[str, str]]) -> dict[str, str] | None:
    for ctrl in controls:
        ctype = (ctrl.get("control_type") or "").lower()
        name = (ctrl.get("name") or "").lower()
        auto_id = (ctrl.get("automation_id") or "").lower()
        if ctype in {"edit", "document"} and any(
            kw in name or kw in auto_id for kw in ("chat", "prompt", "ask", "agent", "input")
        ):
            return ctrl
    return None


def open_agent_panel(
    title_contains: str = ANTIGRAVITY_TITLE,
    desktop: Any | None = None,
    input_backend: FallbackInputBackend | None = None,
) -> ToolAdapterResult:
    """Focus Antigravity and open the Agent panel via UIA first, then verified keyboard fallback."""
    focused = find_and_focus_antigravity(title_contains=title_contains, desktop=desktop)
    if focused.status != ToolExecutionStatus.SUCCESS:
        focused.tool_name = "antigravity_open_agent_panel"
        return focused

    inspected = inspect_antigravity_ui(title_contains=title_contains, desktop=desktop)
    if inspected.status != ToolExecutionStatus.SUCCESS:
        inspected.tool_name = "antigravity_open_agent_panel"
        return inspected

    controls = inspected.output.get("controls", [])
    if _find_chat_input_control(controls) is not None:
        return ToolAdapterResult(
            tool_name="antigravity_open_agent_panel",
            status=ToolExecutionStatus.SUCCESS,
            output={"method": "already_open", "controls_count": len(controls)},
            evidence=ToolEvidence(
                method="uia",
                app_name="Antigravity IDE",
                window_title=focused.output.get("title"),
                details="Agent chat input control already visible in UIA tree.",
            ),
        )

    toggle = _find_agent_toggle_control(controls)
    if toggle is not None:
        clicked = click_ui_control(
            title_contains=title_contains,
            control_name=toggle.get("name") or None,
            automation_id=toggle.get("automation_id") or None,
            desktop=desktop,
        )
        if clicked.status == ToolExecutionStatus.SUCCESS:
            post_inspect = inspect_antigravity_ui(title_contains=title_contains, desktop=desktop)
            post_controls = post_inspect.output.get("controls", [])
            return ToolAdapterResult(
                tool_name="antigravity_open_agent_panel",
                status=ToolExecutionStatus.SUCCESS,
                output={"method": "uia_click", "controls_count": len(post_controls)},
                evidence=ToolEvidence(
                    method="uia",
                    app_name="Antigravity IDE",
                    window_title=focused.output.get("title"),
                    accessible_controls=[c.get("name") or c.get("automation_id", "") for c in post_controls[:10]],
                    details="Opened Agent panel via UIA control and re-inspected UI.",
                ),
            )

    # Fallback: Ctrl+Alt+B only if UIA toggle selector was absent or could not be invoked
    def _verify_after_hotkey() -> bool:
        re_inspect = inspect_antigravity_ui(title_contains=title_contains, desktop=desktop)
        return re_inspect.status == ToolExecutionStatus.SUCCESS and (
            _find_chat_input_control(re_inspect.output.get("controls", [])) is not None
        )

    hk = hotkey_fallback(["ctrl", "alt", "b"], verify_fn=_verify_after_hotkey, backend=input_backend)
    if hk.status != ToolExecutionStatus.SUCCESS:
        return ToolAdapterResult(
            tool_name="antigravity_open_agent_panel",
            status=ToolExecutionStatus.UNSUPPORTED,
            error_code=hk.error_code or "agent_panel_unavailable",
            error_message="Could not open and verify Antigravity Agent panel via UIA or hotkey fallback.",
            evidence=ToolEvidence(
                method="uia",
                app_name="Antigravity IDE",
                window_title=focused.output.get("title"),
                details=hk.error_message,
            ),
        )

    return ToolAdapterResult(
        tool_name="antigravity_open_agent_panel",
        status=ToolExecutionStatus.SUCCESS,
        output={"method": "hotkey_fallback"},
        evidence=ToolEvidence(
            method="coordinate_fallback",
            app_name="Antigravity IDE",
            window_title=focused.output.get("title"),
            details="Opened and verified Agent panel via Ctrl+Alt+B fallback.",
        ),
    )


def ask_antigravity_progress(
    question: str = "What have you done so far?",
    *,
    allow_submit: bool = False,
    title_contains: str = ANTIGRAVITY_TITLE,
    screenshot_path: str | Path | None = None,
    desktop: Any | None = None,
    input_backend: FallbackInputBackend | None = None,
    mss_factory: Callable[[], Any] | None = None,
    ocr_fn: Callable[[Any], str] | None = None,
) -> ToolAdapterResult:
    """Inspect Antigravity and optionally submit a progress question when explicitly authorized."""
    if not question.strip():
        return ToolAdapterResult(
            tool_name="antigravity_ask_progress",
            status=ToolExecutionStatus.ERROR,
            error_code="invalid_question",
            error_message="Progress question must be non-empty.",
        )

    panel = open_agent_panel(title_contains=title_contains, desktop=desktop, input_backend=input_backend)
    if panel.status != ToolExecutionStatus.SUCCESS:
        panel.tool_name = "antigravity_ask_progress"
        return panel

    shot_kwargs: dict[str, Any] = {"output_path": screenshot_path}
    if mss_factory is not None:
        shot_kwargs["mss_factory"] = mss_factory
    shot = capture_screenshot(**shot_kwargs)
    shot_file = shot.output.get("path") if shot.status == ToolExecutionStatus.SUCCESS else None

    if not allow_submit:
        return ToolAdapterResult(
            tool_name="antigravity_ask_progress",
            status=ToolExecutionStatus.UNSUPPORTED,
            error_code="submission_requires_authorization",
            error_message="Agent panel inspected, but prompt submission is blocked unless allow_submit=True.",
            output={"screenshot": shot.output if shot.status == ToolExecutionStatus.SUCCESS else None},
            evidence=ToolEvidence(
                method="uia",
                app_name="Antigravity IDE",
                window_title=panel.evidence.window_title if panel.evidence else None,
                screenshot_path=shot_file,
                details="Inspected Antigravity Agent panel without submitting prompt.",
            ),
        )

    inspected = inspect_antigravity_ui(title_contains=title_contains, desktop=desktop)
    chat_input = _find_chat_input_control(inspected.output.get("controls", []))
    if chat_input is None:
        return ToolAdapterResult(
            tool_name="antigravity_ask_progress",
            status=ToolExecutionStatus.UNSUPPORTED,
            error_code="chat_input_not_accessible",
            error_message="Antigravity chat input control is not exposed to UIA; cannot submit safely.",
            evidence=ToolEvidence(
                method="uia",
                app_name="Antigravity IDE",
                screenshot_path=shot_file,
                details="No editable chat input control found in UIA tree.",
            ),
        )

    entered = set_ui_text(
        question,
        title_contains=title_contains,
        control_name=chat_input.get("name") or None,
        automation_id=chat_input.get("automation_id") or None,
        desktop=desktop,
    )
    if entered.status != ToolExecutionStatus.SUCCESS:
        entered.tool_name = "antigravity_ask_progress"
        return entered

    submitted = press_key_fallback("enter", backend=input_backend)
    if submitted.status != ToolExecutionStatus.SUCCESS:
        submitted.tool_name = "antigravity_ask_progress"
        return submitted

    post_shot = capture_screenshot(**shot_kwargs)
    post_path = post_shot.output.get("path") if post_shot.status == ToolExecutionStatus.SUCCESS else shot_file

    observed_text = None
    if post_path and ocr_fn is not None:
        ocr_res = read_screen_text(image_path=post_path, ocr_fn=ocr_fn)
        if ocr_res.status == ToolExecutionStatus.SUCCESS:
            observed_text = ocr_res.output.get("text")

    return ToolAdapterResult(
        tool_name="antigravity_ask_progress",
        status=ToolExecutionStatus.SUCCESS,
        output={
            "question": question,
            "screenshot_path": post_path,
            "observed_text": observed_text,
        },
        evidence=ToolEvidence(
            method="uia",
            app_name="Antigravity IDE",
            window_title=panel.evidence.window_title if panel.evidence else None,
            screenshot_path=post_path,
            observed_text=observed_text,
            details="Submitted progress question via UIA text entry and captured post-action screenshot.",
        ),
    )
