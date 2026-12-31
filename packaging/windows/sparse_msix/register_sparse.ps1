<#
.SYNOPSIS
    Đăng ký hoặc gỡ Sparse MSIX Package cho bản cài Inno Setup của ZCL Teleport trên Windows 11.
.DESCRIPTION
    Yêu cầu Windows 11 (build >= 22000) và gói .msix đã ký (hoặc Developer Mode cho thử nghiệm).
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$InstallDir,
    [string]$MsixPath,
    [switch]$Unregister
)

$ErrorActionPreference = "Stop"

if ($Unregister) {
    $pkg = Get-AppxPackage -Name "tungkernel.ZCLTeleport.Sparse" -ErrorAction SilentlyContinue
    if ($pkg) {
        Remove-AppxPackage -Package $pkg.PackageFullName
    }
    exit 0
}

$build = [System.Environment]::OSVersion.Version.Build
if ($build -lt 22000) {
    Write-Output "Bỏ qua: Sparse Package chỉ áp dụng trên Windows 11 (build >= 22000)."
    exit 0
}

if (-not $MsixPath) {
    $MsixPath = Join-Path $InstallDir "ZCLTeleport.Sparse.msix"
}
if (-not (Test-Path $MsixPath)) {
    Write-Warning "Không thấy tệp $MsixPath; giữ lối tắt Send to dự phòng."
    exit 0
}

Add-AppxPackage -Path $MsixPath -ExternalLocation $InstallDir
