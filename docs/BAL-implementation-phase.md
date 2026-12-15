# BAL implementation phase: audit and Phase B evidence

Baseline: `origin/main` at `c167ec1` (merged PR #5). Clean checkout before work.
Implementation branch: `codex/bal-conversational-runtime`. No direct merge to main.

## Documentation reviewed

Read the six authoritative PDFs under docs: Scope Definition, Architecture, Tech Stack,
Master Implementation Plan, BAL Work Plan, and Ashwin Work Plan. Also read README,
M01-runtime-v1.md, M01-runtime-v2.md and API_CONTRACT.md. No repository AGENTS.md found.
PDF extraction required installing pypdf in the local environment; it is not an application dependency.
The PDFs specify target functionality, not evidence of its implementation.

## Audit

| Module | Baseline | This change / remaining work |
| --- | --- | --- |
| M01 | Authenticated v1, additive v2, canonical examples and desktop integration | Existing wire schemas unchanged. Conversation result semantics need joint review below. |
| M03 | Exact two-phrase planner; LangGraph execute/observe/verify; bounded v2 lifecycle | Asynchronous hosted provider, bounded context, conversational responses, up to four independently specified tool steps. No live provider acceptance yet. |
| M04 | Single Python-version allowlist, expiry, action approval, cancellation, verification | Explicit enabled capability, input/output schema metadata, bounded audit, approval binding of the entire validated sequence. Still one real adapter; generic adapter-specific verifiers/permissions remain future integration. |
| M07 | Absent; desktop pet form is a temporary preview | Not started. Requires stable conversational result/context contracts first. |
| M08 | No cloud API, schema, portal or auth | Not started. Depends on M07 portability schema; requires Supabase deployment and real RLS isolation tests. |

Preserved: desktop/, shared/contracts/api_types.ts, existing JSON examples, mock API,
Windows UI Automation proof of concept, all original regression tests. Ashwin owns
desktop UI, M05 adapters, M06 productivity, and M09 voice.

## Implemented inference boundary

`backend/llm.py` calls the configured HTTPS OpenAI Responses-compatible endpoint using
strict JSON schema. Credentials stay in the local process environment. Redirects are
disabled. No response bodies, credentials or conversation text are written to audit.
Failures return stable codes, not provider response bodies. No automatic paid retry.

Limits: one model call per turn, 30-second model deadline (32-second orchestration
guard), 128 KiB provider response, 1,600 output tokens, 1,800 reply characters, four
tool steps, 12 context messages per conversation, 32 conversations, 4,096 audit events.
Conversation context is temporary RAM only, never automatically saved as memory.
Tool execution uses the existing LangGraph verification path and a sequence deadline
equal to the sum of registered tool budgets. There is no iterative autonomous loop.
Plans cannot reference preceding output or create new tools.

Only M01 v2 invokes the conversational provider; v1 retains its original planner.
When no model name is configured, the two explicit P1 commands retain the deterministic
compatibility capability. Other v2 messages fail `llm_not_configured`; this is not a
simulated answer. With a configured model, v2 requests are model-interpreted.

All proposed actions are validated before any execution. A sensitive sequence presents
every tool and argument in one approval summary and binds the single-use decision to
that exact stored sequence. Changing the sequence invalidates approval. The model cannot
approve itself. Only independently verified adapter output produces tool success text;
model reply text accompanying tool proposals is discarded.

Fixed a pre-existing bridge defect: failed verification after approval previously could
be promoted to v2 completion. It now remains failed.

## Provider setup and live acceptance gate

Set DEVMATE_LLM_API_KEY and DEVMATE_LLM_MODEL in the launching PowerShell environment.
DEVMATE_LLM_URL defaults to https://api.openai.com/v1/responses. Only configure a trusted
HTTPS service: it receives the selected conversation context and API credential.
The source launcher now loads the ignored repository `.env` file without overriding process variables. Live configuration was provided later; the actual provider authentication check returned HTTP 401. No successful live inference is claimed.
Provider tests use httpx.MockTransport; they do not establish real inference quality,
provider JSON-schema support, account access, cost, or connectivity.

Use the existing documented source launcher after setting those variables. Existing
packaged binaries predate this branch and do not contain this implementation.

Live acceptance still required: arbitrary question, contextual follow-up, tool question,
approval/denial, provider disconnect, and cancellation while inference is pending.

## Shared contract issue blocking progression to M07

The current desktop treats every completed task as COMPLETED / VERIFIED. Conversational
completion means response delivery, not external-world verification. Before product
integration, jointly review an additive `result_kind` on task snapshots and completion
events (`conversation` or `verified_tool`), plus an explicit verification indicator.
Snapshots now recover this distinction after reconnect through the additive `result_kind` field. Completion events carry it in payload.result_kind. Do not interpret model text as execution evidence. Backend implementation and fixtures are available; desktop adoption is pending.

Ashwin integration request: use that agreed field for completion badges, retain normal
reply rendering, expose actionable provider setup errors, and add the corresponding TS
fixtures and reconnect tests. No Ashwin-owned file was edited here.

## Remaining milestones and exact acceptance checks

1. Finalize result-kind contract jointly and configure a live provider. Test both result
   kinds through HTTP, event stream, reconnect snapshot and desktop; rerun P1 smoke and
   package after configuration. Verify real arbitrary questions and contextual follow-ups.
2. Expand M04 with M05 typed adapter contracts, permission scopes and adapter-specific
   verification. Test wrong types, denied scopes, side effects requiring approval, changed
   arguments, expiry/replay/races, per-step timeout and observed failure. Never reuse the
   Python-version verifier for a different adapter.
3. M07: versioned SQLite records/profile, FTS5, optimistic edits and tombstones, selective
   explicit memory capture, context retrieval. Test reopen persistence, FTS query bounds,
   provenance, deduplication, edit conflict, deletion, category validation, and RAM-context
   separation. Add authenticated inspection/edit/delete routes and review UI contracts.
4. M08: eligible portable record envelope, FastAPI auth, versioned PostgreSQL migration
   and RLS, retry-safe sync and conflicts, then Next.js portal. Test with two real Supabase
   users: cross-user reads/writes rejected, anonymous access rejected, owner immutable,
   excluded categories rejected, replay/tombstones/conflicts, and second-install restore
   without sessions, files, reminders, credentials or execution state.

## Actual verification

2026-12-09: `.venv/Scripts/python.exe -m pytest -q`: **40 passed in 10.24s**
(30 existing + 10 new parameterized cases). This includes provider transport tests,
context, no-tool conversation, missing configuration, provider timeout, malformed and
oversized plans, unknown tools, invalid arguments, disabled capability, sequence
approval binding, approved multi-step success, verification failure and inference cancellation.
`git diff --check`: passed (existing LF/CRLF normalization notice only).
Desktop TypeScript typecheck passed; Vitest passed 15 tests (2 files). Existing Vite CJS API deprecation and PostCSS module-type warnings remain.
No new packaged-app or live LLM acceptance is claimed. M03/M04 remain partial; M07/M08
are not complete and must not be represented as implemented by this document.


## Follow-up hardening, 2026-12-09

- Added result_kind to snapshots and completion-event payloads, with canonical
  conversation and verified_tool snapshots. Ashwin integration is specified in
  ASHWIN-M03-M04-integration.md; desktop code remains untouched.
- Added Uvicorn WebSocket ticket redaction; observed [REDACTED] in a real source launch.
- Added actionable provider HTTP failure codes without leaking response bodies.
- Added per-step deadlines inside the sequence deadline.
- Added source-launch `.env` support with UTF-8 BOM handling and explicit python-dotenv dependency.
- Full Python suite: **48 passed in 9.62s**. Desktop typecheck passed and Vitest:
  **15 passed**. Renderer build passed during the source-launch preparation.
  git diff --check passed with line-ending normalization notices only.
- Live provider authentication was attempted twice against the model-list endpoint:
  both returned **HTTP 401**. Saved values had truncated prefixes; the full nonsecret
  endpoint and intended model were restored locally. Credential correction is pending.
- Source application restarted with paired backend and connected v2 WebSocket; this
  is development mode. Existing packaged binaries were not rebuilt.


## Live provider retest and quota handling

After the complete credential was saved locally, GET /v1/models returned HTTP 200
and the configured gpt-6-luna model was listed. The authenticated v2 API accepted a
real conversational request with HTTP 202; hosted inference returned HTTP 429.
A separate minimal diagnostic confirmed error.type=insufficient_quota. No live model
reply, follow-up or real model-selected tool execution succeeded; the initial test
sequence stopped at the first failed request. No automatic retry was introduced.

Added llm_quota_exhausted, separated from temporary llm_rate_limited, with bounded
error parsing and no raw provider-body exposure. Added three quota-category tests
that assert a single provider call. Full suite: **51 passed in 10.80s**;
git diff --check passed. Ashwin's handoff includes the precise quota message.
The source app was restarted and left connected to its paired local backend.
Further live inference requires available quota on the configured API account/project.
M07/M08 remain deferred, and no complete M03/M04 product acceptance is claimed.
