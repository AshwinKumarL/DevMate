# M01 asynchronous task submission proposal

Status: proposed for joint BAL and Ashwin review. Baseline: x64 at 5882adf. Examples below describe a proposed v2 API, not the current implementation. Approval by both owners is required before implementation. The existing v1 endpoint, mock, and P1 workflow remain available during migration.

## Submission and acceptance

All HTTP and WebSocket requests use the existing authenticated loopback session. `POST /api/v2/agent/tasks` accepts the existing message fields. `request_id` is a nonempty string of at most 128 characters, `message` is 1–4096 characters, `conversation_id` is null or a string of at most 128 characters, and `source` is `main_chat`, `floating_chat`, or `voice`, defaulting to `main_chat`. Reject unknown fields and invalid JSON or values with HTTP 422. Preserve submitted values when checking retries. A missing or null conversation ID resolves to `default`.

```http
POST /api/v2/agent/tasks
Authorization: Bearer <session-token>
Content-Type: application/json

{"request_id":"req-123","message":"Python version","source":"main_chat"}
```

After atomic validation, request-ID reservation, task creation, and registration with the session-owned worker, respond HTTP 202 with an immutable acceptance receipt. The initial status is always `planning`, a snapshot at acceptance; execution may advance before the response arrives. Task IDs are opaque and unique within the runtime session.

```json
{"schema_version":"2.0","request_id":"req-123","task_id":"task-123","conversation_id":"default","status":"planning"}
```

Scheduling failure before acceptance returns HTTP 503 with `{"detail":"task_unavailable"}` and leaves no reserved request or task. The worker is owned by the runtime and survives HTTP client disconnects; planning and execution run independently of response delivery. Runtime shutdown ends the session and its in-memory tasks. Only one task may be nonterminal. Another distinct submission receives HTTP 409 `{"detail":"task_active"}`.

## Events, snapshots and recovery

Subscribe to authenticated `WS /api/v2/agent/events` before submitting and retain the connection. Each v2 event carries `schema_version`, `task_id`, a monotonically increasing per-task `revision`, `event_type`, UTC `timestamp`, `message`, and `payload`. Events convey plan and tool progress, approval requests, and terminal results. An `approval_required` payload carries the task-bound `approval_id`, human-readable `approval_summary`, and UTC `expires_at`. A terminal event carries the final reply or error code. `tool_completed` alone never signifies verified task success.

The client buffers events until the acceptance receipt identifies the task, then applies only events with a revision greater than its current snapshot. Because events may precede the HTTP response, the client also fetches a snapshot after acceptance. On WebSocket disconnect, reconnect first, buffer incoming events, then fetch the snapshot and discard buffered events at or below its revision. Repeat recovery on every reconnect. Events are transient and are not replayed; the snapshot is authoritative. A client may poll the snapshot while disconnected. Snapshots include all information required to render an active approval or final result.

```http
GET /api/v2/agent/tasks/task-123
Authorization: Bearer <session-token>
```

```json
{"schema_version":"2.0","request_id":"req-123","task_id":"task-123","conversation_id":"default","status":"awaiting_approval","revision":3,"current_step":"Waiting for approval","reply":null,"error_code":null,"approval":{"approval_id":"opaque-token","approval_summary":"Allow runtime.python_version?","expires_at":"2026-12-08T14:00:00Z"}}
```

The `approval` object is null outside `awaiting_approval`. Expiry invalidates the token and transitions the task to `failed` with `approval_expired`; the snapshot and event reflect that transition without requiring an incoming request. Completed snapshots contain the verified reply, failed snapshots contain an error code, and cancelled snapshots report cancellation. An unknown or evicted task ID returns HTTP 404 `{"detail":"task_not_found"}`. Authenticate before lookup. The snapshot is a consistent, atomic state and revision pair.

## Cancellation and completion races

`POST /api/v2/agent/tasks/{task_id}/cancel` accepts an empty JSON object. It is available as soon as the acceptance receipt exists, including before the worker begins. State transitions are serialized per task. Cancelling planning or an awaiting-approval task invalidates any challenge and commits `cancelled`. For an executing cooperative P1 tool, cancellation requests worker interruption and waits until the worker has stopped before committing `cancelled`. Future adapters that cannot establish that execution stopped need a separately reviewed outcome contract before they are enabled.

```http
POST /api/v2/agent/tasks/task-123/cancel
Authorization: Bearer <session-token>
Content-Type: application/json

{}
```

```json
{"schema_version":"2.0","task_id":"task-123","status":"cancelled","revision":4,"message":"Cancelled"}
```

Terminal transition arbitration has one winner. If verified completion or failure commits first, cancellation returns HTTP 409 with `{"detail":"task_terminal","status":"completed"}` or `failed`; the terminal snapshot remains authoritative. If cancellation commits first, no later completion or failure may overwrite it or emit a contradictory terminal event. Repeating cancellation of a cancelled task returns HTTP 200 with its unchanged terminal snapshot and creates no second terminal event. Unknown or evicted IDs return 404. A cancel received while cooperative interruption is still underway waits for the same transition; it does not claim the operation stopped early. Approval and cancellation use the same per-task transition serialization, so a consumed or invalidated challenge cannot execute twice.

```mermaid
stateDiagram-v2
  [*] --> planning: accepted
  planning --> awaiting_approval: approval required
  planning --> executing: authorized
  awaiting_approval --> executing: approved
  planning --> cancelled: cancel
  awaiting_approval --> cancelled: cancel or deny
  executing --> cancelled: cancel and worker stopped
  executing --> completed: verified
  planning --> failed: invalid plan
  executing --> failed: error, timeout, verification failure
  awaiting_approval --> failed: expiry
```

## Duplicate submissions and retention

Within one runtime session, the server atomically maps `request_id` and the validated request, including defaulted fields, to one immutable acceptance receipt. A byte-different JSON representation that validates to the same field values is the same request. An identical retry, even while the original task is active or terminal, returns HTTP 202 with the same receipt and never schedules a second worker. The client fetches the task snapshot for its current state. Reuse with different validated fields returns HTTP 409 `{"detail":"request_id_conflict"}`. Concurrent identical submissions have the same result. Task and idempotency entries are retained together for the last 128 accepted tasks in the current session; only terminal entries can be evicted. Once evicted or after restart the server cannot identify a replay, so the client must not automatically resubmit old IDs after losing session identity. Durable idempotency is a future decision.

## Compatibility and affected files

This is an additive versioned endpoint because changing the existing synchronous response would break the existing chat. Proposed backend work affects `backend/local_api.py`, `backend/runtime.py`, and potentially `backend/runtime_tools.py` for cooperative interruption. Shared schema and fixtures would affect `shared/contracts/api_models.py`, `shared/contracts/api_types.ts`, and `shared/contracts/examples/`. Backend tests belong in `tests/integration/`. Desktop integration and its tests would involve Ashwin-owned `desktop/src/services/apiClient.ts`, `desktop/src/App.tsx`, and their tests, coordinated and implemented with Ashwin. Existing v1/mock routes and tests remain until a separately agreed retirement. P1 smoke coverage must continue to pass through the existing path; an additional v2 desktop demonstration is required before switching its entry point.

## Regression test plan after approval

1. Start a controllable, cooperative slow tool through the real desktop-to-HTTP boundary. Assert 202 returns while it runs, invoke cancel with the returned ID, observe worker termination and exactly one cancelled terminal event, and verify the UI reaches cancelled.
2. Use synchronization barriers to force both race orders between verified completion and cancellation. Assert the documented response, one immutable terminal snapshot and one terminal event in each order.
3. Check authenticated GET and cancel for unknown and evicted task IDs return 404 without changing the active task.
4. Send simultaneous and repeated cancels, including during worker interruption. Assert identical cancelled state and no duplicate terminal event. Check cancellation after completed and failed tasks returns 409.
5. Disconnect the WebSocket during execution, complete or pause for approval, reconnect and recover from GET. Exercise an event arriving before the snapshot and one arriving after it. Verify revision deduplication and correct approval token, summary, expiry, final reply and UI state.
6. Test concurrent identical retries, conflicting payloads, 128-entry eviction, restart boundaries, invalid inputs and auth failures. Check the one-active-task rule and scheduling failure cleanup.
7. Validate common JSON fixtures with both Pydantic and TypeScript consumers. Run the existing Python suite, desktop typecheck and tests, and the existing P1 Electron smoke before and after integration.

Open review decisions include v2 endpoint naming, snapshot and event field names, cancellation response timing, retention size, session identity signaling after restart, and migration ownership. These are proposed choices, not approved contracts.
