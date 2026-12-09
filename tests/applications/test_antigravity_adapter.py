"""Deterministic mocked tests for M05-D Antigravity adapter."""

from pathlib import Path
from types import SimpleNamespace

from PIL import Image

from backend.tools.applications.antigravity import (
    ask_antigravity_progress,
    find_and_focus_antigravity,
    open_agent_panel,
)
from shared.contracts.tool_contract import ToolExecutionStatus


class _FakeMSS:
    monitors = [
        {"left": 0, "top": 0, "width": 80, "height": 60},
        {"left": 0, "top": 0, "width": 80, "height": 60},
    ]

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def grab(self, target):
        w, h = int(target["width"]), int(target["height"])
        return SimpleNamespace(size=(w, h), rgb=Image.new("RGB", (w, h), (0, 0, 0)).tobytes())


class _MockControl:
    def __init__(self, ctype: str, name: str, auto_id: str = "", editable: bool = False) -> None:
        self.element_info = SimpleNamespace(control_type=ctype, name=name, automation_id=auto_id)
        self._editable = editable
        self._text = ""
        self._on_invoke = None

    def invoke(self) -> None:
        if self._on_invoke:
            self._on_invoke()

    def set_edit_text(self, value: str) -> None:
        if not self._editable:
            raise RuntimeError("Not editable")
        self._text = value

    def texts(self) -> list[str]:
        return [self._text]


class _MockWindow:
    def __init__(self, title: str, controls: list[_MockControl]) -> None:
        self._title = title
        self._controls = controls
        self._active = False

    def window_text(self) -> str:
        return self._title

    def class_name(self) -> str:
        return "Chrome_WidgetWin_1"

    def process_id(self) -> int:
        return 11848

    @property
    def handle(self) -> int:
        return 198358

    def is_active(self) -> bool:
        return self._active

    def set_focus(self) -> None:
        self._active = True

    def descendants(self) -> list[_MockControl]:
        return self._controls


class _MockDesktop:
    def __init__(self, windows: list[_MockWindow]) -> None:
        self._windows = windows

    def windows(self) -> list[_MockWindow]:
        return self._windows

    def active_window(self):
        return next((w for w in self._windows if w.is_active()), None)


class _MockInputBackend:
    def __init__(self, on_hotkey=None) -> None:
        self.hotkeys: list[list[int]] = []
        self.keys: list[int] = []
        self._on_hotkey = on_hotkey

    def get_foreground_window(self) -> int:
        return 1

    def get_cursor_pos(self) -> tuple[int, int]:
        return (0, 0)

    def set_cursor_pos(self, x: int, y: int) -> bool:
        return True

    def mouse_click(self, x: int, y: int, button: str = "left", double: bool = False) -> None:
        pass

    def mouse_scroll(self, clicks: int) -> None:
        pass

    def type_text(self, text: str) -> None:
        pass

    def press_key(self, vk_code: int) -> None:
        self.keys.append(vk_code)

    def hotkey(self, vk_codes: list[int]) -> None:
        self.hotkeys.append(vk_codes)
        if self._on_hotkey:
            self._on_hotkey()


def test_antigravity_missing_window() -> None:
    other = _MockDesktop([_MockWindow("Notepad", [])])
    res = find_and_focus_antigravity(desktop=other)
    assert res.status == ToolExecutionStatus.ERROR
    assert res.error_code == "window_not_found"


def test_open_agent_panel_via_uia_then_hotkey_fallback() -> None:
    toggle = _MockControl("CheckBox", "Toggle Agent (Ctrl+Alt+B)")
    chat_input = _MockControl("Edit", "Agent Chat Input", "agent-chat-input", editable=True)
    win = _MockWindow("DevMate - Antigravity IDE", [toggle])
    toggle._on_invoke = lambda: win._controls.append(chat_input)
    desktop = _MockDesktop([win])

    opened = open_agent_panel(desktop=desktop)
    assert opened.status == ToolExecutionStatus.SUCCESS
    assert opened.output["method"] == "uia_click"

    # Now test fallback when UIA toggle is absent
    win2 = _MockWindow("DevMate - Antigravity IDE", [_MockControl("Button", "Quick Open")])
    desktop2 = _MockDesktop([win2])
    hk_backend = _MockInputBackend(
        on_hotkey=lambda: win2._controls.append(_MockControl("Edit", "Agent Chat Input", "chat", editable=True))
    )
    opened_fb = open_agent_panel(desktop=desktop2, input_backend=hk_backend)
    assert opened_fb.status == ToolExecutionStatus.SUCCESS
    assert opened_fb.output["method"] == "hotkey_fallback"

    # Failed post-action verification when hotkey does not reveal chat input
    win3 = _MockWindow("DevMate - Antigravity IDE", [_MockControl("Button", "Quick Open")])
    failed = open_agent_panel(desktop=_MockDesktop([win3]), input_backend=_MockInputBackend())
    assert failed.status == ToolExecutionStatus.UNSUPPORTED


def test_ask_antigravity_progress_requires_explicit_allow_submit(tmp_path: Path) -> None:
    chat_input = _MockControl("Edit", "Agent Chat Input", "agent-chat-input", editable=True)
    win = _MockWindow("DevMate - Antigravity IDE", [chat_input])
    desktop = _MockDesktop([win])
    shot = tmp_path / "ag.png"

    blocked = ask_antigravity_progress(
        "What have you done?",
        allow_submit=False,
        screenshot_path=shot,
        desktop=desktop,
        mss_factory=_FakeMSS,
    )
    assert blocked.status == ToolExecutionStatus.UNSUPPORTED
    assert blocked.error_code == "submission_requires_authorization"
    assert shot.is_file()

    submitted = ask_antigravity_progress(
        "What have you done?",
        allow_submit=True,
        screenshot_path=shot,
        desktop=desktop,
        input_backend=_MockInputBackend(),
        mss_factory=_FakeMSS,
        ocr_fn=lambda _img: "Completed M05-D",
    )
    assert submitted.status == ToolExecutionStatus.SUCCESS
    assert submitted.output["observed_text"] == "Completed M05-D"
