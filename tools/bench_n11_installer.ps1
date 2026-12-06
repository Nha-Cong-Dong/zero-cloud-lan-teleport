<#
.SYNOPSIS
    Đo đạc và xác minh bộ cài Windows ZCL Teleport cho tiêu chí mvp N11 (`docs/technical/benchmark.md` §8).

.DESCRIPTION
    Thực hiện cài đặt im lặng, kiểm tra:
    - Cỡ tệp bộ cài, tổng dung lượng sau cài và số tệp.
    - Trạng thái `Need to restart Windows?` trong nhật ký cài/gỡ.
    - Hai rule tường lửa mạng Private (`Teleport (TCP-In)`, `Teleport (UDP-In)`) ở chế độ `/ALLUSERS`.
    - Gỡ sạch toàn bộ thư mục cài, khóa `Uninstall\{A82B1EF5-F24A-4DA0-841B-09F4E2F6D4C1}_is1`, lối tắt và rule tường lửa.

.EXAMPLE
    .\tools\bench_n11_installer.ps1 -InstallerPath .\installer\teleport-setup-1.9.0-x64.exe -Mode CURRENTUSER
    .\tools\bench_n11_installer.ps1 -InstallerPath .\installer\teleport-setup-1.9.0-x64.exe -Mode ALLUSERS
#>

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$InstallerPath,

    [ValidateSet("ALLUSERS", "CURRENTUSER")]
    [string]$Mode = "ALLUSERS",

    [string]$InstallDir = "",
    [string]$OutJson = ""
)

$ErrorActionPreference = "Stop"

$AppId = "{A82B1EF5-F24A-4DA0-841B-09F4E2F6D4C1}"
$RuleNames = @("Teleport (TCP-In)", "Teleport (UDP-In)")

function Test-FirewallRulesPresent {
    param([string[]]$Names)
    $found = @{}
    foreach ($name in $Names) {
        $rule = Get-NetFirewallRule -DisplayName $name -ErrorAction SilentlyContinue
        $found[$name] = ($null -ne $rule)
    }
    return $found
}

if (-not (Test-Path $InstallerPath)) {
    throw "Không tìm thấy tệp bộ cài: $InstallerPath"
}

$resolvedInstaller = (Resolve-Path $InstallerPath).Path
$installerItem = Get-Item $resolvedInstaller
$workRoot = Join-Path $env:TEMP ("tp_n11_" + [DateTime]::UtcNow.ToString("yyyyMMdd_HHmmss"))
New-Item -ItemType Directory -Path $workRoot -Force | Out-Null

if (-not $InstallDir) {
    $InstallDir = Join-Path $workRoot "app"
}
$installLog = Join-Path $workRoot "install.log"
$uninstallLog = Join-Path $workRoot "uninstall.log"

$modeFlag = if ($Mode -eq "ALLUSERS") { "/ALLUSERS" } else { "/CURRENTUSER" }
$installArgs = @(
    "/VERYSILENT",
    "/SUPPRESSMSGBOXES",
    $modeFlag,
    "/NORESTART",
    "/DIR=`"$InstallDir`"",
    "/LOG=`"$installLog`""
)

Write-Host "[*] Bắt đầu cài đặt ($Mode): $resolvedInstaller"
$swInstall = [System.Diagnostics.Stopwatch]::StartNew()
$procInstall = Start-Process -FilePath $resolvedInstaller -ArgumentList $installArgs -Wait -PassThru
$swInstall.Stop()
if ($procInstall.ExitCode -ne 0) {
    throw "Cài đặt thất bại với mã thoát $($procInstall.ExitCode). Xem $installLog"
}

$files = Get-ChildItem -Path $InstallDir -Recurse -File
$installedBytes = ($files | Measure-Object -Property Length -Sum).Sum
$installedCount = $files.Count
$rulesAfterInstall = Test-FirewallRulesPresent -Names $RuleNames

$uninstExe = Join-Path $InstallDir "unins000.exe"
if (-not (Test-Path $uninstExe)) {
    throw "Không tìm thấy unins000.exe trong $InstallDir"
}

$uninstallKeyPaths = @(
    "HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\${AppId}_is1",
    "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\${AppId}_is1"
)
$regFoundAfterInstall = ($uninstallKeyPaths | Where-Object { Test-Path $_ }).Count -gt 0

Write-Host "[*] Bắt đầu gỡ cài đặt từ $uninstExe..."
$uninstallArgs = @("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/LOG=`"$uninstallLog`"")
$swUninstall = [System.Diagnostics.Stopwatch]::StartNew()
$procUninstall = Start-Process -FilePath $uninstExe -ArgumentList $uninstallArgs -Wait -PassThru
$swUninstall.Stop()
if ($procUninstall.ExitCode -ne 0) {
    throw "Gỡ cài đặt thất bại với mã thoát $($procUninstall.ExitCode). Xem $uninstallLog"
}

# Inno đợi hoàn tất dọn tiến trình unins000
for ($i = 0; $i -lt 30; $i++) {
    if (-not (Test-Path $InstallDir)) { break }
    Start-Sleep -Milliseconds 200
}

$dirRemoved = -not (Test-Path $InstallDir)
$regRemoved = ($uninstallKeyPaths | Where-Object { Test-Path $_ }).Count -eq 0
$rulesAfterUninstall = Test-FirewallRulesPresent -Names $RuleNames

$installRestart = Select-String -Path $installLog -Pattern "Need to restart Windows\?" -SimpleMatch:$false | Select-Object -Last 1
$uninstallRestart = Select-String -Path $uninstallLog -Pattern "Need to restart Windows\?" -SimpleMatch:$false | Select-Object -Last 1
$removedAll = Select-String -Path $uninstallLog -Pattern "Removed all\?" -SimpleMatch:$false | Select-Object -Last 1

$report = [ordered]@{
    timestamp_utc           = [DateTime]::UtcNow.ToString("o")
    os                      = (Get-CimInstance Win32_OperatingSystem).Caption
    mode                    = $Mode
    installer_path          = $resolvedInstaller
    installer_bytes         = [int64]$installerItem.Length
    install_duration_s      = [Math]::Round($swInstall.Elapsed.TotalSeconds, 3)
    uninstall_duration_s    = [Math]::Round($swUninstall.Elapsed.TotalSeconds, 3)
    installed_bytes         = [int64]$installedBytes
    installed_files         = [int]$installedCount
    uninstall_key_created   = $regFoundAfterInstall
    uninstall_key_removed   = $regRemoved
    install_dir_removed     = $dirRemoved
    firewall_after_install  = $rulesAfterInstall
    firewall_after_uninstall = $rulesAfterUninstall
    install_restart_line    = if ($installRestart) { $installRestart.Line.Trim() } else { "" }
    uninstall_restart_line  = if ($uninstallRestart) { $uninstallRestart.Line.Trim() } else { "" }
    uninstall_removed_line  = if ($removedAll) { $removedAll.Line.Trim() } else { "" }
    install_log             = $installLog
    uninstall_log           = $uninstallLog
}

$jsonText = $report | ConvertTo-Json -Depth 4
Write-Host $jsonText

if ($OutJson) {
    $parent = Split-Path -Parent $OutJson
    if ($parent) { New-Item -ItemType Directory -Path $parent -Force | Out-Null }
    Set-Content -Path $OutJson -Value $jsonText -Encoding UTF8
}
