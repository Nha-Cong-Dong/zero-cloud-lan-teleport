# Phân phối Windows qua Winget (`microsoft/winget-pkgs`)

ZCL Teleport ưu tiên hai kênh cài đặt 1 chạm trên Windows:
1. **Microsoft Store** (`9P97Z0HJFV1W`, gói MSIX do Microsoft ký sẵn — **không bị SmartScreen cảnh báo**).
2. **Winget** (`winget install NhaCongDong.ZCLTeleport` — dùng cho máy doanh nghiệp/người dùng quen dòng lệnh).

## 1. Nộp lần đầu vào `microsoft/winget-pkgs`

1. Tải 3 tệp `.yaml` mới nhất từ artifact `release-manifests-<version>` của workflow `release.yml` (hoặc sinh từ `SHA256SUMS.txt` bằng `python packaging/release/release.py update-manifests v<version> --checksums SHA256SUMS.txt --out manifests`).
2. Kiểm tra cú pháp bằng Winget CLI trên Windows:
   ```powershell
   winget validate --manifest manifests\winget
   ```
3. Fork <https://github.com/microsoft/winget-pkgs>, chép 3 tệp vào `manifests/n/NhaCongDong/ZCLTeleport/<version>/`, và mở Pull Request vào nhánh `master` của `microsoft/winget-pkgs`.

## 2. Tự động hóa cho các bản phát hành sau

Workflow `.github/workflows/release.yml` đã tích hợp sẵn bước tự mở PR lên `microsoft/winget-pkgs` sau khi phát hành bản chính thức. Để kích hoạt:
- Vào **Settings → Secrets and variables → Actions** của repo này:
  - **Secret:** `WINGET_TOKEN` (GitHub PAT có quyền `public_repo` của tài khoản giữ bản fork `winget-pkgs`).
  - **Variable:** `WINGET_FORK_REPO` = `<tài-khoản>/winget-pkgs` (ví dụ `tungkernel/winget-pkgs`).
