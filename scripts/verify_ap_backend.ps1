param(
    [Parameter(Mandatory=$true)][string]$ProjectRoot,
    [Parameter(Mandatory=$true)][string]$ExpectedBuild
)
$ErrorActionPreference = 'Stop'
try {
    $root = [System.IO.Path]::GetFullPath($ProjectRoot)
    $expectedFile = [System.IO.Path]::GetFullPath((Join-Path $root 'backend\ap_app.py'))
    $response = Invoke-RestMethod -Uri 'http://127.0.0.1:8765/api/system/build' -TimeoutSec 5
    $actualFile = [System.IO.Path]::GetFullPath([string]$response.backend_file)
    $expectedReviewHash = (Get-FileHash -Algorithm SHA256 (Join-Path $root 'backend\ap_review.py')).Hash.ToLowerInvariant()
    $expectedFrontendHash = (Get-FileHash -Algorithm SHA256 (Join-Path $root 'frontend\index.html')).Hash.ToLowerInvariant()
    $actualReviewHash = [string]$response.approval_source_sha256
    $actualFrontendHash = [string]$response.frontend_sha256
    $expectedChartHash = (Get-FileHash -Algorithm SHA256 (Join-Path $root 'backend\ap_repositories.py')).Hash.ToLowerInvariant()
    $actualChartHash = [string]$response.chart_source_sha256
    $listener = Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    $isMainEntry = $false
    if ($listener) {
        $proc = Get-CimInstance Win32_Process -Filter ("ProcessId=" + [int]$listener.OwningProcess)
        if ($proc -and $proc.CommandLine -match '(^|[\\/ ])main\.py(\s|$)' -and
            $proc.ExecutablePath -and
            ([System.IO.Path]::GetFullPath([string]$proc.ExecutablePath) -ieq [System.IO.Path]::GetFullPath((Join-Path $root '.venv\Scripts\python.exe')))) {
            $isMainEntry = $true
        }
    }
    if ($isMainEntry -and [string]$response.build -eq $ExpectedBuild -and
        $actualFile -ieq $expectedFile -and
        $actualReviewHash -eq $expectedReviewHash -and
        $actualFrontendHash -eq $expectedFrontendHash -and
        $actualChartHash -eq $expectedChartHash) {
        exit 0
    }
    exit 2
} catch {
    exit 2
}
