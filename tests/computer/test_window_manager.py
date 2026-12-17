"""Deterministic mocked unit tests for M05-A window_manager.py."""

from backend.tools.computer.window_manager import (
    _resolve_executable,
    close_window,
    focus_window,
    get_active_window,
    launch_application,
    launch_named_notepad,
    list_open_windows,
    maximize_window,
    minimize_window,
    restore_window,
    switch_window,
)
from shared.contracts.tool_contract import ToolExecutionStatus


class _MockWindow:
    def __init__(
        self,
        title: str,
        pid: int = 100,
        handle: int = 1,
        active: bool = False,
        desktop: "_MockDesktop | None" = None,
    ) -> None:
        self._title = title
        self._pid = pid
        self._handle = handle
        self._active = active
        self._minimized = False
        self._maximized = False
        self._desktop = desktop
        self.fail_focus_verify = False
        self.fail_close_verify = False

    def window_text(self) -> str:
        return self._title

    def class_name(self) -> str:
        return "MockClass"

    def process_id(self) -> int:
        return self._pid

    @property
    def handle(self) -> int:
        return self._handle

    def is_active(self) -> bool:
        return self._active

    def set_focus(self) -> None:
        if not self.fail_focus_verify:
            self._active = True

    def minimize(self) -> None:
        self._minimized = True
        self._maximized = False

    def is_minimized(self) -> bool:
        return self._minimized

    def restore(self) -> None:
        self._minimized = False
        self._maximized = False

    def maximize(self) -> None:
        if not self._minimized:
            self._maximized = True

    def is_maximized(self) -> bool:
        return self._maximized

    def close(self) -> None:
        if not self.fail_close_verify and self._desktop is not None:
            self._desktop.items = [w for w in self._desktop.items if w.handle != self._handle]


class _MockDesktop:
    def __init__(self, items: list[_MockWindow] | None = None) -> None:
        self.items = items or []

    def windows(self) -> list[_MockWindow]:
        return list(self.items)

    def active_window(self) -> _MockWindow | None:
        return next((w for w in self.items if w.is_active()), None)


def test_unsupported_session_when_no_windows() -> None:
    empty = _MockDesktop([])
    assert list_open_windows(desktop=empty).status == ToolExecutionStatus.UNSUPPORTED
    assert get_active_window(desktop=empty).error_code == "unsupported_session"
    assert focus_window(title_contains="Code", desktop=empty).status == ToolExecutionStatus.UNSUPPORTED


def test_list_and_active_window() -> None:
    w1 = _MockWindow("DevMate - Antigravity", pid=10, handle=1, active=True)
    w2 = _MockWindow("Visual Studio Code", pid=20, handle=2, active=False)
    desktop = _MockDesktop([w1, w2])

    listed = list_open_windows(desktop=desktop)
    assert listed.status == ToolExecutionStatus.SUCCESS
    assert listed.output["count"] == 2

    active = get_active_window(desktop=desktop)
    assert active.status == ToolExecutionStatus.SUCCESS
    assert active.output["title"] == "DevMate - Antigravity"


def test_focus_and_switch_verify_post_state() -> None:
    w1 = _MockWindow("Visual Studio Code", pid=20, handle=2, active=False)
    desktop = _MockDesktop([w1])

    res = switch_window(title_contains="Visual Studio", desktop=desktop)
    assert res.status == ToolExecutionStatus.SUCCESS
    assert res.evidence is not None
    assert res.evidence.window_title == "Visual Studio Code"

    w1._active = False
    w1.fail_focus_verify = True
    failed = focus_window(title_contains="Visual Studio", desktop=desktop)
    assert failed.status == ToolExecutionStatus.ERROR
    assert failed.error_code == "verification_failed"


def test_minimize_restore_maximize_and_close_verify() -> None:
    desktop = _MockDesktop([])
    w1 = _MockWindow("Notepad", pid=30, handle=3, desktop=desktop)
    desktop.items.append(w1)

    assert minimize_window(title_contains="Notepad", desktop=desktop).status == ToolExecutionStatus.SUCCESS
    assert maximize_window(title_contains="Notepad", timeout_seconds=0.0, desktop=desktop, sleep_fn=lambda _t: None).status == ToolExecutionStatus.SUCCESS

    assert minimize_window(title_contains="Notepad", desktop=desktop).status == ToolExecutionStatus.SUCCESS
    assert restore_window(title_contains="Notepad", timeout_seconds=0.0, desktop=desktop, sleep_fn=lambda _t: None).status == ToolExecutionStatus.SUCCESS

    # Missing window & failed maximize verification
    assert maximize_window(title_contains="Missing", desktop=desktop).error_code == "window_not_found"
    w1.maximize = lambda: None
    w1._maximized = False
    failed_max = maximize_window(title_contains="Notepad", timeout_seconds=0.0, desktop=desktop, sleep_fn=lambda _t: None)
    assert failed_max.status == ToolExecutionStatus.ERROR
    assert failed_max.error_code == "verification_failed"

    w1.fail_close_verify = True
    still_open = close_window(title_contains="Notepad", desktop=desktop)
    assert still_open.status == ToolExecutionStatus.ERROR
    assert still_open.error_code == "verification_failed"

    w1.fail_close_verify = False
    closed = close_window(title_contains="Notepad", desktop=desktop)
    assert closed.status == ToolExecutionStatus.SUCCESS


def test_minimize_window_cases() -> None:
    desktop = _MockDesktop([])
    assert minimize_window(title_contains="Missing", desktop=desktop).error_code == "unsupported_session"

    w1 = _MockWindow("Editor", pid=40, handle=4, desktop=desktop)
    desktop.items.append(w1)
    assert minimize_window(title_contains="Missing", desktop=desktop).error_code == "window_not_found"

    # Normal window minimize
    ok = minimize_window(title_contains="Editor", timeout_seconds=0.0, desktop=desktop, sleep_fn=lambda _t: None)
    assert ok.status == ToolExecutionStatus.SUCCESS

    # Already minimized window
    already = minimize_window(title_contains="Editor", timeout_seconds=0.0, desktop=desktop, sleep_fn=lambda _t: None)
    assert already.status == ToolExecutionStatus.SUCCESS
    assert already.output.get("already_minimized") is True

    # Failed minimize verification
    w1._minimized = False
    w1.minimize = lambda: None
    failed = minimize_window(title_contains="Editor", timeout_seconds=0.0, desktop=desktop, sleep_fn=lambda _t: None)
    assert failed.status == ToolExecutionStatus.ERROR
    assert failed.error_code == "verification_failed"


def test_launch_application_verifies_window_appears_and_handles_timeout() -> None:
    desktop = _MockDesktop([])

    class _FakeProc:
        pid = 999

        def poll(self):
            return None

    def _popen_adds_window(_cmd, shell=False):
        assert shell is False
        desktop.items.append(_MockWindow("Code - DevMate", pid=999, handle=9))
        return _FakeProc()

    ok = launch_application(
        "code",
        expected_title="Code",
        timeout_seconds=0.5,
        desktop=desktop,
        popen_fn=_popen_adds_window,
        sleep_fn=lambda _t: None,
    )
    assert ok.status == ToolExecutionStatus.SUCCESS
    assert ok.output["process_id"] == 999

    empty_desktop = _MockDesktop([])
    timed_out = launch_application(
        "code",
        expected_title="NeverAppears",
        timeout_seconds=0.0,
        desktop=empty_desktop,
        popen_fn=lambda _cmd, shell=False: _FakeProc(),
        sleep_fn=lambda _t: None,
    )
    assert timed_out.status == ToolExecutionStatus.ERROR
    assert timed_out.error_code == "launch_verification_timeout"


def test_resolve_executable_handles_chrome_and_vscode_aliases(monkeypatch, tmp_path) -> None:
    fake_chrome = tmp_path / "chrome.exe"
    fake_chrome.write_text("", encoding="utf-8")
    fake_code = tmp_path / "Code.exe"
    fake_code.write_text("", encoding="utf-8")

    monkeypatch.setattr("backend.tools.computer.window_manager.shutil.which", lambda name: {
        "chrome.exe": str(fake_chrome),
        "Code.exe": str(fake_code),
    }.get(name))
    monkeypatch.setattr("backend.tools.computer.window_manager._lookup_app_paths", lambda _name: None)
    monkeypatch.setattr("backend.tools.computer.window_manager.os.path.expandvars", lambda p: str(tmp_path / "missing" / "bin.exe"))

    resolved_chrome, chrome_hint = _resolve_executable("Google Chrome")
    assert resolved_chrome == str(fake_chrome)
    assert chrome_hint == "Chrome"

    resolved_code, code_hint = _resolve_executable("vscode")
    assert resolved_code == str(fake_code)
    assert code_hint == "Visual Studio Code"


def test_launch_named_notepad_creates_file_and_rejects_traversal(tmp_path) -> None:
    bad = launch_named_notepad("../escape", base_dir=tmp_path)
    assert bad.status == ToolExecutionStatus.ERROR
    assert bad.error_code == "invalid_document_name"

    desktop = _MockDesktop([])

    class _FakeProc:
        pid = 555

        def poll(self):
            return None

    seen_cmds: list[list[str]] = []

    def _popen_notepad(cmd, shell=False):
        assert shell is False
        seen_cmds.append(cmd)
        desktop.items.append(_MockWindow("Testing_Agent_DevMate.txt - Notepad", pid=888, handle=12))
        return _FakeProc()

    res = launch_named_notepad(
        "Testing_Agent_DevMate",
        base_dir=tmp_path,
        timeout_seconds=0.5,
        desktop=desktop,
        popen_fn=_popen_notepad,
        sleep_fn=lambda _t: None,
    )
    expected_file = (tmp_path / "Testing_Agent_DevMate.txt").resolve()
    assert res.status == ToolExecutionStatus.SUCCESS
    assert expected_file.is_file()
    assert res.output["document_path"] == str(expected_file)
    assert seen_cmds == [["notepad", str(expected_file)]]
