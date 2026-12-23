param(
    [Parameter(Mandatory=$true)][string]$Source,
    [Parameter(Mandatory=$true)][string]$BackupFolder,
    [Parameter(Mandatory=$true)][string]$ZipPath
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem

$sourceRoot = [IO.Path]::GetFullPath($Source).TrimEnd('\')
$backupRoot = [IO.Path]::GetFullPath($BackupFolder).TrimEnd('\')
$zipFull = [IO.Path]::GetFullPath($ZipPath)
$allFiles = [IO.Directory]::GetFiles($sourceRoot, '*', [IO.SearchOption]::AllDirectories)
$eligible = New-Object 'System.Collections.Generic.List[string]'
foreach ($f in $allFiles) {
    $full = [IO.Path]::GetFullPath($f)
    $leaf = [IO.Path]::GetFileName($full)
    # Office creates transient owner/lock files such as "~$invoice.xlsx".
    # These are not invoice documents and may disappear during enumeration.
    if ($leaf.StartsWith('~$')) { continue }
    # LibreOffice lock metadata is also transient, not source content.
    if ($leaf.StartsWith('.~lock.')) { continue }
    if ([IO.Path]::GetExtension($full) -ieq '.zip') { continue }
    if ($full.StartsWith($backupRoot + '\', [StringComparison]::OrdinalIgnoreCase)) { continue }
    if ($full -ieq $zipFull) { continue }
    $eligible.Add($full)
}
if ($eligible.Count -eq 0) { throw 'No eligible project files found.' }

Write-Host ("Files to compress: " + $eligible.Count)
$zip = $null
$count = 0
$failed = $null
$retryDelays = @(250,500,1000,1500,2000,2000,2000,2000)
try {
    $zip = [IO.Compression.ZipFile]::Open($zipFull, [IO.Compression.ZipArchiveMode]::Create)
    foreach ($file in $eligible) {
        $relative = $file.Substring($sourceRoot.Length).TrimStart('\')
        $lastError = $null
        $copied = $false
        for ($attempt=0; $attempt -le $retryDelays.Count; $attempt++) {
            $entryStream = $null
            $inputStream = $null
            try {
                # Open with read sharing so ordinary preview/scanner readers do not
                # prevent backup. Do not bypass a process that denies read sharing.
                $before = Get-Item -LiteralPath $file
                $inputStream = [IO.File]::Open(
                    $file,
                    [IO.FileMode]::Open,
                    [IO.FileAccess]::Read,
                    ([IO.FileShare]::ReadWrite -bor [IO.FileShare]::Delete)
                )
                $entry = $zip.CreateEntry($relative, [IO.Compression.CompressionLevel]::Optimal)
                $entryStream = $entry.Open()
                $inputStream.CopyTo($entryStream)
                $entryStream.Dispose(); $entryStream = $null
                $inputStream.Dispose(); $inputStream = $null
                $after = Get-Item -LiteralPath $file
                if ($before.Length -ne $after.Length -or $before.LastWriteTimeUtc -ne $after.LastWriteTimeUtc) {
                    throw [IO.IOException]::new("File changed while being backed up.")
                }
                $copied = $true
                break
            } catch {
                $lastError = $_.Exception
                if ($null -ne $entryStream) { $entryStream.Dispose(); $entryStream = $null }
                if ($null -ne $inputStream) { $inputStream.Dispose(); $inputStream = $null }
                # Remove any partial entry before retrying this same file.
                if ($null -ne $entry) {
                    try { $zip.Entries.Remove($entry) } catch {}
                    $entry = $null
                }
                if ($attempt -lt $retryDelays.Count) { Start-Sleep -Milliseconds $retryDelays[$attempt] }
            }
        }
        if (-not $copied) {
            $failed = $file
            throw ("BACKUP FAILED: Could not read a stable copy of '$file' after retries. " +
                   "Close the program using this file (Excel, CSV preview or Explorer Preview pane) and retry. " +
                   "No incomplete ZIP will be kept. Last error: " + $lastError.Message)
        }
        $count++
        if (($count -band 127) -eq 0 -or $count -eq $eligible.Count) {
            Write-Host ("Compressed " + $count + " of " + $eligible.Count + " files...")
        }
    }
    $zip.Dispose(); $zip = $null
    $check = [IO.Compression.ZipFile]::OpenRead($zipFull)
    try {
        if ($check.Entries.Count -ne $count) {
            throw ("ZIP verification failed. Expected " + $count + " entries; found " + $check.Entries.Count)
        }
        foreach ($entry in $check.Entries) {
            $stream = $entry.Open()
            try { $buffer = New-Object byte[] 65536; while ($stream.Read($buffer,0,$buffer.Length) -gt 0) {} }
            finally { $stream.Dispose() }
        }
    } finally { $check.Dispose() }
    Write-Host ""
    Write-Host ("VERIFIED: " + $count + " files in ZIP archive.") -ForegroundColor Green
    Write-Host ("Archive size: " + [Math]::Round((Get-Item -LiteralPath $zipFull).Length / 1MB, 2) + " MB")
    exit 0
} catch {
    if ($null -ne $zip) { $zip.Dispose(); $zip = $null }
    if (Test-Path -LiteralPath $zipFull) { Remove-Item -LiteralPath $zipFull -Force -ErrorAction SilentlyContinue }
    Write-Host ""
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
}
