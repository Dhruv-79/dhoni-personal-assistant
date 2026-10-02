Stop-ScheduledTask "DhoniGateway" -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match "DHONI" -and $_.CommandLine -notmatch "watchdog" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep 2
Start-ScheduledTask "DhoniGateway"
Start-Sleep 8
$out = "D:\dhoni-data\logs\restart_gw.txt"
$ok = $false
foreach ($i in 1..15) {
    try { $r = Invoke-WebRequest "http://127.0.0.1:8000/status" -TimeoutSec 2 -UseBasicParsing; $ok = $true; break } catch { Start-Sleep 1 }
}
"gateway up: $ok at $(Get-Date -Format s)" | Out-File $out
$gw = (Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match "gateway\\api.py" })
"gateway procs: $($gw.Count)" | Out-File $out -Append
$body = @{prompt = "What is today's date?"} | ConvertTo-Json
try {
    $c = Invoke-WebRequest "http://127.0.0.1:8000/chat" -Method Post -Body $body -ContentType "application/json" -TimeoutSec 60 -UseBasicParsing
    "chat: " + $c.Content | Out-File $out -Append
} catch { "chat FAIL: $_" | Out-File $out -Append }
"done" | Out-File $out -Append
