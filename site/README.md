# Trang giới thiệu ZCL Teleport (`site/`)

Trang tĩnh giới thiệu và cổng tải cho [ZCL Teleport](https://github.com/Nha-Cong-Dong/zero-cloud-lan-teleport), quản lý chung trong cùng kho mã nguồn với bản máy tính (`src/`) và bản Android (`android/`).

## Cấu trúc thư mục

- `index.html`: toàn bộ giao diện, kiểu dáng, kịch bản đổi ngôn ngữ (`EN` / `VI`), đổi Sáng/Tối và tab xem 4 màn hình ứng dụng thực tế. Không framework, không bước build.
- `.nojekyll`: tắt xử lý Jekyll khi xuất bản lên GitHub Pages.
- `assets/logo.svg`: biểu tượng chính thức, đồng bộ từ `src/teleport/ui/logo.py`.
- `assets/screens/`: 8 ảnh chụp giao diện thật (4 bản tiếng Anh, 4 bản tiếng Việt), đồng bộ từ `docs/assets/`.

Trang không dùng cookie, không theo dõi và không tải font, ảnh hay kịch bản từ bất kỳ máy chủ bên thứ ba nào.

## Xem thử trên máy

```powershell
.\.venv\Scripts\python.exe -m http.server 8080 --bind 127.0.0.1 --directory site
```

Mở `http://127.0.0.1:8080/` trên trình duyệt (thêm `?lang=vi` hoặc `?lang=en` để kiểm tra từng ngôn ngữ).

## Đồng bộ tài nguyên khi cập nhật giao diện

Khi thay logo ở `src/teleport/ui/logo.py` hoặc cập nhật ảnh chụp màn hình mới trong `docs/assets/`, chép lại các tệp tương ứng vào `site/assets/logo.svg` và `site/assets/screens/` trong cùng PR để trang luôn khớp với phiên bản ứng dụng hiện hành.

## Xuất bản GitHub Pages

Workflow [.github/workflows/pages.yml](../.github/workflows/pages.yml) tự động đóng gói và xuất bản thư mục `site/` mỗi khi có thay đổi trên `main` (hoặc chạy tay bằng `workflow_dispatch`). Trên GitHub, chỉ cần bật một lần tại **Settings → Pages → Build and deployment → Source: GitHub Actions**.

Giấy phép: `GPL-3.0-or-later`, đồng nhất với toàn dự án.
