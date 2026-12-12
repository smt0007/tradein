# =============================================================================
# scripts/service_runner.ps1
# Persistent wrapper that keeps the PTM live runner alive.
#
# Started automatically at logon from the Startup folder (PTM Runner.vbs) or
# manually. If the Python process exits, it is restarted after 30 seconds.
# A lock file prevents duplicate instances.
# =============================================================================

$ErrorActionPreference = 'Continue'

$Root       = 'C:\PTM'
$Python     = Join-Path $Root 'venv\Scripts\python.exe'
$LogDir     = Join-Path $Root 'logs'
$Log        = Join-Path $LogDir 'service_runner.log'
$ConsoleLog = Join-Path $LogDir 'service_runner_console.log'
$Lock       = Join-Path $LogDir 'service_runner.lock'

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
    Write-SvcLog 'Another runner service is already active; exiting.'
    exit 0
}

Write-SvcLog "Runner service starting (PID $PID)."

while ($true) {
    if (-not (Test-Path $Python)) {
        Write-SvcLog "Python not found at $Python; retrying in 60s."
        Start-Sleep -Seconds 60
        continue
    }

    Write-SvcLog 'Launching: python -m live.runner --execute'
    try {
        & $Python -m live.runner --execute *>> $ConsoleLog
        $code = $LASTEXITCODE
    } catch {
        $code = "error: $($_.Exception.Message)"
    }
    Write-SvcLog "live.runner exited ($code); restarting in 30s."
    Start-Sleep -Seconds 30
}
