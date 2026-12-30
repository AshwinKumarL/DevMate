"""Deterministic mocked unit tests for M05-B uia_controls.py."""

from types import SimpleNamespace

from backend.tools.computer.uia_controls import (
    click_ui_control,
    inspect_ui_elements,
    set_ui_text,
)
from shared.contracts.tool_contract import ToolExecutionStatus


class _MockControl:
    def __init__(self, control_type: str, name: str, automation_id: str, editable: bool = False) -> None:
        self.element_info = SimpleNamespace(
            control_type=control_type,
            name=name,
            automation_id=automation_id,
        )
        self._toggle = 0
        self._text = ""
        self._editable = editable
        self.fail_verify_text = False

    def invoke(self) -> None:
        self._toggle = 1 - self._toggle

    def get_toggle_state(self) -> int:
        return self._toggle

    def set_edit_text(self, value: str) -> None:
        if not self._editable:
            raise RuntimeError("Not editable")
        if not self.fail_verify_text:
            self._text = value

    def texts(self) -> list[str]:
        return [self._text]


class _MockWindow:
    def __init__(self, title: str, controls: list[_MockControl]) -> None:
        self._title = title
        self._controls = controls

    def window_text(self) -> str:
        return self._title

    def class_name(self) -> str:
        return "MockWin"

    def process_id(self) -> int:
        return 42

    def descendants(self) -> list[_MockControl]:
        return self._controls


class _MockDesktop:
    def __init__(self, windows: list[_MockWindow]) -> None:
        self._windows = windows

    def windows(self) -> list[_MockWindow]:
        return self._windows


def test_uia_unsupported_session_and_empty_tree() -> None:
    empty = _MockDesktop([])
    assert inspect_ui_elements(desktop=empty).error_code == "unsupported_session"

    no_controls = _MockDesktop([_MockWindow("BlankApp", [])])
    res = inspect_ui_elements(title_contains="BlankApp", desktop=no_controls)
    assert res.status == ToolExecutionStatus.UNSUPPORTED
    assert res.error_code == "uia_tree_empty"


def test_inspect_and_click_ui_control_verifies_toggle() -> None:
    btn = _MockControl("Button", "Send Message", "send-btn")
    desktop = _MockDesktop([_MockWindow("Antigravity", [btn])])

    inspected = inspect_ui_elements(title_contains="Antigravity", desktop=desktop)
    assert inspected.status == ToolExecutionStatus.SUCCESS
    assert inspected.output["count"] == 1

    clicked = click_ui_control(title_contains="Antigravity", automation_id="send-btn", desktop=desktop)
    assert clicked.status == ToolExecutionStatus.SUCCESS
    assert clicked.evidence is not None
    assert "0 -> 1" in (clicked.evidence.details or "")


def test_set_ui_text_verifies_readback_and_catches_mismatch() -> None:
    edit = _MockControl("Edit", "Prompt", "prompt-input", editable=True)
    desktop = _MockDesktop([_MockWindow("Antigravity", [edit])])

    ok = set_ui_text("Hello DevMate", title_contains="Antigravity", automation_id="prompt-input", desktop=desktop)
    assert ok.status == ToolExecutionStatus.SUCCESS
    assert ok.output["observed_text"] == "Hello DevMate"

    edit.fail_verify_text = True
    mismatch = set_ui_text("New Text", title_contains="Antigravity", automation_id="prompt-input", desktop=desktop)
    assert mismatch.status == ToolExecutionStatus.ERROR
    assert mismatch.error_code == "verification_failed"


def test_invoke_button_without_toggle_pattern_and_disabled_control() -> None:
    class _InvokeOnlyButton:
        def __init__(self, enabled: bool = True) -> None:
            self.element_info = SimpleNamespace(control_type="Button", name="OK", automation_id="101")
            self._enabled = enabled
            self.invoked = False

        def is_enabled(self) -> bool:
            return self._enabled

        def is_visible(self) -> bool:
            return True

        def get_toggle_state(self) -> int:
            raise RuntimeError("NoPatternInterfaceError")

        def invoke(self) -> None:
            self.invoked = True

    btn = _InvokeOnlyButton(enabled=True)
    desktop = _MockDesktop([_MockWindow("NativeWin", [btn])])  # type: ignore[list-item]
    clicked = click_ui_control(title_contains="NativeWin", automation_id="101", desktop=desktop)
    assert clicked.status == ToolExecutionStatus.SUCCESS
    assert btn.invoked is True

    disabled_btn = _InvokeOnlyButton(enabled=False)
    desktop2 = _MockDesktop([_MockWindow("NativeWin", [disabled_btn])])  # type: ignore[list-item]
    disabled_res = click_ui_control(title_contains="NativeWin", automation_id="101", desktop=desktop2)
    assert disabled_res.status == ToolExecutionStatus.UNSUPPORTED
    assert disabled_res.error_code == "control_disabled"
