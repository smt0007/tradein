# =============================================================================
# scripts/stop_services.ps1
# Stop the PTM runner + dashboard services (tasks, wrappers, Python children).
# Does NOT remove the autostart registration — use deploy_autostart.ps1
# -Uninstall for that.
# =============================================================================

$ErrorActionPreference = 'SilentlyContinue'

Write-Host 'Stopping scheduled tasks...'
foreach ($name in @('PTM Runner', 'PTM Dashboard')) {
    Stop-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
}

Write-Host 'Stopping service wrappers...'
Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" |
    Where-Object { $_.CommandLine -like '*service_runner.ps1*' -or $_.CommandLine -like '*service_dashboard.ps1*' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }

Write-Host 'Stopping Python processes...'
Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
    Where-Object { $_.CommandLine -like '*live.runner*' -or $_.CommandLine -like '*streamlit*' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }

Start-Sleep -Seconds 2
Write-Host 'Done. (Autostart registration remains; it will start again at next logon.)'
