# Đóng gói Flatpak & Nộp Flathub cho ZCL Teleport

Thư mục này chứa manifest chuẩn Flatpak cho ứng dụng Linux (`io.github.nhacongdong.teleport`), giúp người dùng Ubuntu, Fedora, Linux Mint, Arch, SteamOS cài đặt một chạm trực tiếp từ GNOME Software / Discover mà không cần tải thủ công AppImage.

## 1. Dựng và chạy thử cục bộ trên Linux

Yêu cầu: `flatpak`, `flatpak-builder`, và runtime `org.freedesktop.Platform//24.08` + `org.freedesktop.Sdk//24.08`.

```bash
flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
flatpak install -y flathub org.freedesktop.Platform//24.08 org.freedesktop.Sdk//24.08

flatpak-builder --force-clean --user --install-deps-from=flathub --install \
  build/flatpak packaging/flatpak/io.github.nhacongdong.teleport.yml

flatpak run io.github.nhacongdong.teleport
```

Kiểm định AppStream và chuẩn Flathub trước khi nộp:

```bash
appstreamcli validate --pedantic packaging/linux/io.github.nhacongdong.teleport.metainfo.xml
flatpak run --command=flatpak-builder-lint org.flatpak.Builder manifest packaging/flatpak/io.github.nhacongdong.teleport.yml
```

## 2. Quy trình nộp lần đầu lên Flathub (`flathub/flathub`)

Flathub cấm truy cập mạng trong quá trình build (`--share=network` trong `build-args`). Khi mở PR vào nhánh `new-pr` của `flathub/flathub`:

1. Sinh tệp `python3-deps.yaml` chứa URL + SHA-256 của toàn bộ wheel từ `packaging/pyinstaller/constraints.txt` bằng `req2flatpak` hoặc `flatpak-pip-generator`:
   ```bash
   pip install req2flatpak
   req2flatpak --requirements-file packaging/pyinstaller/constraints.txt \
     --target-platforms 312-x86_64 312-aarch64 \
     --outfile python3-deps.yaml
   ```
2. Trong bản sao manifest nộp lên Flathub:
   - Bỏ `build-args: [--share=network]`.
   - Thêm `- python3-deps.yaml` vào mục `modules:` trước module `zcl-teleport`, và đổi `pip install` thành `--no-index --find-links=file://${PWD}`.
   - Đổi `sources:` từ `type: dir` sang `type: git` trỏ đúng `url: https://github.com/Nha-Cong-Dong/zero-cloud-lan-teleport.git`, `tag: v<phiên-bản>`, `commit: <sha40>`.
3. Mở PR vào `flathub/flathub` nhánh `new-pr` với tiêu đề `Add io.github.nhacongdong.teleport`.
4. Sau khi duyệt, Flathub tạo repo riêng `flathub/io.github.nhacongdong.teleport` và tự động dựng bản cập nhật mỗi khi có tag phát hành mới (`flathub-external-data-checker`).
