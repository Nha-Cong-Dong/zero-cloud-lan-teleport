# Bộ vector kiểm thử giao thức ZCL Teleport (`protocol = 1`)

Thư mục này chứa 10 tệp JSON tất định khóa hợp đồng định dạng trên dây, băm, tên tệp, clipboard và biên nhận của ZCL Teleport v1.x (dùng để kiểm thử chéo giữa bản Python chuẩn và các bản cài đặt ở ngôn ngữ khác như Kotlin/Android cho v2.0).

## Quy ước chung

- Mã hóa tệp: UTF-8 không BOM, `sort_keys=True`, thụt lề 2 khoảng trắng, kết thúc bằng một ký tự xuống dòng `\n`.
- Chuỗi nhị phân và digest: chữ hex thường (`[0-9a-f]+`), thứ tự byte mạng (big-endian) đối với các trường số nguyên như tiêu đề khung và chỉ số khối.
- Mã hóa Base64: chuẩn RFC 4648 kèm dấu đệm `=` bắt buộc và các bit đệm bằng `0` (`non-canonical base64` bị từ chối).
- JSON trên dây (`wire_hex`): `[uint32 big-endian độ dài N][N byte JSON UTF-8]`.
- Surrogate lẻ trong `clipboard_fp.json`: được biểu diễn bằng danh sách code point UTF-16 (`input_codepoints`) để tránh tệp vector JSON bị lỗi mã hóa UTF-8.

## Danh sách tệp

| Tệp | Module tham chiếu | Nội dung |
|---|---|---|
| `framing.json` | `teleport.core.framing` | Khung 4 byte + JSON UTF-8, giới hạn kích thước điều khiển/ghép đôi, giới hạn độ sâu lồng JSON 64 cấp. |
| `messages.json` | `teleport.core.messages` | Toàn bộ 33 loại message điều khiển (bao gồm `hello` với `os: "android"` và đủ capability `swarm-v1`/`pause-v1`/`stream-v1`/`multi-stream-v1`, `data_stream_open`, `resume.streams`, `transfer_pause`/`transfer_resume`), phân loại kết nối và các ca từ chối. |
| `blocks.json` | `teleport.core.blocks` | Công thức tính số khối/độ dài khối và mã hóa/giải mã header khối 41 byte (`0x02`) / 45 byte (`0x03` swarm, `0x04` stream bền vững). |
| `merkle.json` | `teleport.core.merkle` | Merkle root SHA-256 (0, 1, 2, 3, 4, 5, 7, 8 lá) với quy ước đẩy thẳng nút lẻ lên tầng trên. |
| `bitfield.json` | `teleport.core.bitfield` | Bitfield thứ tự MSB-first trong từng byte và quy tắc kiểm tra bit thừa bằng 0. |
| `pairing_code.json` | `teleport.core.pairing_code`, `teleport.trust.identity` | Cam kết nonce, mã ghép đôi 6 số, chứng minh giữ khóa ECDSA P-256 và xác thực chứng chỉ X.509 v3. |
| `discovery_txt.json` | `teleport.core.discovery` | Bản ghi mDNS TXT (cắt `name <= 200` byte UTF-8, `stealth`), lọc địa chỉ IPv4 LAN và từ chối bản ghi giả/hỏng. |
| `filenames.json` | `teleport.core.filenames` | Làm sạch tên tệp/đường dẫn tương đối, khử trùng tên, chặn ký tự Bidi/tên thiết bị Windows. |
| `clipboard_fp.json` | `teleport.core.clipboard` | Chuẩn hóa văn bản (`\r\n` -> `\n`), fingerprint văn bản/ảnh pixel, lọc nhạy cảm, chia và ráp mảnh clip. |
| `receipts.json` | `teleport.core.receipts`, `teleport.core.delta` | Biên nhận `teleport-receipt-v1` (canonical JSON + chữ ký ECDSA P-256) và dò/chỉ mục delta. |

## Kiểm tra và tái tạo

```powershell
python tools/verify_vectors.py --check
```

Chỉ chạy `--write` khi chủ đích bổ sung vector mới mà vẫn giữ nguyên `PROTOCOL_VERSION = 1`.
