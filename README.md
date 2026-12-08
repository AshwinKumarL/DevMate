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
