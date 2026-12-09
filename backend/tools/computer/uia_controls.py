"""M05-B Semantic Windows UI Automation (UIA) control primitives (Ashwin).

Primary interaction mechanism for desktop applications. Every action verifies
post-action state and reports unsupported UIA surfaces honestly.
"""

from __future__ import annotations

from typing import Any

from pywinauto import Desktop

from backend.tools.computer.window_manager import _find_target_window, _unsupported_session, _window_meta
from shared.contracts.tool_contract import ToolAdapterResult, ToolEvidence, ToolExecutionStatus


def _control_meta(ctrl: Any) -> dict[str, str]:
    info = ctrl.element_info
    return {
        "control_type": str(getattr(info, "control_type", "") or ""),
        "name": str((getattr(info, "name", "") or "").strip()),
        "automation_id": str(getattr(info, "automation_id", "") or ""),
    }


def _find_control(
    win: Any,
    control_name: str | None = None,
    automation_id: str | None = None,
    control_type: str | None = None,
) -> Any | None:
    for ctrl in win.descendants():
        meta = _control_meta(ctrl)
        if automation_id and meta["automation_id"] != automation_id:
            continue
        if control_type and meta["control_type"].lower() != control_type.lower():
            continue
        if control_name and control_name.lower() not in meta["name"].lower():
            continue
        return ctrl
    return None


def _read_control_text(ctrl: Any) -> str:
    if hasattr(ctrl, "get_value") and callable(ctrl.get_value):
        try:
            val = ctrl.get_value()
            if val is not None:
                return str(val)
        except Exception:
            pass
    if hasattr(ctrl, "texts") and callable(ctrl.texts):
        try:
            texts = ctrl.texts()
            if texts:
                return "\n".join(str(t) for t in texts if t is not None)
        except Exception:
            pass
    if hasattr(ctrl, "window_text") and callable(ctrl.window_text):
        try:
            return str(ctrl.window_text() or "")
        except Exception:
            pass
    return ""


def inspect_ui_elements(
    title_contains: str | None = None,
    process_id: int | None = None,
    max_controls: int = 50,
    desktop: Any | None = None,
) -> ToolAdapterResult:
    """Inspect accessible UIA descendant controls on a target window."""
    uia = desktop if desktop is not None else Desktop(backend="uia")
    windows = list(uia.windows())
    if not windows:
        return _unsupported_session("inspect_ui_elements")

    win = _find_target_window(windows, title_contains=title_contains, process_id=process_id)
    if win is None:
        return ToolAdapterResult(
            tool_name="inspect_ui_elements",
            status=ToolExecutionStatus.ERROR,
            error_code="window_not_found",
            error_message="No matching window found for UIA inspection.",
        )

    meta = _window_meta(win)
    controls: list[dict[str, str]] = []
    try:
        for ctrl in list(win.descendants())[:max_controls]:
            c_meta = _control_meta(ctrl)
            if c_meta["name"] or c_meta["automation_id"]:
                controls.append(c_meta)
    except Exception as exc:
        return ToolAdapterResult(
            tool_name="inspect_ui_elements",
            status=ToolExecutionStatus.UNSUPPORTED,
            error_code="uia_inspection_failed",
            error_message=f"Window exposed no readable UIA tree: {exc}",
            evidence=ToolEvidence(method="uia", window_title=meta["title"]),
        )

    if not controls:
        return ToolAdapterResult(
            tool_name="inspect_ui_elements",
            status=ToolExecutionStatus.UNSUPPORTED,
            error_code="uia_tree_empty",
            error_message="Window exposes no named or automation_id UIA controls; use visual fallback.",
            evidence=ToolEvidence(method="uia", window_title=meta["title"]),
        )

    return ToolAdapterResult(
        tool_name="inspect_ui_elements",
        status=ToolExecutionStatus.SUCCESS,
        output={"window": meta, "controls": controls, "count": len(controls)},
        evidence=ToolEvidence(
            method="uia",
            window_title=meta["title"],
            accessible_controls=[c["name"] or c["automation_id"] for c in controls[:15]],
            details=f"Inspected {len(controls)} UIA controls.",
        ),
    )


def click_ui_control(
    title_contains: str | None = None,
    process_id: int | None = None,
    control_name: str | None = None,
    automation_id: str | None = None,
    control_type: str | None = None,
    desktop: Any | None = None,
) -> ToolAdapterResult:
    """Invoke or click a semantic UIA control and verify post-action state."""
    if not control_name and not automation_id:
        return ToolAdapterResult(
            tool_name="click_ui_control",
            status=ToolExecutionStatus.ERROR,
            error_code="invalid_target",
            error_message="Provide control_name or automation_id.",
        )

    uia = desktop if desktop is not None else Desktop(backend="uia")
    windows = list(uia.windows())
    if not windows:
        return _unsupported_session("click_ui_control")

    win = _find_target_window(windows, title_contains=title_contains, process_id=process_id)
    if win is None:
        return ToolAdapterResult(
            tool_name="click_ui_control",
            status=ToolExecutionStatus.ERROR,
            error_code="window_not_found",
            error_message="Target window not found.",
        )

    ctrl = _find_control(win, control_name=control_name, automation_id=automation_id, control_type=control_type)
    if ctrl is None:
        return ToolAdapterResult(
            tool_name="click_ui_control",
            status=ToolExecutionStatus.UNSUPPORTED,
            error_code="control_not_found",
            error_message="Matching UIA control not found; visual/coordinate fallback may be required.",
            evidence=ToolEvidence(method="uia", window_title=_window_meta(win)["title"]),
        )

    if hasattr(ctrl, "is_enabled") and callable(ctrl.is_enabled):
        try:
            if not ctrl.is_enabled():
                return ToolAdapterResult(
                    tool_name="click_ui_control",
                    status=ToolExecutionStatus.UNSUPPORTED,
                    error_code="control_disabled",
                    error_message="Target UIA control is disabled.",
                )
        except Exception:
            pass

    if hasattr(ctrl, "is_visible") and callable(ctrl.is_visible):
        try:
            if not ctrl.is_visible():
                return ToolAdapterResult(
                    tool_name="click_ui_control",
                    status=ToolExecutionStatus.UNSUPPORTED,
                    error_code="control_not_visible",
                    error_message="Target UIA control is not visible.",
                )
        except Exception:
            pass

    before_toggle = None
    if hasattr(ctrl, "get_toggle_state") and callable(ctrl.get_toggle_state):
        try:
            before_toggle = ctrl.get_toggle_state()
        except Exception:
            before_toggle = None

    try:
        if hasattr(ctrl, "invoke") and callable(ctrl.invoke):
            ctrl.invoke()
        elif hasattr(ctrl, "toggle") and callable(ctrl.toggle):
            ctrl.toggle()
        elif hasattr(ctrl, "click_input") and callable(ctrl.click_input):
            ctrl.click_input()
        else:
            return ToolAdapterResult(
                tool_name="click_ui_control",
                status=ToolExecutionStatus.UNSUPPORTED,
                error_code="control_not_invocable",
                error_message="UIA control exposes neither invoke(), toggle(), nor click_input().",
            )
    except Exception as exc:
        return ToolAdapterResult(
            tool_name="click_ui_control",
            status=ToolExecutionStatus.ERROR,
            error_code="invoke_failed",
            error_message=f"Control invocation failed: {exc}",
        )

    # Post-action verification: check toggle change if toggleable, else verify control/window responsiveness
    verified = False
    detail = ""
    if before_toggle is not None and hasattr(ctrl, "get_toggle_state"):
        after_toggle = ctrl.get_toggle_state()
        verified = after_toggle != before_toggle
        detail = f"Toggle state changed {before_toggle} -> {after_toggle}."
    elif hasattr(ctrl, "verify_action") and callable(ctrl.verify_action):
        verified = bool(ctrl.verify_action())
        detail = "Control post-action verifier checked."
    else:
        # Verify window is still present and control (or target window) remains readable
        try:
            _ = _window_meta(win)
            if hasattr(ctrl, "is_enabled"):
                verified = bool(ctrl.is_enabled())
            else:
                verified = True
            detail = "Verified target window and control state after invocation."
        except Exception:
            verified = False

    if not verified:
        return ToolAdapterResult(
            tool_name="click_ui_control",
            status=ToolExecutionStatus.ERROR,
            error_code="verification_failed",
            error_message="Control click was attempted, but post-action state verification failed.",
        )

    c_meta = _control_meta(ctrl)
    return ToolAdapterResult(
        tool_name="click_ui_control",
        status=ToolExecutionStatus.SUCCESS,
        output={"control": c_meta},
        evidence=ToolEvidence(
            method="uia",
            window_title=_window_meta(win)["title"],
            accessible_controls=[c_meta["name"] or c_meta["automation_id"]],
            details=detail,
        ),
    )


def set_ui_text(
    text: str,
    title_contains: str | None = None,
    process_id: int | None = None,
    control_name: str | None = None,
    automation_id: str | None = None,
    control_type: str | None = None,
    desktop: Any | None = None,
) -> ToolAdapterResult:
    """Set text on a semantic UIA edit control and verify the text was applied."""
    if not control_name and not automation_id:
        return ToolAdapterResult(
            tool_name="set_ui_text",
            status=ToolExecutionStatus.ERROR,
            error_code="invalid_target",
            error_message="Provide control_name or automation_id.",
        )

    uia = desktop if desktop is not None else Desktop(backend="uia")
    windows = list(uia.windows())
    if not windows:
        return _unsupported_session("set_ui_text")

    win = _find_target_window(windows, title_contains=title_contains, process_id=process_id)
    if win is None:
        return ToolAdapterResult(
            tool_name="set_ui_text",
            status=ToolExecutionStatus.ERROR,
            error_code="window_not_found",
            error_message="Target window not found.",
        )

    ctrl = _find_control(
        win,
        control_name=control_name,
        automation_id=automation_id,
        control_type=control_type,
    )
    if ctrl is None:
        return ToolAdapterResult(
            tool_name="set_ui_text",
            status=ToolExecutionStatus.UNSUPPORTED,
            error_code="control_not_found",
            error_message="Target UIA text control not found; visual/coordinate fallback may be required.",
        )

    if hasattr(ctrl, "is_enabled") and callable(ctrl.is_enabled):
        try:
            if not ctrl.is_enabled():
                return ToolAdapterResult(
                    tool_name="set_ui_text",
                    status=ToolExecutionStatus.UNSUPPORTED,
                    error_code="control_disabled",
                    error_message="Target UIA text control is disabled.",
                )
        except Exception:
            pass

    try:
        if hasattr(ctrl, "set_edit_text") and callable(ctrl.set_edit_text):
            ctrl.set_edit_text(text)
        elif hasattr(ctrl, "set_value") and callable(ctrl.set_value):
            ctrl.set_value(text)
        elif hasattr(ctrl, "set_text") and callable(ctrl.set_text):
            ctrl.set_text(text)
        elif hasattr(ctrl, "type_keys") and callable(ctrl.type_keys):
            ctrl.type_keys(text, with_spaces=True)
        else:
            return ToolAdapterResult(
                tool_name="set_ui_text",
                status=ToolExecutionStatus.UNSUPPORTED,
                error_code="control_not_editable",
                error_message="UIA control does not support text entry.",
            )
    except Exception as exc:
        return ToolAdapterResult(
            tool_name="set_ui_text",
            status=ToolExecutionStatus.ERROR,
            error_code="text_entry_failed",
            error_message=f"UIA text entry failed: {exc}",
        )

    observed = _read_control_text(ctrl)
    if text and text not in observed:
        return ToolAdapterResult(
            tool_name="set_ui_text",
            status=ToolExecutionStatus.ERROR,
            error_code="verification_failed",
            error_message="Text entry was attempted, but control text did not reflect the expected value.",
            evidence=ToolEvidence(
                method="uia",
                window_title=_window_meta(win)["title"],
                observed_text=observed,
                details="Post-action readback mismatch.",
            ),
        )

    return ToolAdapterResult(
        tool_name="set_ui_text",
        status=ToolExecutionStatus.SUCCESS,
        output={"text": text, "observed_text": observed},
        evidence=ToolEvidence(
            method="uia",
            window_title=_window_meta(win)["title"],
            observed_text=observed,
            details="Verified entered text via UIA control readback.",
        ),
    )
