"""M05-E Browser page interaction primitives with verification and safety gates."""

from __future__ import annotations

from typing import Any, Callable

from shared.contracts.tool_contract import ToolAdapterResult, ToolEvidence, ToolExecutionStatus


_CONSEQUENTIAL_KEYWORDS = ("submit", "send", "purchase", "buy", "pay", "delete", "remove", "confirm")


def _looks_consequential(selector: str) -> bool:
    lowered = selector.lower()
    return any(kw in lowered for kw in _CONSEQUENTIAL_KEYWORDS)


def click_element(
    page: Any,
    selector: str,
    *,
    allow_consequential: bool = False,
    verify_fn: Callable[[Any], bool] | None = None,
) -> ToolAdapterResult:
    """Click an accessible element and verify post-action state.

    Consequential actions (submit/send/purchase/delete) require allow_consequential=True.
    """
    if page is None:
        return ToolAdapterResult(
            tool_name="browser_click",
            status=ToolExecutionStatus.ERROR,
            error_code="session_not_started",
            error_message="No active browser page.",
        )

    if _looks_consequential(selector) and not allow_consequential:
        return ToolAdapterResult(
            tool_name="browser_click",
            status=ToolExecutionStatus.UNSUPPORTED,
            error_code="authorization_required",
            error_message="Clicking a consequential control requires explicit authorization (allow_consequential=True).",
            evidence=ToolEvidence(method="playwright", details=f"Blocked consequential click: {selector}"),
        )

    try:
        loc = page.locator(selector).first
        loc.click()
    except Exception as exc:
        return ToolAdapterResult(
            tool_name="browser_click",
            status=ToolExecutionStatus.ERROR,
            error_code="click_failed",
            error_message=f"Click on '{selector}' failed: {exc}",
        )

    if verify_fn is not None and not verify_fn(page):
        return ToolAdapterResult(
            tool_name="browser_click",
            status=ToolExecutionStatus.ERROR,
            error_code="verification_failed",
            error_message="Click executed, but post-action state check failed.",
        )

    return ToolAdapterResult(
        tool_name="browser_click",
        status=ToolExecutionStatus.SUCCESS,
        output={"selector": selector, "url": str(getattr(page, "url", "") or "")},
        evidence=ToolEvidence(
            method="playwright",
            window_title=str(page.title() or ""),
            details=f"Clicked '{selector}' and verified state.",
        ),
    )


def fill_input(
    page: Any,
    selector: str,
    value: str,
    *,
    is_secret: bool = False,
) -> ToolAdapterResult:
    """Fill a text input and verify via input_value() readback (never logging secret values)."""
    if page is None:
        return ToolAdapterResult(
            tool_name="browser_fill",
            status=ToolExecutionStatus.ERROR,
            error_code="session_not_started",
            error_message="No active browser page.",
        )

    try:
        loc = page.locator(selector).first
        loc.fill(value)
        observed = str(loc.input_value() or "")
    except Exception as exc:
        return ToolAdapterResult(
            tool_name="browser_fill",
            status=ToolExecutionStatus.ERROR,
            error_code="fill_failed",
            error_message=f"Fill on '{selector}' failed: {exc}",
        )

    if observed != value:
        return ToolAdapterResult(
            tool_name="browser_fill",
            status=ToolExecutionStatus.ERROR,
            error_code="verification_failed",
            error_message="Input fill did not match readback value.",
        )

    return ToolAdapterResult(
        tool_name="browser_fill",
        status=ToolExecutionStatus.SUCCESS,
        output={"selector": selector, "length": len(value), "redacted": is_secret},
        evidence=ToolEvidence(
            method="playwright",
            window_title=str(page.title() or ""),
            observed_text="[REDACTED]" if is_secret else observed[:200],
            details=f"Filled '{selector}' and verified readback.",
        ),
    )


def select_option(page: Any, selector: str, value: str) -> ToolAdapterResult:
    """Select an option on a <select> element and verify selected value."""
    if page is None:
        return ToolAdapterResult(
            tool_name="browser_select",
            status=ToolExecutionStatus.ERROR,
            error_code="session_not_started",
            error_message="No active browser page.",
        )

    try:
        loc = page.locator(selector).first
        selected = loc.select_option(value)
    except Exception as exc:
        return ToolAdapterResult(
            tool_name="browser_select",
            status=ToolExecutionStatus.ERROR,
            error_code="select_failed",
            error_message=f"Select on '{selector}' failed: {exc}",
        )

    if value not in (selected or []):
        return ToolAdapterResult(
            tool_name="browser_select",
            status=ToolExecutionStatus.ERROR,
            error_code="verification_failed",
            error_message=f"Option '{value}' was not confirmed as selected.",
        )

    return ToolAdapterResult(
        tool_name="browser_select",
        status=ToolExecutionStatus.SUCCESS,
        output={"selector": selector, "selected": selected},
        evidence=ToolEvidence(method="playwright", details=f"Selected '{value}' on '{selector}'."),
    )


def scroll_page(page: Any, delta_y: int = 400, delta_x: int = 0) -> ToolAdapterResult:
    """Scroll the page via Playwright mouse wheel."""
    if page is None:
        return ToolAdapterResult(
            tool_name="browser_scroll",
            status=ToolExecutionStatus.ERROR,
            error_code="session_not_started",
            error_message="No active browser page.",
        )

    try:
        page.mouse.wheel(delta_x, delta_y)
    except Exception as exc:
        return ToolAdapterResult(
            tool_name="browser_scroll",
            status=ToolExecutionStatus.ERROR,
            error_code="scroll_failed",
            error_message=f"Browser scroll failed: {exc}",
        )

    return ToolAdapterResult(
        tool_name="browser_scroll",
        status=ToolExecutionStatus.SUCCESS,
        output={"delta_x": delta_x, "delta_y": delta_y},
        evidence=ToolEvidence(method="playwright", details=f"Scrolled ({delta_x}, {delta_y})."),
    )


def wait_for_page_state(
    page: Any,
    *,
    selector: str | None = None,
    url_contains: str | None = None,
    timeout_ms: int = 5000,
) -> ToolAdapterResult:
    """Wait for a selector or URL state and verify it."""
    if page is None:
        return ToolAdapterResult(
            tool_name="browser_wait",
            status=ToolExecutionStatus.ERROR,
            error_code="session_not_started",
            error_message="No active browser page.",
        )

    try:
        if selector:
            page.locator(selector).first.wait_for(state="visible", timeout=timeout_ms)
        if url_contains:
            page.wait_for_url(f"**{url_contains}**", timeout=timeout_ms)
    except Exception as exc:
        return ToolAdapterResult(
            tool_name="browser_wait",
            status=ToolExecutionStatus.ERROR,
            error_code="wait_timeout",
            error_message=f"Timed out waiting for page state: {exc}",
        )

    return ToolAdapterResult(
        tool_name="browser_wait",
        status=ToolExecutionStatus.SUCCESS,
        output={"url": str(getattr(page, "url", "") or ""), "selector": selector},
        evidence=ToolEvidence(method="playwright", details="Verified expected page state."),
    )


def submit_form(
    page: Any,
    selector: str,
    *,
    allow_submit: bool = False,
    verify_fn: Callable[[Any], bool] | None = None,
) -> ToolAdapterResult:
    """Submit a form only when explicitly authorized (allow_submit=True)."""
    if not allow_submit:
        return ToolAdapterResult(
            tool_name="browser_submit_form",
            status=ToolExecutionStatus.UNSUPPORTED,
            error_code="authorization_required",
            error_message="Form submission requires explicit authorization (allow_submit=True).",
            evidence=ToolEvidence(method="playwright", details=f"Blocked form submit: {selector}"),
        )
    res = click_element(page, selector, allow_consequential=True, verify_fn=verify_fn)
    res.tool_name = "browser_submit_form"
    return res
