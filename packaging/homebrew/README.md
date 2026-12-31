# Phân phối macOS qua Homebrew Tap (`tungkernel/homebrew-tap`)

Vì bản `.dmg` macOS hiện chưa qua Apple notarization (không có tài khoản Apple Developer), Homebrew Cask chính thức (`homebrew/homebrew-cask`) có thể từ chối ứng dụng chưa ký. Dùng **Homebrew Tap riêng** giúp người dùng macOS vẫn cài và cập nhật ZCL Teleport bằng một lệnh duy nhất.

## 1. Thiết lập Tap một lần duy nhất

1. Tạo repo công khai `tungkernel/homebrew-tap` trên GitHub.
2. Tạo thư mục `Casks/` và chép tệp `packaging/homebrew/zcl-teleport.rb` (hoặc bản mới nhất từ artifact `release-manifests-<version>`) vào `Casks/zcl-teleport.rb`.
3. Kiểm tra bằng Homebrew trên macOS:
   ```bash
   brew tap tungkernel/tap
   brew audit --cask tungkernel/tap/zcl-teleport
   brew install --cask --no-quarantine tungkernel/tap/zcl-teleport
   ```

## 2. Tự động cập nhật khi phát hành

Workflow `.github/workflows/release.yml` tự động đẩy `Casks/zcl-teleport.rb` mới vào Tap mỗi khi phát hành tag `v*` chính thức. Để bật:
- Vào **Settings → Secrets and variables → Actions** của repo này:
  - **Secret:** `HOMEBREW_TAP_TOKEN` (PAT có quyền `contents: write` vào `tungkernel/homebrew-tap`).
  - **Variable (tùy chọn):** `HOMEBREW_TAP_REPO` (mặc định `tungkernel/homebrew-tap`).
