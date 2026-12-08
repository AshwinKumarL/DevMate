$ErrorActionPreference = "Stop"
$venvUvicorn = Join-Path $PSScriptRoot "..\.venv\Scripts\uvicorn.exe"
if (Test-Path $venvUvicorn) {
    & $venvUvicorn backend.mock_api:app --host 127.0.0.1 --port 8000 --reload
} else {
    uvicorn backend.mock_api:app --host 127.0.0.1 --port 8000 --reload
}
