# Hướng Dẫn Sử Dụng ZCL Teleport

Tài liệu hướng dẫn chi tiết cách cài đặt, kết nối và sử dụng ZCL Teleport dành cho người dùng thông thường.

---

## 1. Giới Thiệu Chung

**ZCL Teleport** là công cụ giúp bạn gửi nhận file dung lượng lớn và chia sẻ nội dung sao chép trực tiếp giữa các máy tính trong cùng một mạng nội bộ.

- **Trực tiếp và riêng tư:** Dữ liệu đi thẳng từ máy gửi sang máy nhận, không lưu trữ qua máy chủ trung gian trên mạng.
- **Không cần tài khoản:** Không yêu cầu đăng ký, đăng nhập hay nhớ mật khẩu.
- **Không ngại mất mạng:** Đang gửi mà mất kết nối, khi có mạng lại ứng dụng sẽ tự động gửi tiếp đúng phần còn thiếu mà không cần bắt đầu lại từ đầu.
- **An toàn cho máy tính:** File lớn được chia thành các phần nhỏ để đọc ghi tuần tự, không làm đầy bộ nhớ RAM hay gây đơ máy.

---

## 2. Cài Đặt & Khởi Động Lần Đầu

### 2.1. Tải về và cài đặt

Tải bản phát hành mới nhất từ Microsoft Store hoặc trang dự án:
- **Microsoft Store ([9P97Z0HJFV1W](https://apps.microsoft.com/detail/9P97Z0HJFV1W)):** Cài đặt một chạm cho Windows 10/11, đã có chữ ký của Microsoft và tự động cập nhật (bản trả phí để ủng hộ tác giả; mọi tính năng giống hoàn toàn bản tải miễn phí từ trang phát hành).
- **Bản cài đặt tự động (`teleport-setup-x64.exe`):** Bấm đúp vào file và làm theo các bước hướng dẫn trên màn hình. Bản cài đặt sẽ tự động tạo biểu tượng trên màn hình chính và cấu hình cho phép kết nối trong mạng.
- **Bản chạy ngay dạng nén (`teleport-gui-windows-x64.zip`):** Giải nén vào một thư mục trên máy (ví dụ `C:\Teleport\`) và mở trực tiếp file `Teleport.exe`.
- **Trên macOS và Linux:** Mở trực tiếp gói `.dmg` (macOS) hoặc file `.AppImage` / `.deb` (Linux). Khi bật **Khởi động cùng hệ thống** trong Cài đặt hoặc ở lần chạy đầu, ứng dụng sẽ tự đăng ký chạy ngầm khi bạn đăng nhập trên cả Windows, macOS và Linux.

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

> **Trường hợp mạng chặn tự tìm máy:** Nếu điểm phát sóng chặn tính năng tự tìm nhau, bạn chỉ cần bấm nút **Kết nối bằng IP**, gõ địa chỉ của máy bên kia (ví dụ `192.168.1.15`) để kết nối trực tiếp. Bạn có thể chép địa chỉ IP của máy này bằng cách bấm vào nhãn trạng thái ở thẻ **Máy này**.

---

## 4. Gửi & Nhận File Dung Lượng Lớn

### 4.1. Cách gửi file

Có 3 cách đơn giản để gửi:
- **Kéo thả:** Kéo một hoặc nhiều file từ cửa sổ thư mục của bạn và thả trực tiếp vào tên máy nhận ở danh sách bên trái hoặc vào khung gửi.
- **Bấm nút gửi hoặc dán nhanh:** Chọn máy nhận trong danh sách, bấm biểu tượng kẹp giấy (hoặc nhấn phím tắt `Ctrl + O`) để chọn file, bấm dấu `+` để gửi thư mục hoặc chọn ảnh/file từ bộ nhớ tạm (**Dán từ clipboard** / **Chọn từ clipboard…**), hay nhấn trực tiếp `Ctrl + V` vào khung nhập. Mọi ảnh, file và thư mục chọn trong cùng một lượt sẽ được gom gọn vào **khay xếp chờ** ngay phía trên khung nhập để bạn xem lại, thêm bớt rồi mới bấm **Gửi** một lần.
- **Chuột phải:** Nhấn chuột phải vào tên máy nhận và chọn **Gửi file...**, hoặc chọn **Gửi tới nhiều máy...** khi cần phát cùng lúc một bộ file dung lượng lớn cho cả nhóm (các máy đã ghép đôi với nhau sẽ tự chia sẻ phụ giúp máy gửi để giảm nghẽn mạng mà không cần thao tác thêm).

### 4.2. Cách nhận file

- Khi có người gửi dữ liệu tới, một hộp thoại thông báo sẽ xuất hiện trên màn hình máy nhận kèm tên người gửi, tên các file và dung lượng file.
- Bấm **Nhận** để đồng ý tải về, hoặc bấm **Từ chối** nếu không muốn nhận.
- Mặc định, file nhận về sẽ được lưu an toàn trong thư mục `Teleport` tại mục `Tải về (Downloads)` của máy tính (bấm biểu tượng thư mục trên thẻ **Máy này** để mở nhanh). Bạn có thể bật tùy chọn **Tạo thư mục con cho từng lượt nhận** trong **Cài đặt → Chung** để mỗi lần nhận được gom gọn vào một thư mục riêng theo tên máy gửi và thời gian nhận (ví dụ `[Laptop-Minh] (2026-11-18 07-00)`), giúp thư mục Tải về luôn ngăn nắp.

### 4.3. Theo dõi tiến trình truyền

- Thanh tiến trình hiển thị rõ tỉ lệ phần trăm đã nhận, tốc độ truyền tải thực tế và thời gian ước tính còn lại. Bạn có thể bấm **Tạm dừng** / **Tiếp tục** ngay trên thẻ truyền khi cần nhường đường truyền mạng, hoặc kéo file đã nhận xong trực tiếp từ khung trò chuyện thả sang ứng dụng khác.
- **Lưu lịch sử trò chuyện, xem nhanh tài liệu/video & xóa từng mục:** Toàn bộ tin nhắn văn bản và lịch sử file/ảnh được giữ lại sau khi tắt mở lại ứng dụng; nếu gửi tin lúc máy kia ngoại tuyến, tin nhắn sẽ tự xếp hàng và đẩy đi ngay khi hai máy nối lại. Các lô nhiều ảnh và video hiển thị dạng lưới không viền (video có ảnh thu nhỏ kèm nút phát), bấm vào ảnh/video hoặc ô `+N` để mở trình xem toàn màn hình có tab **Tất cả ảnh**. File tài liệu (Word `.docx`, Excel `.xlsx`/`.csv`, PowerPoint `.pptx`, file chữ và mã nguồn) hiện rõ ký hiệu nhận diện (`W`, `X`, `P`, `PDF`, `</>`) và bấm trực tiếp để đọc nhanh nội dung ngay trong ứng dụng mà không cần mở phần mềm ngoài. Bạn có thể xóa riêng từng tin nhắn, từng ảnh hoặc từng file khỏi lịch sử trò chuyện (chỉ ẩn khỏi khung trò chuyện, không xóa file gốc trên ổ đĩa).
- **Tự động gửi tiếp khi mất mạng:** Nếu vô tình bị vấp dây mạng, mất sóng Wi-Fi hoặc máy bị tắt đột ngột, quá trình truyền sẽ tạm dừng. Ngay khi có mạng trở lại, ứng dụng sẽ **tự động gửi tiếp đúng phần còn thiếu** mà không cần gửi lại từ đầu.
- Khi truyền xong, ứng dụng sẽ kiểm tra lại tính toàn vẹn của file và tự lưu biên lai ký số; bạn có thể mở **Cài đặt → Nâng cao → Kiểm tra biên lai** để xem chi tiết chữ ký và đối chiếu file với thư mục bất cứ lúc nào.

---

## 5. Đồng Bộ Nội Dung Sao Chép (Clipboard)

ZCL Teleport hỗ trợ tính năng chia sẻ nội dung sao chép giữa các máy tính đã ghép đôi:
- **Văn bản:** Sao chép một đoạn văn bản ở máy này, bạn có thể dán ngay sang máy kia.
- **Hình ảnh:** Chụp ảnh màn hình ở máy này, bạn có thể dán ngay vào trình soạn thảo ở máy kia.

- **Lịch sử bộ nhớ tạm trong phiên:** Nhấn `Ctrl + Shift + V` để mở nhanh **Lịch sử clipboard** (tối đa 25 mục gần nhất, chỉ giữ tạm trong bộ nhớ RAM và tự xóa sạch khi đóng ứng dụng), cho phép tìm nhanh, xem ảnh thu nhỏ và sao chép lại đầy đủ nội dung văn bản hay ảnh.

> **Lưu ý bảo mật và hoạt động nền:** Để bảo vệ tối đa quyền riêng tư của bạn, tính năng đồng bộ nội dung sao chép **mặc định được tắt**. Bạn chỉ bật lên trong **Cài đặt → Thiết bị & Riêng tư** khi có nhu cầu sử dụng. Ứng dụng cũng tự động phát hiện và bỏ qua các nội dung nhạy cảm từ trình quản lý mật khẩu. Trên một số môi trường màn hình Linux không hỗ trợ đọc clipboard khi ẩn, tính năng tự gửi nội dung mới chỉ chạy khi cửa sổ ZCL Teleport đang mở hoặc vừa được bấm chọn (ứng dụng sẽ hiện nhắc nhẹ ngay trong phần **Cài đặt → Thiết bị & Riêng tư**).

---

## 6. Chia Sẻ Qua Trình Duyệt Bằng Mã QR

Khi muốn gửi ảnh, video hoặc tài liệu giữa máy tính và điện thoại (hoặc máy khác chưa cài ứng dụng) mà không cần cài thêm phần mềm:

1. Trên giao diện máy tính, bấm nút **Chia sẻ qua trình duyệt** (hoặc chọn trong menu khay hệ thống, hay chạy lệnh `teleport guest` trên cửa sổ dòng lệnh). Bạn cũng có thể chọn file từ Windows Explorer qua **Gửi tới › ZCL Teleport** rồi bấm **Chia sẻ qua trình duyệt…**.
2. Trang **Chia sẻ qua trình duyệt** cho phép chọn đúng card mạng / địa chỉ IP (ví dụ Wi-Fi hoặc điểm phát di động Hotspot) và đổi mã QR trực tiếp mà không cần tắt phiên. Bạn có thể bấm thẳng vào mã QR để **phóng to cho người đối diện dễ quét từ xa**, bấm **Chép link trực tiếp**, hoặc nhập địa chỉ ngắn kèm mã PIN 6 số.
3. **Gửi từ trình duyệt sang máy chủ:** Chọn file, thư mục, chụp ảnh trực tiếp, kéo thả hoặc dán từ clipboard (`Ctrl + V`); danh sách gửi hiển thị tốc độ truyền, hỗ trợ nút **Tạm dừng** / **Hủy** / **Thử lại** từng file cùng thanh tiến độ tổng và thời gian còn lại.
4. **Tải về trình duyệt & xem trước trực tiếp:** Kéo thả file/thư mục trực tiếp vào khung chia sẻ. Bộ ảnh và video hiển thị dạng lưới gọn không viền giống ngay trong khung trò chuyện của ứng dụng, hỗ trợ xem toàn màn hình vuốt chuyển trái/phải, phát trực tiếp video và âm thanh, đọc nhanh trực tiếp tài liệu (Word `.docx`, Excel `.xlsx`/`.csv`, PowerPoint `.pptx`, PDF, văn bản/mã nguồn) ngay trên trình duyệt mà không cần tải về trước, bấm **Xem file bên trong** để duyệt và tải lẻ từng file trong thư mục chia sẻ, hoặc tải gói `.zip` có hiển thị tiến độ dung lượng đầy đủ.
5. **Tùy chọn phiên & gia hạn:** Chọn phạm vi quyền (`Gửi và nhận`, `Chỉ nhận file`, `Chỉ gửi file`, hoặc `Hộp nhận kín` để nhận bài/tài liệu riêng một chiều), thời hạn tự tắt phiên (`10 phút`, `30 phút`, `60 phút` hoặc `Không tự tắt`), chế độ **Chỉ dùng 1 lượt** và bấm **Gia hạn +10 phút** khi sắp hết giờ. Bạn cũng có thể tạo mã **QR Wi-Fi** (hỗ trợ `WPA/WPA2`, `WEP`, mạng mở không mật khẩu và mạng ẩn) và bấm **Mở thư mục nhận** ngay trong phiên.

### 6.1. Lối tắt thao tác nhanh hằng ngày

- **Tìm nhanh, ghim và đặt biệt danh:** Nhấn chuột phải vào thiết bị ở thanh bên để **Ghim lên đầu** hoặc **Đặt biệt danh cục bộ**; dùng ô lọc khi có từ 5 máy trở lên, `Ctrl + F` để tìm trong khung trò chuyện, `Ctrl + K` nhảy nhanh giữa các máy và `Ctrl + Shift + V` mở lịch sử clipboard trong RAM.
- **Bật/tắt nhanh ngay trên cửa sổ & khay:** Nhấp trực tiếp vào nhãn trạng thái (**Sẵn sàng nhận** / **Đã tạm dừng nhận** / **Đang ẩn**) ở thẻ **Máy này** dưới cột trái để tạm dừng nhận, ẩn máy hoặc chép địa chỉ IP tức thì; bấm biểu tượng thư mục ngay cạnh để mở thư mục nhận.
- **Tự phân loại & cổng đẩy thư mục dễ dùng:** Trong **Cài đặt → Nâng cao**, bạn có thể thêm mẫu loại trừ (ví dụ `*.tmp, *.crdownload`), gõ thử tên file mẫu để xem trước thư mục đích ngay trên màn hình, và bật tùy chọn nhớ file đã gửi cho từng cổng đẩy tự động.

---

## 7. Xử Lý Các Sự Cố Thường Gặp

### 7.1. Hai máy cùng mạng nhưng không tìm thấy nhau

1. **Kiểm tra trạng thái mở ứng dụng:** Đảm bảo cả hai máy đều đang bật ZCL Teleport.
2. **Kiểm tra loại mạng của Windows (Mạng riêng tư vs Mạng công cộng):**
   - Windows mặc định có thể đặt mạng Wi-Fi ở chế độ Công cộng (Public), chặn các máy tính tìm thấy nhau.
   - Khi phát hiện tình trạng này, ứng dụng sẽ hiện một thanh cảnh báo màu vàng ở đầu màn hình kèm nút **Mở hướng dẫn**.
   - Bấm vào nút **Mở hướng dẫn**, sau đó bấm **Mở cài đặt mạng** để chuyển mạng đang dùng sang chế độ **Mạng riêng tư (Private)**.
3. **Kết nối trực tiếp bằng IP:** Nếu điểm phát sóng (như ở quán cà phê, khách sạn) cố tình cô lập các máy tính, hãy bấm **Kết nối bằng IP** để kết nối thẳng tới địa chỉ của máy cần gửi.

### 7.2. Ứng dụng báo không đủ chỗ trống trên ổ đĩa

- Trước khi bắt đầu nhận file, ZCL Teleport luôn kiểm tra dung lượng còn trống trên ổ đĩa lưu của máy nhận.
- Nếu ổ đĩa của bạn còn trống ít hơn dung lượng file gửi tới, ứng dụng sẽ tự động từ chối và thông báo rõ ràng để tránh làm đầy ổ cứng của bạn.
- Bạn chỉ cần dọn dẹp ổ đĩa hoặc vào **Cài đặt → Chung** chọn một thư mục lưu khác có nhiều dung lượng trống hơn.

### 7.3. Muốn tắt hẳn ứng dụng

- Khi bạn bấm nút đóng cửa sổ (dấu X), ứng dụng sẽ tự động thu nhỏ xuống thanh tác vụ ở góc dưới màn hình để luôn sẵn sàng nhận file khi có người gửi tới.
- Để tắt hoàn toàn ứng dụng, hãy bấm chuột phải vào biểu tượng ứng dụng ở khay hệ thống (cạnh đồng hồ) và chọn **Thoát**.

---

## 8. Sử Dụng Trên Android (`v2.6.1`) và iOS (`v1.2.0`)

- **Cài đặt Android:** Tải file `zcl-teleport-android-2.6.1.apk` từ trang phát hành của dự án và cho phép cài đặt từ nguồn tin cậy trên thiết bị Android 10 trở lên (có thể cài đè trực tiếp lên bản cũ để giữ nguyên danh sách máy tin cậy và lịch sử trò chuyện). Bản **iOS (`v1.2.0`)** phân phối qua file `.ipa` và nguồn AltStore/SideStore tại trang chủ (chi tiết tại [ke_hoach_ios.md](ke_hoach_ios.md)).
- **Tự tìm máy, ghép đôi QR & chia sẻ trình duyệt:** Khi mở ứng dụng, điện thoại tự quét mạng Wi-Fi và nối lại các máy đã ghép đôi. Để ghép máy mới, bấm **Tìm máy mới** trên trang chính, bấm **Quét mã QR** để quét mã từ máy tính/Web LAN Hub, hoặc nhập tay **Kết nối bằng IP** rồi đối chiếu mã 6 số. Bấm biểu tượng quả địa cầu ở góc trên để mở màn hình **Chia sẻ qua trình duyệt** đầy đủ (quét QR, mã PIN 6 số, chọn IP, gửi/nhận file & thư mục, nhắn tin 2 chiều, duyệt trước khi nhận, phóng to mã QR, QR Wi-Fi và chia sẻ thẳng từ Share Sheet sang trình duyệt), hoặc chạm vào thẻ **Máy này** để xem và sao chép riêng từng địa chỉ IP.
- **Gửi file, chụp ảnh, xem ảnh & xóa từng mục:** Trong khung trò chuyện, bạn vẫn có thể soạn tin hoặc gửi file kể cả khi máy kia đang ngoại tuyến (ứng dụng tự xếp hàng và đẩy đi khi nối lại). Nhấn giữ vào một tin nhắn bất kỳ để **Sao chép** hoặc **Xóa tin nhắn**, hoặc xóa từng ảnh/file và từng mục trong lô gửi khỏi lịch sử trò chuyện (không xóa file gốc trên bộ nhớ máy). Bấm nút `+` để chọn **Chụp ảnh**, **Ảnh & video**, **Chọn file**, **Chọn thư mục**, **Gửi bộ nhớ tạm** hoặc **Dán từ bộ nhớ tạm**; các ảnh/file chọn trong một lượt nằm gọn ở khay xếp chờ cho tới khi bạn bấm **Gửi**. Khi nhận nhiều file, bạn có thể bỏ chọn những file không cần tải. Chạm vào bất kỳ ảnh nào hoặc ô `+N` trên lô ảnh (hay trong mục **Ảnh & file đã chia sẻ** ở trang **Thông tin máy**) để duyệt toàn bộ lưới **Tất cả ảnh** và mở trình xem toàn màn hình hỗ trợ vuốt trái/phải, phóng to hai ngón/chạm đúp và **Chia sẻ** / **Mở** trực tiếp. Trên thẻ truyền đang chạy có nút **Tạm dừng** / **Tiếp tục**; khi chia sẻ từ ứng dụng khác, bạn có thể bấm **Chọn nhiều máy** để gửi một lần cho cả nhóm.
- **Tùy chỉnh từng máy, biên lai & ô Cài đặt nhanh:** Trong **Thông tin máy** (biểu tượng `i`), bạn có thể **Ghim lên đầu danh sách**, đặt **Biệt danh cục bộ**, bật **Đồng bộ bộ nhớ tạm** và chọn **Thư mục nhận riêng** cho từng máy. Trong **Cài đặt → Nâng cao** có công tắc **Smart Delta**, mục **Biên lai ký số** và nút **Xuất file log chẩn đoán**. Bạn cũng có thể thêm ô **ZCL Teleport** vào thanh Cài đặt nhanh của Android để bật/tắt chế độ nhận nền bằng một chạm.
- **Lưu ý khi gửi file nhiều GiB:** Không cần giữ sáng màn hình vì ứng dụng giữ dịch vụ nền trong lúc truyền và tự tắt khi xong; trên một số máy có chế độ tối ưu pin gắt, nên đặt ngoại lệ pin cho ZCL Teleport trong **Cài đặt → Nâng cao** nếu muốn truyền liên tục nhiều giờ.

---

## 9. Ủng Hộ Dự Án (Tự Nguyện)

ZCL Teleport hoàn toàn miễn phí, không quảng cáo, không cần tài khoản và không thu thập bất kỳ dữ liệu sử dụng nào. Toàn bộ tính năng đều mở đầy đủ cho mọi người dùng trên Windows, macOS, Linux và Android.

Nếu ứng dụng giúp bạn tiết kiệm thời gian mỗi ngày, bạn có thể ủng hộ tự nguyện để duy trì việc phát triển, đóng gói đa nền tảng và ký mã số cho các bản phát hành:

- **Trang chủ dự án:** https://tungkernel.github.io/#apps/teleport
- **Ủng hộ quốc tế qua GitHub Sponsors:** https://github.com/sponsors/tungkernel

---

*Tài liệu được cập nhật ngày: 2026-12-27 · Tác giả: Nguyễn Hoàng Tùng (@tungkernel)*
