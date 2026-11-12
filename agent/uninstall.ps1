# Go cai dat OGK-Agent hop phap: can quyen Administrator VA mat khau tai khoan phu huynh.
#   powershell -ExecutionPolicy Bypass -File "C:\Program Files\OGK-Agent\uninstall.ps1"
#Requires -RunAsAdministrator
param(
    [string]$Target = "$env:ProgramFiles\OGK-Agent",
    [switch]$Offline,   # may chu khong con hoat dong: go bang quyen Administrator, co ghi Windows Event Log
    [switch]$Purge      # xoa ca du lieu cuc bo trong ProgramData\OGK
)
$ErrorActionPreference = "Stop"
$args2 = @("-m", "ogk_agent", "uninstall")
if ($Offline) { $args2 += "--offline" }
if ($Purge)   { $args2 += "--purge" }
Push-Location $Target
try {
    & "$Target\.venv\Scripts\python.exe" @args2
} finally {
    Pop-Location
}
