# Ashwin: exact M03/M04 integration changes

Provider setup, including Groq's free tier and OpenAI billing, is documented in
LLM-provider-setup.md. Provider/protocol selection is internal backend configuration;
no desktop model selector or provider credential field is required.

Backend branch: codex/bal-conversational-runtime. No desktop files were edited by BAL.

## Additive M01 v2 result classification

Task snapshots now include `result_kind: null | "conversation" | "verified_tool"`.
Completion events carry the same value in `payload.result_kind`. Existing routes,
status enum, IDs, approval body, revisions and reply fields remain unchanged.
Nonterminal and failed/cancelled tasks use null. Old servers/fixtures may omit it.
Missing/null must never imply verified execution. v1 and the mock remain compatible.

In `shared/contracts/api_types.ts`, add to TaskSnapshotV2:

```ts
result_kind?: "conversation" | "verified_tool" | null;
```

`TaskEventV2.payload` already accepts this additive property; narrow it by checking
the string value, not by trusting arbitrary strings as an enum.

## App.tsx

1. Add `resultKind` state with the union above. Reset it on task acceptance/new
   conversation/runtime-session change. Clear it on failure or cancellation.
2. In `applySnapshot`, set it from `snapshot.result_kind ?? null`, including after
   reconnect. Keep using the existing revision filter.
3. In `applyV2Event`, on task_completed set it only when payload.result_kind equals
   one of the two known values; otherwise set null. Keep dropping stale events.
4. Replace completion notifications in those two v2 paths:
   - verified_tool: "Task completed after verification."
   - conversation: "Response ready."
   - missing/null: "Task completed."
5. Change `formatStatus` and the task lifecycle badge: completed plus verified_tool
   displays "COMPLETED · VERIFIED"; conversation displays "RESPONSE READY"; unknown
   displays "COMPLETED". Do not globally label completed tasks as "Verified".
6. Keep rendering the backend reply verbatim as text. A conversational reply is
   generated text; it is not proof of machine state or execution.
7. Keep existing v1 rendering behavior separate. Keep the verified P1 smoke label
   when v2 result_kind is verified_tool.

The current misleading-label sites are `applySnapshot`, `applyV2Event`, the lifecycle
steps array and `formatStatus`. The legacy event handler is separate.

## Provider failures

Display actionable messages for llm_not_configured, llm_authentication_failed,
llm_access_denied, llm_model_or_endpoint_not_found, llm_rate_limited, llm_timeout,
llm_connection_failed, llm_invalid_response and llm_incomplete_response. Do not ask for
or store a provider key in renderer state, localStorage, logs or chat messages.
No retry is automatic; a new user submission uses a new request ID.

Also handle `llm_quota_exhausted`: "The provider reports insufficient API quota.
Check the API project's billing and usage limits." Distinguish it from a temporary
rate limit; repeated automatic retries cannot resolve exhausted quota. Model-list
access can succeed while paid inference is blocked by quota.

## Required desktop tests

- Conversation event and snapshot display RESPONSE READY without a verified badge.
- Verified tool event/snapshot preserves verified P1 display.
- Null/missing result_kind never displays VERIFIED.
- Disconnect and recover each result kind from a snapshot.
- A stale completion cannot replace the current kind/reply.
- A new task clears the preceding result kind.
- Provider configuration/auth/model failures show actionable text without credentials.
- Existing approval/denial/cancel, pet preview, Home navigation and P1 tests still pass.

## Source launch and configuration

Save provider settings in the repository's git-ignored `.env` file, or set them in
the same PowerShell session that launches the source app:

```powershell
# Values are private; do not commit them.
$env:DEVMATE_LLM_API_KEY = "<your key>"
$env:DEVMATE_LLM_MODEL = "<model available to your provider account>"
$env:DEVMATE_LLM_URL = "https://api.openai.com/v1/responses"
.\.venv\Scripts\python.exe -m backend.desktop_session
```

The source launcher loads repository `.env` (UTF-8/BOM accepted) without overriding
existing process variables. Close this source desktop to stop its paired backend.
This does not update or repackage the previously built executable. Packaged config
discovery and credential storage require a separate documented integration.
