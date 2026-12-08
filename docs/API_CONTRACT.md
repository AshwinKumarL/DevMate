# DevMate — M01 Local API Contract (Draft for BAL Coordination)

- **Backend Canonical Owner**: BAL (`shared/contracts/api_models.py`)
- **Frontend Consumer Owner**: Ashwin (`shared/contracts/api_types.ts`)
- **Tool Adapter Evidence Contract**: `shared/contracts/tool_contract.py` (`ToolAdapterResult`, `ToolEvidence`)

## Local Endpoints (Mocked in `backend/mock_api.py` for M02 Vertical Slice)

| Method | Path | Request | Response | Notes |
|---|---|---|---|---|
| `GET` | `/api/health` | — | `HealthResponse` | Loopback health check |
| `GET` | `/api/agent/status` | — | `AgentStatusResponse` | Current task state & pending approval |
| `POST` | `/api/agent/message` | `AgentMessageRequest` | `AgentMessageResponse` | Entry point for `main_chat`, `floating_chat`, `voice` |
| `POST` | `/api/agent/confirm` | `AgentConfirmRequest` | `AgentConfirmResponse` | Explicit user approval/denial bound to `approval_id` + `task_id` |
| `POST` | `/api/agent/cancel` | `AgentCancelRequest` | `AgentCancelResponse` | Cancel active/awaiting task |
| `WS` | `/api/agent/events` | — | `AgentEvent` JSON stream | Live task lifecycle events (`schema_version: "1.0"`) |
