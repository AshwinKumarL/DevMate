# DevMate — M05 Final Implementation Report

Date: 2026-12-09
Branch: `Ash` (baseline `c167ec1`, no BAL-owned or `shared/contracts/*` files modified)

---

## 1. M05 Architecture Overview
M05 implements Ashwin's local Windows computer-interaction, visual fallback, application-adapter, scoped filesystem, and isolated browser automation layers:
- **Generic Primitives (`backend/tools/computer/`, `backend/tools/screen/`)**: Window lifecycle, semantic Windows UI Automation (`pywinauto`), coordinate/keyboard fallback (`ctypes` `user32`), `MSS` + `Pillow` screenshot capture, OCR hook, and scoped read-only filesystem inspection.
- **Application Adapters (`backend/tools/applications/`)**: `antigravity.py`, `vscode.py`, `opencode.py`, `codex.py` — all strictly reuse M05-A/B primitives and never duplicate input/window logic or introduce a second planner.
- **Isolated Browser Subsystem (`backend/tools/browser/`)**: `session.py`, `inspector.py`, `actions.py` — strictly isolated from desktop mouse/keyboard control.

---

## 2. M05-A through M05-E Implementation Status

| Sub-phase | Implementation | Mock-Tested | Live-Tested (Session 3) | Status Notes |
|---|---|---|---|---|
| **M05-A** (`window_manager.py`) | **Implemented** | **Yes** (6 tests) | **Partial** (`list`, `active`, `focus`, `minimize`, `switch`) | `restore_window` + `maximize_window` fix implemented; pending live Session 3 retest |
| **M05-B** (`uia_controls.py`, `input_fallback.py`, `capture.py`) | **Implemented** | **Yes** (9 tests) | **Partial** (`move_mouse`, `click_mouse`, `scroll_mouse` vertical, `type_text`, `press_key`, `capture_screenshot`, Antigravity UIA `31` controls) | Horizontal `MOUSEEVENTF_HWHEEL` implemented (pending live retest); OCR `pytesseract` not installed (`ocr_unavailable`) |
| **M05-C** (`%TEMP%\m05_c_runner.py`, `docs/M05_C_VALIDATION_REPORT.md`) | **Implemented** | N/A | **Executed** (`5 PASSED`, `1 NOT_IMPLEMENTED` pre-fix, `2 FAILED` pre-fix) | Runner updated for horizontal scroll & `restore_window`; ready for live retest |
| **M05-D** (`antigravity.py`, `vscode.py`, `opencode.py`, `codex.py`, `filesystem_readonly.py`) | **Implemented** | **Yes** (10 tests) | **Pending** | All 4 adapters + hardened read-only filesystem mock-tested; pending live app runs |
| **M05-E** (`backend/tools/browser/*`) | **Implemented** | **Yes** (3 tests) | **Pending** | Playwright package not installed (`playwright_unavailable`); requires approval to install |

---

## 3. Files Created and Modified
- **M05-A/B**:
  - `backend/tools/computer/window_manager.py` (added `restore_window`, fixed `maximize_window` restore-before-maximize + async polling)
  - `backend/tools/computer/uia_controls.py`
  - `backend/tools/computer/input_fallback.py` (added `MOUSEEVENTF_HWHEEL` horizontal scroll + validation)
  - `backend/tools/screen/__init__.py`, `backend/tools/screen/capture.py` (added `TesseractNotFoundError` / `FileNotFoundError` handling)
- **M05-D**:
  - `backend/tools/computer/filesystem_readonly.py` (hardened segment-by-segment reparse-point check, UNC/drive/null-byte checks, `os.fstat` regular-file check)
  - `backend/tools/applications/__init__.py`, `antigravity.py`, `vscode.py`, `opencode.py`, `codex.py`
- **M05-E**:
  - `backend/tools/browser/__init__.py`, `session.py`, `inspector.py`, `actions.py`
- **Tests**:
  - `tests/computer/test_window_manager.py`, `test_uia_controls.py`, `test_input_fallback.py`, `test_screen_capture.py`, `test_filesystem_readonly.py`, `test_uia_poc.py`
  - `tests/applications/test_antigravity_adapter.py`, `test_other_adapters.py`
  - `tests/browser/test_browser_subsystem.py`
- **Docs**:
  - `docs/M05_C_VALIDATION_REPORT.md`, `docs/COMPATIBILITY_MATRIX.md`, `docs/M05_FINAL_IMPLEMENTATION_REPORT.md`, `docs/README.md`

---

## 4. Functions & Capabilities Implemented
- **Window**: `list_open_windows`, `get_active_window`, `launch_application`, `focus_window`, `switch_window`, `minimize_window`, `restore_window`, `maximize_window`, `close_window`.
- **UIA**: `inspect_ui_elements`, `click_ui_control`, `set_ui_text`.
- **Fallback Input**: `move_mouse`, `click_mouse`, `scroll_mouse` (`horizontal=False|True`), `type_text_fallback`, `press_key_fallback`, `hotkey_fallback`.
- **Screen / OCR**: `capture_screenshot`, `read_screen_text`.
- **Filesystem (Read-Only)**: `list_project_files(root_dir, relative_path=".")`, `read_project_file(root_dir, relative_path, max_bytes=32768)`.
- **Applications**: `find_and_focus_antigravity`, `inspect_antigravity_ui`, `open_agent_panel`, `ask_antigravity_progress`, `focus_vscode`, `inspect_vscode_ui`, `collect_vscode_evidence`, `open_vscode_quick_open`, `focus_opencode`, `inspect_opencode_ui`, `collect_opencode_evidence`, `trigger_opencode_action`, `focus_codex`, `inspect_codex_ui`, `collect_codex_evidence`.
- **Browser (M05-E)**: `validate_url`, `BrowserSessionManager` (`launch`, `open_tab`, `close_tab`, `navigate_to`, `get_page_info`, `close`), `read_page_text`, `inspect_interactive_elements`, `capture_page_screenshot`, `click_element`, `fill_input`, `select_option`, `scroll_page`, `wait_for_page_state`, `submit_form`.

---

## 5. ToolAdapterResult & ToolEvidence Usage
Every M05 function returns `shared.contracts.tool_contract.ToolAdapterResult` (`tool_name`, `status`, `output`, `error_code`, `error_message`, `evidence`) with `ToolEvidence` (`method`, `window_title`, `app_name`, `observed_text`, `screenshot_path`, `accessible_controls`, `details`). No `shared/contracts/*` files were modified.

---

## 6. Security Restrictions
- **No unrestricted shell/code execution**: `launch_application` uses `shell=False`; browser inspector never runs arbitrary model JS.
- **Filesystem confinement**: Rejects `..`, absolute/UNC/drive paths, null bytes, symlinks/Windows junctions escaping `root_dir`, enforces `max_bytes`, and checks `stat.S_ISREG` via `os.fstat`.
- **Authorization gates**: `ask_antigravity_progress(..., allow_submit=False)` and browser `submit_form(..., allow_submit=False)` / consequential `click_element(..., allow_consequential=False)` block submission until explicitly authorized.
- **Secret redaction**: `fill_input(..., is_secret=True)` redacts `observed_text` as `[REDACTED]`.
- **URL allowlist**: Only `http://` and `https://` permitted; `file://`, `javascript:`, `data:` rejected.

---

## 7. Dependency Requirements (Not Yet Installed — Approval Required)
- **Playwright (`M05-E`)**: `pip install playwright` + `playwright install chromium` (needed for live browser execution; currently returns `playwright_unavailable` honestly).
- **OCR (`M05-B`)**: `pip install pytesseract` + Windows Tesseract OCR binary (needed for live `read_screen_text`; currently returns `ocr_unavailable` honestly).

---

## 8. Test Results (2026-12-09)
- **Focused M05 (`.\.venv\Scripts\python.exe -m pytest tests\applications\ tests\browser\ tests\computer\`)**: **29 passed, 0 skipped, 0 failed** (`0.93s`).
- **Full `pytest`**: **56 passed, 0 skipped, 1 failed** (`7.66s`) — the 1 failure is BAL's pre-existing `tests/integration/test_runtime_v2_api.py::test_v2_concurrent_approval_and_denial_have_one_winner` on `c167ec1`.
- **Desktop (`npm run typecheck` & `npm test`)**: Typecheck **passed**; Vitest **2 test files, 15 passed** (`6.38s`).

---

## 9. Known Limitations & Live Validation Still Required
1. Re-run `%TEMP%\m05_c_runner.py` in Console Session 3 to live-verify horizontal scrolling (`M05-C-04`) and `restore_window` + `maximize_window` (`M05-C-08`).
2. Live-test `antigravity.py`, `vscode.py`, `opencode.py`, and `codex.py` in Session 3.
3. Install `playwright` + Chromium (after approval) and live-test `BrowserSessionManager` against a local HTML test page.
4. Install `pytesseract` + Tesseract OCR (after approval) if live OCR fallback is required.

---

## 10. Integration Instructions for Balaji (M04 ToolRegistry)
- Register M05 functions in M04 `ToolRegistry` with explicit permission scopes (`allow_submit=True` / `allow_consequential=True` gated behind M04 approval tokens; `root_dir` explicitly user-granted for `filesystem_readonly`).
- Use `ToolAdapterResult.status`, `error_code`, and `ToolEvidence` in M03's LangGraph observe/verify steps rather than trusting model text.
