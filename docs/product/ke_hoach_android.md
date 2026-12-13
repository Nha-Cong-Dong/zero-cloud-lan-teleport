# Kế hoạch bản Android (`v2.0.0` – `v2.1.0`) — ZCL Teleport

> **Vai trò:** nguồn duy nhất cho các quyết định kỹ thuật đã chốt, kiến trúc module Gradle, các bẫy kỹ thuật đặc thù của Android và lộ trình phát triển bản Android (`v2.0.0` – `v2.1.0`).
> **Bản chính thức về kỹ thuật dùng chung:** đặc tả giao thức [protocol.md](../technical/protocol.md), phân tầng kiến trúc desktop [architecture.md](../technical/architecture.md), kế hoạch tổng thể [ke_hoach.md](ke_hoach.md) và bộ vector kiểm thử [`tests/vectors/protocol_v1/`](../../tests/vectors/protocol_v1/README.md).
> **Cập nhật:** 2026-12-13

---

## 1. Các quyết định đã chốt

| Hạng mục | Quyết định | Lý do & đánh đổi |
|---|---|---|
| Vị trí mã nguồn | **Monorepo tại thư mục `android/`** ở gốc repo | Dùng trực tiếp 10 tệp JSON trong `tests/vectors/protocol_v1/` cho unit test Gradle và chạy kiểm thử liên thông Python ↔ Kotlin trên cùng một quy trình CI. Cô lập luồng CI (`ci.yml` bỏ qua `android/**`) và tách quy ước tag phát hành riêng cho Android (`android-v2.x.y`) để không kích hoạt `release.yml` của Desktop. |
| Phiên bản Android | **`minSdk = 29` (Android 10), `targetSdk = 35`** | Từ Android 10, Conscrypt hệ thống hỗ trợ sẵn TLS 1.3 và mô hình Scoped Storage thống nhất. Hỗ trợ thấp hơn API 29 buộc phải gánh thêm nhánh lưu trữ cũ và provider TLS ngoài, tăng kích thước APK và chi phí bảo trì. |
| Ngôn ngữ & giao diện | **Kotlin + Jetpack Compose (Material 3) + Coroutines/Flow** | Phần phức tạp của ZCL Teleport nằm ở tầng hệ thống (mTLS tùy biến, NSD, Foreground Service, Storage Access Framework, `Network.bindSocket`). Viết native Kotlin loại bỏ lớp cầu nối dễ lỗi của các framework đa nền tảng và gọn khi làm một mình. |
| Giấy phép & phân phối | **`GPL-3.0-or-later`**, không phụ thuộc Google Play Services | Mọi thư viện chạy/đóng gói phải tương thích GPLv3 (Jetpack, `kotlinx.serialization`, Coroutines: Apache-2.0; BouncyCastle `bcprov`/`bcpkix`: MIT). Phát hành tệp `.apk` kèm `SHA256SUMS.txt` trên GitHub Releases và sẵn sàng cho F-Droid, giữ trọn nguyên tắc Zero-Cloud. |
| Hợp đồng giao thức | **Chạy trực tiếp `protocol = 1`** đã khóa ở `v1.9.0` | Khai báo `hello.os = "android"`, để `capabilities` rỗng ở `v2.0.0`. Bản desktop tự lùi về truyền trực tiếp theo đúng [protocol.md](../technical/protocol.md) mà không cần thay đổi định dạng trên dây. |

---

## 2. Phạm vi `v2.0.0`, `v2.1.0` và các bản sau

### Phạm vi `v2.0.0` (nền tảng lõi)
- Khám phá thiết bị trong mạng nội bộ qua mDNS (`_teleport._tcp.`) và dự phòng nhập IP thủ công (`ip` hoặc `ip:cổng`).
- Ghép đôi xác nhận mã 6 chữ số có nonce cam kết hai chiều (Android ↔ Desktop và Android ↔ Android), hỗ trợ chế độ chờ ghép đôi, chế độ ẩn máy và hủy ghép đôi có hiệu lực ngay.
- Truyền 1 hoặc nhiều tệp, giữ nguyên cấu trúc thư mục con (`rel_path`), kiểm toàn vẹn từng khối 1 MiB kèm Merkle root, tự động nối lại khi mất kết nối (`resume` + nhật ký `.state`) với RAM giữ phẳng.
- Nhắn tin văn bản trực tiếp `chat_text` trên kết nối điều khiển.
- Nhận chia sẻ nhanh từ bất kỳ ứng dụng nào qua Android Share Sheet (`ACTION_SEND`, `ACTION_SEND_MULTIPLE`).
- Chạy `TeleportService` (Foreground Service) khi đang truyền hoặc đang mở phiên nhận tệp, hiển thị thông báo tiến độ kèm nút Hủy.
- Giao diện song ngữ (Tiếng Việt / English), hỗ trợ chế độ sáng/tối.

### Phạm vi `v2.1.0` (đồng bộ giao diện bản máy tính & hoàn thiện trải nghiệm di động)
- Đồng bộ hệ thiết kế từ bản máy tính: 24 token màu theo vai trò, 6 bộ màu nhấn (`mint` mặc định), bo góc, font tiêu đề Bricolage Grotesque, bộ biểu tượng Fluent sinh tự động bằng `tools/android_icons.py` có kiểm tra tự động ở `tests/packaging/test_android_design_parity.py`.
- Chuyển bố cục sang danh sách máy + thẻ **Máy này** (chia 2–3 cột trên màn rộng, ẩn IP thô trên mặt tiền — chạm để mở bảng địa chỉ IP), trang **Tìm máy mới** vòng tròn đồng tâm (bảng **Kết nối bằng IP** gọn qua biểu tượng địa cầu), màn **Thông tin máy** (ẩn mã máy/mã băm trong mục **Chi tiết bảo mật** thu gọn), hộp ghép đôi chống giả mã kèm đếm ngược và 4 mục **Cài đặt** (`Chung`, `Giao diện`, `Thiết bị & Riêng tư`, `Nâng cao`) đồng nhất bản máy tính.
- Bổ sung màn hình chào đầu tinh gọn (chọn tên máy + ngôn ngữ 3 lựa chọn `Theo hệ thống`/`Tiếng Việt`/`English`), hộp lời mời nhận nổi (`IncomingOfferDialog`), thông báo tương tác **Nhận / Từ chối** kèm biểu tượng thương hiệu `ic_stat_teleport`, Photo Picker, xem trước ảnh thu phóng (`pinch-to-zoom` + chạm đúp), danh sách mở rộng nhiều file kèm **Mở / Chia sẻ** từng file, nút **Gửi lại**, menu đính kèm `+` gộp gọn (kèm dán clipboard), tìm kiếm chat, nút cuộn `↓ Tin mới`, tự động nhận riêng từng máy, xóa lịch sử, Chờ ghép đôi khi ẩn máy, tự động nối lại (`PeerReconnectManager`), xếp hàng lượt truyền (`QUEUED`), tạo thư mục con theo lượt nhận, dọn phần nhận dở và lối tắt tối ưu pin.

### Để sang các bản sau (`v2.2.0+`)
- Quick Settings Tile gửi nhanh clipboard (do từ Android 10 trở lên hệ điều hành chặn ứng dụng đọc clipboard khi chạy nền).
- Truyền thông minh phần thay đổi Smart Delta (`delta_probe`, `delta_match`).
- Chuyền tay nội bộ nhiều máy (`swarm-v1`).
- Xuất và kiểm chứng biên lai truyền nhận ký số ngoại tuyến (`teleport-receipt-v1`).

---

## 3. Kiến trúc phân tầng Gradle (`core <- trust <- net <- app <- ui`)

Giữ nguyên ranh giới phụ thuộc một chiều của bản desktop ([architecture.md](../technical/architecture.md)) bằng 5 module Gradle tách biệt để trình biên dịch tự động chặn mọi phụ thuộc ngược:

| Module | Môi trường | Trách nhiệm chính |
|---|---|---|
| **`:core`** | Pure Kotlin JVM (sans-IO) | Không import `android.*`, không I/O mạng hay đĩa. Cài đặt toàn bộ `framing`, `messages` (kiểm chặt kiểu JSON, từ chối số thực cho `int`, giới hạn lồng 64 cấp, Base64 chuẩn có đệm `=`), `blocks` (khung khối 41/45 byte, khối 1 MiB), `merkle`, `bitfield`, `pairing` + `pairing_code`, `transfer`, `resume_state`, `filenames`, `discovery`, `keepalive`, `links`, `admission`. Kiểm thử trực tiếp bằng 10 tệp JSON trong [`tests/vectors/protocol_v1/`](../../tests/vectors/protocol_v1/README.md). |
| **`:trust`** | Android Library | Sinh cặp khóa ECDSA P-256 và chứng chỉ X.509 tự ký (`2000-01-01T00:00:00Z` đến `9999-12-31T23:59:59Z`, `CN=teleport-<device_id>`) bằng BouncyCastle. Không gọi `Security.addProvider(...)` toàn cục để tránh xung đột tên provider `"BC"` với bản BouncyCastle rút gọn có sẵn trên Android; dùng trực tiếp API đối tượng `org.bouncycastle` và bật R8 minify (`isMinifyEnabled = true`) ở bản release để tránh phình APK. Khóa riêng lưu trong bộ nhớ nội bộ (`filesDir`) và được mã hóa bọc bằng khóa AES nằm trong Android Keystore (không tạo trực tiếp cặp khóa danh tính bên trong Keystore vì một số máy OEM không hỗ trợ tùy biến mốc hiệu lực năm 9999). Quản lý `trusted.json` bằng ghi nguyên tử (ghi tệp tạm, `fsync`, đổi tên). Danh tính hỏng hoặc thiếu một nửa thì báo lỗi rõ ràng, không tự tạo mới. |
| **`:net`** | Android Library | Lắng nghe một cổng TCP mặc định `47474` (chọn cổng trống nếu bận). TLS 1.3 + mTLS với `wantClientAuth = true` (`CERT_OPTIONAL`). Cài `X509ExtendedTrustManager` đối chiếu chính xác byte DER với `trusted.json` và bỏ kiểm ngày hiệu lực (`NO_CHECK_TIME`); tạo `SSLContext` mới mỗi khi danh sách tin cậy đổi (đặc biệt khi `unpair` để vô hiệu hóa hoàn toàn khóa session ticket TLS 1.3 cũ) và kiểm tra `isTrusted(fingerprint)` đồng bộ trước khi bàn giao kết nối. Client kết nối điều khiển/dữ liệu ghim duy nhất chứng chỉ máy đích và so toàn bộ SHA-256 fingerprint trước khi gửi `hello`. Khám phá mDNS qua `NsdManager` kèm `WifiManager.MulticastLock` (chỉ giữ khóa khi màn hình Radar hoặc Chờ ghép đôi đang mở). |
| **`:app`** | Android Library | Điều phối `Node`, `PairingService`, `TransferManager` và bộ ghi đĩa tuần tự trên `Dispatchers.IO.limitedParallelism(1)` (vai trò tương đương `DiskExecutor` ở bản desktop). Quản lý vòng đời `TeleportService` (Foreground Service loại `dataSync`) khi đang truyền nhận tệp. |
| **`:ui`** | Android Application | Jetpack Compose (Material 3) đồng bộ hệ màu sáng kem ấm / tối đen-xám `#141416`, 6 bộ màu nhấn, chỉ dùng biểu tượng SVG nét đơn (`stroke-width` 1.8–2.0), không dùng emoji, song ngữ Việt/Anh. Xử lý Intent từ Android Share Sheet và màn hình chính (Danh sách máy, luồng chat + `chat_text`, Radar & Chờ ghép đôi, Hộp thoại ghép đôi, Cài đặt). |

---

## 4. Các bẫy kỹ thuật đặc thù của Android

1. **Wi-Fi nội bộ không có Internet bị chuyển hướng sang dữ liệu di động (4G/5G):**
   Khi điện thoại kết nối vào mạng LAN cô lập hoặc điểm phát Wi-Fi không có đường ra Internet, socket mặc định có thể bị Android định tuyến ra mạng di động. Mọi kết nối TCP đi ra trong `:net` phải lấy đối tượng `Network` có `TRANSPORT_WIFI` (hoặc `TRANSPORT_ETHERNET`) từ `ConnectivityManager` và tạo hoặc gắn socket qua `network.socketFactory` / `network.bindSocket(socket)`.
2. **TLS 1.3 session resumption trên Conscrypt:**
   Đặt `sessionContext.sessionCacheSize = 1` và `session.invalidate()` có thể không kịp ngăn Conscrypt phát `NewSessionTicket` ở TLS 1.3. Chốt chặn đáng tin cậy nhất là tạo lại `SSLContext` mới mỗi khi `unpair` (vô hiệu hóa hoàn toàn khóa ticket của context cũ), kết hợp đặt `sessionCacheSize = 1`, gọi `session.invalidate()` ngay sau bắt tay và kiểm tra lại `isTrusted(fingerprint)` đồng bộ trước khi bàn giao kết nối tương tự [protocol.md](../technical/protocol.md) mục 7.
3. **Giới hạn của `NsdManager` trên Android 10–12 (API 29–32):**
   Gọi `resolveService()` song song cho nhiều thiết bị trên API 29–32 sẽ ném lỗi `FAILURE_ALREADY_ACTIVE`. Tầng `:net` phải tách hai nhánh theo phiên bản API: dùng hàng đợi phân giải tuần tự trên API 29–32 và chuyển sang `registerServiceInfoCallback` trên API 33 trở lên.
4. **Hiệu năng, dung lượng gấp đôi tạm thời và tính toàn vẹn với Storage Access Framework (SAF) / `MediaStore`:**
   - **Chiều gửi:** đọc tuần tự từng khối 1 MiB trực tiếp từ `ContentResolver.openInputStream(uri)` hoặc `ParcelFileDescriptor` + `FileChannel`; tuyệt đối không chép tệp ra thư mục cache trước khi gửi để tránh cạn bộ nhớ lưu trữ khi gửi tệp nhiều GiB.
   - **Chiều nhận:** ghi tệp `.part` và nhật ký `.state` trong thư mục riêng của ứng dụng (`filesDir/.teleport/<transfer_id>/`) để có `FileChannel` chuẩn hỗ trợ seek ngẫu nhiên và `fsync` cho cơ chế nối lại. Chỉ sau khi kiểm tra Merkle root hợp lệ mới xuất tệp sang `Download/ZCL Teleport/` qua `MediaStore` (hoặc thư mục SAF người dùng đã chọn) rồi xóa tệp tạm. Vì bước sao chép tạm thời tiêu tốn **dung lượng gấp đôi** (giữ `.part` trong `filesDir` cùng bản đích ở `MediaStore` trước khi xóa `.part`), kiểm tra chỗ trống (`promised_bytes`) trước khi `accept` phải dự phòng thêm dung lượng cho bước xuất tệp (tránh nhận xong 100% mới lỗi hết bộ nhớ), giao diện cần hiển thị trạng thái "Đang lưu tệp..." trong lúc copy, dọn dẹp bản ghi dở nếu app tắt giữa chừng và đo kiểm hiệu năng `MediaStore.insert()` với thư mục nhiều tệp nhỏ (100 tệp) ở `G3`/`G5`.
5. **Hạn mức thực thi nền trên Android 14–15:**
   Android 15 giới hạn thời gian chạy Foreground Service loại `dataSync` và hệ điều hành siết chặt việc khởi động service từ nền (`ForegroundServiceStartNotAllowedException`). `TeleportService` chỉ chạy khi người dùng đang mở giao diện chờ nhận hoặc đang có lượt truyền hoạt động, và phải tự dừng gọn ngay khi mọi lượt truyền và thao tác ghi đĩa kết thúc.
6. **Giữ Wi-Fi hiệu năng cao và CPU thức khi truyền tệp lớn:**
   Khi người dùng tắt màn hình giữa lượt truyền 2–4 GiB, nhiều thiết bị đưa chip Wi-Fi vào trạng thái tiết kiệm pin gây sụt tốc độ hoặc rớt TCP dù Foreground Service vẫn chạy. `:app` phải giữ `WifiManager.WifiLock` (`WIFI_MODE_FULL_LOW_LATENCY`, từ API 29) và `PowerManager.PARTIAL_WAKE_LOCK` chỉ trong thời gian có lượt truyền đang chạy, và luôn giải phóng trong khối `finally` ngay khi hoàn tất hoặc hủy.

---

## 5. Lộ trình triển khai (10–12 tuần tới `v2.0.0`)

Đây là nơi duy nhất ghi trạng thái tiến độ của bản Android.

| Mã | Giai đoạn | Thời lượng | Đầu việc chính | Tiêu chí hoàn thành (Xong khi) | Trạng thái |
|---|---|---|---|---|---|
| **G0** | Khung dự án & CI | 1 tuần | (Đã xong bước tiền `G0`: cô lập `ci.yml`, `.gitignore`, `pyproject.toml` và hỗ trợ nhãn `Android` trên Desktop). Khởi tạo dự án Gradle đa module trong `android/` (`:core`, `:trust`, `:net`, `:app`, `:ui`), cấu hình lint (`ktlint`/`detekt`) và workflow `.github/workflows/android-ci.yml`. | CI build được debug APK và chạy unit test xanh; `:core` đọc được tệp từ `tests/vectors/protocol_v1/`. | Xong |
| **G1** | Lõi giao thức & Danh tính | 2 tuần | Cài đặt toàn bộ `:core` (sans-IO) và `:trust` (ECDSA P-256, chứng chỉ X.509 tự ký, bọc khóa qua Android Keystore, không `Security.addProvider`, `trusted.json` nguyên tử). | Vượt qua 100% 10 tệp vector trong `tests/vectors/protocol_v1/` trên JVM; sinh/đọc danh tính ổn định, báo lỗi rõ khi tệp danh tính hỏng. | Xong |
| **G2** | Mạng mTLS & Khám phá | 2 tuần | Cài `:net` (TCP + TLS 1.3 mTLS, `NO_CHECK_TIME`, dựng lại `SSLContext` khi `unpair`, `AdmissionGate`, `bindSocket` theo Wi-Fi/Ethernet, `NsdManager` + `MulticastLock`). | Kiểm thử liên thông trực tiếp Kotlin ↔ Python desktop `v1.9.0`: ghép đôi 6 số hai chiều, máy lạ bị chặn, hủy ghép đôi cắt kết nối ngay, thấy nhau qua mDNS và IP thủ công. | Xong |
| **G3** | Truyền file bền bỉ & Service | 2 tuần | Cài `:app` (`Node`, `TransferManager`, đọc stream SAF không tốn cache, ghi `.part`/`.state` nội bộ rồi xuất `MediaStore`/SAF kèm dự phòng chỗ trống gấp đôi, trạng thái đang lưu và dọn file dở, giữ/nhả `WifiLock` + `PARTIAL_WAKE_LOCK`, `TeleportService` Foreground Service). | Truyền tệp 2–4 GiB hai chiều Android ↔ Desktop giữ RAM phẳng; kịch bản 100 tệp nhỏ ổn định; ngắt Wi-Fi giữa chừng tự nối lại đúng khối thiếu; sửa 1 byte trong `.part` bị phát hiện và tải lại đúng khối đó. | Xong |
| **G4** | Giao diện Compose & Share Sheet | 2–3 tuần | Xây `:ui` (Danh sách máy, luồng chat + `chat_text`, Radar & Chờ ghép đôi, Hộp thoại ghép đôi, Cài đặt, chế độ sáng/tối, song ngữ Việt/Anh, Share Sheet `ACTION_SEND`/`ACTION_SEND_MULTIPLE`). | Dùng trọn vẹn không cần dòng lệnh; chia sẻ ảnh, video, thư mục hoặc văn bản từ ứng dụng khác sang máy tính và ngược lại mượt mà. | Xong |
| **G5** | Kiểm thử thực địa & Phát hành `v2.0.0` | 1–2 tuần | Đo thực tế trên máy Android thật (Wi-Fi router, Wi-Fi hotspot không Internet, chế độ tiết kiệm pin, tốc độ xuất `MediaStore`), soak test 50 lượt truyền liên tiếp, bật R8 minify + ký APK release, tạo workflow phát hành riêng (`.github/workflows/release-android.yml` theo tag `android-v*`, tách khỏi `release.yml` của Desktop) kèm `SHA256SUMS.txt` và hoàn thiện tài liệu hướng dẫn. | Ổn định trên thiết bị Android thật, phát hành chính thức tệp `.apk` qua tag `android-v2.0.0` kèm tài liệu hướng dẫn và sẵn sàng nộp F-Droid. | Xong |
| **G6** | Đồng bộ giao diện với bản máy tính (`v2.1.0`) | 1 tuần | Sửa lỗi lặp ActionBar hệ thống (`themes.xml`) và nhãn trạng thái thô; lấy `src/teleport/ui/theme.py` và `assets/icons` làm nguồn chuẩn cho 24 token màu, 6 màu nhấn (`mint` mặc định, ánh xạ màu cũ trong `AppSettings`), bo góc, font tiêu đề Bricolage Grotesque, bộ biểu tượng Fluent sinh bằng `tools/android_icons.py` và kiểm tra tự động ở `tests/packaging/test_android_design_parity.py`; bỏ thanh tab dưới sang trang chính danh sách máy + thẻ "Máy này" (chia 2–3 cột ở màn rộng), làm mới chat (mốc thời gian, giờ, loại file, tốc độ/thời gian còn lại), màn Thông tin máy, trang Tìm máy mới dạng vòng tròn, hộp ghép đôi đúng thứ tự chống giả mã mvp mục 7.2 kèm đếm ngược, và 4 mục Cài đặt đồng bộ bản máy tính. | Toàn bộ test Android (`:core`, `:app`, `:ui`), `ktlintCheck`, `detekt`, `:ui:assembleDebug` và `test_android_design_parity.py` xanh; giao diện điện thoại khớp bản máy tính khi kiểm thử thực địa. | Xong |
| **G7** | Tối ưu UX di động & hoàn thiện tính năng (`v2.1.0`) | 1 tuần | Khắc phục lỗi màu chữ tối (`LocalContentColor`), tràn bố cục màn 360 dp (`AccentSwatches`, `SegmentedControl`, `PairingCode`), lỗi kẹt ô tìm kiếm chat, lỗi không hiện nút dọn tệp tạm mồ côi và nhãn lỗi/trạng thái kỹ thuật thô; Radar vòng tròn đồng tâm thực thụ kèm thẻ nền đục và sheet **Kết nối bằng IP**, edge-to-edge, biểu tượng thông báo riêng `ic_stat_teleport` + icon theo OS (`ic_phone`/`ic_laptop`/`ic_desktop`), đơn vị `KB`/`MB`/`GB` dấu phẩy tiếng Việt, thống nhất từ `file` và ngôn ngữ `Theo hệ thống`; bổ sung màn hình chào đầu tinh gọn, hộp lời mời nhận nổi (`IncomingOfferDialog`), thông báo tương tác Nhận/Từ chối và mở thẳng cuộc trò chuyện, Photo Picker, xem trước ảnh hỗ trợ thu phóng (`pinch-to-zoom` + chạm đúp), danh sách mở rộng nhiều file kèm Mở/Chia sẻ từng file, nút Gửi lại, nút `+` đính kèm gộp gọn (kèm dán clipboard), tìm kiếm chat, nút cuộn `↓ Tin mới`, tự động nhận riêng từng máy, xóa lịch sử, Chờ ghép đôi khi ẩn máy, tự động nối lại (`RECONNECTING`), xếp hàng lượt truyền (`QUEUED`), tạo thư mục con theo lượt nhận, dọn phần nhận dở và lối tắt tối ưu pin trong Cài đặt. | Toàn bộ test Android (`:core`, `:app`, `:ui`), `ktlintCheck`, `detekt`, `:ui:assembleDebug`, `tools/android_icons.py --check` và `test_android_design_parity.py` xanh; kiểm thử mượt trên máy Android 360 dp chế độ Sáng/Tối. | Xong |

---

## 6. Checklist kiểm thử thực địa trên thiết bị Android thật (`G5` / `G7`)

- **Mạng Wi-Fi router gia đình/văn phòng:** Xác minh tìm thấy nhau qua `NsdManager`, ghép đôi 6 số hai chiều với máy tính, gửi/nhận tệp > 2 GiB giữ RAM ổn định.
- **Wi-Fi Hotspot không Internet:** Bật điểm phát di động trên Android cho máy tính kết nối vào, kiểm tra ghép đôi và truyền qua nhập tay `IP:cổng` khi không có Internet.
- **Ngắt mạng & khóa màn hình giữa chừng:** Tắt màn hình khi truyền tệp lớn để kiểm tra `TeleportService` + `WifiLock(WIFI_MODE_FULL_LOW_LATENCY)` + `PARTIAL_WAKE_LOCK`; bật tắt Wi-Fi giữa lượt truyền để xác minh nối lại đúng khối thiếu và tự động nối lại (`PeerReconnectManager`).
- **Xuất `MediaStore` & chọn thư mục SAF:** Kiểm tra trạng thái `"Đang lưu tệp..."` với nhiều tệp nhỏ, và kiểm tra quyền ghi bền vững qua `OpenDocumentTree`.
- **Giao diện & trải nghiệm `v2.1.0` trên máy thật:** Kiểm tra bố cục màn hẹp `360 dp` chế độ Sáng/Tối, màn hình chào đầu, Photo Picker, xem trước ảnh (lightbox), thông báo tương tác **Nhận / Từ chối** và chạm mở thẳng cuộc trò chuyện.
- **Sẵn sàng F-Droid & Release:** Kiểm tra `dependenciesInfo` đã tắt trong `android/ui/build.gradle.kts`, tệp metadata nằm đúng chuẩn `android/fastlane/metadata/android/{vi,en-US}/` (kèm `changelogs/20100.txt`), đã cấu hình đủ 4 GitHub Secrets ký APK (`ANDROID_KEYSTORE_BASE64`, `ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_ALIAS`, `ANDROID_KEY_PASSWORD`), và chạy khô workflow `.github/workflows/release-android.yml` trước khi đẩy tag `android-v2.1.0`.
