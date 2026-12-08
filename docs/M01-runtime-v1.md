# M01 local runtime contract 1.0 (proposed for Ashwin's review)

The existing Pydantic and TypeScript message, status, confirm, cancel and event shapes stay compatible. The mock remains a separate entry point. BAL owns the runtime and Python validation. Ashwin reviews renderer compatibility. Breaking wire changes require both owners.

* HTTP and the events WebSocket require a per-launch bearer credential on loopback. Electron main supplies it to the exact local API for the trusted built chat. The renderer receives no credential. The real service runs as one process.
* Live message validation limits request and conversation IDs to 128 characters and message text to 4096. Messages and confirmations reject extra fields. Approval requires a JSON boolean. Validation errors return HTTP 422.
* One active task per installation. A message returns a terminal result or an approval challenge. While pending, a different request receives 409. Identical request IDs replay the current result in the retained history; conflicting reuse receives 409. Cancellation consumes any approval. Terminal tasks cannot be restarted by confirm/cancel.
* The event stream uses the existing version 1.0 envelope. A tool completion records execution; only task_completed indicates evidence passed independent verification. Failures carry a machine-readable code in event payload. A reconnecting client can query status.
* P1 accepts “Python version” and “confirm Python version”. The latter explicitly requests confirmation of the same read-only operation. Example POST /api/agent/message body: `{"request_id":"p1-1","message":"Python version","source":"main_chat"}`. Example confirmation: `{"task_id":"<task>","approval_id":"<challenge>","approved":true}`. Unknown requests fail closed.
* Registry entries declare a stable name, risk, validated arguments, output schema and timeout. Evidence uses the existing ToolEvidence model. Approval applies once to the stored task and validated action; tool output is data.
* Proposed later portable envelope: schema_version, owner_id, records with stable id, kind, version, updated_at, deleted_at and eligibility. Identity and eligible learned memories only. M07 owns eligibility; M08 owns authenticated transport, conflict resolution and restore. Profile, backup, restore and sync-status routes, migration rules and TS fixtures require joint review before P0 sign-off.

## Validation record, 2026-12-08

On Windows with Python 3.12.10, Node 24.18.0 and npm 12.2.3, the original four Python tests passed. The full runtime suite passed 15 tests, including authentication, approval binding and expiry, denial, cancellation during execution, idempotent replay, invalid plans, tool errors, timeouts and independent verification failure. Desktop typecheck, six Vitest tests and the Vite/Electron build passed. The existing approval UI test emitted a duplicate React key warning.

The live Electron smoke submitted the example through the chat form and read back “Verified Python 3.12.10” with completed status and the task_completed WebSocket event. The backend logged task_started, plan_created, tool_started, tool_completed and task_completed for task 5b5ffc88-0612-4be0-acc2-4e1b3253d994. This verifies the P1 development workflow. Packaged launch and clean-machine installation remain unverified. Ashwin's contract review and joint P0 sign-off are pending.
