[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$envPath = Join-Path $projectRoot '.env'
if (Test-Path -LiteralPath $envPath) {
    $content = [IO.File]::ReadAllText($envPath)
} else {
    $content = [IO.File]::ReadAllText((Join-Path $projectRoot '.env.example'))
}
foreach ($key in @('POSTGRES_PASSWORD', 'JARVIS_DB_PASSWORD', 'N8N_DB_PASSWORD', 'N8N_ENCRYPTION_KEY', 'N8N_RUNNERS_AUTH_TOKEN', 'JARVIS_API_TOKEN', 'JARVIS_OWNER_TOKEN')) {
    if ($content -match "(?m)^$key=.+$") { continue }
    $bytes = New-Object byte[] 32
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    $secret = ([BitConverter]::ToString($bytes)).Replace('-', '').ToLowerInvariant()
    if ($content -match "(?m)^$key=\r?$") {
        $content = [regex]::Replace($content, "(?m)^$key=\r?$", "$key=$secret")
    } else {
        $content = $content.TrimEnd() + "`n$key=$secret`n"
    }
}
[IO.File]::WriteAllText($envPath, $content, [Text.UTF8Encoding]::new($false))
Write-Output 'Local .env ready; existing non-empty secrets preserved.'
