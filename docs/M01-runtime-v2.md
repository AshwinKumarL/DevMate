# M01 v2 local agent contract

Status: approved for backend implementation by the team. This document incorporates the lifecycle, validation, snapshot recovery, race, idempotency and retention semantics in [the asynchronous task proposal](M01-async-task-proposal.md), with the route and authentication changes below. The implementation and fixtures are authoritative only after validation and review.

All HTTP routes require the existing local bearer session credential. `GET /api/health` includes `runtime_session_id`, a fresh opaque identifier for each runtime instance. Every v2 acceptance, snapshot, ticket response and event carries that identifier. Clients compare it with the session in which a request ID was generated before retrying or recovering tasks.

* `POST /api/v2/agent/tasks` accepts the message schema in the proposal and returns HTTP 202 with `schema_version`, `runtime_session_id`, `request_id`, `task_id`, `conversation_id`, and initial `status`.
* `GET /api/v2/agent/tasks/{task_id}` returns the revisioned task snapshot.
* `POST /api/v2/agent/tasks/{task_id}/cancel` accepts an empty object and follows the proposal's cancellation and terminal-state semantics.
* `POST /api/v2/agent/tasks/{task_id}/approvals/{approval_id}/decision` accepts `{ "revision": <integer>, "approved": <boolean> }`; `approved` must be a JSON boolean. The opaque `approval_id` is the single-use action-bound token and is scoped to the task's stored validated action. A decision is accepted only when the submitted revision equals the active approval snapshot revision, the unexpired token matches that pending action, and the action has not already been decided or cancelled. A stale revision or consumed, expired or mismatched token returns HTTP 409. Successful approval or denial consumes the token atomically and emits an explicit decision audit event.
* `POST /api/v2/auth/ws-ticket` returns a short-lived, single-use ticket and expiration time. `WS /api/v2/agent/events?ticket=<ticket>` consumes the ticket before accepting the connection. The credential is scoped to this runtime session. A client requests a new ticket for each reconnection. Tickets must never be logged.

Events have a monotonically increasing per-task revision and include the session ID. The authenticated task snapshot is authoritative after event loss. The client connects first, buffers events, reads the snapshot and applies buffered events with greater revisions. The v1 API and mock remain operational, and v2 does not change Ashwin-owned desktop files.

The deterministic planner and current Python-version adapter are the initial v2 capability. The registry validates the planned action and policy before execution. Verification consumes observation evidence rather than model-generated claims; only a successful verification may produce `completed`. Cancellation of an executing tool reports `cancelled` only after cooperative termination is established. Future non-cooperative and side-effecting adapters require an independently reviewed outcome contract.

Session state, snapshots, request IDs and audit records are retained in memory. They do not survive restart. Desktop v2 integration and shared TypeScript fixtures are owned by Ashwin and are outside BAL backend completion.

## Conversational result addition (BAL feature branch; Ashwin integration pending)

Snapshots add optional `result_kind`: `conversation`, `verified_tool`, or null.
Completion events include it under `payload.result_kind`. Missing/null is unclassified,
never evidence of verification. For conversation, `completed` means model response
delivery; only `verified_tool` means the registered adapter passed independent verification.
The earlier completed-only verification requirement applies to tool workflows.
The existing status enum, approval requests, IDs, revisions and v1 routes are unchanged.
See ASHWIN-M03-M04-integration.md for precise UI/type changes and reconnect checks.
