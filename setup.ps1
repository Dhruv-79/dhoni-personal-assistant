param([string]$Action = "install")

$Python = "C:\Users\dell\AppData\Local\Python\pythoncore-3.12-64\python.exe"
$Chrome  = "C:\Program Files\Google\Chrome\Application\chrome.exe"
$LogDir  = "D:\dhoni-data\logs"
$GatewayScript = "D:\DHONI\gateway\api.py"
$WatchdogScript = "D:\DHONI\scheduler\watchdog.py"

New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

function New-DhoniTask($name, $trigger, $action, $principal) {
    $t = if ($trigger -eq "Startup") { New-ScheduledTaskTrigger -AtStartup } else { New-ScheduledTaskTrigger -AtLogOn }
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
        -StartWhenAvailable -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) `
        -ExecutionTimeLimit ([TimeSpan]::Zero)
    Register-ScheduledTask -TaskName $name -Action $action -Trigger $t -Principal $principal -Settings $settings -Force | Out-Null
}

if ($Action -eq "install") {
    # 1. Gateway: starts at boot BEFORE login, as SYSTEM (direct python; cmd /c quote rules break redirects)
    $gAction = New-ScheduledTaskAction -Execute $Python -Argument "`"$GatewayScript`""
    $sysPrincipal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
    New-DhoniTask "DhoniGateway" "Startup" $gAction $sysPrincipal

    # 2. Watchdog: starts at boot, every 5 min loop, as SYSTEM
    $wAction = New-ScheduledTaskAction -Execute $Python -Argument "`"$WatchdogScript`""
    New-DhoniTask "DhoniWatchdog" "Startup" $wAction $sysPrincipal

    # 3. Dashboard: opens full screen in Chrome app mode at log on
    $dAction = New-ScheduledTaskAction -Execute $Chrome `
        -Argument "--app=http://127.0.0.1:8000/dashboard/?v=3 --start-fullscreen"
    $userPrincipal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Highest
    New-DhoniTask "DhoniDashboard" "LogOn" $dAction $userPrincipal

    Write-Host "Installed: DhoniGateway, DhoniWatchdog (at startup), DhoniDashboard (at log on)."
    Write-Host "Run .\setup.ps1 start  to start them now without rebooting."
}
elseif ($Action -eq "start") {
    Start-ScheduledTask "DhoniWatchdog"
    Start-ScheduledTask "DhoniGateway"
    Write-Host "Started DhoniGateway and DhoniWatchdog."
}
elseif ($Action -eq "stop") {
    Stop-ScheduledTask "DhoniGateway" -ErrorAction SilentlyContinue
    Stop-ScheduledTask "DhoniWatchdog" -ErrorAction SilentlyContinue
    Get-Process python -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "*pythoncore*" } | Stop-Process -Force -ErrorAction SilentlyContinue
    Write-Host "Stopped DHONI tasks and gateway process."
}
elseif ($Action -eq "uninstall") {
    Unregister-ScheduledTask "DhoniGateway" -Confirm:$false -ErrorAction SilentlyContinue
    Unregister-ScheduledTask "DhoniWatchdog" -Confirm:$false -ErrorAction SilentlyContinue
    Unregister-ScheduledTask "DhoniDashboard" -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "Removed all DHONI scheduled tasks."
}
else {
    Write-Host "Usage: .\setup.ps1 [install|start|stop|uninstall]"
}
