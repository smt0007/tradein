# =============================================================================
# deploy/deploy_to_server.ps1
# One-command deploy from Windows: package, upload, and run the bootstrap on
# the server over SSH.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File C:\PTM\deploy\deploy_to_server.ps1 `
#       -ServerIp 203.0.113.10 -KeyPath C:\keys\oracle.key
#
# You will be prompted on the server for the OANDA token, dashboard password,
# etc. (nothing secret is stored on your PC or in the tarball).
# =============================================================================

param(
    [Parameter(Mandatory = $true)][string]$ServerIp,
    [Parameter(Mandatory = $true)][string]$KeyPath,
    [string]$User = "ubuntu"
)

$ErrorActionPreference = 'Stop'

foreach ($cmd in @('scp', 'ssh')) {
    if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) {
        throw "OpenSSH '$cmd' not found. Install the Windows OpenSSH client."
    }
}
if (-not (Test-Path $KeyPath)) {
    throw "SSH key not found: $KeyPath"
}

$root = Split-Path $PSScriptRoot -Parent
$tarball = Join-Path $root 'ptm-cloud.tar.gz'

Write-Host "==> Building the upload bundle..."
& powershell -NoProfile -ExecutionPolicy Bypass `
    -File (Join-Path $PSScriptRoot 'package_for_cloud.ps1')
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $tarball)) {
    throw "Packaging failed."
}

Write-Host "==> Uploading to ${User}@${ServerIp} ..."
scp -i $KeyPath $tarball "${User}@${ServerIp}:/tmp/ptm-cloud.tar.gz"
if ($LASTEXITCODE -ne 0) { throw "scp failed." }

Write-Host "==> Unpacking and running the bootstrap (answer the prompts)..."
$remote = "sudo mkdir -p /opt/ptm && " +
          "sudo tar -xzf /tmp/ptm-cloud.tar.gz -C /opt/ptm && " +
          "sudo chown -R ${User}:${User} /opt/ptm && " +
          "sudo bash /opt/ptm/deploy/bootstrap.sh"

ssh -t -i $KeyPath "${User}@${ServerIp}" $remote
if ($LASTEXITCODE -ne 0) { throw "Remote setup failed (exit $LASTEXITCODE)." }

Write-Host ""
Write-Host "Done. Open https://<your-ip>.sslip.io once the certificate is issued."
