param([Parameter(Mandatory=$true)][string]$ProjectRoot)
$ErrorActionPreference = 'Stop'
try {
    $root = [System.IO.Path]::GetFullPath($ProjectRoot)
    $listener = Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $listener) { exit 0 }

    $proc = Get-CimInstance Win32_Process -Filter ("ProcessId=" + [int]$listener.OwningProcess)
    if (-not $proc) { Write-Host 'Could not identify port owner; leaving it untouched.'; exit 3 }

    $expectedExe = [System.IO.Path]::GetFullPath((Join-Path $root '.venv\Scripts\python.exe'))
    $actualExe = ''
    if ($proc.ExecutablePath) { $actualExe = [System.IO.Path]::GetFullPath([string]$proc.ExecutablePath) }
    $cmd = [string]$proc.CommandLine
    $isProjectBackend = ($proc.Name -match '^python(w)?\.exe$') -and
        ($actualExe -ieq $expectedExe) -and
        ($cmd -match '(^|[\\/ ])main\.py(\s|$)|backend\.ap_app') -and
        ($cmd -match '(^|[\\/ ])main\.py(\s|$)|backend\.ap_app')

    if ($isProjectBackend) {
        Stop-Process -Id $proc.ProcessId -Force
        Start-Sleep -Seconds 2
        exit 0
    }
    Write-Host 'Port 8765 belongs to a different application. It was not stopped.'
    exit 3
} catch {
    Write-Host $_.Exception.Message
    exit 4
}
