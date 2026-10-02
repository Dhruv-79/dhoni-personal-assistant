$out = "D:\dhoni-data\logs\probe3.txt"
"probe start $(Get-Date -Format s)" | Out-File $out
$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -StartWhenAvailable

# A: SYSTEM + cmd
Register-ScheduledTask -TaskName "DhoniProbeA" -Action (New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c echo A-ran>> D:\dhoni-data\logs\probeA.log") -Principal (New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest) -Settings $s -Force | Out-Null
Start-ScheduledTask DhoniProbeA; Start-Sleep 4
"A: result=$((Get-ScheduledTaskInfo DhoniProbeA).LastTaskResult)" | Out-File $out -Append

# B: SYSTEM + powershell
Register-ScheduledTask -TaskName "DhoniProbeB" -Action (New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -Command `"B-ran | Out-File D:\dhoni-data\logs\probeB.txt`"") -Principal (New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest) -Settings $s -Force | Out-Null
Start-ScheduledTask DhoniProbeB; Start-Sleep 5
"B: result=$((Get-ScheduledTaskInfo DhoniProbeB).LastTaskResult)" | Out-File $out -Append

# C: user dell, S4U
Register-ScheduledTask -TaskName "DhoniProbeC" -Action (New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c echo C-ran>> D:\dhoni-data\logs\probeC.log") -Principal (New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType S4U -RunLevel Highest) -Settings $s -Force -ErrorAction Continue | Out-Null
Start-ScheduledTask DhoniProbeC -ErrorAction Continue; Start-Sleep 4
"C: result=$((Get-ScheduledTaskInfo DhoniProbeC).LastTaskResult)" | Out-File $out -Append

# D: python via SYSTEM, full path
Register-ScheduledTask -TaskName "DhoniProbeD" -Action (New-ScheduledTaskAction -Execute "C:\Users\dell\AppData\Local\Python\pythoncore-3.12-64\python.exe" -Argument "-c `"open(r'D:\dhoni-data\logs\probeD.txt','w').write('D-ran')`"") -Principal (New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest) -Settings $s -Force | Out-Null
Start-ScheduledTask DhoniProbeD; Start-Sleep 5
"D: result=$((Get-ScheduledTaskInfo DhoniProbeD).LastTaskResult)" | Out-File $out -Append

Unregister-ScheduledTask DhoniProbeA -Confirm:$false -ErrorAction SilentlyContinue
Unregister-ScheduledTask DhoniProbeB -Confirm:$false -ErrorAction SilentlyContinue
Unregister-ScheduledTask DhoniProbeC -Confirm:$false -ErrorAction SilentlyContinue
Unregister-ScheduledTask DhoniProbeD -Confirm:$false -ErrorAction SilentlyContinue
"done" | Out-File $out -Append
