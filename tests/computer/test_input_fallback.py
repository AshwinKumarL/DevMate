"""Deterministic mocked unit tests for M05-B input_fallback.py."""

from backend.tools.computer.input_fallback import (
    click_mouse,
    hotkey_fallback,
    move_mouse,
    press_key_fallback,
    scroll_mouse,
    type_text_fallback,
)
from shared.contracts.tool_contract import ToolExecutionStatus


class _MockFallbackBackend:
    def __init__(self, fg: int = 101) -> None:
        self.fg = fg
        self.pos = (0, 0)
        self.move_lies = False
        self.typed: list[str] = []
        self.keys: list[int] = []
        self.hotkeys: list[list[int]] = []
        self.scrolls: list[int] = []

    def get_foreground_window(self) -> int:
        return self.fg

    def get_cursor_pos(self) -> tuple[int, int]:
        return (999, 999) if self.move_lies else self.pos

    def set_cursor_pos(self, x: int, y: int) -> bool:
        self.pos = (x, y)
        return True

    def mouse_click(self, x: int, y: int, button: str = "left", double: bool = False) -> None:
        self.pos = (x, y)

    def mouse_scroll(self, clicks: int, horizontal: bool = False) -> None:
        self.scrolls.append((clicks, horizontal))

    def type_text(self, text: str) -> None:
        self.typed.append(text)

    def press_key(self, vk_code: int) -> None:
        self.keys.append(vk_code)

    def hotkey(self, vk_codes: list[int]) -> None:
        self.hotkeys.append(vk_codes)


def test_locked_session_returns_unsupported() -> None:
    locked = _MockFallbackBackend(fg=0)
    res = move_mouse(10, 20, backend=locked)
    assert res.status == ToolExecutionStatus.UNSUPPORTED
    assert res.error_code == "unsupported_session"


def test_move_and_click_verify_cursor_and_post_state() -> None:
    api = _MockFallbackBackend()
    moved = move_mouse(150, 250, backend=api)
    assert moved.status == ToolExecutionStatus.SUCCESS
    assert moved.output == {"x": 150, "y": 250}

    api.move_lies = True
    failed_move = move_mouse(150, 250, backend=api)
    assert failed_move.status == ToolExecutionStatus.ERROR
    assert failed_move.error_code == "verification_failed"

    api.move_lies = False
    clicked = click_mouse(100, 120, button="right", verify_fn=lambda: True, backend=api)
    assert clicked.status == ToolExecutionStatus.SUCCESS
    assert clicked.tool_name == "right_click"

    failed_verify = click_mouse(100, 120, verify_fn=lambda: False, backend=api)
    assert failed_verify.status == ToolExecutionStatus.ERROR
    assert failed_verify.error_code == "verification_failed"


def test_type_key_scroll_and_hotkey_require_verification() -> None:
    api = _MockFallbackBackend()
    no_verifier = type_text_fallback("abc", backend=api)
    assert no_verifier.status == ToolExecutionStatus.ERROR
    assert no_verifier.error_code == "verification_required"

    ok_type = type_text_fallback("abc", verify_fn=lambda: api.typed == ["abc"], backend=api)
    assert ok_type.status == ToolExecutionStatus.SUCCESS

    assert scroll_mouse(-3, verify_fn=lambda: api.scrolls[-1] == (-3, False), backend=api).status == ToolExecutionStatus.SUCCESS
    assert scroll_mouse(5, horizontal=True, verify_fn=lambda: api.scrolls[-1] == (5, True), backend=api).status == ToolExecutionStatus.SUCCESS
    assert scroll_mouse(-4, horizontal=True, verify_fn=lambda: api.scrolls[-1] == (-4, True), backend=api).status == ToolExecutionStatus.SUCCESS
    assert scroll_mouse(0, backend=api).error_code == "invalid_scroll_clicks"
    assert scroll_mouse(True, backend=api).error_code == "invalid_scroll_clicks"
    assert press_key_fallback("enter", backend=api).status == ToolExecutionStatus.SUCCESS
    assert hotkey_fallback(["ctrl", "c"], backend=api).status == ToolExecutionStatus.SUCCESS
    assert hotkey_fallback(["unknown_key"], backend=api).error_code == "unsupported_key"


def test_move_and_click_allow_small_dpi_rounding_tolerance_and_reject_large_drift() -> None:
    class _DpiBackend(_MockFallbackBackend):
        def __init__(self, drift: int) -> None:
            super().__init__()
            self.drift = drift

        def set_cursor_pos(self, x: int, y: int) -> bool:
            self.pos = (x + self.drift, y)
            return True

        def mouse_click(self, x: int, y: int, button: str = "left", double: bool = False) -> None:
            self.pos = (x + self.drift, y)

    within = _DpiBackend(drift=5)
    assert move_mouse(200, 430, backend=within).status == ToolExecutionStatus.SUCCESS
    assert click_mouse(200, 430, backend=within).status == ToolExecutionStatus.SUCCESS

    outside = _DpiBackend(drift=15)
    assert move_mouse(200, 430, backend=outside).error_code == "verification_failed"
    assert click_mouse(200, 430, backend=outside).error_code == "verification_failed"
