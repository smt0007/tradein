# =============================================================================
# scripts/deploy_autostart.ps1
# Deploy the PTM runner + dashboard so they start automatically at logon and
# survive reboots.
#
# Default mode installs hidden VBS launchers in the current user's Startup
# folder (no admin required, most reliable on this machine).
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File scripts\deploy_autostart.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\deploy_autostart.ps1 -Start
#   powershell -ExecutionPolicy Bypass -File scripts\deploy_autostart.ps1 -Uninstall
#   powershell -ExecutionPolicy Bypass -File scripts\deploy_autostart.ps1 -ScheduledTasks [-Start]
# =============================================================================

param(
    [switch]$Start,
    [switch]$Uninstall,
    [switch]$ScheduledTasks
)

$ErrorActionPreference = 'Stop'

$Root       = 'C:\PTM'
$RunnerPs   = Join-Path $Root 'scripts\service_runner.ps1'
$DashPs     = Join-Path $Root 'scripts\service_dashboard.ps1'
$Startup    = [Environment]::GetFolderPath('Startup')
$PowerShell = (Get-Command powershell.exe).Source

$RunnerTask = 'PTM Runner'
$DashTask   = 'PTM Dashboard'

function Remove-TaskRegistration {
    foreach ($name in @($RunnerTask, $DashTask)) {
        try { Stop-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue } catch {}
        try { Unregister-ScheduledTask -TaskName $name -Confirm:$false -ErrorAction SilentlyContinue } catch {}
    }
}

function Remove-StartupShortcuts {
    foreach ($f in @('PTM Runner.vbs', 'PTM Dashboard.vbs')) {
        $p = Join-Path $Startup $f
        if (Test-Path $p) { Remove-Item $p -Force }
    }
}

if ($Uninstall) {
    Remove-TaskRegistration
    Remove-StartupShortcuts
    Write-Host 'PTM autostart removed (scheduled tasks and Startup shortcuts).'
    return
}

function Install-StartupShortcut {
    param([string]$Name, [string]$Description, [string]$Script)
    $vbsPath = Join-Path $Startup "$Name.vbs"
    $vbs = @"
' $Description
Set sh = CreateObject("WScript.Shell")
sh.Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""$Script""", 0, False
"@
    Set-Content -Path $vbsPath -Value $vbs -Encoding ASCII
    return $vbsPath
}

function Register-PtmTask {
    param([string]$Name, [string]$Script, [string]$Description)
    $arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$Script`""
    $action = New-ScheduledTaskAction -Execute $PowerShell -Argument $arguments -WorkingDirectory $Root
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
    $settings = New-ScheduledTaskSettingsSet `
        -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries `
        -StartWhenAvailable `
        -RestartCount 999 `
        -RestartInterval (New-TimeSpan -Minutes 1) `
        -MultipleInstances IgnoreNew `
        -ExecutionTimeLimit ([TimeSpan]::Zero)
    $principal = New-ScheduledTaskPrincipal `
        -UserId "$env:USERDOMAIN\$env:USERNAME" `
        -LogonType Interactive `
        -RunLevel Limited
    Register-ScheduledTask -TaskName $Name -Action $action -Trigger $trigger `
        -Settings $settings -Principal $principal -Description $Description -Force | Out-Null
}

$mode = ''
if ($ScheduledTasks) {
    try {
        Register-PtmTask -Name $RunnerTask -Script $RunnerPs -Description 'PTM GBPUSD H1 demo runner (auto-restart)'
        Register-PtmTask -Name $DashTask   -Script $DashPs   -Description 'PTM live Streamlit dashboard (auto-restart)'
        Remove-StartupShortcuts
        $mode = 'scheduled-tasks'
        Write-Host "Registered scheduled tasks: '$RunnerTask', '$DashTask'."
    } catch {
        Write-Warning "Scheduled task registration failed: $($_.Exception.Message)"
        Write-Host 'Falling back to Startup folder launchers.'
        $ScheduledTasks = $false
    }
}

if (-not $ScheduledTasks) {
    # Startup-folder mode is the default and the fallback.
    Remove-TaskRegistration
    Install-StartupShortcut -Name 'PTM Runner' `
        -Description 'PTM live runner' -Script $RunnerPs | Out-Null
    Install-StartupShortcut -Name 'PTM Dashboard' `
        -Description 'PTM live dashboard' -Script $DashPs | Out-Null
    $mode = 'startup-folder'
    Write-Host "Installed Startup launchers in: $Startup"
}

if ($Start) {
    if ($mode -eq 'scheduled-tasks') {
        Start-ScheduledTask -TaskName $RunnerTask
        Start-ScheduledTask -TaskName $DashTask
        Write-Host "Started tasks: '$RunnerTask', '$DashTask'."
    } else {
        Start-Process wscript.exe -ArgumentList ('"' + (Join-Path $Startup 'PTM Runner.vbs') + '"')
        Start-Process wscript.exe -ArgumentList ('"' + (Join-Path $Startup 'PTM Dashboard.vbs') + '"')
        Write-Host 'Started services via Startup launchers.'
    }
}

Write-Host "DEPLOY_MODE=$mode"
