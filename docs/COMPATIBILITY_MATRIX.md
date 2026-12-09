# DevMate — Application & Browser Compatibility Matrix (M05-C)

Status: **M05-C Session 3 Validation Complete (5 Passed, 1 Not Implemented, 2 Failed; See `docs/M05_C_VALIDATION_REPORT.md`)**

## 1. Verified Interactive Session 3 Evidence (2026-12-09)
- **`M05-C-01` (`move_mouse`)**: **PASSED** — `(633, 591) -> (210, 183)` verified via `GetCursorPos()`.
- **`M05-C-02` (`click_mouse`)**: **PASSED** — Tkinter button click counter `0 -> 1`.
- **`M05-C-03` (`scroll_mouse` vertical)**: **PASSED** — `Text.yview()`: `0.000 -> 0.164 -> 0.000`.
- **`M05-C-04` (Horizontal scroll)**: **Implemented post-M05-C** (`MOUSEEVENTF_HWHEEL` added to `input_fallback.scroll_mouse`; mocked tests pass, pending live Session 3 retest).
- **`M05-C-05` (`type_text_fallback` + `press_key_fallback`)**: **PASSED** — `Entry.get()`: `'DevMate123'` → `'DevMate12'` (Backspace).
- **`M05-C-06` (`capture_screenshot`)**: **PASSED** — Two valid `1920x1080` PNGs (`m05_c_shot_before.png`, `m05_c_shot_after.png`).
- **`M05-C-07` (`uia_controls`)**: **FAILED** — `inspect_ui_elements` succeeded (`13` controls), but Tkinter `Button`/`Entry` were not exposed to UIA (`control_not_found`).
- **`M05-C-08` (`window_manager`)**: `list`, `active`, `focus`, `minimize`, `switch` passed live; `maximize_window` from minimized state failed pre-fix and was updated to restore + poll `is_maximized()` (mocked tests pass, pending live Session 3 retest).
- **`read_screen_text()` (OCR)**: **UNSUPPORTED** (`ocr_unavailable` — `pytesseract` not installed).
- **`inspect_ui_elements(title_contains="Antigravity")`**: **PASSED** (`31` controls including `CheckBox "Toggle Agent (Ctrl+Alt+B)"`).

## 2. Capability Validation Summary

| Capability | Interactive Session 3 | Mocked Unit Tests | Notes / Limitations |
|---|---|---|---|
| **Window Management (M05-A)** | **Passed** (`list_open_windows`, `focus_window`) | **Passed** (`5/5`) | Minimize/maximize/close/launch verified via unit tests; interactive close/launch not run on user apps |
| **UI Automation (M05-B)** | **Passed** (`inspect_ui_elements` on Antigravity: `31` controls) | **Passed** (`3/3`) | `Toggle Agent (Ctrl+Alt+B)` CheckBox & `RootWebArea` exposed via UIA |
| **Mouse & Keyboard Fallback (M05-B)** | **Passed** (`move_mouse`, `click_mouse`, `scroll_mouse` vertical, `type_text`, `press_key`) | **Passed** (`3/3`) | Horizontal `MOUSEEVENTF_HWHEEL` added post-M05-C; pending live Session 3 retest |
| **Screenshot Capture (M05-B)** | **Passed** (`1920x1080` PNG) | **Passed** (`3/3`) | `MSS` + `Pillow` verified |
| **OCR Hook (M05-B)** | **Unsupported** (`ocr_unavailable`) | **Passed** (`ocr_unavailable` + mock) | Requires `pytesseract` + Tesseract binary if OCR fallback is needed |

## 3. Application Compatibility Matrix

| Target | Process / Class | Detection | Focus | UIA Inspection | Controls / Text Entry | Scrolling | Screenshot | Fallback Needed | Status & Notes |
|---|---|---|---|---|---|---|---|---|---|
| **Antigravity** | `Antigravity IDE.exe` (`Chrome_WidgetWin_1`) | **Passed** | **Not tested** (inspected directly) | **Passed** (`31` controls) | **Partially supported** (chrome/Agent toggle exposed; inner chat DOM controls need deeper UIA tree check) | **Not tested** | **Passed** (`1920x1080`) | Likely needed only if inner chat input lacks UIA automation ID | **Ready for M05-D PoC** |
| **Visual Studio Code** | `Code.exe` (not running) | **Not tested** | **Not tested** | **Not tested** | **Not tested** | **Not tested** | **Not tested** | Expected partial (similar Electron/Chromium chrome) | **Not tested** |
| **OpenCode** | `OpenCode.exe` (not running) | **Not tested** | **Not tested** | **Not tested** | **Not tested** | **Not tested** | **Not tested** | Expected keyboard/OCR fallback | **Not tested** |
| **Codex** | `codex.exe` | Process running | **Not tested** | **Not tested** | **Not tested** | **Not tested** | **Not tested** | Expected CLI/keyboard/OCR fallback | **Not tested** |
| **Chrome** | `chrome.exe` (`Chrome_WidgetWin_1`) | **Passed** | **Passed** (`PID=15284`) | N/A (isolated) | Use Playwright (M05-E) | N/A | **Passed** | Playwright subsystem (M05-E) | **Ready for M05-E** |
