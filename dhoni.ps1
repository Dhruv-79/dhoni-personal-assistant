param([string]$Action = "status")

$GatewayUp = $false
try {
    $r = Invoke-WebRequest -Uri "http://127.0.0.1:8000/status" -UseBasicParsing -TimeoutSec 3
    $GatewayUp = ($r.StatusCode -eq 200)
} catch {}

$OllamaUp = $false
try {
    $r = Invoke-WebRequest -Uri "http://127.0.0.1:11434/api/tags" -UseBasicParsing -TimeoutSec 3
    $OllamaUp = ($r.StatusCode -eq 200)
} catch {}

$Hb = "D:\dhoni-data\logs\heartbeat.log"
$LastHb = "never"
if (Test-Path $Hb) {
    $line = Get-Content $Hb -Tail 1
    try { $LastHb = (ConvertFrom-Json $line).ts } catch { $LastHb = $line }
}

$Vault = Test-Path "D:\dhoni-data\vault"
$VaultNotes = 0
if ($Vault) { $VaultNotes = (Get-ChildItem "D:\dhoni-data\vault" -Recurse -Filter *.md -ErrorAction SilentlyContinue).Count }

$Tasks = @("DhoniGateway", "DhoniWatchdog", "DhoniDashboard", "DhoniOrb", "DhoniCapture") | ForEach-Object {
    $q = (& schtasks /query /tn $_ 2>&1 | Out-String)
    if ($LASTEXITCODE -eq 0) {
        if ($q -match "Ready") { "$_ : Ready" } elseif ($q -match "Running") { "$_ : Running" } else { "$_ : Registered" }
    } elseif ($q -match "Access is denied") {
        "$_ : Registered (system task, requires admin to query)"
    } else {
        "$_ : NOT REGISTERED"
    }
}

if ($Action -eq "status") {
    Write-Host "=== DHONI STATUS ==="
    Write-Host ("Gateway  : " + $(if ($GatewayUp) { "ONLINE" } else { "OFFLINE" }))
    Write-Host ("Ollama    : " + $(if ($OllamaUp) { "ONLINE" } else { "OFFLINE" }))
    Write-Host ("Vault     : " + $(if ($Vault) { "OK ($VaultNotes notes)" } else { "MISSING" }))
    Write-Host ("Last HB   : $LastHb")
    Write-Host "Tasks     :"
    $Tasks | ForEach-Object { Write-Host "  $_" }
}
elseif ($Action -eq "start") { Start-Process powershell -ArgumentList "-File D:\DHONI\setup.ps1 start" -Verb RunAs }
elseif ($Action -eq "stop")  { Start-Process powershell -ArgumentList "-File D:\DHONI\setup.ps1 stop" -Verb RunAs }
else { Write-Host "Usage: .\dhoni.ps1 [status|start|stop]" }
