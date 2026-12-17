"""M05-B Screenshot capture and OCR fallback primitives (Ashwin).

Uses MSS + Pillow (installed) and optionally pytesseract if available.
Verifies saved screenshots exist and have valid image dimensions before returning success.
"""

from __future__ import annotations

from pathlib import Path
import tempfile
from typing import Any, Callable

import mss
from PIL import Image

from shared.contracts.tool_contract import ToolAdapterResult, ToolEvidence, ToolExecutionStatus


def _capture_image(
    region: tuple[int, int, int, int] | None = None,
    monitor_index: int = 1,
    mss_factory: Callable[[], Any] = mss.mss,
) -> Image.Image:
    with mss_factory() as sct:
        if region is not None:
            left, top, width, height = region
            target = {"left": left, "top": top, "width": width, "height": height}
        else:
            monitors = sct.monitors
            if monitor_index < 0 or monitor_index >= len(monitors):
                raise ValueError(f"Monitor index {monitor_index} out of range (count={len(monitors)}).")
            target = monitors[monitor_index]

        raw = sct.grab(target)
        return Image.frombytes("RGB", raw.size, raw.rgb)


def capture_screenshot(
    output_path: str | Path | None = None,
    region: tuple[int, int, int, int] | None = None,
    monitor_index: int = 1,
    mss_factory: Callable[[], Any] = mss.mss,
) -> ToolAdapterResult:
    """Capture a screen or region screenshot, save PNG, and verify file + dimensions."""
    try:
        img = _capture_image(region=region, monitor_index=monitor_index, mss_factory=mss_factory)
    except Exception as exc:
        return ToolAdapterResult(
            tool_name="capture_screenshot",
            status=ToolExecutionStatus.ERROR,
            error_code="capture_failed",
            error_message=f"Screenshot capture failed: {exc}",
        )

    if output_path is not None:
        dest = Path(output_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
    else:
        tmp = tempfile.NamedTemporaryFile(prefix="devmate_shot_", suffix=".png", delete=False)
        tmp.close()
        dest = Path(tmp.name)

    img.save(dest, format="PNG")

    # Post-action verification: file exists, non-empty, and readable image dimensions > 0
    if not dest.is_file() or dest.stat().st_size == 0:
        return ToolAdapterResult(
            tool_name="capture_screenshot",
            status=ToolExecutionStatus.ERROR,
            error_code="verification_failed",
            error_message="Screenshot file was not written or is empty.",
        )

    with Image.open(dest) as verified_img:
        width, height = verified_img.size

    if width <= 0 or height <= 0:
        return ToolAdapterResult(
            tool_name="capture_screenshot",
            status=ToolExecutionStatus.ERROR,
            error_code="verification_failed",
            error_message="Captured screenshot has invalid dimensions.",
        )

    return ToolAdapterResult(
        tool_name="capture_screenshot",
        status=ToolExecutionStatus.SUCCESS,
        output={"path": str(dest), "width": width, "height": height},
        evidence=ToolEvidence(
            method="screenshot",
            screenshot_path=str(dest),
            details=f"Verified PNG screenshot ({width}x{height}).",
        ),
    )


def read_screen_text(
    image_path: str | Path | None = None,
    region: tuple[int, int, int, int] | None = None,
    ocr_fn: Callable[[Image.Image], str] | None = None,
    mss_factory: Callable[[], Any] = mss.mss,
) -> ToolAdapterResult:
    """Extract text from a screenshot or region using an OCR engine (visual fallback)."""
    if ocr_fn is None:
        try:
            import pytesseract  # type: ignore[import-not-found]
            ocr_fn = pytesseract.image_to_string
        except ImportError:
            return ToolAdapterResult(
                tool_name="read_screen_text",
                status=ToolExecutionStatus.UNSUPPORTED,
                error_code="ocr_unavailable",
                error_message="pytesseract is not installed; OCR fallback is unavailable in this environment.",
                evidence=ToolEvidence(method="ocr", details="OCR dependency not installed."),
            )

    try:
        if image_path is not None:
            with Image.open(image_path) as loaded:
                img = loaded.convert("RGB")
        else:
            img = _capture_image(region=region, mss_factory=mss_factory)
    except Exception as exc:
        return ToolAdapterResult(
            tool_name="read_screen_text",
            status=ToolExecutionStatus.ERROR,
            error_code="image_load_failed",
            error_message=f"Could not acquire image for OCR: {exc}",
        )

    try:
        text = (ocr_fn(img) or "").strip()
    except FileNotFoundError as exc:
        return ToolAdapterResult(
            tool_name="read_screen_text",
            status=ToolExecutionStatus.UNSUPPORTED,
            error_code="tesseract_not_found",
            error_message=f"Tesseract OCR executable not found: {exc}",
            evidence=ToolEvidence(method="ocr", details="Tesseract executable missing."),
        )
    except Exception as exc:
        if type(exc).__name__ == "TesseractNotFoundError":
            return ToolAdapterResult(
                tool_name="read_screen_text",
                status=ToolExecutionStatus.UNSUPPORTED,
                error_code="tesseract_not_found",
                error_message=f"Tesseract OCR executable not found: {exc}",
                evidence=ToolEvidence(method="ocr", details="Tesseract executable missing."),
            )
        return ToolAdapterResult(
            tool_name="read_screen_text",
            status=ToolExecutionStatus.ERROR,
            error_code="ocr_failed",
            error_message=f"OCR extraction failed: {exc}",
        )

    return ToolAdapterResult(
        tool_name="read_screen_text",
        status=ToolExecutionStatus.SUCCESS,
        output={"text": text, "char_count": len(text)},
        evidence=ToolEvidence(
            method="ocr",
            observed_text=text[:500],
            screenshot_path=str(image_path) if image_path is not None else None,
            details=f"Extracted {len(text)} characters via OCR.",
        ),
    )
