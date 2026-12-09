$ErrorActionPreference = "Stop"
Push-Location "$PSScriptRoot\..\desktop"
try {
    npm run electron:dev
} finally {
    Pop-Location
}
