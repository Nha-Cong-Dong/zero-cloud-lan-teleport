# Kế hoạch bản iOS (`v1.2.0`, unsigned `.ipa` & AltStore Source) — ZCL Teleport

> **Vai trò:** nguồn duy nhất cho các quyết định kỹ thuật đã chốt, kiến trúc SwiftPM, các bẫy kỹ thuật đặc thù của iOS và lộ trình phát triển bản iOS (`v1.0.0` – `v1.2.0` và các mốc sau).
> **Bản chính thức về kỹ thuật dùng chung:** đặc tả giao thức [protocol.md](../technical/protocol.md), phân tầng kiến trúc desktop [architecture.md](../technical/architecture.md), kế hoạch tổng thể [ke_hoach.md](ke_hoach.md) và bộ vector kiểm thử [`tests/vectors/protocol_v1/`](../../tests/vectors/protocol_v1/README.md).
> **Cập nhật:** 2027-01-01

---

## 1. Các quyết định đã chốt

| Hạng mục | Quyết định | Lý do & đánh đổi |
|---|---|---|
| Vị trí mã nguồn | **Monorepo tại thư mục `ios/`** ở gốc repo | Dùng trực tiếp 10 tệp JSON trong `tests/vectors/protocol_v1/` cho `swift test` và kiểm thử liên thông Python ↔ Swift trên cùng runner `macos-latest`. Cô lập luồng CI (`ci.yml` bỏ qua `ios/**`) và tách quy ước tag phát hành riêng (`ios-v*`). |
| Phiên bản iOS | **iOS 16.0+** | Có sẵn `NavigationStack`, Swift Concurrency (`async`/`await`, `actor`), `CryptoKit`, `Network.framework` TLS 1.3 và `PHPickerViewController`. |
| Ngôn ngữ & build | **Swift 5.10 + SwiftUI + SwiftPM + XcodeGen (`ios/project.yml`)** | Không commit `.xcodeproj` vào git; toàn bộ mã nguồn chỉnh sửa được trên mọi hệ điều hành và sinh project tự động bằng `xcodegen generate` trên macOS CI. |
| Giấy phép & phân phối | **`GPL-3.0-or-later`**, phát hành **unsigned `.ipa`** kèm `SHA256SUMS.txt` | Cài qua sideload (AltStore, SideStore, Sideloadly, TrollStore), miễn phí không cần Apple Developer và không vướng xung đột GPLv3 với App Store. Phụ thuộc ngoài duy nhất (`swift-certificates` / `swift-asn1`) là Apache-2.0. |
| Hợp đồng giao thức | **Chạy trực tiếp `protocol = 1`** | Khai báo `hello.os = "ios"`, tương thích 100% với bản Desktop và Android. |

---

## 2. Kiến trúc phân tầng SwiftPM (`TeleportCore <- TeleportTrust <- TeleportNet <- TeleportApp <- ZCLTeleport`)

| Module | Trách nhiệm chính |
|---|---|
| **`TeleportCore`** | Swift thuần sans-IO (không `Network`, `UIKit`, `SwiftUI`). Cài `Framing`, `Messages`, `Blocks`, `Merkle`, `Bitfield`, `PairingCode`, `PairingStateMachine`, `DiscoveryCore`, `Filenames`, `TransferCore`, `ResumeState`, `Keepalive`, `LinkTracker`, `AdmissionGate`, `ClipboardCore`, `ReceiptsCore`. Kiểm thử trực tiếp bằng 10 tệp vector `tests/vectors/protocol_v1/`. |
| **`TeleportTrust`** | ECDSA P-256 (`CryptoKit`), dựng & xác thực chứng chỉ X.509 v3 tự ký (`2000-01-01T00:00:00Z` → `9999-12-31T23:59:59Z`, `CN=teleport-<device_id>`) qua `swift-certificates`, lưu danh tính an toàn trong iOS Keychain (`SecIdentity`) và `trusted.json` nguyên tử. |
| **`TeleportNet`** | `Network.framework` (`NWListener`, `NWConnection`, `NWBrowser`). TLS 1.3 + mTLS (`CERT_OPTIONAL` cho server, ghim fingerprint cho client, bỏ kiểm ngày hiệu lực, tắt TLS session tickets), lọc IPv4 LAN qua `getifaddrs()`, chặn cellular cho kết nối LAN, và máy chủ HTTP LAN nhẹ `WebGuestServer` cho Web Guest. |
| **`TeleportApp`** | `TeleportNode` (`actor`), `DiskActor` (đọc/ghi đĩa tuần tự 1 MiB, `.part`/`.part.state` ở `Caches/.teleport/`, `moveItem` sang `Documents/ZCL Teleport/`, tiết lưu ghi `.part.state` theo chu kỳ 24 khối và `history.json` theo chu kỳ 2,5 s), `PairingService`, `SettingsStore`, `ChatHistoryStore`, quản lý `beginBackgroundTask` & `isIdleTimerDisabled`. |
| **`ZCLTeleport` (UI)** | SwiftUI đồng bộ 1:1 với Desktop/Android qua `tools/ios_icons.py` và `tests/packaging/test_ios_design_parity.py`: đủ 24 token màu sáng/tối (`#FAF7F2`/`#1B1A14`), 6 màu nhấn (`graphite` mặc định), 46 biểu tượng Fluent UI nét đơn, font tiêu đề `Bricolage Grotesque`, không emoji, song ngữ Việt/Anh (`AppCopy.swift`). Gồm `OnboardingView`, điều hướng thích ứng `NavigationSplitView`/`NavigationStack`, Danh sách máy (lọc/ghim/Share Sheet), Luồng chat & media (QuickLook, xem ảnh vuốt ngang, tìm kiếm, khay chờ, chụp ảnh, clipboard), `DeviceInfoView`, Radar + `QrDisplaySheet`/`QrScannerView`, `PairingSheet` chống giả mã, `IncomingOfferSheet`, `ReceiptViewerSheet`, `WebGuestView` và Cài đặt 4 mục. |

---

## 3. Lộ trình triển khai (`v1.0.0` – `v1.2.0`)

| Mã | Giai đoạn | Đầu việc chính | Trạng thái |
|---|---|---|---|
| **Tiền G0** | Chuẩn bị repo Desktop | Cô lập `ci.yml`/`pyproject.toml`/`.gitignore`, hỗ trợ nhãn & icon `iOS` trên Desktop, tạo `ke_hoach_ios.md`. | Xong |
| **G0** | Khung dự án & CI `.ipa` | Khởi tạo `ios/Packages/TeleportKit/Package.swift`, `ios/project.yml`, `Info.plist`, `.github/workflows/ios-ci.yml` và `release-ios.yml`. | Xong |
| **G1** | Lõi giao thức & Danh tính | Cài đặt `TeleportCore` (đồng bộ đủ 10/10 bộ vector `protocol_v1` trong `ProtocolVectorsTests.swift` gồm `messages.json` và `filenames.json`) và `TeleportTrust` (X.509 v3, Keychain `kSecAttrPublicKeyHash`, `trusted.json` nguyên tử không lưu khóa thô). | Đã sửa tĩnh (cần chạy `swift test` trên macOS CI) |
| **G2** | Mạng mTLS & Bonjour | Cài đặt `TeleportNet` (`NWListener` trích chứng chỉ riêng theo từng `NWConnection` sau `.ready`, `NWConnection` tuần tự đọc/timeout hủy sạch + Swift 5.10 `StrictConcurrency`, Bonjour thuần DNS-SD `NetService` không chọc TCP cổng 47474) và test liên thông Python ↔ Swift. | Đã sửa tĩnh (cần chạy `swift test` trên macOS CI) |
| **G3** | Điều phối & Truyền file | Cài đặt `TeleportApp` (`TeleportNode`, `DiskActor` xác minh đầy đủ Merkle root đối chiếu `complete`/`verified`, kiểm quyền `transfer.deviceId`, `PairingService` không deadlock timeout 60 s, nối lại `.part.state`). | Đã sửa tĩnh (cần chạy `swift test` trên macOS CI) |
| **G4** | Giao diện SwiftUI | Cài đặt `ios/App/` đồng bộ giao diện Desktop, song ngữ VI/EN, xuất unsigned `.ipa` trên CI. | Đã sửa tĩnh (cần build trên macOS CI) |
| **G5** | Hoàn thiện vận hành `v1.1.0` | Song ngữ VI/EN đầy đủ (`AppCopy`), đồng bộ 6 màu nhấn + `createSubfolderPerTransfer`, hàng đợi ngoại tuyến, `resume`/`verified`, `pause-v1`, luồng bền vững `stream-v1` (khung `0x04`), gửi thư mục đệ quy, quét mã QR (`AVCaptureSession`), Share Extension (`ios/ShareExtension/` + URL scheme `zclteleport://share-import` khóa chặt App Group `PendingShare`), nguồn AltStore/SideStore 1-chạm (`site/altstore-source.json` tự động đồng bộ kích thước `.ipa` trong `release-ios.yml`) và sao chép chẩn đoán an toàn. | Đã sửa tĩnh (cần xác minh trên macOS CI) |
| **G6** | Đồng bộ giao diện & tính năng `v1.2.0` | Khóa Design System 24 token + 46 icon Fluent UI + font `Bricolage Grotesque` + `AppIcon` (`tools/ios_icons.py`, `tests/packaging/test_ios_design_parity.py`); sửa `PhotosPicker` (giữ định dạng ảnh/video gốc) và khép kín Share Extension + App Groups; thêm `OnboardingView`, điều hướng thích ứng iPad/iPhone, lọc/ghim thiết bị, `QrDisplaySheet`, `PairingSheet` chống giả mã, `IncomingOfferSheet` + Luôn nhận, tìm kiếm chat, QuickLook, `MediaViewerView` vuốt ngang (`AVPlayer` giữ trong `@State`), chụp ảnh, khay xếp chờ, `DeviceInfoView` 3 tab thư viện, Cài đặt 4 mục đầy đủ, `ClipboardCore`, `ReceiptsCore`/`ReceiptViewerSheet` xác minh chữ ký + Merkle, và `WebGuestServer` (streaming, khóa IP 429, Cookie `HttpOnly`)/`WebGuestView`. | Đã sửa tĩnh (cần xác minh trên macOS CI) |
