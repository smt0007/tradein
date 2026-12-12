# =============================================================================
# scripts/start_services.ps1
# Start the PTM runner + dashboard now, detached from this shell/app so they
# keep running even if the terminal or the app that launched them closes.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File scripts\start_services.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\start_services.ps1 -Restart
# =============================================================================

param([switch]$Restart)

$ErrorActionPreference = 'Stop'
$Root = 'C:\PTM'

if ($Restart) {
    & powershell.exe -NoProfile -ExecutionPolicy Bypass `
        -File (Join-Path $Root 'scripts\stop_services.ps1')
    Start-Sleep -Seconds 2
}

$PS = (Get-Command powershell.exe).Source

$targets = @(
    @{ Script = Join-Path $Root 'scripts\service_runner.ps1';    Name = 'runner' },
    @{ Script = Join-Path $Root 'scripts\service_dashboard.ps1'; Name = 'dashboard' }
)

foreach ($t in $targets) {
    $cmd = '"{0}" -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{1}"' -f $PS, $t.Script
    try {
        $res = Invoke-CimMethod -ClassName Win32_Process -MethodName Create `
            -Arguments @{ CommandLine = $cmd }
        if ($res.ReturnValue -eq 0) {
            Write-Host ("{0,-10} started (pid {1})" -f $t.Name, $res.ProcessId)
        } else {
            Write-Warning ("{0}: Win32_Process.Create returned {1}" -f $t.Name, $res.ReturnValue)
        }
    } catch {
        Write-Warning ("{0}: detached launch failed ({1}); using Start-Process" -f $t.Name, $_.Exception.Message)
        Start-Process -FilePath $PS -ArgumentList @(
            '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden',
            '-File', $t.Script
        ) -WindowStyle Hidden
    }
}

Write-Host 'Services launched. Run scripts\status_services.ps1 to verify.'
