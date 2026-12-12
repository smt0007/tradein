# =============================================================================
# scripts/service_dashboard.ps1
# Persistent wrapper that keeps the Streamlit dashboard alive.
#
# Started automatically at logon from the Startup folder
# (PTM Dashboard.vbs) or manually. If Streamlit exits, it is restarted after
# 15 seconds. A lock file prevents duplicate instances.
# =============================================================================

$ErrorActionPreference = 'Continue'

$Root       = 'C:\PTM'
$Python     = Join-Path $Root 'venv\Scripts\python.exe'
$App        = Join-Path $Root 'dashboard\live_dashboard.py'
$LogDir     = Join-Path $Root 'logs'
$Log        = Join-Path $LogDir 'service_dashboard.log'
$ConsoleLog = Join-Path $LogDir 'service_dashboard_console.log'
$Lock       = Join-Path $LogDir 'service_dashboard.lock'

New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
Set-Location $Root
$env:PYTHONIOENCODING = 'utf-8'

function Write-SvcLog([string]$Message) {
    try {
        Add-Content -Path $Log -Encoding utf8 `
            -Value "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')  $Message"
    } catch {
        # If the log is briefly busy, don't let it stop the service.
    }
}

# --- single-instance guard --------------------------------------------------
$lockStream = $null
try {
    $lockStream = [System.IO.File]::Open(
        $Lock, [System.IO.FileMode]::OpenOrCreate,
        [System.IO.FileAccess]::Write, [System.IO.FileShare]::None
    )
} catch {
    Write-SvcLog 'Another dashboard service is already active; exiting.'
    exit 0
}

Write-SvcLog "Dashboard service starting (PID $PID)."

while ($true) {
    if (-not (Test-Path $Python)) {
        Write-SvcLog "Python not found at $Python; retrying in 60s."
        Start-Sleep -Seconds 60
        continue
    }

    Write-SvcLog 'Launching: python -m streamlit run dashboard\live_dashboard.py'
    try {
        & $Python -m streamlit run $App `
            --server.headless true `
            --server.port 8501 `
            --server.address localhost `
            --browser.gatherUsageStats false *>> $ConsoleLog
        $code = $LASTEXITCODE
    } catch {
        $code = "error: $($_.Exception.Message)"
    }
    Write-SvcLog "Streamlit exited ($code); restarting in 15s."
    Start-Sleep -Seconds 15
}
