# Start DevMate Electron + Vite desktop client (Windows PowerShell)
$ErrorActionPreference = "Stop"
Push-Location "$PSScriptRoot\..\desktop"
try {
    npm run dev
} finally {
    Pop-Location
}
