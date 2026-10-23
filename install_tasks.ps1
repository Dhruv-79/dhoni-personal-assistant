# Runs elevated: registers (if needed), starts, and verifies DHONI tasks.
$out = "D:\dhoni-data\logs\install_run.txt"
"=== DHONI elevated install $(Get-Date -Format s) ===" | Out-File $out

# Stop any previous instances (fresh code deploy)
Stop-ScheduledTask "DhoniGateway" -ErrorAction SilentlyContinue
Stop-ScheduledTask "DhoniWatchdog" -ErrorAction SilentlyContinue
Stop-ScheduledTask "DhoniOrb" -ErrorAction SilentlyContinue
Stop-ScheduledTask "DhoniSticky" -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process -Filter "Name='python.exe' or Name='pythonw.exe'" | Where-Object { $_.CommandLine -match "DHONI" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
# close old dashboard/orb app windows (only DHONI app windows - never user's Chrome tabs)
Get-CimInstance Win32_Process -Filter "Name='chrome.exe'" | Where-Object { $_.CommandLine -match "app=http://127.0.0.1:8000" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep 2
"stopped previous instances" | Out-File $out -Append

$Python = "C:\Users\dell\AppData\Local\Python\pythoncore-3.12-64\python.exe"
$Pythonw = "C:\Users\dell\AppData\Local\Python\pythoncore-3.12-64\pythonw.exe"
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

# --- Dashboard task (NO trigger: boot = orb only; opens on demand via orb click / voice / schtasks /run) ---
$dAction = New-ScheduledTaskAction -Execute $Chrome -Argument "--app=http://127.0.0.1:8000/dashboard/?v=5 --window-size=1240,760 --window-position=260,20"
Register-ScheduledTask -TaskName "DhoniDashboard" -Action $dAction -Force -ErrorAction Continue | Out-Null
"registered DhoniDashboard (on demand, no logon trigger)" | Out-File $out -Append

# --- Logon trigger (user tasks below start at logon; dashboard deliberately excluded) ---
$userTrig = New-ScheduledTaskTrigger -AtLogOn

# --- Orb task (logon; pythonw = no console ever; PySide6 orb_window + watchdog fallback) ---
$oSettings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -RestartCount 99 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero)
$oAction = New-ScheduledTaskAction -Execute $Pythonw -Argument "`"D:\DHONI\gateway\orb_window.py`""
Register-ScheduledTask -TaskName "DhoniOrb" -Action $oAction -Trigger $userTrig -Settings $oSettings -Force -ErrorAction Continue | Out-Null
"registered DhoniOrb" | Out-File $out -Append

# --- Speak player task (logon; pythonw; plays queued Kokoro wavs in the user session) ---
$sAction = New-ScheduledTaskAction -Execute $Pythonw -Argument "`"D:\DHONI\gateway\speak_player.py`""
Register-ScheduledTask -TaskName "DhoniSpeak" -Action $sAction -Trigger $userTrig -Settings $oSettings -Force -ErrorAction Continue | Out-Null
"registered DhoniSpeak" | Out-File $out -Append

# --- Hotword listener task (logon; pythonw; vosk wake "DHONI, you there" -> /listen -> /chat) ---
$lAction = New-ScheduledTaskAction -Execute $Pythonw -Argument "`"D:\DHONI\gateway\listen_daemon.py`""
Register-ScheduledTask -TaskName "DhoniListen" -Action $lAction -Trigger $userTrig -Settings $oSettings -Force -ErrorAction Continue | Out-Null
"registered DhoniListen" | Out-File $out -Append

# --- Sticky notes task (logon; pythonw; Personal/Professional mini-windows) ---
$stAction = New-ScheduledTaskAction -Execute $Pythonw -Argument "`"D:\DHONI\gateway\sticky_window.py`""
Register-ScheduledTask -TaskName "DhoniSticky" -Action $stAction -Trigger $userTrig -Settings $oSettings -Force -ErrorAction Continue | Out-Null
"registered DhoniSticky" | Out-File $out -Append

# --- B2 digest (daily 09:30, SYSTEM; SILENT: file + notes only; StartWhenAvailable catches sleep) ---
$digAction = New-ScheduledTaskAction -Execute $Pythonw -Argument "`"D:\DHONI\gateway\run_digest.py`""
$digTrig = New-ScheduledTaskTrigger -Daily -At "09:30"
Register-ScheduledTask -TaskName "DhoniDigest" -Action $digAction -Trigger $digTrig -Principal $sysPrincipal -Settings $settings -Force -ErrorAction Continue | Out-Null
"registered DhoniDigest" | Out-File $out -Append

# --- B2 boot catch-up (startup, SYSTEM; runs the same runner - no-op unless 09:30 was missed) ---
Register-ScheduledTask -TaskName "DhoniCatchup" -Action $digAction -Trigger $gTrig -Principal $sysPrincipal -Settings $settings -Force -ErrorAction Continue | Out-Null
"registered DhoniCatchup" | Out-File $out -Append

# --- B2 hourly trickle (SYSTEM; new mail -> sticky notes, silent, deduped) ---
$trAction = New-ScheduledTaskAction -Execute $Pythonw -Argument "`"D:\DHONI\gateway\run_trickle.py`""
$trTrig = New-ScheduledTaskTrigger -Daily -At "00:05"
# hourly repetition via the CIM pattern (New-ScheduledTaskRepetition does not exist)
$trTrig.Repetition.Interval = "PT1H"
$trTrig.Repetition.Duration = "P1D"
Register-ScheduledTask -TaskName "DhoniTrickle" -Action $trAction -Trigger $trTrig -Principal $sysPrincipal -Settings $settings -Force -ErrorAction Continue | Out-Null
"registered DhoniTrickle" | Out-File $out -Append

# --- Capture task (on-demand, no trigger; runs in the user session for screenshots) ---
$cAction = New-ScheduledTaskAction -Execute $Python -Argument "`"D:\DHONI\gateway\capture_screen.py`""
Register-ScheduledTask -TaskName "DhoniCapture" -Action $cAction -Force -ErrorAction Continue | Out-Null
"registered DhoniCapture" | Out-File $out -Append

# --- Action task (on-demand, no trigger; user session so launched UI is visible) ---
$aAction = New-ScheduledTaskAction -Execute $Python -Argument "`"D:\DHONI\gateway\run_action.py`""
Register-ScheduledTask -TaskName "DhoniAction" -Action $aAction -Force -ErrorAction Continue | Out-Null
"registered DhoniAction" | Out-File $out -Append

# --- Start now (dashboard intentionally NOT started: opens on demand only) ---
Start-ScheduledTask "DhoniWatchdog" -ErrorAction Continue
"started watchdog" | Out-File $out -Append
Start-ScheduledTask "DhoniGateway" -ErrorAction Continue
"started gateway" | Out-File $out -Append
Start-ScheduledTask "DhoniOrb" -ErrorAction SilentlyContinue
Start-ScheduledTask "DhoniSpeak" -ErrorAction SilentlyContinue
Start-ScheduledTask "DhoniListen" -ErrorAction SilentlyContinue
Start-ScheduledTask "DhoniSticky" -ErrorAction SilentlyContinue

Start-Sleep -Seconds 10

$gi = Get-ScheduledTaskInfo -TaskName "DhoniGateway"
$wi = Get-ScheduledTaskInfo -TaskName "DhoniWatchdog"
"gw: lastresult=$($gi.LastTaskResult) state=$((Get-ScheduledTask -TaskName DhoniGateway).State)" | Out-File $out -Append
"wd: lastresult=$($wi.LastTaskResult) state=$((Get-ScheduledTask -TaskName DhoniWatchdog).State)" | Out-File $out -Append
# truthful per-task check (a failed Register-ScheduledTask above must not go unnoticed)
foreach ($t in @("DhoniGateway","DhoniWatchdog","DhoniDashboard","DhoniOrb","DhoniSpeak","DhoniListen","DhoniCapture","DhoniAction","DhoniSticky","DhoniDigest","DhoniCatchup","DhoniTrickle")) {
    $st = try { (Get-ScheduledTask -TaskName $t -ErrorAction Stop).State.ToString() } catch { "MISSING" }
    "task $t = $st" | Out-File $out -Append
}
$procs = Get-Process python -ErrorAction SilentlyContinue | ForEach-Object { "$($_.Id) $($_.Path)" }
"python procs:" | Out-File $out -Append
$procs | Out-File $out -Append
"=== done ===" | Out-File $out -Append
