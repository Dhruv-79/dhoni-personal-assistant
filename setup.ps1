param([string]$Action)

$ServiceName = "DhoniGateway"
$ScriptPath = "D:\DHONI\gateway\api.py"
$PythonPath = (Get-Command python).Source

if ($Action -eq "install") {
    Write-Host "Installing Dhoni Gateway & Watchdog services..."
    
    # Register Gateway Scheduled Task
    $ActionGateway = New-ScheduledTaskAction -Execute "$PythonPath" -Argument "$ScriptPath"
    $TriggerGateway = New-ScheduledTaskTrigger -AtStartup
    $Principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
    Register-ScheduledTask -TaskName "DhoniGatewayTask" -Action $ActionGateway -Trigger $TriggerGateway -Principal $Principal -Force
    
    # Register Watchdog Scheduled Task
    $WatchdogPath = "D:\DHONI\scheduler\watchdog.py"
    $ActionWatchdog = New-ScheduledTaskAction -Execute "$PythonPath" -Argument "$WatchdogPath"
    $TriggerWatchdog = New-ScheduledTaskTrigger -AtStartup
    Register-ScheduledTask -TaskName "DhoniWatchdogTask" -Action $ActionWatchdog -Trigger $TriggerWatchdog -Principal $Principal -Force
    
    Write-Host "DHONI services installed successfully for startup execution."
} elseif ($Action -eq "start") {
    Start-ScheduledTask -TaskName "DhoniGatewayTask" -ErrorAction SilentlyContinue
    Start-ScheduledTask -TaskName "DhoniWatchdogTask" -ErrorAction SilentlyContinue
    Write-Host "DHONI services started."
} elseif ($Action -eq "stop") {
    Stop-ScheduledTask -TaskName "DhoniGatewayTask" -ErrorAction SilentlyContinue
    Stop-ScheduledTask -TaskName "DhoniWatchdogTask" -ErrorAction SilentlyContinue
    Write-Host "DHONI services stopped."
} else {
    Write-Host "Usage: .\setup.ps1 [install|start|stop]"
}
