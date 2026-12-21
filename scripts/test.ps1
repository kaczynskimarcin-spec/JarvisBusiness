[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    & (Join-Path $PSScriptRoot 'init-env.ps1')
    docker compose --profile test build tests
    if ($LASTEXITCODE -ne 0) { throw 'Test image build failed.' }
    docker compose --profile test run --rm tests
    if ($LASTEXITCODE -ne 0) { throw 'Tests failed.' }
} finally {
    # Never use down -v: DEV volumes and services must survive a test run.
    docker compose --profile test stop test-db
    Pop-Location
}
