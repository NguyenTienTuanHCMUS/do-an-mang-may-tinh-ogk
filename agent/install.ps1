# Cai dat OGK-Agent tren may cua tre. Chay trong PowerShell "Run as administrator":
#   powershell -ExecutionPolicy Bypass -File agent\install.ps1
# (Thong bao viet khong dau de tranh loi ma hoa tren Windows PowerShell 5.1.)
#Requires -RunAsAdministrator
param(
    [string]$Server,   # vi du https://192.168.1.10:8443
    [string]$Code,     # ma ghep 8 ky tu tren dashboard
    [string]$Pin,      # dau van tay SHA-256 cua chung chi may chu
    [string]$Target = "$env:ProgramFiles\OGK-Agent"
)
$ErrorActionPreference = "Stop"

Write-Host "== OGK-Agent: cong cu dong hanh, khong phai phan mem theo doi len ==" -ForegroundColor Cyan
Write-Host "Chi cai tren may cua con ban va hay noi cho con biet. Bieu tuong la ban se luon hien o khay he thong."

# 1. Chep ma nguon vao Program Files (Users chi doc -> tre khong sua duoc ma nguon agent)
if ((Resolve-Path $PSScriptRoot).Path -ne $Target) {
    New-Item -ItemType Directory -Force $Target | Out-Null
    Copy-Item "$PSScriptRoot\*" $Target -Recurse -Force -Exclude ".venv", ".dev", "__pycache__"
}

# 2. Moi truong Python rieng. Python phai duoc cai "for all users" de tai khoan cua tre chay duoc Tray UI.
$py = Get-Command py -ErrorAction SilentlyContinue
$venv = Join-Path $Target ".venv"
if (-not (Test-Path "$venv\Scripts\python.exe")) {
    if ($py) { & py -3 -m venv $venv } else { & python -m venv $venv }
}
& "$venv\Scripts\python.exe" -m pip install --quiet --upgrade pip
& "$venv\Scripts\python.exe" -m pip install --quiet -r "$Target\requirements.txt"

# 3. Ghep doi voi tai khoan phu huynh (diem ghi nhan su dong y cua cha me)
if (-not $Server) { $Server = Read-Host "Dia chi may chu (vi du https://192.168.1.10:8443)" }
if (-not $Code)   { $Code   = Read-Host "Ma ghep 8 ky tu" }
if (-not $Pin)    { $Pin    = Read-Host "Dau van tay chung chi (SHA-256)" }

Push-Location $Target
try {
    & "$venv\Scripts\python.exe" -m ogk_agent install --prepare-only
    & "$venv\Scripts\python.exe" -m ogk_agent enroll --server $Server --code $Code --pin $Pin
    if ($LASTEXITCODE -ne 0) { throw "Ghep doi that bai" }
    # 4. Cai dich vu Windows (tu khoi dong) + Tray UI (tu chay khi dang nhap)
    & "$venv\Scripts\python.exe" -m ogk_agent install
    & "$venv\Scripts\python.exe" -m ogk_agent status
} finally {
    Pop-Location
}
Write-Host "Xong. Kiem tra: services.msc -> 'OGK Agent - Dong hanh cung con'." -ForegroundColor Green
