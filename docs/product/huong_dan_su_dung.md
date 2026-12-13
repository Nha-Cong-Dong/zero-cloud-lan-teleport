# Hướng Dẫn Sử Dụng ZCL Teleport

Tài liệu hướng dẫn chi tiết cách cài đặt, kết nối và sử dụng ZCL Teleport dành cho người dùng thông thường.

---

## 1. Giới Thiệu Chung

**ZCL Teleport** là công cụ giúp bạn gửi nhận tệp tin dung lượng lớn và chia sẻ nội dung sao chép trực tiếp giữa các máy tính trong cùng một mạng nội bộ.

- **Trực tiếp và riêng tư:** Dữ liệu đi thẳng từ máy gửi sang máy nhận, không lưu trữ qua máy chủ trung gian trên mạng.
- **Không cần tài khoản:** Không yêu cầu đăng ký, đăng nhập hay nhớ mật khẩu.
- **Không ngại mất mạng:** Đang gửi mà mất kết nối, khi có mạng lại ứng dụng sẽ tự động gửi tiếp đúng phần còn thiếu mà không cần bắt đầu lại từ đầu.
- **An toàn cho máy tính:** Tệp tin lớn được chia thành các phần nhỏ để đọc ghi tuần tự, không làm đầy bộ nhớ RAM hay gây đơ máy.

---

## 2. Cài Đặt & Khởi Động Lần Đầu

### 2.1. Tải về và cài đặt

Tải bản phát hành mới nhất từ Microsoft Store hoặc trang dự án:
- **Microsoft Store ([9P97Z0HJFV1W](https://apps.microsoft.com/detail/9P97Z0HJFV1W)):** Cài đặt một chạm cho Windows 10/11, đã có chữ ký của Microsoft và tự động cập nhật (bản trả phí để ủng hộ tác giả; mọi tính năng giống hoàn toàn bản tải miễn phí từ trang phát hành).
- **Bản cài đặt tự động (`teleport-setup-x64.exe`):** Bấm đúp vào tệp và làm theo các bước hướng dẫn trên màn hình. Bản cài đặt sẽ tự động tạo biểu tượng trên màn hình chính và cấu hình cho phép kết nối trong mạng.
- **Bản chạy ngay dạng nén (`teleport-gui-windows-x64.zip`):** Giải nén vào một thư mục trên máy (ví dụ `C:\Teleport\`) và mở trực tiếp tệp `Teleport.exe`.
- **Trên macOS và Linux:** Mở trực tiếp gói `.dmg` (macOS) hoặc tệp `.AppImage` / `.deb` (Linux). Khi bật **Khởi động cùng hệ thống** trong Cài đặt hoặc ở lần chạy đầu, ứng dụng sẽ tự đăng ký chạy ngầm khi bạn đăng nhập trên cả Windows, macOS và Linux.

### 2.2. Xử lý cảnh báo mở lần đầu trên Windows

- **Nếu màn hình hiện thông báo bảo vệ của Windows** (chỉ gặp ở bản `.exe`/`.zip` tải miễn phí từ GitHub Releases, không xuất hiện trên bản Microsoft Store): Bấm vào dòng chữ **Thêm thông tin (More info)**, sau đó bấm nút **Vẫn chạy (Run anyway)**.
- **Nếu hộp thoại tường lửa hỏi quyền truy cập:** Hãy tích chọn **Mạng riêng tư (Private networks)** và bấm **Cho phép truy cập (Allow access)**.

---

## 3. Tìm Máy & Ghép Đôi Thiết Bị

Để hai máy tính có thể gửi nhận dữ liệu với nhau, bạn chỉ cần thực hiện ghép đôi một lần duy nhất.

```
   Máy A                                                  Máy B
┌──────────┐                                           ┌──────────┐
│ Teleport │  1. Tự động nhận diện nhau trong mạng     │ Teleport │
│          │ ◄───────────────────────────────────────► │          │
│          │  2. Đối chiếu mã 6 số hiển thị màn hình   │          │
│          │ ◄───────────────────────────────────────► │          │
└──────────┘  3. Bấm xác nhận -> Trở thành máy tin cậy  └──────────┘
```

### Các bước thực hiện:

1. Mở ZCL Teleport trên cả hai máy tính (cùng bắt chung một điểm phát Wi-Fi hoặc cùng cắm dây mạng).
2. Tại máy gửi, bấm nút **Tìm máy mới** (biểu tượng kính lúp). Các máy tính đang mở ứng dụng trong mạng sẽ tự động xuất hiện trên màn hình radar.
3. Bấm vào tên máy bạn muốn kết nối.
4. Màn hình của cả hai máy sẽ cùng hiển thị một **mã xác nhận gồm 6 chữ số**.
5. Nhìn màn hình của hai máy: nếu 6 chữ số trùng khớp hoàn toàn, bấm nút **Trùng khớp** ở cả hai bên.
6. Sau khi xác nhận xong, hai máy đã trở thành máy tin cậy của nhau và sẽ luôn tự động nhận ra nhau trong những lần sử dụng sau.

> **Trường hợp mạng chặn tự tìm máy:** Nếu điểm phát sóng chặn tính năng tự tìm nhau, bạn chỉ cần bấm nút **Nhập địa chỉ thủ công**, gõ địa chỉ hiển thị trên máy bên kia (ví dụ `192.168.1.15`) để kết nối trực tiếp.

---

## 4. Gửi & Nhận Tệp Tin Dung Lượng Lớn

### 4.1. Cách gửi tệp tin

Có 3 cách đơn giản để gửi:
- **Kéo thả:** Kéo một hoặc nhiều tệp từ cửa sổ thư mục của bạn và thả trực tiếp vào tên máy nhận ở danh sách bên trái hoặc vào khung gửi.
- **Bấm nút gửi:** Chọn máy nhận trong danh sách, bấm nút **Gửi file** (hoặc nhấn phím tắt `Ctrl + O`) rồi chọn tệp cần gửi.
- **Chuột phải:** Nhấn chuột phải vào tên máy nhận và chọn **Gửi file...**, hoặc chọn **Gửi tới nhiều máy...** khi cần phát cùng lúc một bộ tệp dung lượng lớn cho cả nhóm (các máy đã ghép đôi với nhau sẽ tự chia sẻ phụ giúp máy gửi để giảm nghẽn mạng mà không cần thao tác thêm).

### 4.2. Cách nhận tệp tin

- Khi có người gửi dữ liệu tới, một hộp thoại thông báo sẽ xuất hiện trên màn hình máy nhận kèm tên người gửi, tên các tệp tin và dung lượng tệp.
- Bấm **Nhận** để đồng ý tải về, hoặc bấm **Từ chối** nếu không muốn nhận.
- Mặc định, tệp tin nhận về sẽ được lưu an toàn trong thư mục `Teleport` tại mục `Tải về (Downloads)` của máy tính. Bạn có thể bật tùy chọn **Tạo thư mục con cho từng lượt nhận** trong Cài đặt để mỗi lần nhận được gom gọn vào một thư mục riêng theo tên máy gửi và thời gian nhận (ví dụ `[Laptop-Minh] (2026-11-18 07-00)`), giúp thư mục Tải về luôn ngăn nắp.

### 4.3. Theo dõi tiến trình truyền

- Thanh tiến trình hiển thị rõ tỉ lệ phần trăm đã nhận, tốc độ truyền tải thực tế và thời gian ước tính còn lại.
- **Tự động gửi tiếp khi mất mạng:** Nếu vô tình bị vấp dây mạng, mất sóng Wi-Fi hoặc máy bị tắt đột ngột, quá trình truyền sẽ tạm dừng. Ngay khi có mạng trở lại, ứng dụng sẽ **tự động gửi tiếp đúng phần còn thiếu** mà không cần gửi lại từ đầu.
- Khi truyền xong, ứng dụng sẽ kiểm tra lại tính toàn vẹn của tệp tin để đảm bảo nội dung tệp nhận được khớp từng phần với tệp gốc trước khi mở cho bạn sử dụng.

---

## 5. Đồng Bộ Nội Dung Sao Chép (Clipboard)

ZCL Teleport hỗ trợ tính năng chia sẻ nội dung sao chép giữa các máy tính đã ghép đôi:
- **Văn bản:** Sao chép một đoạn văn bản ở máy này, bạn có thể dán ngay sang máy kia.
- **Hình ảnh:** Chụp ảnh màn hình ở máy này, bạn có thể dán ngay vào trình soạn thảo ở máy kia.

> **Lưu ý bảo mật và hoạt động nền:** Để bảo vệ tối đa quyền riêng tư của bạn, tính năng đồng bộ nội dung sao chép **mặc định được tắt**. Bạn chỉ bật lên trong phần Cài đặt khi có nhu cầu sử dụng. Ứng dụng cũng tự động phát hiện và bỏ qua các nội dung nhạy cảm từ trình quản lý mật khẩu. Trên một số môi trường màn hình Linux không hỗ trợ đọc clipboard khi ẩn, tính năng tự gửi nội dung mới chỉ chạy khi cửa sổ ZCL Teleport đang mở hoặc vừa được bấm chọn (ứng dụng sẽ hiện nhắc nhẹ ngay trong phần Cài đặt Thiết bị tin cậy).

---

## 6. Chuyển Tệp Nhanh Với Điện Thoại Qua Mã QR

Khi muốn gửi ảnh, video hoặc tài liệu giữa máy tính và điện thoại mà không cần cài thêm phần mềm lên điện thoại:

1. Trên giao diện máy tính, bấm nút **Chuyển tệp với điện thoại** (hoặc chọn trong menu khay hệ thống, hay chạy lệnh `teleport guest` trên cửa sổ dòng lệnh). Bạn cũng có thể chọn tệp từ Windows Explorer qua **Gửi tới › ZCL Teleport** rồi bấm **Gửi qua điện thoại (Web QR)…**.
2. Trang **Chuyển tệp với điện thoại** sẽ mở mã QR và giữ phiên hoạt động liên tục ngay cả khi bạn quay lại màn hình chính để làm việc khác. Hãy mở máy ảnh điện thoại (đang dùng chung mạng Wi-Fi với máy tính) để quét mã và mở đường dẫn trên trình duyệt web.
3. **Gửi từ điện thoại sang máy tính:** Tại mục **Gửi sang máy tính**, chọn tệp, thư mục, chụp ảnh trực tiếp hoặc kéo thả; danh sách gửi hỗ trợ nút **Hủy** / **Thử lại** từng tệp cùng thanh tiến độ tổng và thời gian còn lại. Tệp nhận về hiện ngay trong trang với nút **Mở file** (chỉ bật cho định dạng an toàn) và **Hiện trong thư mục**.
4. **Tải từ máy tính về điện thoại:** Trên máy tính bạn có thể kéo thả tệp/thư mục trực tiếp vào khung chia sẻ hoặc bấm **+ Thêm tệp…** / **+ Thêm thư mục…**, gỡ từng mục khi cần. Trên điện thoại có thể xem trước ảnh thu nhỏ trước khi tải về, hoặc bấm **Tải tất cả (.zip)** để tải trọn bộ không tốn dung lượng tạm.
5. **Nhắn văn bản và đổi quyền phiên:** Gửi/nhận liên kết hoặc ghi chú hai chiều theo thời gian thực với dấu báo tin mới ở tab. Khi xong việc, bấm **Dừng phiên** trên trang (hoặc rời trang vẫn chạy tới khi hết 10 phút không thao tác). Lưu ý: nếu đổi quyền phiên hoặc chế độ dùng 1 lượt khi đang chạy, ứng dụng sẽ tạo mã QR mới và làm mã cũ hết hạn.

### 6.1. Lối tắt thao tác nhanh hằng ngày

- **Tìm nhanh và lọc máy:** Dùng ô lọc ở cột danh sách thiết bị khi có từ 5 máy trở lên, hoặc nhấn `Ctrl + F` trong khung trò chuyện để tìm nhanh theo tên tệp / văn bản; dùng `Ctrl + Shift + V` để gửi ngay ảnh đang sao chép trong clipboard.
- **Bật/tắt nhanh ngay trên cửa sổ & khay:** Nhấp trực tiếp vào nhãn trạng thái (**Sẵn sàng nhận** / **Đã tạm dừng nhận** / **Đang ẩn**) ở thẻ máy dưới cột trái để tạm dừng nhận hoặc ẩn máy tức thì; dùng biểu tượng khay hệ thống để mở nhanh thư mục nhận hoặc trang Web QR.
- **Tự phân loại & cổng đẩy thư mục dễ dùng:** Trong **Cài đặt → Truyền file**, bạn có thể bấm **Sửa** từng quy tắc, dùng các nút chọn nhanh loại file (**Ảnh**, **Video**, **Tài liệu**, **Nén**, **Nhạc**) thay vì gõ tay, và bấm **Tạm dừng tất cả** khi cần tạm ngưng mọi cổng đẩy.

---

## 7. Xử Lý Các Sự Cố Thường Gặp

### 7.1. Hai máy cùng mạng nhưng không tìm thấy nhau

1. **Kiểm tra trạng thái mở ứng dụng:** Đảm bảo cả hai máy đều đang bật ZCL Teleport.
2. **Kiểm tra loại mạng của Windows (Mạng riêng tư vs Mạng công cộng):**
   - Windows mặc định có thể đặt mạng Wi-Fi ở chế độ Công cộng (Public), chặn các máy tính tìm thấy nhau.
   - Khi phát hiện tình trạng này, ứng dụng sẽ hiện một thanh cảnh báo màu vàng ở đầu màn hình kèm nút **Mở hướng dẫn**.
   - Bấm vào nút **Mở hướng dẫn**, sau đó bấm **Mở cài đặt mạng** để chuyển mạng đang dùng sang chế độ **Mạng riêng tư (Private)**.
3. **Nhập địa chỉ trực tiếp:** Nếu điểm phát sóng (như ở quán cà phê, khách sạn) cố tình cô lập các máy tính, hãy bấm **Nhập địa chỉ thủ công** để kết nối thẳng tới địa chỉ của máy cần gửi.

### 7.2. Ứng dụng báo không đủ chỗ trống trên ổ đĩa

- Trước khi bắt đầu nhận tệp, ZCL Teleport luôn kiểm tra dung lượng còn trống trên ổ đĩa lưu của máy nhận.
- Nếu ổ đĩa của bạn còn trống ít hơn dung lượng tệp gửi tới, ứng dụng sẽ tự động từ chối và thông báo rõ ràng để tránh làm đầy ổ cứng của bạn.
- Bạn chỉ cần dọn dẹp ổ đĩa hoặc vào Cài đặt chọn một thư mục lưu khác có nhiều dung lượng trống hơn.

### 7.3. Muốn tắt hẳn ứng dụng

- Khi bạn bấm nút đóng cửa sổ (dấu X), ứng dụng sẽ tự động thu nhỏ xuống thanh tác vụ ở góc dưới màn hình để luôn sẵn sàng nhận tệp khi có người gửi tới.
- Để tắt hoàn toàn ứng dụng, hãy bấm chuột phải vào biểu tượng ứng dụng ở khay hệ thống (cạnh đồng hồ) và chọn **Thoát**.

---

## 8. Sử Dụng Trên Android (`v2.1.0`)

- **Cài đặt:** Tải tệp `zcl-teleport-android-2.1.0.apk` từ trang phát hành của dự án và cho phép cài đặt từ nguồn tin cậy trên thiết bị Android 10 trở lên.
- **Ghép đôi với máy tính hoặc điện thoại khác:** Kết nối chung mạng Wi-Fi (hoặc dùng điểm phát Wi-Fi di động trên điện thoại). Trên trang chính, bấm **Ghép đôi máy mới** để quét tự động trên màn hình vòng tròn (hoặc chuyển sang **Dạng danh sách**), hay gõ trực tiếp địa chỉ `IP:cổng` rồi đối chiếu mã 6 chữ số trên cả hai màn hình.
- **Chia sẻ nhanh từ ứng dụng khác:** Trong Thư viện ảnh, Trình duyệt tệp hoặc Trình duyệt web, bấm **Chia sẻ**, chọn **ZCL Teleport**, rồi chạm vào máy muốn gửi trên trang chính.
- **Xem thông tin máy và đổi nơi lưu tệp:** Trong cuộc trò chuyện, bấm biểu tượng chữ `i` ở góc trên để xem mã máy, kết nối lại hoặc hủy ghép đôi. Mặc định tệp nhận được lưu vào `Download/ZCL Teleport`; bạn có thể đổi sang thư mục khác bất kỳ trong biểu tượng bánh răng (**Cài đặt → Chung → Thư mục nhận → Đổi…**).
- **Lưu ý khi gửi tệp nhiều GiB:** Không cần giữ sáng màn hình vì ứng dụng giữ dịch vụ nền trong lúc truyền và tự tắt khi xong; trên một số máy có chế độ tối ưu pin gắt, nên đặt ngoại lệ pin cho ZCL Teleport nếu muốn truyền liên tục nhiều giờ.

---

## 9. Ủng Hộ Dự Án (Tự Nguyện)

ZCL Teleport hoàn toàn miễn phí, không quảng cáo, không cần tài khoản và không thu thập bất kỳ dữ liệu sử dụng nào. Toàn bộ tính năng đều mở đầy đủ cho mọi người dùng trên Windows, macOS, Linux và Android.

Nếu ứng dụng giúp bạn tiết kiệm thời gian mỗi ngày, bạn có thể ủng hộ tự nguyện để duy trì việc phát triển, đóng gói đa nền tảng và ký mã số cho các bản phát hành:

- **Trang chủ dự án:** https://tungkernel.github.io/#apps/teleport
- **Ủng hộ quốc tế qua GitHub Sponsors:** https://github.com/sponsors/tungkernel

---

*Tài liệu được cập nhật ngày: 2026-12-13 · Tác giả: Nguyễn Hoàng Tùng (@tungkernel)*
