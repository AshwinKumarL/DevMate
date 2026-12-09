"""M05-E Isolated Browser Automation Subsystem (owned by Ashwin).

Strictly isolated from generic desktop mouse/keyboard control.
Uses Playwright when installed (or an injected backend for deterministic tests).
"""

from backend.tools.browser.actions import (
    click_element,
    fill_input,
    scroll_page,
    select_option,
    submit_form,
    wait_for_page_state,
)
from backend.tools.browser.inspector import (
    capture_page_screenshot,
    inspect_interactive_elements,
    read_page_text,
)
from backend.tools.browser.session import BrowserSessionManager, validate_url

__all__ = [
    "BrowserSessionManager",
    "capture_page_screenshot",
    "click_element",
    "fill_input",
    "inspect_interactive_elements",
    "read_page_text",
    "scroll_page",
    "select_option",
    "submit_form",
    "validate_url",
    "wait_for_page_state",
]
