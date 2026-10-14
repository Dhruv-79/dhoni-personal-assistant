$ErrorActionPreference = "Stop"
$py   = "C:\Users\dell\AppData\Local\Python\pythoncore-3.12-64\python.exe"
$root = "D:\dhoni-data\tts\rvc\kaggle"
$tok  = "$env:USERPROFILE\.kaggle\access_token"

if (-not $env:KAGGLE_API_TOKEN -and -not (Test-Path $tok)) {
    Write-Host "TOKEN MISSING."
    Write-Host "1) Open https://www.kaggle.com/settings/api and click 'Generate New Token'"
    Write-Host "2) Save the token text (only the token, no extra text) to file: $tok"
    Write-Host "3) Re-run this script"
    exit 1
}

if (-not (Test-Path "$root\data\dataset-metadata.json")) {
    & $py -m kaggle datasets init -p "$root\data"
}
Write-Host "== dataset-metadata.json =="
$dmJson = Get-Content "$root\data\dataset-metadata.json" -Raw
Write-Host $dmJson
$dsId = ($dmJson | ConvertFrom-Json).id
if (-not $dsId) { Write-Host "dataset id missing - fix dataset-metadata.json"; exit 1 }
$user = ($dsId -split '/')[0]

Write-Host "== creating dataset (upload ~123 MB) =="
& $py -m kaggle datasets create -p "$root\data" -r zip
if ($LASTEXITCODE -ne 0) { Write-Host "dataset create failed (may already exist - continuing)" }

if (-not (Test-Path "$root\kernel-metadata.json")) {
    & $py -m kaggle kernels init -p "$root"
}
$m = Get-Content "$root\kernel-metadata.json" -Raw | ConvertFrom-Json
$m.id = "$user/dhoni-rvc-train"
$m.title = "dhoni-rvc-train"
$m.code_file = "train_kernel.py"
$m.language = "python"
$m.kernel_type = "script"
$m.dataset_sources = @($dsId)
foreach ($n in @("enable_gpu","is_gpu","gpu")) { if ($m.PSObject.Properties[$n]) { $m.$n = $true } }
foreach ($n in @("enable_internet","is_internet")) { if ($m.PSObject.Properties[$n]) { $m.$n = $true } }
$m | ConvertTo-Json -Depth 20 | Set-Content "$root\kernel-metadata.json" -Encoding UTF8
Write-Host "== kernel-metadata.json =="
Get-Content "$root\kernel-metadata.json"

Write-Host "== pushing kernel =="
& $py -m kaggle kernels push -p $root --accelerator GPU
if ($LASTEXITCODE -ne 0) { Write-Host "PUSH FAILED"; exit 1 }

Write-Host "PUSHED OK."
Write-Host "Status:  & `"$py`" -m kaggle kernels status $user/dhoni-rvc-train"
Write-Host "Output:  & `"$py`" -m kaggle kernels output $user/dhoni-rvc-train -p `"$root\out`""
