"""M05-A Generic Windows application and window management primitives (Ashwin).

Uses pywinauto UIA as the primary mechanism, verifies every post-action state,
and reports unsupported/locked Windows sessions honestly.
"""

from __future__ import annotations

import ctypes
import subprocess
import time
from typing import Any, Callable

from pywinauto import Desktop

from shared.contracts.tool_contract import ToolAdapterResult, ToolEvidence, ToolExecutionStatus


def _get_desktop(desktop: Any | None) -> Any:
    return desktop if desktop is not None else Desktop(backend="uia")


def _safe_windows(desktop: Any) -> list[Any]:
    return list(desktop.windows())


def _window_meta(win: Any) -> dict[str, Any]:
    title = (win.window_text() or "").strip()
    class_name = ""
    pid = 0
    handle = 0
    try:
        class_name = win.class_name() or ""
    except Exception:
        pass
    try:
        pid = int(win.process_id())
    except Exception:
        pass
    try:
        handle = int(getattr(win, "handle", 0) or 0)
    except Exception:
        pass
    return {
        "title": title,
        "class_name": class_name,
        "process_id": pid,
        "handle": handle,
    }


def _unsupported_session(tool_name: str) -> ToolAdapterResult:
    return ToolAdapterResult(
        tool_name=tool_name,
        status=ToolExecutionStatus.UNSUPPORTED,
        error_code="unsupported_session",
        error_message="UIA returned 0 top-level windows (desktop may be locked or non-interactive).",
        evidence=ToolEvidence(
            method="uia",
            details="No top-level UIA windows available in current session.",
        ),
    )


def _find_target_window(
    windows: list[Any],
    title_contains: str | None = None,
    process_id: int | None = None,
) -> Any | None:
    needle = title_contains.lower().strip() if title_contains else None
    for win in windows:
        meta = _window_meta(win)
        if not meta["title"]:
            continue
        if process_id is not None and meta["process_id"] != process_id:
            continue
        if needle is not None and needle not in meta["title"].lower():
            continue
        return win
    return None


def _is_window_active(win: Any, desktop: Any) -> bool:
    try:
        if hasattr(win, "is_active") and callable(win.is_active):
            if win.is_active():
                return True
    except Exception:
        pass
    try:
        if hasattr(desktop, "active_window") and callable(desktop.active_window):
            active = desktop.active_window()
            if active is not None:
                a_meta = _window_meta(active)
                w_meta = _window_meta(win)
                if w_meta["handle"] and a_meta["handle"]:
                    return a_meta["handle"] == w_meta["handle"]
                return a_meta["title"] == w_meta["title"] and a_meta["process_id"] == w_meta["process_id"]
    except Exception:
        pass
    return False


def list_open_windows(desktop: Any | None = None) -> ToolAdapterResult:
    """List visible top-level windows with titles."""
    uia = _get_desktop(desktop)
    windows = _safe_windows(uia)
    if not windows:
        return _unsupported_session("list_open_windows")

    items = [meta for win in windows if (meta := _window_meta(win))["title"]]
    return ToolAdapterResult(
        tool_name="list_open_windows",
        status=ToolExecutionStatus.SUCCESS,
        output={"windows": items, "count": len(items)},
        evidence=ToolEvidence(
            method="uia",
            details=f"Enumerated {len(items)} titled top-level windows.",
        ),
    )


def get_active_window(desktop: Any | None = None) -> ToolAdapterResult:
    """Inspect the currently active foreground window."""
    uia = _get_desktop(desktop)
    windows = _safe_windows(uia)
    if not windows:
        return _unsupported_session("get_active_window")

    active = None
    if hasattr(uia, "active_window") and callable(uia.active_window):
        try:
            active = uia.active_window()
        except Exception:
            active = None

    if active is None:
        for win in windows:
            try:
                if hasattr(win, "is_active") and win.is_active():
                    active = win
                    break
            except Exception:
                continue

    if active is None:
        return ToolAdapterResult(
            tool_name="get_active_window",
            status=ToolExecutionStatus.ERROR,
            error_code="active_window_unavailable",
            error_message="Could not determine an active foreground window.",
            evidence=ToolEvidence(method="uia", details="No active foreground window detected."),
        )

    meta = _window_meta(active)
    return ToolAdapterResult(
        tool_name="get_active_window",
        status=ToolExecutionStatus.SUCCESS,
        output=meta,
        evidence=ToolEvidence(
            method="uia",
            window_title=meta["title"],
            details=f"Active window PID={meta['process_id']}.",
        ),
    )


def launch_application(
    executable: str,
    args: list[str] | None = None,
    expected_title: str | None = None,
    timeout_seconds: float = 5.0,
    poll_interval: float = 0.25,
    desktop: Any | None = None,
    popen_fn: Callable[..., Any] | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> ToolAdapterResult:
    """Launch an application (shell=False) and verify its process/window appears."""
    if not executable or not executable.strip():
        return ToolAdapterResult(
            tool_name="launch_application",
            status=ToolExecutionStatus.ERROR,
            error_code="invalid_executable",
            error_message="Executable path or command must be non-empty.",
        )

    launcher = popen_fn or subprocess.Popen
    cmd = [executable.strip(), *(args or [])]
    try:
        proc = launcher(cmd, shell=False)
    except OSError as exc:
        return ToolAdapterResult(
            tool_name="launch_application",
            status=ToolExecutionStatus.ERROR,
            error_code="launch_failed",
            error_message=f"Failed to launch '{executable}': {exc}",
        )

    pid = int(getattr(proc, "pid", 0) or 0)
    uia = _get_desktop(desktop)
    deadline = time.monotonic() + max(timeout_seconds, 0.0)

    while True:
        windows = _safe_windows(uia)
        if windows:
            matched = _find_target_window(
                windows,
                title_contains=expected_title,
                process_id=pid if expected_title is None and pid else None,
            )
            if matched is None and expected_title:
                matched = _find_target_window(windows, title_contains=expected_title)
            if matched is not None:
                meta = _window_meta(matched)
                return ToolAdapterResult(
                    tool_name="launch_application",
                    status=ToolExecutionStatus.SUCCESS,
                    output={"process_id": pid, "window": meta},
                    evidence=ToolEvidence(
                        method="uia",
                        window_title=meta["title"],
                        app_name=executable,
                        details=f"Verified launched window PID={meta['process_id']}.",
                    ),
                )

        if hasattr(proc, "poll") and proc.poll() not in (None, 0):
            return ToolAdapterResult(
                tool_name="launch_application",
                status=ToolExecutionStatus.ERROR,
                error_code="process_exited_early",
                error_message=f"Process exited with code {proc.poll()} before window appeared.",
            )

        if time.monotonic() >= deadline:
            break
        sleep_fn(poll_interval)

    return ToolAdapterResult(
        tool_name="launch_application",
        status=ToolExecutionStatus.ERROR,
        error_code="launch_verification_timeout",
        error_message="Application launched, but no matching window could be verified within timeout.",
        evidence=ToolEvidence(
            method="uia",
            app_name=executable,
            details=f"Timed out verifying window for PID={pid}.",
        ),
    )


def focus_window(
    title_contains: str | None = None,
    process_id: int | None = None,
    desktop: Any | None = None,
    tool_name: str = "focus_window",
) -> ToolAdapterResult:
    """Bring a matching window to the foreground and verify it is active."""
    if not title_contains and process_id is None:
        return ToolAdapterResult(
            tool_name=tool_name,
            status=ToolExecutionStatus.ERROR,
            error_code="invalid_target",
            error_message="Provide title_contains or process_id.",
        )

    uia = _get_desktop(desktop)
    windows = _safe_windows(uia)
    if not windows:
        return _unsupported_session(tool_name)

    win = _find_target_window(windows, title_contains=title_contains, process_id=process_id)
    if win is None:
        return ToolAdapterResult(
            tool_name=tool_name,
            status=ToolExecutionStatus.ERROR,
            error_code="window_not_found",
            error_message="No matching window found.",
            evidence=ToolEvidence(method="uia", details="Target window not present."),
        )

    try:
        win.set_focus()
    except Exception as exc:
        return ToolAdapterResult(
            tool_name=tool_name,
            status=ToolExecutionStatus.ERROR,
            error_code="focus_failed",
            error_message=f"set_focus failed: {exc}",
        )

    if not _is_window_active(win, uia):
        meta = _window_meta(win)
        return ToolAdapterResult(
            tool_name=tool_name,
            status=ToolExecutionStatus.ERROR,
            error_code="verification_failed",
            error_message="set_focus was called, but the target window did not become active.",
            evidence=ToolEvidence(
                method="uia",
                window_title=meta["title"],
                details="Post-action active window check failed.",
            ),
        )

    meta = _window_meta(win)
    return ToolAdapterResult(
        tool_name=tool_name,
        status=ToolExecutionStatus.SUCCESS,
        output=meta,
        evidence=ToolEvidence(
            method="uia",
            window_title=meta["title"],
            details=f"Verified foreground window PID={meta['process_id']}.",
        ),
    )


def switch_window(
    title_contains: str | None = None,
    process_id: int | None = None,
    desktop: Any | None = None,
) -> ToolAdapterResult:
    """Switch foreground focus to the specified window and verify."""
    return focus_window(
        title_contains=title_contains,
        process_id=process_id,
        desktop=desktop,
        tool_name="switch_window",
    )


def _is_window_minimized(win: Any) -> bool:
    try:
        if hasattr(win, "is_minimized") and callable(win.is_minimized):
            if win.is_minimized():
                return True
    except Exception:
        pass
    try:
        hwnd = int(getattr(win, "handle", 0) or 0)
        if hwnd and hasattr(ctypes, "windll"):
            return bool(ctypes.windll.user32.IsIconic(hwnd))
    except Exception:
        pass
    return False


def minimize_window(
    title_contains: str | None = None,
    process_id: int | None = None,
    timeout_seconds: float = 1.0,
    poll_interval: float = 0.05,
    desktop: Any | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> ToolAdapterResult:
    """Minimize a window and verify its minimized state."""
    uia = _get_desktop(desktop)
    windows = _safe_windows(uia)
    if not windows:
        return _unsupported_session("minimize_window")

    win = _find_target_window(windows, title_contains=title_contains, process_id=process_id)
    if win is None:
        return ToolAdapterResult(
            tool_name="minimize_window",
            status=ToolExecutionStatus.ERROR,
            error_code="window_not_found",
            error_message="No matching window found.",
        )

    meta = _window_meta(win)
    if _is_window_minimized(win):
        return ToolAdapterResult(
            tool_name="minimize_window",
            status=ToolExecutionStatus.SUCCESS,
            output={**meta, "already_minimized": True},
            evidence=ToolEvidence(
                method="uia",
                window_title=meta["title"],
                details="Window was already minimized.",
            ),
        )

    try:
        win.minimize()
    except Exception as exc:
        return ToolAdapterResult(
            tool_name="minimize_window",
            status=ToolExecutionStatus.ERROR,
            error_code="minimize_failed",
            error_message=f"minimize failed: {exc}",
        )

    minimized = _wait_until(
        lambda: _is_window_minimized(win),
        timeout_seconds=timeout_seconds,
        poll_interval=poll_interval,
        sleep_fn=sleep_fn,
    )
    if not minimized:
        return ToolAdapterResult(
            tool_name="minimize_window",
            status=ToolExecutionStatus.ERROR,
            error_code="verification_failed",
            error_message="minimize was called, but window did not report minimized state.",
        )

    return ToolAdapterResult(
        tool_name="minimize_window",
        status=ToolExecutionStatus.SUCCESS,
        output=meta,
        evidence=ToolEvidence(
            method="uia",
            window_title=meta["title"],
            details="Verified window is minimized.",
        ),
    )


def _wait_until(
    predicate: Callable[[], bool],
    timeout_seconds: float = 1.0,
    poll_interval: float = 0.05,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> bool:
    deadline = time.monotonic() + max(timeout_seconds, 0.0)
    while True:
        try:
            if predicate():
                return True
        except Exception:
            pass
        if time.monotonic() >= deadline:
            return False
        sleep_fn(poll_interval)


def restore_window(
    title_contains: str | None = None,
    process_id: int | None = None,
    timeout_seconds: float = 1.0,
    poll_interval: float = 0.05,
    desktop: Any | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> ToolAdapterResult:
    """Restore a minimized or maximized window and verify it is no longer minimized."""
    uia = _get_desktop(desktop)
    windows = _safe_windows(uia)
    if not windows:
        return _unsupported_session("restore_window")

    win = _find_target_window(windows, title_contains=title_contains, process_id=process_id)
    if win is None:
        return ToolAdapterResult(
            tool_name="restore_window",
            status=ToolExecutionStatus.ERROR,
            error_code="window_not_found",
            error_message="No matching window found.",
        )

    try:
        win.restore()
    except Exception as exc:
        return ToolAdapterResult(
            tool_name="restore_window",
            status=ToolExecutionStatus.ERROR,
            error_code="restore_failed",
            error_message=f"restore failed: {exc}",
        )

    if hasattr(win, "is_minimized"):
        restored = _wait_until(
            lambda: not win.is_minimized(),
            timeout_seconds=timeout_seconds,
            poll_interval=poll_interval,
            sleep_fn=sleep_fn,
        )
        if not restored:
            return ToolAdapterResult(
                tool_name="restore_window",
                status=ToolExecutionStatus.ERROR,
                error_code="verification_failed",
                error_message="restore was called, but window remained minimized.",
            )

    meta = _window_meta(win)
    return ToolAdapterResult(
        tool_name="restore_window",
        status=ToolExecutionStatus.SUCCESS,
        output=meta,
        evidence=ToolEvidence(
            method="uia",
            window_title=meta["title"],
            details="Verified window restored from minimized state.",
        ),
    )


def maximize_window(
    title_contains: str | None = None,
    process_id: int | None = None,
    timeout_seconds: float = 1.0,
    poll_interval: float = 0.05,
    desktop: Any | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> ToolAdapterResult:
    """Maximize a window (restoring first if minimized) and verify its maximized state."""
    uia = _get_desktop(desktop)
    windows = _safe_windows(uia)
    if not windows:
        return _unsupported_session("maximize_window")

    win = _find_target_window(windows, title_contains=title_contains, process_id=process_id)
    if win is None:
        return ToolAdapterResult(
            tool_name="maximize_window",
            status=ToolExecutionStatus.ERROR,
            error_code="window_not_found",
            error_message="No matching window found.",
        )

    try:
        if hasattr(win, "is_minimized") and win.is_minimized() and hasattr(win, "restore"):
            win.restore()
            _wait_until(
                lambda: not win.is_minimized(),
                timeout_seconds=timeout_seconds,
                poll_interval=poll_interval,
                sleep_fn=sleep_fn,
            )
        win.maximize()
    except Exception as exc:
        return ToolAdapterResult(
            tool_name="maximize_window",
            status=ToolExecutionStatus.ERROR,
            error_code="maximize_failed",
            error_message=f"maximize failed: {exc}",
        )

    maximized = hasattr(win, "is_maximized") and _wait_until(
        lambda: bool(win.is_maximized()),
        timeout_seconds=timeout_seconds,
        poll_interval=poll_interval,
        sleep_fn=sleep_fn,
    )
    if not maximized:
        return ToolAdapterResult(
            tool_name="maximize_window",
            status=ToolExecutionStatus.ERROR,
            error_code="verification_failed",
            error_message="maximize was called, but window did not report maximized state.",
        )

    meta = _window_meta(win)
    return ToolAdapterResult(
        tool_name="maximize_window",
        status=ToolExecutionStatus.SUCCESS,
        output=meta,
        evidence=ToolEvidence(
            method="uia",
            window_title=meta["title"],
            details="Verified window is maximized.",
        ),
    )


def close_window(
    title_contains: str | None = None,
    process_id: int | None = None,
    desktop: Any | None = None,
) -> ToolAdapterResult:
    """Close a window and verify it is no longer present in top-level windows."""
    uia = _get_desktop(desktop)
    windows = _safe_windows(uia)
    if not windows:
        return _unsupported_session("close_window")

    win = _find_target_window(windows, title_contains=title_contains, process_id=process_id)
    if win is None:
        return ToolAdapterResult(
            tool_name="close_window",
            status=ToolExecutionStatus.ERROR,
            error_code="window_not_found",
            error_message="No matching window found.",
        )

    before_meta = _window_meta(win)
    try:
        win.close()
    except Exception as exc:
        return ToolAdapterResult(
            tool_name="close_window",
            status=ToolExecutionStatus.ERROR,
            error_code="close_failed",
            error_message=f"close failed: {exc}",
        )

    remaining = _safe_windows(uia)
    still_there = any(
        (
            before_meta["handle"]
            and _window_meta(w)["handle"] == before_meta["handle"]
        )
        or (
            not before_meta["handle"]
            and _window_meta(w)["title"] == before_meta["title"]
            and _window_meta(w)["process_id"] == before_meta["process_id"]
        )
        for w in remaining
    )
    if still_there:
        return ToolAdapterResult(
            tool_name="close_window",
            status=ToolExecutionStatus.ERROR,
            error_code="verification_failed",
            error_message="close was called, but window is still open (e.g., unsaved-changes prompt).",
            evidence=ToolEvidence(
                method="uia",
                window_title=before_meta["title"],
                details="Window remained in UIA top-level list after close().",
            ),
        )

    return ToolAdapterResult(
        tool_name="close_window",
        status=ToolExecutionStatus.SUCCESS,
        output=before_meta,
        evidence=ToolEvidence(
            method="uia",
            window_title=before_meta["title"],
            details="Verified window is no longer in top-level UIA list.",
        ),
    )
