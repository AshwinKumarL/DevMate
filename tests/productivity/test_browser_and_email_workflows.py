"""Tests for M06 browser workflows and approval-gated email workflows."""

from backend.tools.productivity.browser_workflows import (
    browser_open_and_summarize,
    browser_search_and_read,
)
from backend.tools.productivity.email_workflows import (
    draft_email,
    list_email_drafts,
    send_email_draft,
)
from shared.contracts.tool_contract import ToolAdapterResult, ToolExecutionStatus


class _MockLocator:
    def inner_text(self) -> str:
        return "Line one.\nLine two with details."


class _MockPage:
    url = "https://example.com/docs"

    def title(self) -> str:
        return "Example Docs"

    def locator(self, _selector: str) -> _MockLocator:
        return _MockLocator()


class _MockBrowserSession:
    def __init__(self) -> None:
        self.page = _MockPage()
        self.urls: list[str] = []

    def get_page(self):
        return self.page

    def navigate_to(self, url: str) -> ToolAdapterResult:
        self.urls.append(url)
        return ToolAdapterResult(tool_name="navigate_to", status=ToolExecutionStatus.SUCCESS)

    def get_page_info(self) -> ToolAdapterResult:
        return ToolAdapterResult(
            tool_name="get_page_info",
            status=ToolExecutionStatus.SUCCESS,
            output={"url": self.urls[-1], "title": "Example Docs"},
        )

    def close(self) -> ToolAdapterResult:
        return ToolAdapterResult(tool_name="close", status=ToolExecutionStatus.SUCCESS)


def test_browser_search_and_summarize_uses_isolated_session() -> None:
    session = _MockBrowserSession()
    res = browser_search_and_read("DevMate FastAPI", session=session)
    assert res.status == ToolExecutionStatus.SUCCESS
    assert "google.com/search?q=DevMate+FastAPI" in res.output["url"]
    assert res.output["untrusted_content"] is True
    assert "Line one." in res.output["summary"]

    bad = browser_open_and_summarize("file:///C:/Windows/System32", session=session)
    assert bad.status == ToolExecutionStatus.ERROR
    assert bad.error_code == "invalid_url"


def test_email_draft_and_send_requires_transport_and_persists_locally(tmp_path) -> None:
    db = tmp_path / "email.db"
    bad = draft_email("not-an-email", "Hello", "Body", db_path=db)
    assert bad.error_code == "invalid_recipient"

    draft = draft_email("bal@example.com", "M06 Ready", "All tests passing.", db_path=db)
    assert draft.status == ToolExecutionStatus.SUCCESS
    draft_id = draft.output["draft"]["id"]

    listed = list_email_drafts(db_path=db)
    assert listed.output["count"] == 1

    no_transport = send_email_draft(draft_id, db_path=db)
    assert no_transport.status == ToolExecutionStatus.UNSUPPORTED
    assert no_transport.error_code == "email_provider_not_configured"

    sent_calls: list[tuple[str, str, str]] = []
    sent = send_email_draft(
        draft_id,
        transport_fn=lambda r, s, b: sent_calls.append((r, s, b)) is None or True,
        db_path=db,
    )
    assert sent.status == ToolExecutionStatus.SUCCESS
    assert sent.output["draft"]["status"] == "sent"
    assert sent_calls == [("bal@example.com", "M06 Ready", "All tests passing.")]
