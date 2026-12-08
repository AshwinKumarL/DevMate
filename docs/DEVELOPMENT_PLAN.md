# DevMate Development Plan

## Two-Developer Ownership

### Person 1 — Ash (`feature/ash-desktop-computer-control`)
- `desktop/` (Electron main/preload, React Main App, Floating Mini-Chat, default mascot placeholder, task progress & approval UI)
- `backend/tools/computer/` (mouse, keyboard, window management)
- `backend/tools/screen/` (screenshot capture, Windows UI Automation, OCR)
- `tests/computer/`

### Person 2 — Bal (`feature/bal-agent-app-workflows`)
- `backend/api/` (FastAPI routes & WebSocket events)
- `backend/agent/` (LLM provider implementation, planner, executor, tool registry)
- `backend/tools/applications/` (Antigravity, VS Code, OpenCode, Codex adapters)
- `backend/tools/browser/` (Chrome/Google, WhatsApp, Gmail limited workflows)
- `backend/security/` & `backend/storage/` (approvals, SQLite persistence, activity logging)
- `tests/agent/`, `tests/browser/`, `tests/applications/`

## Shared Responsibilities
- `shared/contracts/` (`api_models.py`, `api_types.ts`, `tool_contract.py`)
- `tests/integration/`
- Daily integration and PR reviews before merging to `main`.
