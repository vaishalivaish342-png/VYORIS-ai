# Instant rollback script — restores the exact original EvidenceGraph AI UI/UX.
$ErrorActionPreference = "Stop"
$src = Join-Path $PSScriptRoot "ui_backup_original\frontend"
$dst = Join-Path $PSScriptRoot "frontend"

if (-not (Test-Path $src)) {
    throw "Backup folder not found: $src"
}

Copy-Item -Recurse -Force "$src\*" "$dst\"
Write-Host "Original UI/UX restored successfully. Refresh http://127.0.0.1:5173 in your browser."
