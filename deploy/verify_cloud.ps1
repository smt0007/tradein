# =============================================================================
# deploy/verify_cloud.ps1
# Check the free GitHub + Streamlit deployment.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File C:\PTM\deploy\verify_cloud.ps1 `
#       -Repo <you>/<repo> [-StreamlitUrl https://<app>.streamlit.app]
#
# Run it after pushing, and again after the first workflow run.
# =============================================================================

param(
    [Parameter(Mandatory = $true)][string]$Repo,
    [string]$StreamlitUrl = ""
)

$ErrorActionPreference = 'Stop'

# Accept either "owner/repo" or a full GitHub URL.
if ($Repo -match '^https://github\.com/([^/]+/[^/]+?)(\.git)?/?$') {
    $Repo = $Matches[1]
}

$headers = @{ 'User-Agent' = 'ptm-verify' }

try {
    $info = Invoke-RestMethod -Uri "https://api.github.com/repos/$Repo" `
        -Headers $headers -TimeoutSec 20
} catch {
    throw "Cannot read repository '$Repo': $($_.Exception.Message)"
}

$default = $info.default_branch
$visibility = if ($info.private) {
    'PRIVATE (Streamlit free needs a public repo!)'
} else {
    'public (good)'
}

Write-Host "Repository : $($info.full_name)"
Write-Host "Visibility : $visibility"
Write-Host "Default    : $default"

function Get-HttpStatus([string]$Url) {
    try {
        $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 20
        return $response.StatusCode
    } catch {
        return $null
    }
}

$workflowUrl = "https://raw.githubusercontent.com/$Repo/$default/.github/workflows/trader.yml"
$workflowStatus = Get-HttpStatus $workflowUrl
if ($workflowStatus) {
    Write-Host "Workflow   : OK (HTTP $workflowStatus)"
} else {
    Write-Host "Workflow   : MISSING - push the project first"
}

$stateUrl = "https://raw.githubusercontent.com/$Repo/state/database/runtime.db"
try {
    $response = Invoke-WebRequest -Uri $stateUrl -UseBasicParsing -TimeoutSec 20
    $kb = [math]::Round($response.RawContentLength / 1KB, 1)
    Write-Host "State DB   : OK ($kb KB)"
} catch {
    Write-Host "State DB   : MISSING - run the workflow once to create the 'state' branch"
}

if ($StreamlitUrl) {
    try {
        $response = Invoke-WebRequest -Uri $StreamlitUrl -UseBasicParsing -TimeoutSec 25
        Write-Host "Dashboard  : OK (HTTP $($response.StatusCode))"
    } catch {
        Write-Host "Dashboard  : $($_.Exception.Message)"
    }
}

Write-Host ""
Write-Host "Repository secrets cannot be checked without your token."
Write-Host "If the workflow fails, open Actions -> PTM demo trader -> latest run."
