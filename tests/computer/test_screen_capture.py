"""Deterministic mocked unit tests for M05-B screen/capture.py."""

from pathlib import Path
from types import SimpleNamespace

from PIL import Image

from backend.tools.screen.capture import capture_screenshot, read_screen_text
from shared.contracts.tool_contract import ToolExecutionStatus


class _FakeMSS:
    monitors = [
        {"left": 0, "top": 0, "width": 100, "height": 100},
        {"left": 0, "top": 0, "width": 64, "height": 48},
    ]

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def grab(self, target):
        w = int(target["width"])
        h = int(target["height"])
        rgb = Image.new("RGB", (w, h), color=(10, 20, 30)).tobytes()
        return SimpleNamespace(size=(w, h), rgb=rgb)


def test_capture_screenshot_saves_and_verifies_png(tmp_path: Path) -> None:
    dest = tmp_path / "shot.png"
    res = capture_screenshot(output_path=dest, mss_factory=_FakeMSS)
    assert res.status == ToolExecutionStatus.SUCCESS
    assert res.output["width"] == 64
    assert res.output["height"] == 48
    assert dest.is_file()
    assert res.evidence is not None
    assert res.evidence.screenshot_path == str(dest)


def test_capture_screenshot_handles_invalid_monitor(tmp_path: Path) -> None:
    res = capture_screenshot(output_path=tmp_path / "bad.png", monitor_index=99, mss_factory=_FakeMSS)
    assert res.status == ToolExecutionStatus.ERROR
    assert res.error_code == "capture_failed"


def test_read_screen_text_with_mock_ocr_and_missing_ocr(tmp_path: Path) -> None:
    img_path = tmp_path / "sample.png"
    Image.new("RGB", (40, 20), color=(255, 255, 255)).save(img_path)

    ok = read_screen_text(image_path=img_path, ocr_fn=lambda _img: "Build succeeded")
    assert ok.status == ToolExecutionStatus.SUCCESS
    assert ok.output["text"] == "Build succeeded"

    # When pytesseract is not installed and no ocr_fn provided, report unsupported honestly
    missing = read_screen_text(image_path=img_path)
    assert missing.status == ToolExecutionStatus.UNSUPPORTED
    assert missing.error_code == "ocr_unavailable"

    # When Tesseract executable is missing
    def _missing_tesseract(_img):
        raise FileNotFoundError("tesseract not in PATH")

    missing_bin = read_screen_text(image_path=img_path, ocr_fn=_missing_tesseract)
    assert missing_bin.status == ToolExecutionStatus.UNSUPPORTED
    assert missing_bin.error_code == "tesseract_not_found"
