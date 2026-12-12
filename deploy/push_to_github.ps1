# =============================================================================
# deploy/push_to_github.ps1
# Publish this project to a GitHub repository (used by the free GitHub Actions
# deployment).  The repo should be PUBLIC so Streamlit Community Cloud can run
# the dashboard for free.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File C:\PTM\deploy\push_to_github.ps1 `
#       -RepoUrl https://github.com/<you>/<repo>.git
#
# .env files are git-ignored and additionally blocked by this script.
# =============================================================================

param(
    [Parameter(Mandatory = $true)][string]$RepoUrl,
    [string]$Branch = "main"
)

$ErrorActionPreference = 'Stop'

# Accept either a full URL or a short "owner/repo" form.
if ($RepoUrl -notmatch '^(https?://|git@)') {
    if ($RepoUrl -match '^[^/]+/[^/]+$') {
        $RepoUrl = "https://github.com/$RepoUrl.git"
    } else {
        throw "RepoUrl must be https://github.com/<you>/<repo>.git or <you>/<repo>."
    }
}

$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

Write-Host "==> Initialising git in $root"
if (-not (Test-Path (Join-Path $root '.git'))) {
    git init -b $Branch 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) {
        git init | Out-Null
        git checkout -b $Branch
    }
}

Write-Host "==> Staging files"
git add -A

$tracked = git ls-files
$leaks = $tracked | Where-Object {
    $_ -match '(^|/)\.env$' -or $_ -match 'deploy/\.env$'
}
if ($leaks) {
    throw "Refusing to commit secret files:`n$($leaks -join "`n")"
}

if (-not $tracked) {
    throw "Nothing to commit."
}

Write-Host "==> Committing"
git -c user.name="PTM" -c user.email="ptm@users.noreply.github.com" `
    -c commit.gpgsign=false commit -m "PTM free cloud deployment" 2>$null

$remotes = git remote
if ($remotes -contains 'origin') {
    git remote set-url origin $RepoUrl
} else {
    git remote add origin $RepoUrl
}

Write-Host "==> Pushing to $RepoUrl ($Branch)"
git push -u origin $Branch
if ($LASTEXITCODE -ne 0) {
    Write-Warning "Push rejected. If the repo was created with a README, retrying with --force..."
    git push -u --force origin $Branch
}
if ($LASTEXITCODE -ne 0) {
    throw @"
Push failed. Common fixes:
  * Sign in once with Git Credential Manager:
        git credential-manager github login
  * Or when Git asks for a password, paste a GitHub Personal Access Token
    (classic, 'repo' scope) instead of your account password.
  * Make sure the repository exists and your account has write access.
"@
}

Write-Host ""
Write-Host "Done. Next:"
Write-Host "  1. Add repository secrets OANDA_ACCOUNT_ID and OANDA_API_TOKEN."
Write-Host "  2. Actions -> 'PTM demo trader' -> Run workflow (creates the state branch)."
Write-Host "  3. Deploy dashboard/live_dashboard.py on https://share.streamlit.io"
Write-Host "     See deploy/GITHUB_FREE.md for the exact settings."
