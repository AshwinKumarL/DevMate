# DevMate

Native Windows AI developer companion with local computer interaction and cloud-backed portable pet identity & eligible memories.

## Project Documentation

All authoritative specification PDFs and working reference docs are maintained in [docs/](docs/README.md).

## Current Branch Status (`Ash`)

- **M00 / M01**: Baseline config, `.env.example`, `pyproject.toml`, and M01 draft contracts (`shared/contracts/`) ready for BAL coordination.
- **M02 (Thin Vertical Slice)**: Electron shell with context isolation + narrow preload bridge, React + TypeScript + Tailwind CSS chat UI connected to `backend/mock_api.py`.
- **M05 (PoC)**: Windows UI Automation inspection script (`backend/tools/computer/uia_poc.py`) and initial `docs/COMPATIBILITY_MATRIX.md`.

## Quick Start (Windows PowerShell)

1. **Mock Local API (for M02 UI development)**:
   ```powershell
   .\scripts\dev-mock-api.ps1
   ```
2. **Desktop App (Vite + Electron)**:
   ```powershell
   .\scripts\dev-desktop.ps1
   ```
3. **Run Tests & Build**:
   ```powershell
   .\.venv\Scripts\python.exe -m pytest
   cd desktop; npm run typecheck; npm test; npm run build
   ```
4. **Windows Packaging (`electron-builder`)**:
   ```powershell
   cd desktop
   # First time on npm 11+, approve Electron/esbuild install scripts if prompted:
   # npm install-scripts approve electron esbuild electron-winstaller
   npm run package:smoke   # unpacked directory build
   npm run dist            # NSIS & portable Windows installer
   ```
   - **Production Backend Sidecar**: In packaged builds (`app.isPackaged`), Electron probes `http://127.0.0.1:8000/api/health` and, if not already running, looks for a bundled PyInstaller executable at `resources/backend/devmate-backend.exe`. Until BAL's M03/M04 backend is frozen as a sidecar, start the local backend separately or the packaged UI will launch cleanly in offline-ready mode with an unreachable-API banner.

## BAL local runtime and P1 development demo

Verified Windows development environment: CPython 3.12.10, Node 24.18.0, npm 12.2.3. From the checkout root:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
npm.cmd --prefix desktop ci
npm.cmd --prefix desktop run typecheck
npm.cmd --prefix desktop test
npm.cmd --prefix desktop run build
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m backend.desktop_session
```

Enter **Python version** for the verified read-only workflow, or **confirm Python version** to exercise the approval UI. For a repeatable demonstration, add `--smoke` to the last command. It sends the request through the actual Electron form and checks the displayed reply, terminal status and WebSocket event before exiting. Close the desktop window to stop the paired runtime. Port 8000 must be free. The mock and real runtimes use the same port in separate sessions.

The development launcher serves the built renderer locally and supplies a fresh API credential from Electron main. The packaged sidecar remains a separate integration task. Runtime history holds the last 128 requests in memory. Events and audit output are session-local. See the [versioned contract proposal](docs/M01-runtime-v1.md) for the interface under joint review.
