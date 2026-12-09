"""Deterministic mocked tests for M05-E isolated browser subsystem."""

from pathlib import Path

from PIL import Image

from backend.tools.browser import (
    BrowserSessionManager,
    capture_page_screenshot,
    click_element,
    fill_input,
    inspect_interactive_elements,
    read_page_text,
    scroll_page,
    select_option,
    submit_form,
    validate_url,
    wait_for_page_state,
)
from shared.contracts.tool_contract import ToolExecutionStatus


class _FakeElement:
    def __init__(self, text: str = "", attrs: dict[str, str] | None = None, value: str = "") -> None:
        self._text = text
        self._attrs = attrs or {}
        self._value = value
        self.clicked = False
        self.selected: list[str] = []

    @property
    def first(self):
        return self

    def count(self) -> int:
        return 1

    def nth(self, _idx: int):
        return self

    def inner_text(self) -> str:
        return self._text

    def get_attribute(self, key: str):
        return self._attrs.get(key)

    def click(self) -> None:
        self.clicked = True

    def fill(self, value: str) -> None:
        self._value = value

    def input_value(self) -> str:
        return self._value

    def select_option(self, value: str) -> list[str]:
        self.selected = [value]
        return self.selected

    def wait_for(self, **_kwargs) -> None:
        pass


class _FakeMouse:
    def __init__(self) -> None:
        self.wheels: list[tuple[int, int]] = []

    def wheel(self, dx: int, dy: int) -> None:
        self.wheels.append((dx, dy))


class _FakePage:
    def __init__(self) -> None:
        self.url = "about:blank"
        self._title = "Blank"
        self.closed = False
        self.mouse = _FakeMouse()
        self._locators = {
            "body": _FakeElement("Welcome to DevMate Docs"),
            "a[href]": _FakeElement("Docs", {"href": "https://example.com/docs"}),
            "button, input[type='button'], input[type='submit']": _FakeElement("Search", {"aria-label": "Search"}),
            "input:not([type='hidden']):not([type='button']):not([type='submit']), textarea": _FakeElement(
                "", {"name": "q", "placeholder": "Search"}
            ),
            "select": _FakeElement("", {"name": "env"}),
            "form": _FakeElement("", {"name": "search-form"}),
            "#search": _FakeElement("", {"name": "q"}),
            "#btn": _FakeElement("Details"),
            "#submit-btn": _FakeElement("Submit"),
            "#env": _FakeElement("", {"name": "env"}),
        }

    def goto(self, url: str, **_kwargs) -> None:
        self.url = url
        self._title = "Example Domain"

    def title(self) -> str:
        return self._title

    def locator(self, selector: str) -> _FakeElement:
        return self._locators.get(selector, _FakeElement(selector))

    def wait_for_url(self, *_args, **_kwargs) -> None:
        pass

    def screenshot(self, path: str) -> None:
        Image.new("RGB", (120, 80), (15, 25, 35)).save(path, format="PNG")

    def close(self) -> None:
        self.closed = True


class _FakeContext:
    def __init__(self) -> None:
        self.pages: list[_FakePage] = []
        self.closed = False

    def new_page(self) -> _FakePage:
        p = _FakePage()
        self.pages.append(p)
        return p

    def close(self) -> None:
        self.closed = True


class _FakeBrowser:
    def __init__(self) -> None:
        self.ctx = _FakeContext()
        self.closed = False

    def new_context(self) -> _FakeContext:
        return self.ctx

    def close(self) -> None:
        self.closed = True


class _FakePlaywrightCM:
    def __init__(self) -> None:
        self.browser = _FakeBrowser()
        self.chromium = type("Chromium", (), {"launch": lambda _self, **_kw: self.browser})()

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


def test_url_validation_rejects_dangerous_schemes() -> None:
    assert validate_url("https://example.com") is None
    assert validate_url("http://127.0.0.1:8000") is None
    assert validate_url("file:///C:/Windows/win.ini") is not None
    assert validate_url("javascript:alert(1)") is not None
    assert validate_url("data:text/html,hi") is not None


def test_missing_playwright_reports_unsupported_honestly() -> None:
    def _missing():
        raise ImportError("No module named 'playwright'")

    mgr = BrowserSessionManager(playwright_factory=_missing)
    res = mgr.launch()
    assert res.status == ToolExecutionStatus.UNSUPPORTED
    assert res.error_code == "playwright_unavailable"


def test_browser_lifecycle_inspection_interaction_and_gates(tmp_path: Path) -> None:
    mgr = BrowserSessionManager(playwright_factory=_FakePlaywrightCM)
    assert mgr.launch().status == ToolExecutionStatus.SUCCESS

    tab2 = mgr.open_tab()
    assert tab2.status == ToolExecutionStatus.SUCCESS
    nav = mgr.navigate_to("https://example.com")
    assert nav.status == ToolExecutionStatus.SUCCESS
    assert nav.output["title"] == "Example Domain"

    bad_nav = mgr.navigate_to("file:///C:/secret.txt")
    assert bad_nav.status == ToolExecutionStatus.ERROR
    assert bad_nav.error_code == "invalid_url"

    page = mgr.get_page()
    assert mgr.get_page_info().output["url"] == "https://example.com"
    assert "DevMate Docs" in read_page_text(page).output["text"]
    assert inspect_interactive_elements(page).output["total_count"] == 5

    shot = capture_page_screenshot(page, output_path=tmp_path / "page.png")
    assert shot.status == ToolExecutionStatus.SUCCESS
    assert shot.output["width"] == 120

    assert click_element(page, "#btn").status == ToolExecutionStatus.SUCCESS
    filled = fill_input(page, "#search", "my-secret", is_secret=True)
    assert filled.status == ToolExecutionStatus.SUCCESS
    assert filled.evidence.observed_text == "[REDACTED]"

    assert select_option(page, "#env", "prod").status == ToolExecutionStatus.SUCCESS
    assert scroll_page(page, delta_y=300).status == ToolExecutionStatus.SUCCESS
    assert wait_for_page_state(page, selector="#btn", url_contains="example.com").status == ToolExecutionStatus.SUCCESS

    # Consequential action gates
    blocked_click = click_element(page, "#submit-btn", allow_consequential=False)
    assert blocked_click.status == ToolExecutionStatus.UNSUPPORTED
    assert blocked_click.error_code == "authorization_required"

    blocked_submit = submit_form(page, "#submit-btn", allow_submit=False)
    assert blocked_submit.status == ToolExecutionStatus.UNSUPPORTED
    assert blocked_submit.error_code == "authorization_required"

    allowed_submit = submit_form(page, "#submit-btn", allow_submit=True)
    assert allowed_submit.status == ToolExecutionStatus.SUCCESS

    assert mgr.close_tab(tab2.output["tab_id"]).status == ToolExecutionStatus.SUCCESS
    assert mgr.close().status == ToolExecutionStatus.SUCCESS
