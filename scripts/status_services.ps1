# =============================================================================
# scripts/status_services.ps1
# Show whether the PTM runner + dashboard services are running.
# =============================================================================

$Root = 'C:\PTM'

Write-Host '=== Scheduled tasks ==='
foreach ($name in @('PTM Runner', 'PTM Dashboard')) {
    $t = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
    if ($t) {
        $info = $t | Get-ScheduledTaskInfo
        Write-Host ("{0,-14} state={1,-10} lastRun={2} lastResult={3}" -f `
            $name, $t.State, $info.LastRunTime, $info.LastTaskResult)
    } else {
        Write-Host ("{0,-14} not registered" -f $name)
    }
}

Write-Host ''
Write-Host '=== Startup-folder launchers ==='
$startup = [Environment]::GetFolderPath('Startup')
foreach ($f in @('PTM Runner.vbs', 'PTM Dashboard.vbs')) {
    $p = Join-Path $startup $f
    Write-Host ("{0,-20} {1}" -f $f, $(if (Test-Path $p) { 'present' } else { 'absent' }))
}

Write-Host ''
Write-Host '=== Processes ==='
$runner = Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
    Where-Object { $_.CommandLine -like '*live.runner*' }
$dash = Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
    Where-Object { $_.CommandLine -like '*streamlit*' }
Write-Host ("runner python : {0}" -f $(if ($runner) { ($runner.ProcessId -join ', ') } else { 'not running' }))
Write-Host ("dashboard     : {0}" -f $(if ($dash) { ($dash.ProcessId -join ', ') } else { 'not running' }))

Write-Host ''
Write-Host '=== Dashboard HTTP ==='
try {
    $r = Invoke-WebRequest -Uri 'http://localhost:8501' -UseBasicParsing -TimeoutSec 5
    Write-Host "HTTP $($r.StatusCode) OK"
} catch {
    Write-Host "unreachable: $($_.Exception.Message)"
}

Write-Host ''
Write-Host '=== Runner state ==='
try {
    @'
import sys; sys.path.insert(0, r"C:\PTM")
from live import state
print("mode      =", state.get_kv("runner_mode"))
print("heartbeat =", state.get_kv("runner_heartbeat"))
print("open      =", state.get_open_trade())
'@ | & (Join-Path $Root 'venv\Scripts\python.exe') -
} catch {
    Write-Host "could not read state: $($_.Exception.Message)"
}
