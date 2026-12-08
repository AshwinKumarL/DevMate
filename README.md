# DevMate

Minimal, developer-focused Windows desktop mini-agent.

## Overview

DevMate lets developers issue natural-language instructions from either a **Main Desktop App** or a **Floating Mini-Chat** widget, backed by a single Python FastAPI agent, conversation state, and deterministic tool execution engine.

## Repository Structure

```text
DevMate/
├── backend/            # FastAPI backend, agent, security, storage, tools
├── desktop/            # Electron + React + TypeScript desktop UI
├── shared/contracts/   # Shared Pydantic & TypeScript API/tool contracts
├── tests/              # Unit and integration tests
├── docs/               # Architecture, API, tool, security, and team docs
├── scripts/            # Windows PowerShell dev scripts
├── .env.example        # Backend environment template
└── pyproject.toml      # Pytest configuration
```

## Quick Start (Windows PowerShell)

1. Copy `.env.example` to `.env` and fill in backend-only settings.
2. Start the backend:
   ```powershell
   .\scripts\dev-backend.ps1
   ```
3. In a second terminal, install desktop dependencies and start Vite/Electron:
   ```powershell
   cd desktop
   npm install
   ..\scripts\dev-desktop.ps1
   ```

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [API Contract](docs/API_CONTRACT.md)
- [Tool Catalog](docs/TOOL_CATALOG.md)
- [Security](docs/SECURITY.md)
- [Development Plan](docs/DEVELOPMENT_PLAN.md)
- [Test Plan](docs/TEST_PLAN.md)
- [Contributing](docs/CONTRIBUTING.md)
