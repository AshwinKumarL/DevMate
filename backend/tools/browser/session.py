"""M05-E Browser lifecycle, isolated sessions, and URL safety validation."""

from __future__ import annotations

from typing import Any, Callable
from urllib.parse import urlparse

from shared.contracts.tool_contract import ToolAdapterResult, ToolEvidence, ToolExecutionStatus


ALLOWED_SCHEMES = frozenset({"http", "https"})


def validate_url(url: str) -> str | None:
    """Validate URL scheme and host; return error message if unsafe/invalid, else None."""
    if not url or not isinstance(url, str):
        return "URL must be a non-empty string."
    stripped = url.strip()
    parsed = urlparse(stripped)
    scheme = (parsed.scheme or "").lower()
    if scheme not in ALLOWED_SCHEMES:
        return f"Disallowed URL scheme '{scheme or 'none'}'; only http and https are permitted."
    if not parsed.netloc:
        return "URL must include a valid host."
    return None


def _default_playwright_factory() -> Any:
    from playwright.sync_api import sync_playwright  # type: ignore[import-not-found]

    return sync_playwright()


class BrowserSessionManager:
    """Manages an isolated Playwright browser context and tabs."""

    def __init__(
        self,
        playwright_factory: Callable[[], Any] | None = None,
        headless: bool = False,
    ) -> None:
        self._factory = playwright_factory or _default_playwright_factory
        self._headless = headless
        self._pw_cm: Any = None
        self._pw: Any = None
        self._browser: Any = None
        self._context: Any = None
        self._pages: dict[str, Any] = {}
        self._next_tab_id = 1

    def launch(self) -> ToolAdapterResult:
        """Start an isolated Playwright browser and context."""
        if self._browser is not None and self._context is not None:
            return ToolAdapterResult(
                tool_name="browser_launch",
                status=ToolExecutionStatus.SUCCESS,
                output={"already_running": True, "tab_count": len(self._pages)},
                evidence=ToolEvidence(method="playwright", details="Browser session already active."),
            )

        try:
            self._pw_cm = self._factory()
            self._pw = self._pw_cm.__enter__()
            self._browser = self._pw.chromium.launch(headless=self._headless)
            self._context = self._browser.new_context()
            page = self._context.new_page()
            tab_id = self._register_page(page)
        except ImportError:
            self._reset_handles()
            return ToolAdapterResult(
                tool_name="browser_launch",
                status=ToolExecutionStatus.UNSUPPORTED,
                error_code="playwright_unavailable",
                error_message="Playwright is not installed; install playwright and browser binaries after approval.",
                evidence=ToolEvidence(method="playwright", details="Playwright package not installed."),
            )
        except Exception as exc:
            self._reset_handles()
            return ToolAdapterResult(
                tool_name="browser_launch",
                status=ToolExecutionStatus.ERROR,
                error_code="browser_launch_failed",
                error_message=f"Failed to launch browser: {exc}",
            )

        return ToolAdapterResult(
            tool_name="browser_launch",
            status=ToolExecutionStatus.SUCCESS,
            output={"tab_id": tab_id, "headless": self._headless},
            evidence=ToolEvidence(
                method="playwright",
                details=f"Launched isolated browser session (tab_id={tab_id}).",
            ),
        )

    def _register_page(self, page: Any) -> str:
        tab_id = f"tab-{self._next_tab_id}"
        self._next_tab_id += 1
        self._pages[tab_id] = page
        return tab_id

    def get_page(self, tab_id: str | None = None) -> Any | None:
        if tab_id is not None:
            return self._pages.get(tab_id)
        if not self._pages:
            return None
        return next(iter(self._pages.values()))

    def open_tab(self) -> ToolAdapterResult:
        """Open a new tab in the isolated browser context."""
        if self._context is None:
            return ToolAdapterResult(
                tool_name="browser_open_tab",
                status=ToolExecutionStatus.ERROR,
                error_code="session_not_started",
                error_message="Browser session is not running.",
            )
        page = self._context.new_page()
        tab_id = self._register_page(page)
        return ToolAdapterResult(
            tool_name="browser_open_tab",
            status=ToolExecutionStatus.SUCCESS,
            output={"tab_id": tab_id, "tab_count": len(self._pages)},
            evidence=ToolEvidence(method="playwright", details=f"Opened {tab_id}."),
        )

    def close_tab(self, tab_id: str) -> ToolAdapterResult:
        """Close a specific tab and verify it was removed."""
        page = self._pages.pop(tab_id, None)
        if page is None:
            return ToolAdapterResult(
                tool_name="browser_close_tab",
                status=ToolExecutionStatus.ERROR,
                error_code="tab_not_found",
                error_message=f"Tab '{tab_id}' not found.",
            )
        page.close()
        return ToolAdapterResult(
            tool_name="browser_close_tab",
            status=ToolExecutionStatus.SUCCESS,
            output={"tab_id": tab_id, "remaining_tabs": len(self._pages)},
            evidence=ToolEvidence(method="playwright", details=f"Closed {tab_id}."),
        )

    def navigate_to(self, url: str, tab_id: str | None = None) -> ToolAdapterResult:
        """Validate URL and navigate the target tab, verifying resulting URL and title."""
        if (err := validate_url(url)) is not None:
            return ToolAdapterResult(
                tool_name="browser_navigate",
                status=ToolExecutionStatus.ERROR,
                error_code="invalid_url",
                error_message=err,
            )

        page = self.get_page(tab_id)
        if page is None:
            return ToolAdapterResult(
                tool_name="browser_navigate",
                status=ToolExecutionStatus.ERROR,
                error_code="session_not_started",
                error_message="No active browser tab; launch browser first.",
            )

        try:
            page.goto(url, wait_until="domcontentloaded")
            current_url = str(getattr(page, "url", "") or "")
            title = str(page.title() or "")
        except Exception as exc:
            return ToolAdapterResult(
                tool_name="browser_navigate",
                status=ToolExecutionStatus.ERROR,
                error_code="navigation_failed",
                error_message=f"Navigation to '{url}' failed: {exc}",
            )

        if not current_url:
            return ToolAdapterResult(
                tool_name="browser_navigate",
                status=ToolExecutionStatus.ERROR,
                error_code="verification_failed",
                error_message="Navigation completed without a verifiable page URL.",
            )

        return ToolAdapterResult(
            tool_name="browser_navigate",
            status=ToolExecutionStatus.SUCCESS,
            output={"url": current_url, "title": title},
            evidence=ToolEvidence(
                method="playwright",
                window_title=title,
                details=f"Navigated to {current_url}.",
            ),
        )

    def get_page_info(self, tab_id: str | None = None) -> ToolAdapterResult:
        """Retrieve current URL and title of the active or specified tab."""
        page = self.get_page(tab_id)
        if page is None:
            return ToolAdapterResult(
                tool_name="browser_page_info",
                status=ToolExecutionStatus.ERROR,
                error_code="session_not_started",
                error_message="No active browser tab.",
            )
        current_url = str(getattr(page, "url", "") or "")
        title = str(page.title() or "")
        return ToolAdapterResult(
            tool_name="browser_page_info",
            status=ToolExecutionStatus.SUCCESS,
            output={"url": current_url, "title": title},
            evidence=ToolEvidence(method="playwright", window_title=title, details=f"URL: {current_url}"),
        )

    def _reset_handles(self) -> None:
        self._pages.clear()
        self._context = None
        self._browser = None
        self._pw = None
        self._pw_cm = None

    def close(self) -> ToolAdapterResult:
        """Close all tabs, browser context, and Playwright runtime cleanly."""
        errors: list[str] = []
        for obj, method in (
            (self._context, "close"),
            (self._browser, "close"),
            (self._pw_cm, "__exit__"),
        ):
            if obj is not None:
                try:
                    if method == "__exit__":
                        obj.__exit__(None, None, None)
                    else:
                        getattr(obj, method)()
                except Exception as exc:
                    errors.append(str(exc))

        self._reset_handles()
        if errors:
            return ToolAdapterResult(
                tool_name="browser_close",
                status=ToolExecutionStatus.ERROR,
                error_code="close_error",
                error_message="; ".join(errors),
            )

        return ToolAdapterResult(
            tool_name="browser_close",
            status=ToolExecutionStatus.SUCCESS,
            output={"closed": True},
            evidence=ToolEvidence(method="playwright", details="Closed browser session cleanly."),
        )
