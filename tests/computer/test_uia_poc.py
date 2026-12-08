"""Unit tests for M05 UIA proof-of-concept using deterministic mock windows."""

from types import SimpleNamespace

from backend.tools.computer.uia_poc import inspect_target_windows


class _MockDesktopEmpty:
    def windows(self):
        return []


class _MockControl:
    def __init__(self, control_type: str, name: str, automation_id: str) -> None:
        self.element_info = SimpleNamespace(
            control_type=control_type,
            name=name,
            automation_id=automation_id,
        )


class _MockWindow:
    def __init__(self, title: str, controls: list[_MockControl]) -> None:
        self._title = title
        self._controls = controls

    def window_text(self) -> str:
        return self._title

    def class_name(self) -> str:
        return "Chrome_WidgetWin_1"

    def process_id(self) -> int:
        return 1234

    def descendants(self) -> list[_MockControl]:
        return self._controls


class _MockDesktopWithAntigravity:
    def windows(self):
        return [
            _MockWindow(
                "DevMate - Antigravity",
                [_MockControl("Edit", "Chat Input", "chat-input")],
            )
        ]


def test_inspect_reports_unsupported_session_when_no_windows() -> None:
    res = inspect_target_windows(desktop=_MockDesktopEmpty())
    assert res["status"] == "unsupported_session"
    assert res["windows"] == []


def test_inspect_samples_target_antigravity_controls() -> None:
    res = inspect_target_windows(desktop=_MockDesktopWithAntigravity())
    assert res["status"] == "ok"
    assert len(res["windows"]) == 1
    win = res["windows"][0]
    assert win["title"] == "DevMate - Antigravity"
    assert win["uia_accessible"] is True
    assert win["sample_controls"][0]["automation_id"] == "chat-input"
