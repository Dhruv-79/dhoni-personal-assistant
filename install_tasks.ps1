# Runs elevated: registers (if needed), starts, and verifies DHONI tasks.
$out = "D:\dhoni-data\logs\install_run.txt"
"=== DHONI elevated install $(Get-Date -Format s) ===" | Out-File $out

# Stop any previous instances (fresh code deploy)
Stop-ScheduledTask "DhoniGateway" -ErrorAction SilentlyContinue
Stop-ScheduledTask "DhoniWatchdog" -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match "DHONI" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep 2
"stopped previous instances" | Out-File $out -Append

$Python = "C:\Users\dell\AppData\Local\Python\pythoncore-3.12-64\python.exe"
$Chrome  = "C:\Program Files\Google\Chrome\Application\chrome.exe"
$LogDir  = "D:\dhoni-data\logs"

# --- Gateway task (direct python action; cmd /c quote rules mangle redirects) ---
$gAction = New-ScheduledTaskAction -Execute $Python -Argument "`"D:\DHONI\gateway\api.py`""
$sysPrincipal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero)
$gTrig = New-ScheduledTaskTrigger -AtStartup
Register-ScheduledTask -TaskName "DhoniGateway" -Action $gAction -Trigger $gTrig -Principal $sysPrincipal -Settings $settings -Force -ErrorAction Continue | Out-Null
"registered DhoniGateway" | Out-File $out -Append

# --- Watchdog task (direct python action) ---
$wAction = New-ScheduledTaskAction -Execute $Python -Argument "`"D:\DHONI\scheduler\watchdog.py`""
Register-ScheduledTask -TaskName "DhoniWatchdog" -Action $wAction -Trigger $gTrig -Principal $sysPrincipal -Settings $settings -Force -ErrorAction Continue | Out-Null
"registered DhoniWatchdog" | Out-File $out -Append

# --- Dashboard task (logon; ?v= busts any stale cached page) ---
$dAction = New-ScheduledTaskAction -Execute $Chrome -Argument "--app=http://127.0.0.1:8000/dashboard/?v=3 --start-fullscreen"
$userTrig = New-ScheduledTaskTrigger -AtLogOn
Register-ScheduledTask -TaskName "DhoniDashboard" -Action $dAction -Trigger $userTrig -Force -ErrorAction Continue | Out-Null
"registered DhoniDashboard" | Out-File $out -Append

# --- Start now ---
Start-ScheduledTask "DhoniWatchdog" -ErrorAction Continue
"started watchdog" | Out-File $out -Append
Start-ScheduledTask "DhoniGateway" -ErrorAction Continue
"started gateway" | Out-File $out -Append

Start-Sleep -Seconds 10

$gi = Get-ScheduledTaskInfo -TaskName "DhoniGateway"
$wi = Get-ScheduledTaskInfo -TaskName "DhoniWatchdog"
"gw: lastresult=$($gi.LastTaskResult) state=$((Get-ScheduledTask -TaskName DhoniGateway).State)" | Out-File $out -Append
"wd: lastresult=$($wi.LastTaskResult) state=$((Get-ScheduledTask -TaskName DhoniWatchdog).State)" | Out-File $out -Append
$procs = Get-Process python -ErrorAction SilentlyContinue | ForEach-Object { "$($_.Id) $($_.Path)" }
"python procs:" | Out-File $out -Append
$procs | Out-File $out -Append
"=== done ===" | Out-File $out -Append
