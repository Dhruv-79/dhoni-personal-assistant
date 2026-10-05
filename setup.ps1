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

    # 3. Dashboard: NO trigger - boot = orb only; opens on demand (orb click / voice / schtasks /run)
    $dAction = New-ScheduledTaskAction -Execute $Chrome `
        -Argument "--app=http://127.0.0.1:8000/dashboard/?v=4 --window-size=1240,760 --window-position=260,20"
    $userPrincipal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Highest
    Register-ScheduledTask -TaskName "DhoniDashboard" -Action $dAction -Force | Out-Null

    # 4. Orb widget: always-on-top top-left box with orb taskbar icon, at log on
    $oAction = New-ScheduledTaskAction -Execute $Python -Argument "`"D:\DHONI\gateway\orb_widget.py`""
    New-DhoniTask "DhoniOrb" "LogOn" $oAction $userPrincipal

    # 5. Capture: on-demand screenshots in the user session (gateway SYSTEM has no desktop)
    $cAction = New-ScheduledTaskAction -Execute $Python -Argument "`"D:\DHONI\gateway\capture_screen.py`""
    Register-ScheduledTask -TaskName "DhoniCapture" -Action $cAction -Force | Out-Null

    Write-Host "Installed: DhoniGateway, DhoniWatchdog (at startup), DhoniOrb (at log on), DhoniDashboard + DhoniCapture (on demand)."
    Write-Host "Run .\setup.ps1 start  to start them now without rebooting."
}
elseif ($Action -eq "start") {
    Start-ScheduledTask "DhoniWatchdog"
    Start-ScheduledTask "DhoniGateway"
    Start-ScheduledTask "DhoniDashboard" -ErrorAction SilentlyContinue
    Start-ScheduledTask "DhoniOrb" -ErrorAction SilentlyContinue
    Write-Host "Started DhoniGateway, DhoniWatchdog, DhoniDashboard, DhoniOrb."
}
elseif ($Action -eq "stop") {
    Stop-ScheduledTask "DhoniGateway" -ErrorAction SilentlyContinue
    Stop-ScheduledTask "DhoniWatchdog" -ErrorAction SilentlyContinue
    Stop-ScheduledTask "DhoniOrb" -ErrorAction SilentlyContinue
    Get-CimInstance Win32_Process -Filter "Name='chrome.exe'" | Where-Object { $_.CommandLine -match "app=http://127.0.0.1:8000" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Get-Process python -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "*pythoncore*" } | Stop-Process -Force -ErrorAction SilentlyContinue
    Write-Host "Stopped DHONI tasks, windows, and gateway process."
}
elseif ($Action -eq "uninstall") {
    Unregister-ScheduledTask "DhoniGateway" -Confirm:$false -ErrorAction SilentlyContinue
    Unregister-ScheduledTask "DhoniWatchdog" -Confirm:$false -ErrorAction SilentlyContinue
    Unregister-ScheduledTask "DhoniDashboard" -Confirm:$false -ErrorAction SilentlyContinue
    Unregister-ScheduledTask "DhoniOrb" -Confirm:$false -ErrorAction SilentlyContinue
    Unregister-ScheduledTask "DhoniCapture" -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "Removed all DHONI scheduled tasks."
}
else {
    Write-Host "Usage: .\setup.ps1 [install|start|stop|uninstall]"
}
