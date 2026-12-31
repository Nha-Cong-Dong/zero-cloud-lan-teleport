# Hướng dẫn nộp ZCL Teleport Android lên F-Droid, IzzyOnDroid & Obtainium

Thư mục này gom toàn bộ cấu hình phân phối Android miễn phí, mã nguồn mở và không phụ thuộc Google Play Services.

## 1. Điều kiện kỹ thuật đã đáp ứng sẵn trong mã nguồn

- Giấy phép `GPL-3.0-or-later`; toàn bộ thư viện Android (Jetpack, CameraX, ZXing Core, Coroutines, `kotlinx.serialization`, BouncyCastle) đều tương thích GPLv3, không dùng Firebase hay Google Play Services.
- Đã tắt `dependenciesInfo` (`includeInApk = false`, `includeInBundle = false`) trong `android/ui/build.gradle.kts` để tránh chèn khối chữ ký mã hóa của Google.
- Metadata Fastlane song ngữ `vi` / `en-US` nằm sẵn tại `android/fastlane/metadata/android/` (gồm `title.txt`, `short_description.txt`, `full_description.txt`, `images/icon.png` 512×512 và `changelogs/<versionCode>.txt`, được kiểm tự động ở `tests/packaging/test_version_parity.py`).

## 2. Kênh nhanh nhất: Obtainium (dùng được ngay)

Người dùng cài ứng dụng **Obtainium** trên Android có thể nhập trực tiếp tệp `packaging/fdroid/obtainium.json` (hoặc dán URL GitHub repo `https://github.com/Nha-Cong-Dong/zero-cloud-lan-teleport` kèm bộ lọc tag `android-v*`) để tự động nhận thông báo và cập nhật `.apk` 1 chạm mỗi khi có bản phát hành mới trên GitHub Releases.

## 3. Kênh trung gian nhanh (vài ngày): IzzyOnDroid

1. Truy cập <https://izzyondroid.org/contact/> để mở issue tracker chính thức của IzzyOnDroid trên **Codeberg** và tạo issue theo mẫu **Request for Inclusion** (repo cũ trên GitLab đã lưu trữ).
2. Điền thông tin:
   - **App ID:** `io.github.tungkernel.teleport`
   - **Source / Releases:** `https://github.com/Nha-Cong-Dong/zero-cloud-lan-teleport`
   - **Fastlane metadata:** nằm trong thư mục `android/fastlane/metadata/android/`
   - **APK pattern:** `zcl-teleport-android-*.apk` ở các release gắn tag `android-v*`
   - **Ghi chú:** Đã tắt `dependenciesInfo`, không có tracker, không phụ thuộc GMS.
3. IzzyOnDroid lấy thẳng `.apk` đã ký bởi tác giả từ GitHub Releases, nên người dùng có thể cài qua F-Droid client / Droid-ify ngay sau vài ngày duyệt.

## 4. Kênh chính thức: F-Droid (`fdroiddata`)

1. Fork repo <https://gitlab.com/fdroid/fdroiddata>.
2. Chép tệp `packaging/fdroid/io.github.tungkernel.teleport.yml` vào `metadata/io.github.tungkernel.teleport.yml` trong bản fork.
3. Chạy kiểm tra cục bộ bằng `fdroidserver`:
   ```bash
   fdroid readmeta
   fdroid lint io.github.tungkernel.teleport
   fdroid build -v -l io.github.tungkernel.teleport
   ```
4. (Khuyến nghị) Nếu muốn bật **Reproducible Build** để APK trên F-Droid giữ đúng chữ ký của tác giả (trùng GitHub Releases):
   - Bổ sung trường `Binaries: https://github.com/Nha-Cong-Dong/zero-cloud-lan-teleport/releases/download/android-v%v/zcl-teleport-android-%v.apk` và `AllowedAPKSigningKeys: <sha256-cert-của-keystore>` vào tệp `.yml`.
5. Mở Merge Request vào `fdroid/fdroiddata` với tiêu đề `New App: ZCL Teleport (io.github.tungkernel.teleport)`.
6. Nếu muốn thêm ảnh chụp màn hình trên trang F-Droid, chép ảnh màn hình điện thoại vào `android/fastlane/metadata/android/{vi,en-US}/images/phoneScreenshots/`.
