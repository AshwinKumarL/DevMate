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
   .\.venv\Scripts\python.exe -m pip install "pyinstaller>=6,<7"
   .\scripts\build-packaged-backend.ps1
   cd desktop
   # First time on npm 11+, approve Electron/esbuild install scripts if prompted:
   # npm install-scripts approve electron esbuild electron-winstaller
   npm run package:smoke   # unpacked directory build
   npm run dist            # NSIS & portable Windows installer
   ```
   - The packaged application starts its bundled local backend with a fresh session credential. Port 8000 must be free. Close any development instance before launching it. Closing the packaged application stops its managed backend.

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

The development launcher serves the built renderer locally and supplies a fresh API credential from Electron main. Electron Builder is configured to bundle a PyInstaller local-agent sidecar under `resources/backend/`; Electron starts it with a per-launch credential and stops the child on quit. The M01 v2 desktop client uses ticketed WebSockets and task snapshots for recovery. Runtime history holds the last 128 requests in memory; events and audit output are session-local. See the [M01 v2 contract](docs/M01-runtime-v2.md) for the current interface.


## Conversational runtime (BAL feature branch)

The source launcher reads the repository's ignored `.env` file. Copy `.env.example`
locally and set `DEVMATE_LLM_API_KEY`, `DEVMATE_LLM_MODEL`, and optionally
`DEVMATE_LLM_URL` (defaults to the OpenAI Responses endpoint). Use the complete key
and exact model ID available to your account. Restart the source app after changing
settings. Existing process environment values take precedence over `.env`.

Run `.\.venv\Scripts\python.exe -m backend.desktop_session` after the documented
renderer build. This launches the current source backend and desktop together;
previously built executables do not automatically include source changes.
Provider failures are reported explicitly. Model replies are conversational text;
only `result_kind=verified_tool` indicates independently verified tool execution.
See [Ashwin's integration handoff](docs/ASHWIN-M03-M04-integration.md).

## Local memory and cloud backup

See the [BAL memory and cloud guide](docs/BAL-memory-and-cloud.md) for the local
memory CLI and API, the Supabase migration, and the separate Next.js account portal.
