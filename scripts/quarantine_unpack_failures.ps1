# Move (or delete) corpus files that still fail ST Unpacker after a full_scan.
# Default: dry-run. Use -Execute to move. Use -Delete only if you really want files gone.
param(
    [string]$HardDriveRoot = "E:\Emulation\Atari_Hard_Drive",
    [string]$ScanJson = "D:\My Windows Files\Desktop\Code\UnPublished\GFA Decompiler\scratch_rt\full_scan.json",
    [string]$QuarantineRoot = "",
    [switch]$Execute,
    [switch]$Delete
)

if (-not $QuarantineRoot) {
    $QuarantineRoot = Join-Path $HardDriveRoot "PACKED\_unpack_failed"
}

if (-not (Test-Path -LiteralPath $ScanJson)) {
    Write-Error "Run full_scan.py first: $ScanJson"
    exit 1
}

$rows = Get-Content -LiteralPath $ScanJson -Raw | ConvertFrom-Json
$failed = $rows | Where-Object { $_.result -eq "failed" } | Sort-Object -Property path -Unique
Write-Host "Failed unpack paths: $($failed.Count) (unique rows in scan)"

$manifest = Join-Path $QuarantineRoot "MANIFEST.txt"
if (-not $Execute) {
    Write-Host "[dry-run] Would quarantine under: $QuarantineRoot"
    $failed | ForEach-Object { Write-Host "  $($_.path)  [$($_.fmt)] $($_.err)" }
    Write-Host "Re-run with -Execute to move files (and parent game tree if you pass -IncludeGameFolders later)."
    exit 0
}

New-Item -ItemType Directory -Force -Path $QuarantineRoot | Out-Null
$failed | ForEach-Object { "$($_.path)`t$($_.fmt)`t$($_.err)" } | Set-Content -Path $manifest

foreach ($rec in $failed) {
    $src = $rec.path
    if (-not (Test-Path -LiteralPath $src)) { continue }
    $rel = $src.Substring($HardDriveRoot.Length).TrimStart('\', '/')
    $dest = Join-Path $QuarantineRoot $rel
    $destDir = Split-Path -Parent $dest
    New-Item -ItemType Directory -Force -Path $destDir | Out-Null
    if ($Delete) {
        Remove-Item -LiteralPath $src -Force
        Write-Host "deleted $src"
    }
    else {
        Move-Item -LiteralPath $src -Destination $dest -Force
        Write-Host "moved -> $dest"
    }
}

Write-Host "Manifest: $manifest"