[CmdletBinding()]
param([switch]$Test)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Push-Location $projectRoot
try {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        throw 'Docker not found. Start Docker Desktop and reopen the terminal.'
    }
    docker info --format '{{.ServerVersion}}'
    if ($LASTEXITCODE -ne 0) { throw 'Docker Engine is unavailable.' }
    docker compose version
    if ($LASTEXITCODE -ne 0) { throw 'Docker Compose is unavailable.' }
    & (Join-Path $PSScriptRoot 'init-env.ps1')
    $existing = docker compose ps --format json | Out-String
    foreach ($port in @(8100, 5688)) {
        $listener = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue
        if ($listener -and $existing -notmatch "\b$port\b") { throw "Port $port is already in use." }
    }
    docker compose config --quiet
    if ($LASTEXITCODE -ne 0) { throw 'Invalid Compose configuration.' }
    docker compose up -d --build --wait --wait-timeout 240
    if ($LASTEXITCODE -ne 0) { throw 'Startup failed. Inspect docker compose logs.' }
    if ($Test) {
        & (Join-Path $PSScriptRoot 'test.ps1')
    }
    Write-Output 'API http://localhost:8100/docs | n8n http://localhost:5688'
} finally { Pop-Location }
