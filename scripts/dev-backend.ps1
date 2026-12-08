# Start DevMate FastAPI backend (Windows PowerShell)
$ErrorActionPreference = "Stop"
$venvUvicorn = Join-Path $PSScriptRoot "..\.venv\Scripts\uvicorn.exe"
if (Test-Path $venvUvicorn) {
    & $venvUvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
} else {
    uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
}
