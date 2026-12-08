# DevMate Architecture

## System Overview

DevMate consists of two local processes communicating over HTTP (`127.0.0.1:8000`) and WebSocket:

1. **Desktop Client (`desktop/`)** — Electron + React + TypeScript.
   - **Main Desktop Application**: Full conversation view, task progress, and approval prompts.
   - **Floating Mini-Chat**: Compact, draggable, collapsible overlay near the bottom-right corner with a single default mascot placeholder.
   - Both views connect to the **same** backend runtime and share conversation state.

2. **Backend (`backend/`)** — Python + FastAPI.
   - **API (`backend/api/`)**: REST endpoints and WebSocket `/api/agent/events`.
   - **Agent (`backend/agent/`)**: `AgentOrchestrator`, `ToolRegistry`, and abstract `LLMProvider`.
   - **Security (`backend/security/`)**: `ApprovalManager` for sensitive actions.
   - **Storage (`backend/storage/`)**: SQLite persistence for conversations, messages, and activity logs.
   - **Tools (`backend/tools/`)**: Deterministic, schema-validated tools grouped by category.

## Execution Model

```text
UNDERSTAND -> PLAN -> SELECT TOOL -> VALIDATE -> EXECUTE -> OBSERVE -> VERIFY -> RESPOND
```

- The LLM selects from registered tools only (no unrestricted shell or arbitrary code execution).
- Arguments are validated by Pydantic before `execute()`.
- Application adapters (`backend/tools/applications/`) reuse the generic computer-control and screen tools (`backend/tools/computer/`, `backend/tools/screen/`) instead of duplicating mouse/keyboard input.
