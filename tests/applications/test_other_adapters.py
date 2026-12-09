"""Deterministic mocked tests for VS Code, OpenCode, and Codex adapters."""

from pathlib import Path
from types import SimpleNamespace

from PIL import Image

from backend.tools.applications.codex import collect_codex_evidence, focus_codex
from backend.tools.applications.opencode import (
    collect_opencode_evidence,
    focus_opencode,
    trigger_opencode_action,
)
from backend.tools.applications.vscode import (
    collect_vscode_evidence,
    focus_vscode,
    open_vscode_quick_open,
)
from shared.contracts.tool_contract import ToolExecutionStatus


class _FakeMSS:
    monitors = [
        {"left": 0, "top": 0, "width": 64, "height": 48},
        {"left": 0, "top": 0, "width": 64, "height": 48},
    ]

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def grab(self, target):
        w, h = int(target["width"]), int(target["height"])
        return SimpleNamespace(size=(w, h), rgb=Image.new("RGB", (w, h), (1, 2, 3)).tobytes())


class _MockControl:
    def __init__(self, ctype: str, name: str) -> None:
        self.element_info = SimpleNamespace(control_type=ctype, name=name, automation_id="")

    def invoke(self) -> None:
        pass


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
        return 555

    @property
    def handle(self) -> int:
        return 777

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


class _MockInput:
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
        pass

    def hotkey(self, vk_codes: list[int]) -> None:
        pass


def test_missing_windows_report_honestly() -> None:
    empty_other = _MockDesktop([_MockWindow("Notepad", [])])
    assert focus_vscode(desktop=empty_other).error_code == "window_not_found"
    assert focus_opencode(desktop=empty_other).error_code == "window_not_found"
    assert focus_codex(desktop=empty_other).error_code == "window_not_found"


def test_vscode_evidence_and_quick_open(tmp_path: Path) -> None:
    win = _MockWindow("DevMate - Visual Studio Code", [_MockControl("Button", "Quick Open")])
    desktop = _MockDesktop([win])

    ev = collect_vscode_evidence(screenshot_path=tmp_path / "vs.png", desktop=desktop, mss_factory=_FakeMSS)
    assert ev.status == ToolExecutionStatus.SUCCESS
    assert ev.output["controls_count"] == 1

    qo = open_vscode_quick_open(desktop=desktop)
    assert qo.status == ToolExecutionStatus.SUCCESS

    # When Quick Open button missing and Ctrl+P fails verification
    win_no_btn = _MockWindow("DevMate - Visual Studio Code", [_MockControl("Pane", "Editor")])
    failed = open_vscode_quick_open(desktop=_MockDesktop([win_no_btn]), input_backend=_MockInput())
    assert failed.status == ToolExecutionStatus.UNSUPPORTED


def test_opencode_and_codex_adapters(tmp_path: Path) -> None:
    oc_win = _MockWindow("OpenCode", [])
    oc_ev = collect_opencode_evidence(
        screenshot_path=tmp_path / "oc.png",
        desktop=_MockDesktop([oc_win]),
        mss_factory=_FakeMSS,
    )
    assert oc_ev.status == ToolExecutionStatus.SUCCESS
    assert oc_ev.output["uia_status"] == "unsupported"

    hk_ok = trigger_opencode_action(
        control_name="Missing",
        fallback_hotkey=["ctrl", "k"],
        verify_fn=lambda: True,
        desktop=_MockDesktop([oc_win]),
        input_backend=_MockInput(),
    )
    assert hk_ok.status == ToolExecutionStatus.SUCCESS

    cx_win = _MockWindow("Codex", [_MockControl("Text", "Session")])
    cx_ev = collect_codex_evidence(
        screenshot_path=tmp_path / "cx.png",
        desktop=_MockDesktop([cx_win]),
        mss_factory=_FakeMSS,
    )
    assert cx_ev.status == ToolExecutionStatus.SUCCESS
    assert cx_ev.output["controls_count"] == 1
