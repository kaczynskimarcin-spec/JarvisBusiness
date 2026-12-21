[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$envPath = Join-Path $projectRoot '.env'
if (-not (Test-Path -LiteralPath $envPath)) { throw 'Run scripts/init-env.ps1 first.' }
$secureKey = Read-Host 'OpenAI project API key (hidden; never paste it into chat)' -AsSecureString
$keyPointer = [IntPtr]::Zero
try {
    $keyPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureKey)
    $apiKey = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($keyPointer)
    if ($apiKey.Length -lt 20 -or $apiKey -match '\s') { throw 'Invalid key format.' }
    # Restrict only this project's secret file before storing the credential.
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent().User
    $fileAcl = New-Object Security.AccessControl.FileSecurity
    $fileAcl.SetOwner($identity)
    $fileAcl.SetAccessRuleProtection($true, $false)
    foreach ($sid in @($identity, [Security.Principal.SecurityIdentifier]::new('S-1-5-18'), [Security.Principal.SecurityIdentifier]::new('S-1-5-32-544'))) {
        $fileAcl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new($sid, 'FullControl', 'Allow'))
    }
    Set-Acl -LiteralPath $envPath -AclObject $fileAcl
    $content = [IO.File]::ReadAllText($envPath)
    $content = [regex]::Replace($content, '(?m)^JARVIS_OPENAI_API_KEY=.*\r?\n?', '')
    $content = $content.TrimEnd() + "`nJARVIS_OPENAI_API_KEY=$apiKey`n"
    [IO.File]::WriteAllText($envPath, $content, [Text.UTF8Encoding]::new($false))
    Write-Output 'Key stored locally. Paid execution remains disabled; no API request was made.'
} finally {
    if ($keyPointer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($keyPointer) }
    $apiKey = $null
    $content = $null
    $secureKey.Dispose()
}
