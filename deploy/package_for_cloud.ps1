# =============================================================================
# deploy/package_for_cloud.ps1
# Build a small tarball of the project for upload to the server.
#
# Usage (from Windows PowerShell):
#   powershell -ExecutionPolicy Bypass -File C:\PTM\deploy\package_for_cloud.ps1
#
# Excludes the virtualenv, caches, logs, local secrets and live runtime state.
# =============================================================================

param(
    [string]$Output = "C:\PTM\ptm-cloud.tar.gz"
)

$ErrorActionPreference = 'Stop'
$src = 'C:\PTM'

if (Test-Path $Output) {
    Remove-Item $Output -Force
}

Push-Location $src
try {
    tar -czf $Output `
        --exclude=venv `
        --exclude=.venv `
        --exclude=__pycache__ `
        --exclude='*/__pycache__' `
        --exclude='*.pyc' `
        --exclude=.git `
        --exclude=.claude `
        --exclude=logs `
        --exclude=state `
        --exclude=STOP `
        --exclude=.env `
        --exclude=deploy/.env `
        --exclude=database/runtime.db `
        --exclude=database/runtime.db-shm `
        --exclude=database/runtime.db-wal `
        --exclude=ptm-cloud.tar.gz `
        .
} finally {
    Pop-Location
}

$mb = [math]::Round((Get-Item $Output).Length / 1MB, 1)
Write-Host "Created $Output ($mb MB)"
Write-Host ""
Write-Host "Upload it with:"
Write-Host "  scp -i <your-key.pem> `"$Output`" ubuntu@<SERVER_IP>:/tmp/"
