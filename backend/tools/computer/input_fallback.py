"""M05-B Coordinate-based mouse & keyboard fallback primitives (Ashwin).

STRICTLY A FALLBACK when semantic Windows UI Automation controls are unavailable.
Uses Windows user32 via ctypes (no extra external dependencies required) and
verifies post-action state before reporting success.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from typing import Any, Callable, Protocol

from shared.contracts.tool_contract import ToolAdapterResult, ToolEvidence, ToolExecutionStatus


class FallbackInputBackend(Protocol):
    def get_foreground_window(self) -> int: ...
    def get_cursor_pos(self) -> tuple[int, int]: ...
    def set_cursor_pos(self, x: int, y: int) -> bool: ...
    def mouse_click(self, x: int, y: int, button: str = "left", double: bool = False) -> None: ...
    def mouse_scroll(self, clicks: int, horizontal: bool = False) -> None: ...
    def type_text(self, text: str) -> None: ...
    def press_key(self, vk_code: int) -> None: ...
    def hotkey(self, vk_codes: list[int]) -> None: ...


# Virtual key subset for common developer hotkeys & navigation
VK_MAP: dict[str, int] = {
    "enter": 0x0D,
    "return": 0x0D,
    "esc": 0x1B,
    "escape": 0x1B,
    "tab": 0x09,
    "space": 0x20,
    "backspace": 0x08,
    "ctrl": 0x11,
    "control": 0x11,
    "alt": 0x12,
    "shift": 0x10,
    "win": 0x5B,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
}
for _ch in "abcdefghijklmnopqrstuvwxyz0123456789":
    VK_MAP[_ch] = ord(_ch.upper())


class WindowsUser32Backend:
    """Default Windows user32 implementation via ctypes."""

    MOUSEEVENTF_LEFTDOWN = 0x0002
    MOUSEEVENTF_LEFTUP = 0x0004
    MOUSEEVENTF_RIGHTDOWN = 0x0008
    MOUSEEVENTF_RIGHTUP = 0x0010
    MOUSEEVENTF_WHEEL = 0x0800
    MOUSEEVENTF_HWHEEL = 0x01000
    KEYEVENTF_KEYUP = 0x0002
    KEYEVENTF_UNICODE = 0x0004

    def __init__(self) -> None:
        self._user32 = ctypes.windll.user32

    def get_foreground_window(self) -> int:
        return int(self._user32.GetForegroundWindow())

    def get_cursor_pos(self) -> tuple[int, int]:
        pt = wintypes.POINT()
        self._user32.GetCursorPos(ctypes.byref(pt))
        return int(pt.x), int(pt.y)

    def set_cursor_pos(self, x: int, y: int) -> bool:
        return bool(self._user32.SetCursorPos(int(x), int(y)))

    def mouse_click(self, x: int, y: int, button: str = "left", double: bool = False) -> None:
        self.set_cursor_pos(x, y)
        down = self.MOUSEEVENTF_RIGHTDOWN if button == "right" else self.MOUSEEVENTF_LEFTDOWN
        up = self.MOUSEEVENTF_RIGHTUP if button == "right" else self.MOUSEEVENTF_LEFTUP
        count = 2 if double else 1
        for _ in range(count):
            self._user32.mouse_event(down, 0, 0, 0, 0)
            self._user32.mouse_event(up, 0, 0, 0, 0)

    def mouse_scroll(self, clicks: int, horizontal: bool = False) -> None:
        flag = self.MOUSEEVENTF_HWHEEL if horizontal else self.MOUSEEVENTF_WHEEL
        self._user32.mouse_event(flag, 0, 0, int(clicks) * 120, 0)

    def type_text(self, text: str) -> None:
        for ch in text:
            code = ord(ch)
            self._user32.keybd_event(0, code, self.KEYEVENTF_UNICODE, 0)
            self._user32.keybd_event(0, code, self.KEYEVENTF_UNICODE | self.KEYEVENTF_KEYUP, 0)

    def press_key(self, vk_code: int) -> None:
        self._user32.keybd_event(vk_code, 0, 0, 0)
        self._user32.keybd_event(vk_code, 0, self.KEYEVENTF_KEYUP, 0)

    def hotkey(self, vk_codes: list[int]) -> None:
        for vk in vk_codes:
            self._user32.keybd_event(vk, 0, 0, 0)
        for vk in reversed(vk_codes):
            self._user32.keybd_event(vk, 0, self.KEYEVENTF_KEYUP, 0)


def _get_backend(backend: FallbackInputBackend | None) -> FallbackInputBackend:
    return backend if backend is not None else WindowsUser32Backend()


def _require_active_session(tool_name: str, api: FallbackInputBackend) -> ToolAdapterResult | None:
    if api.get_foreground_window() == 0:
        return ToolAdapterResult(
            tool_name=tool_name,
            status=ToolExecutionStatus.UNSUPPORTED,
            error_code="unsupported_session",
            error_message="No active foreground window (desktop may be locked or non-interactive).",
            evidence=ToolEvidence(method="coordinate_fallback", details="GetForegroundWindow() returned 0."),
        )
    return None


def move_mouse(
    x: int,
    y: int,
    tolerance: int = 8,
    backend: FallbackInputBackend | None = None,
) -> ToolAdapterResult:
    """Move cursor to (x, y) as fallback and verify actual cursor position."""
    api = _get_backend(backend)
    if (err := _require_active_session("move_mouse", api)) is not None:
        return err

    if not api.set_cursor_pos(x, y):
        return ToolAdapterResult(
            tool_name="move_mouse",
            status=ToolExecutionStatus.ERROR,
            error_code="move_failed",
            error_message=f"SetCursorPos({x}, {y}) failed.",
        )

    actual_x, actual_y = api.get_cursor_pos()
    if abs(actual_x - x) > tolerance or abs(actual_y - y) > tolerance:
        return ToolAdapterResult(
            tool_name="move_mouse",
            status=ToolExecutionStatus.ERROR,
            error_code="verification_failed",
            error_message=f"Cursor at ({actual_x}, {actual_y}), expected ({x}, {y}).",
        )

    return ToolAdapterResult(
        tool_name="move_mouse",
        status=ToolExecutionStatus.SUCCESS,
        output={"x": actual_x, "y": actual_y},
        evidence=ToolEvidence(
            method="coordinate_fallback",
            details=f"Verified cursor position ({actual_x}, {actual_y}).",
        ),
    )


def click_mouse(
    x: int,
    y: int,
    button: str = "left",
    double: bool = False,
    tolerance: int = 8,
    verify_fn: Callable[[], bool] | None = None,
    backend: FallbackInputBackend | None = None,
) -> ToolAdapterResult:
    """Click at (x, y) as fallback and verify cursor target and optional post-state."""
    tool_name = "double_click" if double else ("right_click" if button == "right" else "click_mouse")
    api = _get_backend(backend)
    if (err := _require_active_session(tool_name, api)) is not None:
        return err

    api.mouse_click(x, y, button=button, double=double)
    actual_x, actual_y = api.get_cursor_pos()
    if abs(actual_x - x) > tolerance or abs(actual_y - y) > tolerance:
        return ToolAdapterResult(
            tool_name=tool_name,
            status=ToolExecutionStatus.ERROR,
            error_code="verification_failed",
            error_message=f"Cursor moved to ({actual_x}, {actual_y}), expected ({x}, {y}).",
        )

    if verify_fn is not None and not verify_fn():
        return ToolAdapterResult(
            tool_name=tool_name,
            status=ToolExecutionStatus.ERROR,
            error_code="verification_failed",
            error_message="Mouse click executed, but post-click state check failed.",
        )

    return ToolAdapterResult(
        tool_name=tool_name,
        status=ToolExecutionStatus.SUCCESS,
        output={"x": actual_x, "y": actual_y, "button": button, "double": double},
        evidence=ToolEvidence(
            method="coordinate_fallback",
            details=f"Verified {tool_name} at ({actual_x}, {actual_y}).",
        ),
    )


def scroll_mouse(
    clicks: int,
    horizontal: bool = False,
    verify_fn: Callable[[], bool] | None = None,
    backend: FallbackInputBackend | None = None,
) -> ToolAdapterResult:
    """Scroll mouse wheel vertically or horizontally as fallback and verify session/post-state."""
    if isinstance(clicks, bool) or not isinstance(clicks, int) or clicks == 0:
        return ToolAdapterResult(
            tool_name="scroll_mouse",
            status=ToolExecutionStatus.ERROR,
            error_code="invalid_scroll_clicks",
            error_message="clicks must be a non-zero integer.",
        )

    api = _get_backend(backend)
    if (err := _require_active_session("scroll_mouse", api)) is not None:
        return err

    try:
        api.mouse_scroll(clicks, horizontal=horizontal)
    except TypeError:
        if horizontal:
            return ToolAdapterResult(
                tool_name="scroll_mouse",
                status=ToolExecutionStatus.UNSUPPORTED,
                error_code="horizontal_scroll_unsupported",
                error_message="Configured input backend does not support horizontal scrolling.",
            )
        api.mouse_scroll(clicks)

    if verify_fn is not None and not verify_fn():
        return ToolAdapterResult(
            tool_name="scroll_mouse",
            status=ToolExecutionStatus.ERROR,
            error_code="verification_failed",
            error_message="Scroll executed, but post-scroll verification failed.",
        )

    direction = "horizontal" if horizontal else "vertical"
    return ToolAdapterResult(
        tool_name="scroll_mouse",
        status=ToolExecutionStatus.SUCCESS,
        output={"clicks": clicks, "horizontal": horizontal},
        evidence=ToolEvidence(
            method="coordinate_fallback",
            details=f"Scrolled {direction} {clicks} clicks.",
        ),
    )


def type_text_fallback(
    text: str,
    verify_fn: Callable[[], bool] | None = None,
    backend: FallbackInputBackend | None = None,
) -> ToolAdapterResult:
    """Type text via Unicode key events as fallback and verify foreground/post-state."""
    api = _get_backend(backend)
    if (err := _require_active_session("type_text", api)) is not None:
        return err

    if verify_fn is None:
        return ToolAdapterResult(
            tool_name="type_text",
            status=ToolExecutionStatus.ERROR,
            error_code="verification_required",
            error_message="Fallback typing requires a post-action verifier (e.g., UIA/OCR readback).",
        )

    api.type_text(text)
    if not verify_fn():
        return ToolAdapterResult(
            tool_name="type_text",
            status=ToolExecutionStatus.ERROR,
            error_code="verification_failed",
            error_message="Fallback text was typed, but expected text/state was not verified.",
        )

    return ToolAdapterResult(
        tool_name="type_text",
        status=ToolExecutionStatus.SUCCESS,
        output={"length": len(text)},
        evidence=ToolEvidence(
            method="coordinate_fallback",
            details="Typed text and verified expected post-action state.",
        ),
    )


def press_key_fallback(
    key: str,
    verify_fn: Callable[[], bool] | None = None,
    backend: FallbackInputBackend | None = None,
) -> ToolAdapterResult:
    """Press a single key via fallback and verify active session / optional state."""
    vk = VK_MAP.get(key.lower().strip())
    if vk is None:
        return ToolAdapterResult(
            tool_name="press_key",
            status=ToolExecutionStatus.ERROR,
            error_code="unsupported_key",
            error_message=f"Unsupported key '{key}'.",
        )

    api = _get_backend(backend)
    if (err := _require_active_session("press_key", api)) is not None:
        return err

    api.press_key(vk)
    if verify_fn is not None and not verify_fn():
        return ToolAdapterResult(
            tool_name="press_key",
            status=ToolExecutionStatus.ERROR,
            error_code="verification_failed",
            error_message="Key press executed, but post-action verification failed.",
        )

    return ToolAdapterResult(
        tool_name="press_key",
        status=ToolExecutionStatus.SUCCESS,
        output={"key": key},
        evidence=ToolEvidence(method="coordinate_fallback", details=f"Pressed key '{key}'."),
    )


def hotkey_fallback(
    keys: list[str],
    verify_fn: Callable[[], bool] | None = None,
    backend: FallbackInputBackend | None = None,
) -> ToolAdapterResult:
    """Press a key combination via fallback and verify active session / optional state."""
    if not keys:
        return ToolAdapterResult(
            tool_name="hotkey",
            status=ToolExecutionStatus.ERROR,
            error_code="invalid_keys",
            error_message="Hotkey list must not be empty.",
        )

    vks: list[int] = []
    for k in keys:
        vk = VK_MAP.get(k.lower().strip())
        if vk is None:
            return ToolAdapterResult(
                tool_name="hotkey",
                status=ToolExecutionStatus.ERROR,
                error_code="unsupported_key",
                error_message=f"Unsupported key '{k}' in hotkey.",
            )
        vks.append(vk)

    api = _get_backend(backend)
    if (err := _require_active_session("hotkey", api)) is not None:
        return err

    api.hotkey(vks)
    if verify_fn is not None and not verify_fn():
        return ToolAdapterResult(
            tool_name="hotkey",
            status=ToolExecutionStatus.ERROR,
            error_code="verification_failed",
            error_message="Hotkey executed, but post-action verification failed.",
        )

    return ToolAdapterResult(
        tool_name="hotkey",
        status=ToolExecutionStatus.SUCCESS,
        output={"keys": keys},
        evidence=ToolEvidence(method="coordinate_fallback", details=f"Executed hotkey {'+'.join(keys)}."),
    )
