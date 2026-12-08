# DevMate Shared API Contract

Source of truth:
- Backend Pydantic models: `shared/contracts/api_models.py`
- Frontend TypeScript types: `shared/contracts/api_types.ts`

Neither developer may redefine these models independently without coordinating a PR.

## REST Endpoints

| Method | Path | Request Model | Response Model | Purpose |
|---|---|---|---|---|
| `GET` | `/api/health` | — | `HealthResponse` | Backend health check |
| `POST` | `/api/agent/message` | `AgentMessageRequest` | `AgentMessageResponse` | Submit instruction from `main_app` or `mini_chat` |
| `GET` | `/api/agent/status` | — | `AgentStatusResponse` | Current task state and active step |
| `POST` | `/api/agent/confirm` | `AgentConfirmRequest` | `AgentConfirmResponse` | Approve or deny pending sensitive action |
| `GET` | `/api/agent/history` | `?conversation_id=` | `AgentHistoryResponse` | Retrieve conversation messages |

## WebSocket Endpoint

- `WS /api/agent/events` — Streams `AgentEvent` JSON payloads.

Supported `event_type` values:
- `task_started`
- `plan_created`
- `tool_started`
- `tool_completed`
- `approval_required`
- `task_completed`
- `task_failed`
