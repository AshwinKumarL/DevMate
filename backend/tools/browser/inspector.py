"""M05-E Browser page inspection: visible text, interactive elements, and screenshots."""

from __future__ import annotations

from pathlib import Path
import tempfile
from typing import Any

from PIL import Image

from shared.contracts.tool_contract import ToolAdapterResult, ToolEvidence, ToolExecutionStatus


def read_page_text(page: Any, max_chars: int = 8000) -> ToolAdapterResult:
    """Read bounded visible text from the page body without executing model-generated JS."""
    if page is None:
        return ToolAdapterResult(
            tool_name="browser_read_page",
            status=ToolExecutionStatus.ERROR,
            error_code="session_not_started",
            error_message="No active browser page.",
        )

    try:
        raw = str(page.locator("body").inner_text() or "")
    except Exception as exc:
        return ToolAdapterResult(
            tool_name="browser_read_page",
            status=ToolExecutionStatus.ERROR,
            error_code="read_failed",
            error_message=f"Failed to read page text: {exc}",
        )

    clipped = raw[:max_chars]
    title = str(page.title() or "")
    return ToolAdapterResult(
        tool_name="browser_read_page",
        status=ToolExecutionStatus.SUCCESS,
        output={
            "url": str(getattr(page, "url", "") or ""),
            "title": title,
            "text": clipped,
            "truncated": len(raw) > max_chars,
        },
        evidence=ToolEvidence(
            method="playwright",
            window_title=title,
            observed_text=clipped[:500],
            details=f"Read {len(clipped)} characters from page.",
        ),
    )


def inspect_interactive_elements(page: Any, max_per_kind: int = 25) -> ToolAdapterResult:
    """Identify links, buttons, inputs, selects, and forms using structured locators."""
    if page is None:
        return ToolAdapterResult(
            tool_name="browser_inspect_elements",
            status=ToolExecutionStatus.ERROR,
            error_code="session_not_started",
            error_message="No active browser page.",
        )

    categories = {
        "links": "a[href]",
        "buttons": "button, input[type='button'], input[type='submit']",
        "inputs": "input:not([type='hidden']):not([type='button']):not([type='submit']), textarea",
        "selects": "select",
        "forms": "form",
    }

    summary: dict[str, list[str]] = {}
    try:
        for key, selector in categories.items():
            loc = page.locator(selector)
            count = min(int(loc.count()), max_per_kind)
            items: list[str] = []
            for idx in range(count):
                el = loc.nth(idx)
                label = ""
                try:
                    label = (
                        el.get_attribute("aria-label")
                        or el.get_attribute("name")
                        or el.get_attribute("placeholder")
                        or el.inner_text()
                        or el.get_attribute("href")
                        or ""
                    )
                except Exception:
                    pass
                cleaned = " ".join(str(label).split())[:80]
                items.append(cleaned or f"<{key[:-1]}#{idx}>")
            summary[key] = items
    except Exception as exc:
        return ToolAdapterResult(
            tool_name="browser_inspect_elements",
            status=ToolExecutionStatus.ERROR,
            error_code="inspect_failed",
            error_message=f"Element inspection failed: {exc}",
        )

    total = sum(len(v) for v in summary.values())
    title = str(page.title() or "")
    return ToolAdapterResult(
        tool_name="browser_inspect_elements",
        status=ToolExecutionStatus.SUCCESS,
        output={"elements": summary, "total_count": total},
        evidence=ToolEvidence(
            method="playwright",
            window_title=title,
            accessible_controls=[item for group in summary.values() for item in group[:5]][:15],
            details=f"Inspected {total} interactive elements.",
        ),
    )


def capture_page_screenshot(
    page: Any,
    output_path: str | Path | None = None,
) -> ToolAdapterResult:
    """Capture a Playwright page screenshot and verify valid non-empty PNG dimensions."""
    if page is None:
        return ToolAdapterResult(
            tool_name="browser_screenshot",
            status=ToolExecutionStatus.ERROR,
            error_code="session_not_started",
            error_message="No active browser page.",
        )

    if output_path is not None:
        dest = Path(output_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
    else:
        tmp = tempfile.NamedTemporaryFile(prefix="devmate_browser_", suffix=".png", delete=False)
        tmp.close()
        dest = Path(tmp.name)

    try:
        page.screenshot(path=str(dest))
    except Exception as exc:
        return ToolAdapterResult(
            tool_name="browser_screenshot",
            status=ToolExecutionStatus.ERROR,
            error_code="screenshot_failed",
            error_message=f"Browser screenshot failed: {exc}",
        )

    if not dest.is_file() or dest.stat().st_size == 0:
        return ToolAdapterResult(
            tool_name="browser_screenshot",
            status=ToolExecutionStatus.ERROR,
            error_code="verification_failed",
            error_message="Browser screenshot file was not created or is empty.",
        )

    with Image.open(dest) as img:
        width, height = img.size

    return ToolAdapterResult(
        tool_name="browser_screenshot",
        status=ToolExecutionStatus.SUCCESS,
        output={"path": str(dest), "width": width, "height": height},
        evidence=ToolEvidence(
            method="playwright",
            window_title=str(page.title() or ""),
            screenshot_path=str(dest),
            details=f"Verified browser screenshot ({width}x{height}).",
        ),
    )
