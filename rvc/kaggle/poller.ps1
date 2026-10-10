$py    = "C:\Users\dell\AppData\Local\Python\pythoncore-3.12-64\python.exe"
$k     = "D:\dhoni-data\tts\rvc\kaggle"
$status= "$k\poll_status.txt"
$deadline = (Get-Date).AddHours(8)

function St($t) { "$(Get-Date -Format 'HH:mm:ss') $t" | Set-Content $status -Encoding UTF8 }

St "poller started, kernel=dhruvshah79/dhoni-rvc-train2"
while ((Get-Date) -lt $deadline) {
    Start-Sleep 600
    $raw = (& $py -m kaggle kernels status dhruvshah79/dhoni-rvc-train2 2>&1 | Out-String)
    $line = ($raw -split "`n" | Where-Object { $_ -match 'has status' } | Select-Object -First 1)
    if (-not $line) { $line = "status line not found: " + $raw.Substring(0, [Math]::Min(200, $raw.Length)) }
    St $line
    if ($line -match 'COMPLETE') {
        New-Item -ItemType Directory -Force -Path "$k\out" | Out-Null
        & $py -m kaggle kernels output dhruvshah79/dhoni-rvc-train2 -p "$k\out" -o -q 2>&1 | Out-Null
        if (Test-Path "$k\out\dhoni_rvc_model.zip") {
            Copy-Item "$k\out\dhoni_rvc_model.zip" "D:\dhoni-data\tts\rvc\weights\dhoni_rvc_model.zip" -Force
            St "COMPLETE + model downloaded to D:\dhoni-data\tts\rvc\weights\dhoni_rvc_model.zip"
        } else {
            St "COMPLETE but zip missing in output - check kernel log"
        }
        exit 0
    }
    if ($line -match 'ERROR|CANCELLED|NOCHANGE') {
        St "FAILED state: $line"
        exit 1
    }
}
St "poller timeout after 8h - check manually"
