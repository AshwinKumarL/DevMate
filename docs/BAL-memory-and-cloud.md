# BAL modules: memory and cloud portability

M03/M04 keeps the existing P1 workflow and v1/v2 routes. The v2 planner now
generates its tool argument schemas from the enabled registry. The runtime
validates the entire plan before execution, pauses when policy requires
approval, and calls the selected adapter's verifier before showing a success
result. Two built-in read-only capabilities are Python version and operating
system identification. Windows application adapters remain a separate integration.

## Local memory

On Windows the database defaults to `%LOCALAPPDATA%\DevMate\memory.sqlite3`.
Set `DEVMATE_MEMORY_DB` before launching to select a different database.
The authenticated local API exposes:

| Method and path | Operation |
| --- | --- |
| GET /api/v2/memory/records | List records, including revision and deletion state |
| GET /api/v2/memory/records?query=Python | Search current memory with SQLite FTS5 |
| PUT /api/v2/memory/records/{uuid} | Create, edit, or delete using `expected_revision`. Send `record: null` to delete. |
| GET /api/v2/memory/export | Return the versioned portable backup |
| POST /api/v2/memory/restore | Validate and atomically merge a backup |

Records come from explicit user input. Portable backup and model context are
separate opt-in flags. A context-enabled record can reach the hosted provider
when relevant to a conversation. Context is selected per installation and is
independent of the desktop's private transcript toggle. These additions do not
capture chat transcripts or automatically learn memories. The Electron settings
preview needs a follow-up integration with the profile API.

Use the CLI from the repository root to manage records or move a backup:

```powershell
.\.venv\Scripts\python.exe -m backend.memory_cli remember preference 'Prefer short Python examples' --portable --use-in-context
.\.venv\Scripts\python.exe -m backend.memory_cli pet Finch Curious Warm --portable --use-in-context
.\.venv\Scripts\python.exe -m backend.memory_cli list
.\.venv\Scripts\python.exe -m backend.memory_cli export .\devmate-backup.json
.\.venv\Scripts\python.exe -m backend.memory_cli restore .\devmate-backup.json
```

An edit uses `--revision` from `list`, plus `--id` for a non-pet record. A
deleted record retains a revision and portable deletion marker. Restore accepts
new IDs, exact replays and direct descendants. It skips older portable records
and rejects conflicting branches, skipped revisions and collisions with local-only
records. A conflict leaves all existing records intact. Treat export files as private.

## Cloud and portal

Apply the migration in `supabase/migrations/` to a dedicated test project,
with the Data API enabled for the public schema. Use the same project's
publishable key and HTTPS origin in the FastAPI and portal environments.

```powershell
# First terminal, at the repository root
$env:DEVMATE_SUPABASE_URL = 'https://YOUR_PROJECT.supabase.co'
$env:DEVMATE_SUPABASE_PUBLIC_KEY = 'sb_publishable_...'
.\.venv\Scripts\python.exe -m uvicorn cloud.api:create_app --factory --host 127.0.0.1 --port 8100

# Second terminal, at the repository root
$env:NEXT_PUBLIC_SUPABASE_URL = 'https://YOUR_PROJECT.supabase.co'
$env:NEXT_PUBLIC_SUPABASE_PUBLIC_KEY = 'sb_publishable_...'
cd portal
npm ci
npm run dev
```

Open the portal at http://localhost:3000. Sign in, refresh the backup and upload
the local export. Update the pet profile if needed. On another installation,
sign in to the same account, download the backup and run the restore command.
The account owns one current versioned backup. Updates require its current
revision, and an identical retry can recover the acknowledged result.

Before release, test two authenticated Supabase accounts, anonymous access,
concurrent backup writes, a stale edit, and a restore on a second installation.
Run the portal build against its lockfile. For deployment, set the portal's
`DEVMATE_CLOUD_ORIGIN` to the cloud API origin, bound request sizes at the
ingress, and serve the portal and API over HTTPS.
