$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    & .\.venv\Scripts\python.exe -m PyInstaller --noconfirm --onedir --name devmate-backend --paths . --collect-all langgraph --collect-all langchain_core --collect-all uvicorn --distpath backend/packaged-dist --workpath backend/packaged-build --specpath backend/packaged-spec backend/packaged_agent.py
    if ($LASTEXITCODE -ne 0) { throw "Backend packaging failed." }
} finally {
    Pop-Location
}
