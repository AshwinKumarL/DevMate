# DevMate Test Plan

## Test Structure

- `tests/computer/` (Ash): Unit tests for mouse, keyboard, window, screenshot, OCR, and UI Automation tools (mocking OS calls where appropriate in CI).
- `tests/agent/` (Bal): Unit tests for `ToolRegistry`, `AgentOrchestrator`, `ApprovalManager`, and `LLMProvider` mocks.
- `tests/browser/` (Bal): Unit/mocked tests for Google search, page reading, WhatsApp/Gmail draft & approval gates.
- `tests/applications/` (Bal): Tests for developer app adapters reusing generic computer/screen tools.
- `tests/integration/` (Shared): FastAPI `TestClient` contract tests for REST endpoints and WebSocket `/api/agent/events`.

## Running Tests

```powershell
pytest
```

For TypeScript typechecking in `desktop/`:

```powershell
cd desktop
npm run typecheck
```
