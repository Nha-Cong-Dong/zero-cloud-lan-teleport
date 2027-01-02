<div align="center">

<p><a href="../../README.md">English</a> · <b>Tiếng Việt</b></p>

<img src="../assets/logo.png" alt="Logo ZCL Teleport" width="160">

# ZCL Teleport

**Chuyển file dung lượng lớn, nhắn tin trực tiếp và chia sẻ qua trình duyệt giữa máy tính và điện thoại trong cùng mạng nội bộ.**<br>
**Windows · macOS · Linux · Android · Chế độ Web (PWA) · Không trung gian · Không tài khoản · Tự động tiếp tục.**

[![CI](https://github.com/Nha-Cong-Dong/zero-cloud-lan-teleport/actions/workflows/ci.yml/badge.svg)](https://github.com/Nha-Cong-Dong/zero-cloud-lan-teleport/actions/workflows/ci.yml)
[![Bản phát hành](https://img.shields.io/github/v/release/Nha-Cong-Dong/zero-cloud-lan-teleport?include_prereleases&label=b%E1%BA%A3n%20ph%C3%A1t%20h%C3%A0nh)](https://github.com/Nha-Cong-Dong/zero-cloud-lan-teleport/releases)
[![Microsoft Store](https://img.shields.io/badge/Microsoft%20Store-9P97Z0HJFV1W-0078D4?logo=microsoft&logoColor=white)](https://apps.microsoft.com/detail/9P97Z0HJFV1W)
![Nền tảng](https://img.shields.io/badge/n%E1%BB%81n%20t%E1%BA%A3ng-Windows%20%7C%20macOS%20%7C%20Linux%20%7C%20Android-555)
[![Giấy phép](https://img.shields.io/badge/gi%E1%BA%A5y%20ph%C3%A9p-GPL--3.0-blue)](../../LICENSE)
![Python](https://img.shields.io/badge/python-3.12%2B-3776AB?logo=python&logoColor=white)
[![Tài trợ](https://img.shields.io/badge/t%C3%A0i%20tr%E1%BB%A3-tungkernel-EA4AAA?logo=githubsponsors&logoColor=white)](https://github.com/sponsors/tungkernel)

**[Trang web chính thức](https://nha-cong-dong.github.io/zero-cloud-lan-teleport/)** · **[Tải bản phát hành](https://github.com/Nha-Cong-Dong/zero-cloud-lan-teleport/releases)** · **[Microsoft Store](https://apps.microsoft.com/detail/9P97Z0HJFV1W)** · **[Tài liệu chi tiết](../README.md)**

</div>

> **Giới thiệu:** ZCL Teleport giúp bạn chuyển các file dung lượng rất lớn và đồng bộ nội dung sao chép giữa các máy tính trong cùng một mạng nội bộ nhanh chóng, bảo mật trực tiếp giữa hai máy mà không đi qua máy chủ bên ngoài hay thu thập thông tin người dùng. Khi đường truyền bị ngắt giữa chừng, ứng dụng tự động gửi tiếp phần còn lại ngay khi kết nối trở lại.

> [!NOTE]
> **Bản máy tính `v1.18.1` và bản Android `v2.6.1` (`android-v2.6.1`) đã sẵn sàng** cho Windows, macOS, Linux và Android. Chi tiết thay đổi: [docs/community/CHANGELOG.md](../community/CHANGELOG.md). Lộ trình và tiến độ: [docs/product/ke_hoach.md](ke_hoach.md) và [docs/product/ke_hoach_android.md](ke_hoach_android.md). Kết quả đo tốc độ thực tế: [docs/technical/benchmark.md](../technical/benchmark.md).

---

## Mục Lục

- [Mục Đích Sử Dụng](#mục-đích-sử-dụng)
- [Tính Năng Nổi Bật](#tính-năng-nổi-bật)
- [Bắt Đầu Nhanh](#bắt-đầu-nhanh)
- [Hướng Dẫn Sử Dụng Giao Diện](#hướng-dẫn-sử-dụng-giao-diện)
- [Sử Dụng Dòng Lệnh](#sử-dụng-dòng-lệnh)
- [Cách Thức Hoạt Động](#cách-thức-hoạt-động)
- [An Toàn & Quyền Riêng Tư](#an-toàn--quyền-riêng-tư)
- [Câu Hỏi Thường Gặp](#câu-hỏi-thường-gặp)
- [Lộ Trình Phát Triển](#lộ-trình-phát-triển)
- [Dành Cho Lập Trình Viên](#dành-cho-lập-trình-viên)
- [Đóng Góp · Bảo Mật · Giấy Phép](#đóng-góp--bảo-mật--giấy-phép)

---

## Mục Đích Sử Dụng

Khi hai máy tính ở gần nhau và dùng chung một mạng nội bộ, việc chuyển các tệp tin nặng hàng chục GB thường gặp nhiều phiền phức:

| Cách thông thường | Hạn chế |
|---|---|
| **Ứng dụng nhắn tin** | File bị nén giảm chất lượng, giới hạn kích thước, phải đăng nhập tài khoản |
| **Lưu trữ mạng ngoài** | Tốn hai lần thời gian (tải lên rồi tải về), phụ thuộc tốc độ đường truyền ra ngoài |
| **Ổ nhớ rời (USB)** | Cần thiết bị cắm ngoài, cắm qua cắm lại giữa các máy |
| **Chia sẻ thư mục mặc định** | Cài đặt phức tạp; khi mất mạng đột ngột phải sao chép lại từ đầu |

**Teleport chuyển file trực tiếp từ máy này sang máy kia** qua kết nối nội bộ:
- **Không phức tạp:** Không cần tạo tài khoản, không cần cấu hình địa chỉ rắc rối.
- **Trực tiếp & riêng tư:** Dữ liệu chỉ chạy trong mạng nội bộ của bạn, có mã hóa an toàn.
- **Tiết kiệm bộ nhớ:** File lớn cỡ nào cũng đọc ghi tuần tự theo từng phần, không làm chậm máy.
- **Không sợ rớt mạng:** Mất mạng giữa chừng thì khi có lại sẽ tự động gửi tiếp đúng phần còn thiếu.

### Gom trọn các tính năng truyền nặng trong cùng một ứng dụng

| Khả năng | Hoạt động thực tế |
|---|---|
| **Nối lại xuyên mất điện hai chiều** | Cả máy gửi và máy nhận đều lưu trạng thái truyền trên đĩa; dù một bên mất điện hoặc khởi động lại, khi mở lại ứng dụng chỉ gửi tiếp phần còn thiếu. |
| **Truyền thông minh phần thay đổi** | Khi máy nhận đã có bản cũ hoặc gần giống của tệp lớn, chỉ các phần dữ liệu thay đổi được truyền đi thay vì gửi lại toàn bộ tệp. |
| **Tự phân loại & cổng đẩy tự động** | Tự sắp xếp tệp nhận vào thư mục đích theo loại tệp hoặc máy gửi, và tự gửi ngay tệp mới thả vào thư mục theo dõi. |
| **Dòng lệnh tích hợp sẵn** | Lệnh `teleport` nói chuyện thẳng với ứng dụng đang chạy nền, thuận tiện cho thao tác nhanh và tự động hóa. |

Chi tiết nguyên tắc thiết kế: [docs/product/y_tuong.md](y_tuong.md).

---

## Tính Năng Nổi Bật

Tiêu chí chi tiết cho từng tính năng: [docs/product/mvp.md](mvp.md).

| Tính năng | Mô tả chi tiết | Trạng thái |
|---|---|:---:|
| **Tự tìm máy trong mạng** | Mở ứng dụng là nhìn thấy ngay các máy khác đang mở Teleport gần bạn. Nếu mạng chặn tìm tự động, có thể nhập địa chỉ máy để kết nối. | Hoàn thành |
| **Ghép đôi một lần duy nhất** | Lần đầu kết nối, hai máy hiển thị cùng một mã 6 chữ số để xác nhận. Sau đó hai máy sẽ tự nhận ra nhau. | Hoàn thành |
| **Gửi file dung lượng cực lớn & bong bóng nổi** | Kéo thả một hoặc nhiều file, hoặc ghim bong bóng tròn luôn nổi cho từng máy để kéo thả gửi nhanh khi cửa sổ chính thu gọn. Bên nhận luôn được hỏi ý kiến trước khi nhận; hiển thị rõ tốc độ và tiến độ truyền. | Hoàn thành |
| **Gửi cả thư mục & nhiều máy** | Hỗ trợ gửi toàn bộ cây thư mục con giữ nguyên cấu trúc; gửi cùng lúc tới nhiều thiết bị trong mạng nội bộ. | Hoàn thành |
| **Nhắn tin trực tiếp, đọc nhanh tài liệu & thư viện media** | Trao đổi văn bản trực tiếp có lưu bền lịch sử (`chat_history.json`), xếp hàng khi ngoại tuyến, khung lưới ảnh và video thu nhỏ không viền kèm chế độ **Tất cả ảnh**, biểu tượng nhận diện loại tệp nét đơn (`W`, `X`, `P`, `PDF`, `</>`) và trình đọc nhanh tài liệu tích hợp (`.docx`, `.xlsx`/`.csv`, `.pptx`, văn bản/mã nguồn), hộp thoại danh sách tệp thống nhất, xóa cục bộ từng tin nhắn và từng ảnh/file trên máy tính và điện thoại, tông tối than ấm, lưới ảnh chia sẻ 4 cột theo tháng và khay xếp chờ đính kèm (`Ctrl+V`). | Hoàn thành |
| **Web LAN Hub & chia sẻ qua trình duyệt (QR / PIN / PWA)** | Giao diện Web dùng chung giữa Máy tính và Android, chọn card mạng/IP trực tiếp, phóng to mã QR, 4 chế độ quyền (gồm Hộp nhận kín), phiên 1 lượt, gia hạn `+10 phút`, tách riêng cuộc trò chuyện theo trình duyệt kèm mốc thời gian ở giữa, lưới ảnh/video không viền, đọc nhanh tài liệu và PDF trực tiếp trên trình duyệt, duyệt cây thư mục tải lẻ, xem trước video/âm thanh, mã PIN 6 số + Cookie `HttpOnly`, ghép đôi trình duyệt–trình duyệt, truyền file qua RAM và công tắc **Tự động nhận file**. | Hoàn thành |
| **Tự phân loại & cổng đẩy tự động** | Tự động sắp xếp file nhận vào thư mục đích theo loại file hoặc máy gửi kèm mẫu loại trừ và ô chạy thử quy tắc; tự gửi file mới đặt vào thư mục theo dõi có nhớ trạng thái, nút sửa quy tắc, mẫu chọn nhanh và tạm dừng toàn bộ. | Hoàn thành |
| **Tạm dừng thủ công & tự động nhận tiếp** | Tạm dừng/tiếp tục chủ động từng lượt truyền (`pause-v1`), ưu tiên lượt xếp hàng hoặc tự động gửi tiếp đúng phần còn thiếu khi kết nối trở lại. | Hoàn thành |
| **Kiểm tra toàn vẹn & biên lai ký số** | Từng phần nhỏ và toàn bộ file đều được kiểm tra khớp bản gốc trước khi hoàn tất, kèm biên lai ký số ECDSA P-256 xem và đối chiếu lại ngoại tuyến bất cứ lúc nào. | Hoàn thành |
| **Đồng bộ clipboard & lịch sử trong RAM** | Sao chép văn bản hoặc ảnh ở máy này để dán ngay trên máy kia khi bạn bật cho phép (mặc định tắt để bảo vệ riêng tư), kèm **Lịch sử clipboard** trong RAM (`Ctrl+Shift+V`) tự xóa sạch khi thoát. | Hoàn thành |
| **Chạy ngầm tiện lợi** | Thu gọn xuống khay hệ thống với lối tắt Web QR và mở thư mục nhận; hiển thị tiến độ ngay trên biểu tượng thanh tác vụ; có thể bật tự khởi động cùng máy. | Hoàn thành |
| **Tùy biến linh hoạt** | Đổi tên máy, đổi thư mục lưu file nhận, bật/tắt nhanh trạng thái ngay trên thẻ máy, ẩn danh khỏi máy lạ, đổi giao diện sáng/tối. | Hoàn thành |
| **Hỗ trợ hai ngôn ngữ** | Tiếng Việt và Tiếng Anh. | Hoàn thành |
| **Hỗ trợ dòng lệnh** | Cung cấp lệnh điều khiển cho người thích thao tác nhanh hoặc tự động hóa công việc. | Hoàn thành |
| **Gói cài đặt đa nền tảng** | Bộ cài đặt và gói chạy độc lập cho Windows (Microsoft Store, `.exe`, `.zip` chạy ngay), macOS (`.dmg`) và Linux (`AppImage`). | Hoàn thành |

### Giao diện tối (mặc định)

<table>
<tr>
<td width="50%"><img src="../assets/tim-may-moi.png" alt="Màn hình tìm máy ở giao diện tối: hiển thị các máy đang mở ZCL Teleport trong mạng nội bộ"></td>
<td width="50%"><img src="../assets/hoi-nhan-file.png" alt="Màn hình trò chuyện trực tiếp, lưới ảnh không viền, tiến độ gửi file và hộp xác nhận nhận file ở giao diện tối"></td>
</tr>
<tr>
<td align="center"><b>Tìm máy trong mạng</b></td>
<td align="center"><b>Nhắn tin trực tiếp, gửi file &amp; xác nhận nhận</b></td>
</tr>
<tr>
<td width="50%"><img src="../assets/web-qr-khach.png" alt="Trang Chia sẻ qua trình duyệt 3 cột ở giao diện tối với mã QR, mã PIN 6 số, nhắn tin hai chiều và duyệt file tải lên"></td>
<td width="50%"><img src="../assets/tu-dong-hoa-cai-dat.png" alt="Trang Cài đặt truyền file ở giao diện tối hiển thị truyền thông minh phần thay đổi, tự phân loại và cổng đẩy tự động"></td>
</tr>
<tr>
<td align="center"><b>Chia sẻ qua trình duyệt (QR &amp; mã PIN 6 số)</b></td>
<td align="center"><b>Tự phân loại tệp nhận &amp; cổng đẩy tự động</b></td>
</tr>
</table>

### Giao diện sáng

<table>
<tr>
<td width="50%"><img src="../assets/tim-may-moi-light.png" alt="Màn hình tìm máy ở giao diện sáng: hiển thị các máy đang mở ZCL Teleport trong mạng nội bộ"></td>
<td width="50%"><img src="../assets/hoi-nhan-file-light.png" alt="Màn hình trò chuyện trực tiếp, lưới ảnh không viền, tiến độ gửi file và hộp xác nhận nhận file ở giao diện sáng"></td>
</tr>
<tr>
<td align="center"><b>Tìm máy trong mạng (Sáng)</b></td>
<td align="center"><b>Nhắn tin trực tiếp, gửi file &amp; xác nhận nhận (Sáng)</b></td>
</tr>
<tr>
<td width="50%"><img src="../assets/web-qr-khach-light.png" alt="Trang Chia sẻ qua trình duyệt 3 cột ở giao diện sáng với mã QR, mã PIN 6 số, nhắn tin hai chiều và duyệt file tải lên"></td>
<td width="50%"><img src="../assets/tu-dong-hoa-cai-dat-light.png" alt="Trang Cài đặt truyền file ở giao diện sáng hiển thị truyền thông minh phần thay đổi, tự phân loại và cổng đẩy tự động"></td>
</tr>
<tr>
<td align="center"><b>Chia sẻ qua trình duyệt (Sáng)</b></td>
<td align="center"><b>Tự phân loại tệp nhận &amp; cổng đẩy tự động (Sáng)</b></td>
</tr>
</table>

---

## Bắt Đầu Nhanh

Cần **hai máy tính bất kỳ trong cùng một mạng nội bộ (Windows, macOS hoặc Linux — ghép chéo thoải mái)**, mỗi máy mở ứng dụng Teleport. Tải gói tương ứng tại trang [Bản phát hành](https://github.com/Nha-Cong-Dong/zero-cloud-lan-teleport/releases).

> [!NOTE]
> **Mức độ kiểm thử theo nền tảng:** Windows 10/11 là nền tảng chính đã được thử trên máy thật. Gói macOS (`.dmg`) và Linux (`AppImage`) được build và kiểm thử tự động trên CI, chưa thử trên máy Mac hoặc Linux vật lý — rất hoan nghênh phản hồi lỗi từ người dùng hai hệ điều hành này.

### Windows (10 / 11, x64)
- **[Microsoft Store](https://apps.microsoft.com/detail/9P97Z0HJFV1W):** Bản trả phí để ủng hộ tác giả, có chữ ký của Microsoft (không hiện cảnh báo SmartScreen) và tự động cập nhật; đầy đủ tính năng giống bản miễn phí trên GitHub Releases.
- `teleport-setup-<phiên-bản>-x64.exe`: Bản cài đặt tiêu chuẩn miễn phí trên GitHub Releases (khuyên dùng).
- `teleport-gui-<phiên-bản>-windows-x64.zip`: Bản chạy ngay không cần cài đặt.
- `teleport-cli-<phiên-bản>-windows-x64.zip`: Bản dòng lệnh.

Lần đầu mở các bản tải từ GitHub Releases, Windows SmartScreen có thể cảnh báo vì bản chưa ký mã (chọn **More info → Run anyway**), và tường lửa có thể hỏi xác nhận — hãy chọn cho phép trên mạng riêng tư (**Private**).

### macOS (12+)
- `Teleport-<phiên-bản>-macOS.dmg`: Đóng gói trên GitHub Actions (`macos-latest`).

Mở tệp `.dmg` và kéo `Teleport.app` vào **Applications**. Do ứng dụng chưa ký mã, Gatekeeper có thể chặn lần mở đầu: vào **System Settings → Privacy & Security → Open Anyway**, và cấp quyền **Local Network** khi macOS hỏi để tìm thấy máy trong mạng.

### Linux (Ubuntu 22.04+ / x86_64)
- `Teleport-<phiên-bản>-x86_64.AppImage`: Gói AppImage chạy trực tiếp.

```bash
chmod +x Teleport-*-x86_64.AppImage
./Teleport-*-x86_64.AppImage
```

AppImage cần FUSE (`libfuse2`, hoặc `libfuse2t64` trên Ubuntu 24.04). Nếu máy không có FUSE, chạy kèm `--appimage-extract-and-run`. Nếu tường lửa (`ufw`, `firewalld`) chặn kết nối nội bộ, hãy cho phép lưu lượng mạng nội bộ và mDNS (UDP 5353).

---

## Hướng Dẫn Sử Dụng Giao Diện

1. **Lần đầu khởi động:** Ứng dụng hiển thị tên đại diện của máy bạn. Nhấn **Bắt đầu**.
2. **Tìm máy:** Bấm vào biểu tượng tìm kiếm hoặc nút **Ghép đôi máy mới**. Các máy đang mở ứng dụng sẽ tự động hiện lên trên màn hình.
3. **Ghép đôi (chỉ làm lần đầu):** Bấm vào máy bạn muốn kết nối. Cả hai máy sẽ hiện cùng một mã 6 chữ số: nếu trùng khớp, bấm **Trùng khớp** ở cả hai máy.
4. **Gửi file hoặc nhắn tin:** Kéo thả file vào tên máy ở danh sách bên trái (hoặc thả thẳng lên **bong bóng nổi** của máy đó khi đang thu gọn), dùng nút chọn file/thư mục (`Ctrl + O`, hoặc `Cmd + O` trên macOS), dán tệp/ảnh từ clipboard (`Ctrl + V`), hoặc nhập tin nhắn nhiều dòng (`Shift + Enter` xuống dòng, `Enter` để gửi).
5. **Nhận file:** Bên nhận sẽ nhận được thông báo gồm tên người gửi, tên file và dung lượng. Bấm **Nhận** để đồng ý hoặc **Từ chối**. Mặc định file được lưu vào thư mục `Teleport` trong mục Tải về.
6. **Chia sẻ với điện thoại hoặc trình duyệt:** Mở **Chia sẻ qua trình duyệt** để thiết bị khác tham gia qua mã QR hoặc địa chỉ ngắn (`:7777`) kèm mã PIN 6 số, ghép đôi trực tiếp giữa các trình duyệt và trao đổi tệp/tin nhắn không cần cài app. Khi cần hỏi trước mỗi tệp gửi từ trình duyệt, tắt công tắc **Tự động nhận file** ở cột phải.
7. **Theo dõi tiến độ:** Tốc độ truyền tải và thời gian dự kiến hiển thị trực quan. Nếu mạng bị gián đoạn, ứng dụng chuyển sang trạng thái chờ và tự động gửi tiếp khi có mạng.
8. **Đóng ứng dụng:** Đóng cửa sổ ứng dụng sẽ thu nhỏ xuống thanh tác vụ (và hiện bong bóng nổi nếu đang bật) để tiếp tục nhận file khi cần. Để tắt hẳn, nhấn chuột phải vào biểu tượng dưới thanh tác vụ và chọn **Thoát**.

---

## Sử Dụng Dòng Lệnh

Lệnh `teleport` chạy được trên cả Windows, macOS và Linux. Trên Windows có gói riêng `teleport-cli-*-windows-x64.zip`; trên macOS và Linux, cài từ mã nguồn bằng Python 3.12+ (xem mục [Dành Cho Lập Trình Viên](#dành-cho-lập-trình-viên)) rồi chạy `teleport` (hoặc `python -m teleport`):

```bash
# Máy B: Mở chế độ chờ ghép đôi
teleport listen

# Máy A: Xem danh sách máy trong mạng và tiến hành ghép đôi
teleport list
teleport pair May-Van-Phong

# Máy B: Sẵn sàng nhận file gửi tới
teleport receive

# Máy A: Gửi tệp sang máy B
teleport send tailieu.zip --to May-Van-Phong
```

Xem đầy đủ trợ giúp với lệnh: `teleport --help`. Đặc tả hành vi dòng lệnh: [docs/product/mvp.md](mvp.md).

---

## Cách Thức Hoạt Động

```
   Máy A                                                  Máy B
┌──────────┐  1. Tự động nhận diện nhau trong mạng nội bộ  ┌──────────┐
│ Teleport │ ◄─────────────────────────────────────────► │ Teleport │
│          │  2. Ghép đôi xác nhận mã 6 số một lần duy nhất │          │
│          │  3. Kết nối trực tiếp, mã hóa bảo mật         │          │
│  Tệp tin ┼──► 4. Dữ liệu chia nhỏ truyền thẳng vào ổ đĩa ┼──► Ổ đĩa  │
│          │  5. Ngắt quãng tự động truyền tiếp phần thiếu │          │
└──────────┘                                             └──────────┘
                  Truyền trực tiếp giữa hai máy tính
```

1. **Nhận diện tự động:** Các máy tính tự thông báo sự có mặt trong cùng mạng nội bộ.
2. **Ghép đôi an toàn:** Hai bên đối chiếu mã 6 số để tạo lòng tin và lưu nhớ thông tin nhận diện.
3. **Kết nối mã hóa:** Mọi luồng thông tin truyền qua lại đều được mã hóa trực tiếp giữa hai máy.
4. **Chia nhỏ tệp tin:** Tệp tin lớn được chia thành các phần nhỏ 1 MiB để truyền tuần tự, bảo đảm không gây tràn bộ nhớ máy tính.
5. **Đảm bảo nguyên vẹn:** Máy nhận kiểm tra từng phần nhận được, ghi trực tiếp xuống ổ đĩa. Khi xong toàn bộ mới đổi sang tên tệp chính thức.

Chi tiết giải thích trực quan: [docs/product/hieu_du_an.md](hieu_du_an.md). Đặc tả kỹ thuật chi tiết: [docs/technical/protocol.md](../technical/protocol.md).

---

## An Toàn & Quyền Riêng Tư

| Tình huống | Cách Teleport bảo vệ bạn |
|---|---|
| **Người khác cùng mạng theo dõi dữ liệu** | Toàn bộ dữ liệu được mã hóa trực tiếp giữa hai máy, người ngoài không thể đọc được. |
| **Máy lạ giả mạo để kết nối** | Bắt buộc phải xác nhận mã 6 số hiển thị trên hai màn hình trước khi gửi dữ liệu. |
| **Nhận file không mong muốn** | Luôn hiển thị câu hỏi xin phép trước khi bắt đầu tải file về máy. |
| **Nguy cơ ghi đè file hệ thống** | Ứng dụng lọc sạch tên tệp, chỉ lưu vào thư mục được chỉ định và không bao giờ ghi đè file có sẵn. |
| **Bảo vệ mật khẩu khi sao chép** | Tính năng đồng bộ nội dung sao chép mặc định tắt; tự động bỏ qua nếu phát hiện nội dung nhạy cảm từ các ứng dụng quản lý mật khẩu. |
| **Không thu thập dữ liệu cá nhân** | Không lưu trữ qua máy chủ trung gian, không gửi bất kỳ thông tin nào ra ngoài mạng nội bộ của bạn. |

Chi tiết chính sách an toàn: [docs/community/SECURITY.md](../community/SECURITY.md).

---

## Câu Hỏi Thường Gặp

<details>
<summary><b>Ứng dụng có cần kết nối Internet để hoạt động không?</b></summary>

Không cần. Ứng dụng chỉ cần các máy tính cùng kết nối vào một mạng nội bộ (cùng cắm dây mạng hoặc cùng bắt chung điểm phát sóng). Dù rút dây mạng Internet ra thì việc chuyển file vẫn diễn ra bình thường với tốc độ tối đa của mạng nội bộ.
</details>

<details>
<summary><b>Hai máy tính cùng mạng nhưng không tìm thấy nhau?</b></summary>

Một số điểm phát sóng nơi công cộng có tính năng chặn các máy tính nói chuyện với nhau. Bạn có thể kiểm tra xem tường lửa trên máy đã cho phép ứng dụng hoạt động trên mạng riêng tư chưa, hoặc nhập trực tiếp địa chỉ máy cần kết nối vào ô tìm kiếm.
</details>

<details>
<summary><b>File lớn bao nhiêu thì có thể gửi được?</b></summary>

Ứng dụng có thể gửi các file rất lớn (hàng chục đến hàng trăm GB) một cách ổn định vì dữ liệu được đọc và ghi tuần tự từng phần nhỏ, không gây tốn bộ nhớ máy tính.
</details>

<details>
<summary><b>Nếu đang chuyển mà bị mất mạng hoặc tắt máy thì sao?</b></summary>

Các phần dữ liệu đã nhận được lưu trữ an toàn. Khi máy nhận mở ứng dụng lại và có kết nối, quá trình chuyển sẽ tự động tiếp tục phần còn lại mà không cần phải gửi lại từ đầu.
</details>

<details>
<summary><b>Cần mở ứng dụng trên cả hai máy không?</b></summary>

Có. Cả máy gửi và máy nhận đều cần mở ứng dụng để nhận diện và bắt tay kết nối với nhau.
</details>

---

## Lộ Trình Phát Triển

Tiến độ chi tiết từng giai đoạn được cập nhật tại [docs/product/ke_hoach.md](ke_hoach.md).

- **Giai đoạn 1:** Nền tảng kết nối trực tiếp, tìm kiếm máy trong mạng và cơ chế ghép đôi an toàn (Đã hoàn thành).
- **Giai đoạn 2 (`v0.1.0-alpha`):** Chuyển file dung lượng lớn trực tiếp giữa hai máy đã ghép đôi trên Windows (Đã phát hành).
- **Giai đoạn 3:** Hoàn thiện cơ chế tự động gửi tiếp dữ liệu khi ngắt kết nối kéo dài (Đã hoàn thành).
- **Giai đoạn 4:** Hoàn thiện giao diện đồ họa, tối ưu khay hệ thống, ngôn ngữ Tiếng Việt và Tiếng Anh (Đã hoàn thành).
- **Giai đoạn 5:** Hoàn thiện tính năng đồng bộ nội dung sao chép an toàn (Đã hoàn thành).
- **Bản chính thức (`v1.0.0`):** Đóng gói bộ cài đặt tiêu chuẩn, tài liệu người dùng và kịch bản đa nền tảng (Đã hoàn thành).
- **Mở rộng `v1.1.0` – `v1.2.0`:** Gửi cả cây thư mục con, gửi song song nhiều máy, ẩn tên thiết bị trên mạng công cộng và Chế độ khách qua Web QR cho điện thoại (Đã hoàn thành).
- **Bản nâng cấp `v1.3.0`:** Kết nối thông suốt giữa dòng lệnh và giao diện đang chạy nền, tự gom thư mục con theo từng lượt nhận, tải gói nén `.zip` trực tiếp và kéo thả thư mục trên Web QR, khóa tạm thời chống dò mã, và tối ưu bộ nhớ kiểm tra toàn vẹn (Đã hoàn thành).
- **Bản nâng cấp `v1.4.0`:** Chọn gửi cả thư mục và gửi đồng thời nhiều máy trực tiếp trên giao diện, chế độ ẩn danh hoàn toàn, quản lý/hủy lượt nhận dở và kiểm tra cập nhật thủ công từ Cài đặt (Đã hoàn thành).
- **Lộ trình `v1.5.0` – `v1.7.0`:** Nối lại bền qua mất điện hai chiều, biên lai truyền nhận xác thực hai bên, truyền thông minh phần thay đổi, tự phân loại thư mục nhận, cổng đẩy tự động, Web QR 2.0 (trang riêng, xem trước ảnh trực tiếp, nhắn văn bản hai chiều) và tối ưu thao tác nhanh trên khay hệ thống, thẻ máy và thanh tác vụ (Đã hoàn thành).
- **Bản nâng cấp `v1.8.0 – v1.8.1`:** Làm mới giao diện có chuyển động mượt, đón người dùng mới trong phút đầu tiên, radar tìm máy sống động, cột thông tin thiết bị bên phải, hiệu ứng âm thanh tùy chọn, thông báo tự tắt, toàn màn hình `F11`, vá tìm lại máy sau rớt mạng dài và tự động xuất manifest gói phát hành (Đã hoàn thành).
- **Bản nâng cấp `v1.8.5`:** Mở rộng Chế độ khách thành Web LAN Hub & PWA kèm mã PIN 6 số, ghép đôi và truyền tệp qua RAM giữa các trình duyệt, tách riêng cuộc trò chuyện theo từng trình duyệt kèm công tắc **Tự động nhận file**, nhắn tin trực tiếp nhiều dòng tự giãn kèm dán ảnh/video từ clipboard trên Web và App, bong bóng thả file nổi gắn thiết bị, tinh chỉnh ẩn viền bấm chuột và menu ngữ cảnh bo tròn đồng bộ (Đã hoàn thành).
- **Bản nâng cấp `v1.9.0`:** Bộ vector kiểm thử giao thức `protocol = 1` chuẩn hóa, tự khởi động cùng hệ điều hành trên Linux và macOS, xử lý đồng bộ clipboard nền cho macOS và Wayland, gợi ý dọn mục ghép đôi cũ trùng tên và bộ công cụ đo `N2` / `N11` (Đã hoàn thành).
- **Bản nâng cấp `v1.10.0`:** Gửi nhiều file song song và gộp thẻ nhóm file trên Web Guest, chọn thư mục nhận riêng theo từng máy trên cả ứng dụng máy tính và Web Guest, trình xem ảnh toàn màn hình hỗ trợ thu phóng/kéo vùng ảnh, thu gọn mục Cài đặt nâng cao và chuẩn hóa khung chat (Đã hoàn thành).
- **Bản nâng cấp `v1.11.0`:** Tối ưu trải nghiệm người dùng, tinh giản nội dung kỹ thuật thừa và đồng bộ giao diện đa nền tảng (Web, máy tính, Android): đồng bộ tự động token màu, font và 26 biểu tượng Fluent cho Web qua `/theme.css` + SSE trực tiếp, gọn 4 mục Cài đặt, màn hình chính và luồng chat sạch sẽ, thống nhất thuật ngữ `file` (Đã hoàn thành).
- **Bản nâng cấp `v1.12.0`:** Hoàn thiện toàn diện hiệu năng, tính năng và giao diện Máy tính, Web LAN Hub và CLI: nhận nhiều file nhỏ nhanh hơn 3× trên Windows NTFS, tạm dừng/tiếp tục thủ công (`pause-v1`), lưu bền lịch sử chat & hàng chờ ngoại tuyến, khay xếp chờ file/ảnh thống nhất kèm dán `Ctrl+V`, lịch sử clipboard trong RAM (`Ctrl+Shift+V`), trình xem biên lai ký số, mẫu loại trừ & IPC CLI đầy đủ, nâng cấp Web LAN Hub (đổi card mạng trực tiếp, gia hạn phiên, duyệt cây thư mục, xem trước media/gallery) và tinh gọn bong bóng chat kèm nút sao chép cạnh giờ gửi (Đã hoàn thành).
- **Bản nâng cấp `v1.13.0`:** Tăng tốc truyền file qua Wi-Fi bằng luồng bền vững đa tệp (`stream-v1`) và đa luồng TCP song song (`multi-stream-v1`, giữ tương thích ngược `protocol = 1`), tối ưu đọc/ghi `256 KiB` và Web Guest HTTP/1.1 Keep-Alive, chống treo Wi-Fi kèm ưu tiên dây mạng LAN, gộp trang giới thiệu tĩnh `site/` + GitHub Pages, khóa bổ sung bộ vector `protocol_v1` và kiểm tra tự động chống lệch phiên bản (Đã hoàn thành).
- **Bản nâng cấp `v1.14.0`:** Làm mới giao diện với tông tối than ấm (`Than chì` mặc định), bong bóng tối giản kèm nút thao tác tròn nổi, lưới ảnh `2×2` không bày tên file dài, mục **Ảnh & file đã chia sẻ** 4 cột theo tháng, ghép đôi bằng mã QR trên máy tính, xóa từng tin nhắn đồng bộ đa nền tảng, chọn nhận từng file, nén thích ứng `zstd-v1`, đồng bộ thư mục 1-1, nâng cấp hiệu năng truyền đợt 2 (`101,7 tệp/s` trên NTFS), vá treo tạm dừng sớm và khởi tạo bản iOS (`ios/`) (Đã hoàn thành).
- **Bản nâng cấp `v1.15.0`:** Đồng bộ toàn diện giao diện, tính năng và bảo mật cho Chia sẻ qua trình duyệt (Web Guest / Web LAN Hub) giữa Máy tính, Web và Android: dùng chung một nguồn Web UI (`tools/web_design_sync.py`), xác thực Cookie `HttpOnly` và tiêu đề bảo mật HTTP, giới hạn gia hạn phiên, chuyển thông báo trong khung chat sang toast nổi gọn ở đáy, đồng bộ luồng tin nhắn căn trên kèm mốc thời gian giữa và nút sao chép ẩn khi di chuột, thanh cuộn ẩn hiện đại, bố cục 2 hàng nút trên `WebGuestPage` và vá lỗi thanh thông báo ghép đôi Web Hub không tự đóng (Đã hoàn thành).
- **Bản Android (`v2.0.0` – `v2.6.1`):** Ứng dụng Kotlin + Jetpack Compose trong [`android/`](../../android/) chạy trực tiếp trên nền `protocol = 1`, dùng chung Web UI với bản máy tính (`WebGuestScreen`, mã PIN 6 số + Cookie `HttpOnly`, SSE, phát media Range/206, tải ZIP theo luồng, duyệt thư mục, tải lên nối tiếp, 4 chế độ quyền, QR Wi-Fi, kết nối trực tiếp không cần router và chia sẻ thẳng từ Share Sheet; chi tiết xem [ke_hoach_android.md](ke_hoach_android.md)).
- **Bản iOS (`v1.0.0` – `v1.2.0`):** Ứng dụng Swift/SwiftUI + Share Extension trong [`ios/`](../../ios/) phân phối unsigned `.ipa` & nguồn AltStore/SideStore, đồng bộ Design System và giao thức `protocol = 1` (chi tiết xem [ke_hoach_ios.md](ke_hoach_ios.md)).

---

## Dành Cho Lập Trình Viên

Yêu cầu môi trường: **Python 3.12+**.

```bash
git clone https://github.com/Nha-Cong-Dong/zero-cloud-lan-teleport.git
cd zero-cloud-lan-teleport
python3 -m venv .venv

# macOS / Linux:
source .venv/bin/activate
# Windows (PowerShell):
# .\.venv\Scripts\Activate.ps1

pip install -e ".[dev,gui]"
pytest                                # Chạy kiểm thử tự động
teleport-gui                          # Khởi chạy giao diện đồ họa
teleport --help                       # Khởi chạy dòng lệnh
```

Mã nguồn được phân tầng rõ ràng theo quy tắc `core <- trust <- net <- app <- ui / cli`. Các tầng bên dưới độc lập hoàn toàn với tầng bên trên, giúp việc kiểm thử tự động đạt độ tin cậy cao mà không cần môi trường mạng thực tế.

| Tài liệu tham khảo | Nội dung chi tiết |
|---|---|
| [docs/README.md](../README.md) | Bản đồ định hướng toàn bộ tài liệu |
| [docs/community/CONTRIBUTING.md](../community/CONTRIBUTING.md) | Quy định đóng góp mã nguồn, kiểm tra chất lượng và phát hành |
| [docs/technical/architecture.md](../technical/architecture.md) | Kiến trúc phân tầng mã nguồn, mô hình tiến trình và cấu trúc dữ liệu |
| [docs/technical/protocol.md](../technical/protocol.md) | Đặc tả định dạng truyền dữ liệu trực tiếp |

---

## Đóng Góp · Bảo Mật · Giấy Phép

- **Đóng góp:** Xem hướng dẫn tại [docs/community/CONTRIBUTING.md](../community/CONTRIBUTING.md).
- **Ủng hộ dự án:** Phần mềm miễn phí trên GitHub Releases; bạn có thể ủng hộ hoàn toàn tự nguyện qua [GitHub Sponsors](https://github.com/sponsors/tungkernel) hoặc mua bản [Microsoft Store](https://apps.microsoft.com/detail/9P97Z0HJFV1W) (có chữ ký Microsoft và tự động cập nhật). Chi tiết: [SPONSORS.md](../community/SPONSORS.md).
- **Bảo mật & Toàn vẹn phát hành:** Báo cáo vấn đề an toàn, quy trình build công khai và quyền riêng tư tại [docs/community/SECURITY.md](../community/SECURITY.md).
- **Xác minh bản tải về:** Bản trên [Microsoft Store](https://apps.microsoft.com/detail/9P97Z0HJFV1W) được Microsoft ký sẵn; các bản Windows độc lập trên GitHub Releases vẫn chưa ký mã và đều đính kèm `SHA256SUMS.txt` sinh từ GitHub Actions để kiểm tra toàn vẹn.
- **Giấy phép:** Phần mềm được phát hành theo giấy phép tự do nguồn mở [GPL-3.0-or-later](../../LICENSE).
- **Tác giả:** Bản quyền (C) 2026 Nguyễn Hoàng Tùng (@tungkernel).
