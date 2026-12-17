"""M06 User-Facing Browser Search, Navigation, Read, and Summarize Workflows (Ashwin).

Uses M05's isolated Playwright BrowserSessionManager and inspector; never mixes
with generic desktop mouse/keyboard control.
"""

from __future__ import annotations

from urllib.parse import quote_plus

from backend.tools.browser.inspector import read_page_text
from backend.tools.browser.session import BrowserSessionManager, validate_url
from shared.contracts.tool_contract import ToolAdapterResult, ToolEvidence, ToolExecutionStatus


def _summarize_text(text: str, max_chars: int = 800) -> str:
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    joined = " ".join(lines)
    if len(joined) <= max_chars:
        return joined
    return joined[: max_chars - 3].rstrip() + "..."


def browser_open_and_summarize(
    url: str,
    max_chars: int = 4000,
    session: BrowserSessionManager | None = None,
) -> ToolAdapterResult:
    """Navigate to an http/https URL in the isolated browser subsystem and summarize visible text."""
    err_msg = validate_url(url)
    if err_msg is not None:
        return ToolAdapterResult(
            tool_name="browser_open_and_summarize",
            status=ToolExecutionStatus.ERROR,
            error_code="invalid_url",
            error_message=err_msg,
        )

    owns_session = session is None
    mgr = session or BrowserSessionManager()
    try:
        if mgr.get_page() is None:
            launched = mgr.launch()
            if launched.status != ToolExecutionStatus.SUCCESS:
                return launched.model_copy(update={"tool_name": "browser_open_and_summarize"})

        nav = mgr.navigate_to(url)
        if nav.status != ToolExecutionStatus.SUCCESS:
            return nav.model_copy(update={"tool_name": "browser_open_and_summarize"})

        page = mgr.get_page()
        if page is None:
            return ToolAdapterResult(
                tool_name="browser_open_and_summarize",
                status=ToolExecutionStatus.ERROR,
                error_code="no_active_page",
                error_message="Browser session had no active page after navigation.",
            )

        read_res = read_page_text(page, max_chars=max_chars)
        if read_res.status != ToolExecutionStatus.SUCCESS:
            return read_res.model_copy(update={"tool_name": "browser_open_and_summarize"})

        page_text = str(read_res.output.get("text", ""))
        summary = _summarize_text(page_text)
        info = mgr.get_page_info()
        title = info.output.get("title", "") if info.status == ToolExecutionStatus.SUCCESS else ""
        final_url = info.output.get("url", url) if info.status == ToolExecutionStatus.SUCCESS else url

        return ToolAdapterResult(
            tool_name="browser_open_and_summarize",
            status=ToolExecutionStatus.SUCCESS,
            output={
                "url": final_url,
                "title": title,
                "summary": summary,
                "text_length": len(page_text),
                "untrusted_content": True,
            },
            evidence=ToolEvidence(
                method="playwright",
                window_title=str(title),
                observed_text=summary[:200],
                details=f"Navigated to {final_url} and summarized {len(page_text)} chars.",
            ),
        )
    finally:
        if owns_session:
            mgr.close()


def browser_search_and_read(
    query: str,
    max_chars: int = 4000,
    session: BrowserSessionManager | None = None,
) -> ToolAdapterResult:
    """Search Google via the isolated Playwright browser subsystem and summarize visible results."""
    clean_query = (query or "").strip()
    if not clean_query:
        return ToolAdapterResult(
            tool_name="browser_search_and_read",
            status=ToolExecutionStatus.ERROR,
            error_code="invalid_query",
            error_message="Search query must be non-empty.",
        )

    search_url = f"https://www.google.com/search?q={quote_plus(clean_query)}"
    res = browser_open_and_summarize(search_url, max_chars=max_chars, session=session)
    return res.model_copy(update={"tool_name": "browser_search_and_read"})
