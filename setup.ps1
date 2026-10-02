param([string]$Action)

$ServiceName = "DhoniWatchdog"
$ScriptPath = "D:\DHONI\scheduler\watchdog.py"
$PythonPath = (Get-Command python).Source

if ($Action -eq "install") {
    Write-Host "Installing Dhoni Watchdog service..."
    # Using Scheduled Task for persistence without external tools like NSSM
    $ActionObj = New-ScheduledTaskAction -Execute "$PythonPath" -Argument "$ScriptPath"
    $Trigger = New-ScheduledTaskTrigger -AtStartup
    $Principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
    Register-ScheduledTask -TaskName "DhoniWatchdogTask" -Action $ActionObj -Trigger $Trigger -Principal $Principal -Force
    Write-Host "Watchdog scheduled task installed successfully."
} else {
    Write-Host "Usage: .\setup.ps1 install"
}
