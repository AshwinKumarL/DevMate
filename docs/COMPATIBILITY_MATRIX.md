# DevMate — Application & Browser Compatibility Matrix (M05)

Status: **Initial Baseline (Pending Interactive Session UIA Verification)**

## Observed Machine Environment
- Target processes observed via `tasklist` in Windows Console Session 3:
  - `Antigravity IDE.exe` (running)
  - `OpenCode.exe` / `opencode-cli.exe` (running)
  - `codex.exe` (running)
  - `chrome.exe` (running)
- **Important Limitation Observed**: Running `backend/tools/computer/uia_poc.py` from a non-interactive/headless command runner returned `0` top-level UIA windows (`unsupported_session`). Per `DevMate_Architecture.pdf` §4 and `DevMate_Master_Implementation_Plan.pdf` §9, Windows UIA requires an unlocked, active interactive desktop session. Interactive UIA control enumeration must be run directly from the user's active desktop terminal.

## Compatibility Matrix

| Target | Process / Runtime | Primary Interaction Strategy | Expected UIA Accessibility | Fallback Strategy | Verified Status |
|---|---|---|---|---|---|
| **Antigravity** | `Antigravity IDE.exe` (Electron/Chromium-based) | Window focus + UIA semantic controls | Partial (Chromium/Electron apps often require `--force-renderer-accessibility` or expose limited inner DOM controls to UIA) | Screenshot + OCR (`MSS` + OCR) + bounded coordinate input + local project file verification | **Pending interactive desktop UIA run** |
| **Visual Studio Code** | `Code.exe` (Electron/Chromium-based) | Window focus + UIA / VS Code CLI (`code`) | Partial (workbench chrome accessible; editor canvas requires accessibility mode or CLI/file inspection) | VS Code CLI / local file inspection + OCR/coordinate fallback | **Not yet tested** |
| **OpenCode** | `OpenCode.exe` / `opencode-cli.exe` | Window focus + UIA / terminal/CLI | Depends on Electron/TUI surface; terminal/web views expose limited UIA trees | Local project inspection + OCR/keyboard fallback | **Not yet tested** |
| **Codex** | `codex.exe` | Window focus + UIA / CLI | Limited UIA if TUI/Electron | CLI / keyboard / OCR fallback | **Not yet tested** |
| **Browser Sessions (Chrome)** | `chrome.exe` | **Isolated Playwright subsystem (M05)** | Do not mix generic UIA/mouse/keyboard with Playwright browser automation | Report session/auth state honestly; never bypass MFA/auth | **Pending M05 Playwright adapter** |

## Next Verification Action
Run from an interactive Windows desktop terminal in Session 3:
```powershell
.\.venv\Scripts\python.exe -m backend.tools.computer.uia_poc
```
Record the returned `sample_controls` and `uia_accessible` values here before building the Antigravity adapter.
