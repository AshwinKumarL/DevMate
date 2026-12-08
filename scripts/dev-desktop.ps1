$ErrorActionPreference = "Stop"
Push-Location "$PSScriptRoot\..\desktop"
try {
    npm run dev
} finally {
    Pop-Location
}
