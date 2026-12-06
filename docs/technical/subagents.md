# Cấu Trúc Thư Mục & Đội Ngũ Subagents

> [!NOTE]
> Chỉ kích hoạt đầy đủ quy trình 6 bước bên dưới khi thay đổi lớn chạm giao thức trên dây, bảo mật hoặc ranh giới kiến trúc. Với các đầu việc vừa và nhỏ, xử lý trực tiếp trong phiên chính (hoặc tối đa 1 subagent `research` chạy model nhẹ) để tránh nhân bản chi phí Cache Read.

---

## 1. Cấu Trúc Mã Nguồn & Thư Mục

Ngoài các tệp cấu hình ẩn (`.gitignore`, `.gitattributes`), gốc kho mã nguồn chỉ giữ `README.md`, `LICENSE`, `pyproject.toml` và `GEMINI.md`; mọi tài liệu Markdown khác nằm trong `docs/`:

```text
teleport/
├── .agents/                      # Cấu hình đội ngũ 14 trợ lý AI (4 chuyên gia miền + 10 quy trình)
├── .github/workflows/            # CI đa nền tảng & phát hành (ci.yml, build-cli/gui/linux/macos, release.yml)
├── src/teleport/                 # Toàn bộ mã nguồn ứng dụng Python 3.12+
│   ├── paths.py, lock.py, atomic.py  # Tiện ích dùng chung (mọi tầng trừ core được dùng)
│   ├── core/                     # Giao thức thuần túy, máy trạng thái, QR, MerkleStream (sans-IO)
│   ├── trust/                    # Quản lý danh tính, chứng chỉ máy và kho thiết bị tin cậy
│   ├── net/                      # Kết nối mạng nội bộ, mTLS, mDNS và máy chủ Web Guest HTTP
│   ├── app/                      # Điều phối nghiệp vụ, lưu trữ, IPC nội bộ, tường lửa, Web Guest
│   ├── ui/                       # Giao diện đồ họa PySide6 / Qt
│   └── cli.py, __main__.py       # Giao diện dòng lệnh (`teleport` / `python -m teleport`)
├── docs/                         # Toàn bộ tài liệu dự án
│   ├── README.md                 # Bản đồ tra cứu tài liệu & bảng thuật ngữ
│   ├── product/                  # Tài liệu sản phẩm, định hướng & lộ trình
│   │   ├── y_tuong.md
│   │   ├── mvp.md
│   │   ├── ke_hoach.md
│   │   ├── hieu_du_an.md
│   │   ├── huong_dan_su_dung.md
│   │   └── README.vi.md          # Bản tiếng Việt của README.md (README.md ở gốc là bản tiếng Anh mặc định)
│   ├── technical/                # Đặc tả kỹ thuật & đo đạc
│   │   ├── architecture.md
│   │   ├── protocol.md
│   │   ├── benchmark.md
│   │   └── subagents.md
│   ├── community/                # Quy chuẩn đóng góp & chính sách
│   │   ├── CONTRIBUTING.md
│   │   ├── SECURITY.md
│   │   ├── SPONSORS.md
│   │   └── CHANGELOG.md
│   └── assets/                   # Hình ảnh giao diện thực tế và tài nguyên
├── packaging/                    # Đóng gói, đa ngôn ngữ & ký mã
│   ├── pyinstaller/              # Cấu hình đóng gói độc lập --onedir và kiểm giấy phép
│   ├── inno/                     # Script bộ cài Windows (teleport.iss), bản dịch & giấy phép
│   ├── linux/                    # Kịch bản đóng gói AppImage và tệp desktop/metainfo
│   ├── macos/                    # Kịch bản đóng gói .dmg và Info.plist.in
│   ├── release/                  # Công cụ kiểm tra phát hành (release.py)
│   ├── signing/                  # Cấu hình và hướng dẫn ký mã SignPath Foundation
│   └── i18n/                     # Công cụ cập nhật/biên dịch bản dịch (.ts/.qm): update.py
├── tools/                        # Kịch bản đo đạc hiệu năng & mô phỏng (bench_d2_smb.py, bench_d4_disk.py, bench_d5_d6_d7_sim.py)
├── tests/                        # Hệ thống kiểm thử tự động theo từng tầng (pytest + hypothesis)
├── pyproject.toml                # Cấu hình dự án, ruff, mypy và pytest
├── LICENSE                       # Giấy phép bản quyền GPL-3.0-or-later
├── README.md                     # Trang giới thiệu chính của repository
└── GEMINI.md                     # Quy chuẩn phát triển cốt lõi & bẫy kỹ thuật
```

---

## 2. Đội Ngũ Subagents & Quy Trình Phối Hợp

Toàn bộ 14 trợ lý AI chuyên biệt được khai báo trong `.agents/` (YAML frontmatter yêu cầu bọc `description` bằng dấu ngoặc kép `"..."` nếu có chuỗi `": "`). Đây là nguồn tham chiếu duy nhất cho đội ngũ subagents và quy trình điều phối.

### 2.1. Nhóm Chuyên Gia Miền (Domain Specialists)

| Agent | Chuyên trách | Phạm vi file / chỉnh sửa |
|---|---|---|
| **`lan-protocol-specialist`** | Giao thức truyền dữ liệu trực tiếp, khám phá nội bộ, mã hóa mTLS, `AdmissionGate`, `MerkleStream`, mã QR và máy chủ Web Guest HTTP | `src/teleport/core/`, `trust/`, `net/` |
| **`desktop-ui-designer`** | Kiến trúc & giao diện PySide6 / Qt, icon SVG nét đơn giản, chủ đề sáng/tối, đa ngôn ngữ (`F11`), trợ năng (`N12`), cầu nối `NodeHost` | `src/teleport/ui/` |
| **`packaging-engineer`** | Đóng gói PyInstaller (`--onedir`), Inno Setup Windows, Linux AppImage, macOS `.dmg`, workflow CI/CD, ký mã SignPath và kiểm giấy phép | `packaging/`, `.github/workflows/`, `pyproject.toml` |
| **`qa-tester`** | Chiến lược kiểm thử tự động `pytest` + `hypothesis`, bảo vệ ranh giới kiến trúc, kịch bản phục hồi truyền tiếp và đối chiếu bộ đo `tools/` | `tests/`, `tools/` |

### 2.2. Nhóm Quy Trình Kỹ Thuật (Pipeline Agents)

| Agent | Vai trò | Phạm vi sửa file |
|---|---|---|
| **`truong-nhom`** | Lập kế hoạch thiết kế, chia việc, đặt tiêu chí hoàn thành; cuối cùng thẩm định bằng chứng và ra phán quyết ĐẠT / CHƯA ĐẠT | Không sửa file |
| **`hoi-lai`** | Phản biện kế hoạch trước khi viết mã: đối chiếu code thật, tìm điểm mơ hồ, mâu thuẫn kiến trúc/giao thức và rủi ro bảo mật | Không sửa file |
| **`lap-trinh`** | Triển khai tác vụ đã chốt trong `src/teleport/` (kèm cập nhật `protocol.md`, `architecture.md`), chạy `ruff` + `mypy` + `pytest` | `src/teleport/`, `docs/technical/` |
| **`viet-test`** | Viết kiểm thử trong `tests/` bám sát đặc tả và tiêu chí chấp nhận (chạy song song với lập trình); tìm ca biên còn thiếu | Chỉ `tests/` |
| **`soat-code`** | Soát `git diff` theo mức độ nghiêm trọng: tính đúng đắn, an toàn đầu vào, phân tầng, giao thức, test và đồng bộ tài liệu | Không sửa file |
| **`tan-cong`** | Viết và chạy kịch bản tấn công thật trên `127.0.0.1` (cổng node, Web Guest HTTP, IPC nội bộ) trong thư mục tạm `scratch/` để tái hiện lỗi | Chỉ thư mục tạm `scratch/` |
| **`do-dac`** | Đo hiệu năng `mvp N1`–`N12` và kịch bản mô phỏng (`tools/`), ghi số liệu thực tế vào [benchmark.md](benchmark.md) | Chỉ `benchmark.md`, `docs/README.md` (khi mới tạo) & `scratch/` |
| **`soat-tai-lieu`** | Soát toàn bộ `docs/`, `README.md`, `GEMINI.md`, `.agents/` theo luật "mỗi sự thật một chỗ", liên kết sống và quy tắc diễn đạt | Không sửa file |
| **`giao-dien`** | Lập trình tầng `ui` (PySide6/Qt), đa ngôn ngữ (`F11`) và trợ năng (`N12`), cập nhật `.ts`/`.qm` và hàng tầng `ui` trong `architecture.md` | `src/teleport/ui/`, `tests/ui/`, phần `ui` trong `architecture.md` |
| **`dong-goi`** | Xây dựng bộ cài đa nền tảng, workflow phát hành, cấu hình ký mã và kiểm tra giấy phép phụ thuộc | `packaging/`, `.github/workflows/`, `pyproject.toml` (khi được giao) |

### 2.3. Quy Trình Phối Hợp 6 Bước

Các subagent không tự gọi chéo nhau mà do phiên chính điều phối theo trình tự sau cho mọi tính năng hoặc thay đổi đáng kể:
1. **`truong-nhom`** lập kế hoạch: xác định mục tiêu (`F...`/`N...`), quyết định thiết kế từng tầng, bảng phân công và tiêu chí hoàn thành đo được.
2. **`hoi-lai`** phản biện kế hoạch (bắt buộc khi chạm giao thức trên dây, bảo mật hoặc hành vi người dùng thấy) để chốt câu hỏi chặn với người dùng thành một đặc tả thống nhất.
3. **`lap-trinh`** (hoặc **`giao-dien`** cho tầng `ui`, có thể tham chiếu **`lan-protocol-specialist`** / **`desktop-ui-designer`** theo miền) và **`viet-test`** triển khai song song từ đặc tả đã chốt.
4. **`soat-code`** soát thay đổi; chạy song song **`tan-cong`** (khi nhận dữ liệu từ máy khác, HTTP Web Guest hoặc IPC), **`do-dac`** (khi thay đổi ảnh hưởng ngưỡng `N1`–`N12`) và **`dong-goi`** (khi đổi bộ cài hoặc phụ thuộc). Lặp lại vòng sửa tới khi hết lỗi mức **nghiêm trọng** và **cao**.
5. Chạy lại đầy đủ `ruff`, `mypy` và `pytest` sau lần sửa cuối, sau đó gửi toàn bộ bằng chứng cho **`truong-nhom`** ra phán quyết **ĐẠT** / **CHƯA ĐẠT**.
6. Phiên chính cập nhật [CHANGELOG.md](../community/CHANGELOG.md), trình người dùng xem cùng thông điệp commit (tuân thủ `GEMINI.md`) trước khi thực hiện commit.

Chạy **`soat-tai-lieu`** trước mỗi lần phát hành hoặc sau đợt cập nhật nhiều tài liệu. Các bản vá nhỏ vài dòng không đổi hợp đồng kiến trúc có thể bỏ qua quy trình đầy đủ.
