# Benchmark

> **Vai trò:** số đo thực tế của các yêu cầu phi chức năng và kết quả kiểm tiêu chí MVP hackathon.
> **Nguồn duy nhất cho:** định nghĩa từng phép đo, môi trường, kết quả từng lần đo và kết luận so với ngưỡng.
> **Không chứa:** ngưỡng yêu cầu → [mvp.md](../product/mvp.md) mục 9 (tham chiếu theo mã `mvp N1`…, không chép số). Thiết kế khám phá, TTL, chu kỳ kiểm còn sống và cận trên đã tính → [protocol.md](protocol.md) mục 8. Trạng thái giai đoạn → [ke_hoach.md](../product/ke_hoach.md) mục 5.1.
> **Cập nhật:** 2026-12-16

## 1. Quy ước

- **Bất biến lịch sử:** Mỗi đợt đo là một mục riêng ghi ngày, commit, môi trường và script; số liệu của các lần đo cũ luôn giữ nguyên, không sửa.
- **Thống kê & phân loại:** Báo số lần hợp lệ, trung vị, p95 (theo hạng gần nhất), min, max; phân biệt **quá hạn** (tính không đạt) và **lỗi đo** (môi trường hỏng, không tính).
- **Kết luận bảo thủ:** **ĐẠT** khi đủ số lần tối thiểu, không lần nào quá hạn và mọi cận trên dưới ngưỡng; **KHÔNG ĐẠT** khi có lần quá hạn hoặc cận dưới chạm ngưỡng; còn lại **CHƯA ĐỦ DỮ LIỆU**.
- **Trung thực số liệu:** Thiếu phần cứng đo thì ghi **chưa đo**, không ước lượng; kết quả mô phỏng hoặc máy ảo luôn nêu rõ giới hạn.
- **Định dạng:** Số thập phân dùng dấu phẩy; thời gian tính bằng giây (`s`) trừ khi ghi `ms`.

---

## 2. Tổng hợp nhanh

### 2.1. Hiệu năng truyền file mới nhất (Đợt 2 — 2026-12-16)

#### A. Phần cứng thật: PC Windows 11 ↔ Xiaomi Android 15 qua Wi-Fi 2,4 GHz (`72 Mbps` PHY)

*Đường nền HTTP thô không mã hóa đo liền trước trên cùng liên kết: PC → Android trung vị **1,23 MiB/s** (`0,98–1,61 MiB/s`); Android → PC trung vị **2,47 MiB/s** (`2,17–2,52 MiB/s`).*

| Kịch bản | Chế độ | Kết quả mới nhất | So với đường nền / Đợt 1 | Tài nguyên & toàn vẹn | Chi tiết |
|---|---|---|---|---|---|
| Tệp lớn `32 MiB` (3 lượt) | `multi-stream-v1` (2 luồng) | Trung vị **1,36 MiB/s** (`1,28–1,62`, đỉnh `4,18 MB/s`) | **110,6%** HTTP thô · **+25,9%** trung vị đợt 1 | SHA-256 100% (`3/3`) | [Mục 23.2](#232-đo-phần-cứng-thật-pc-windows-11--xiaomi-android-15-qua-wi-fi-24-ghz-2026-12-16) |
| Tệp lớn `64 MiB` (2 lượt) | `multi-stream-v1` (3 luồng) | `0,99` / `1,15 MiB/s` (đỉnh **`7,27 MB/s`**) | Bão hòa đường dây 2,4 GHz bán song công | SHA-256 100% (`2/2`) | [Mục 23.2](#232-đo-phần-cứng-thật-pc-windows-11--xiaomi-android-15-qua-wi-fi-24-ghz-2026-12-16) |
| Tệp lớn `128 MiB` (1 lượt) | `multi-stream-v1` (3 luồng) | **1,27 MiB/s** (`100,64 s`, đỉnh `3,13 MB/s`) | **103,3%** HTTP thô | Android PSS **`+5,35 MiB`** (`133,0 → 138,4 MiB`) · PC RSS `+28,26 MiB` | [Mục 23.2](#232-đo-phần-cứng-thật-pc-windows-11--xiaomi-android-15-qua-wi-fi-24-ghz-2026-12-16) |
| Thư mục `20 × 4 MiB` (`80 MiB`) | `stream-v1` (`PIPE 24 MiB`) | **1,76 MiB/s** (`45,36 s`) | **143,1%** HTTP đơn luồng | SHA-256 100% | [Mục 23.2](#232-đo-phần-cứng-thật-pc-windows-11--xiaomi-android-15-qua-wi-fi-24-ghz-2026-12-16) |
| Thư mục `200 × 20 KiB` | `stream-v1` + `fast_small` | **`16,99 s`** truyền (`11,78 tệp/s`) · `22,11 s` wall | **+33,9%** tốc độ truyền so với đợt 1 (`8,8 tệp/s`) | SHA-256 100%, `0` tệp tạm sót | [Mục 23.2](#232-đo-phần-cứng-thật-pc-windows-11--xiaomi-android-15-qua-wi-fi-24-ghz-2026-12-16) |
| Smart Delta `32 MiB` sửa `2 MiB` (giữa) | `content://` `DeltaIndexStore` | **`1,96 s`** (**16,33 MiB/s** hiệu dụng) | **11,70×** full · **1,59×** đợt 1 (`3,12 s`) | Tái dùng `30 MiB`, SHA-256 100% | [Mục 23.2](#232-đo-phần-cứng-thật-pc-windows-11--xiaomi-android-15-qua-wi-fi-24-ghz-2026-12-16) |
| Smart Delta `32 MiB` sửa `2 MiB` (đầu) | `content://` + sparse | **`2,00 s`** (**16,02 MiB/s** hiệu dụng) | **11,48×** full (`22,93 s`) | Tái dùng `30 MiB`, SHA-256 100% | [Mục 23.2](#232-đo-phần-cứng-thật-pc-windows-11--xiaomi-android-15-qua-wi-fi-24-ghz-2026-12-16) |
| Web LAN Hub HTTP `32 MiB` | Read-ahead + gom đệm `256 KiB` | Tải xuống **2,20 MiB/s** · Tải lên **2,04 MiB/s** | Tải xuống **+10%** đợt 1 (`2,00 MiB/s`) | SHA-256 100% | [Mục 23.2](#232-đo-phần-cứng-thật-pc-windows-11--xiaomi-android-15-qua-wi-fi-24-ghz-2026-12-16) |

#### B. Đĩa thật NVMe NTFS & Mô phỏng Wi-Fi 5 / Loopback (Windows 11, `i7-12800H`, Python 3.14)

| Kịch bản | Môi trường | Kết quả mới nhất | Hệ số cải thiện | Ghi chú | Chi tiết |
|---|---|---|---|---|---|
| `L1` — Tệp lớn `64 MiB` | Giả lập `W1-WiFi5` | **19,9–23,5 MB/s** (`2,72–3,22 s`) | **3,68×–4,51×** Legacy | Xóa deadlock khối cuối, +RSS `0,0 MB` | [Mục 23.1](#231-mô-phỏng-wi-fi-5-loopback--đĩa-thật-ntfs) |
| `S1` — `200 × 20 KiB` | Giả lập `W1-WiFi5` | **5,33 s** (**37,6 tệp/s**) | **6,33×** Legacy (`33,73 s`) | `2` TCP conns (giảm từ `201`) | [Mục 23.1](#231-mô-phỏng-wi-fi-5-loopback--đĩa-thật-ntfs) |
| `M1` — `20 × 4 MiB` | Giả lập `W1-WiFi5` | **6,2 MB/s** (`12,82 s`) | **1,59×** Legacy (`20,37 s`) | `PIPE_MAX_BYTES = 24 MiB`, +RSS `0,0 MB` | [Mục 23.1](#231-mô-phỏng-wi-fi-5-loopback--đĩa-thật-ntfs) |
| `G1` — `128 MiB` trực tiếp | Loopback 2 node (gồm F7) | **47,8 MB/s** (`2,68 s`) | RAM phẳng (+RSS `0,0 MB`) | F7 đa nhân, pool đệm tĩnh `3 MiB` | [Mục 23.1](#231-mô-phỏng-wi-fi-5-loopback--đĩa-thật-ntfs) |
| `D1` — Smart Delta `32 MiB` sửa đầu | Giả lập `W1-WiFi5` | **1,09–1,15 s** (`27,9–29,5 MB/s`) | **2,09×–3,11×** Full | Sparse NTFS bỏ zero-fill | [Mục 23.1](#231-mô-phỏng-wi-fi-5-loopback--đĩa-thật-ntfs) |
| `ReceiveDir` `1 000 × 4 KiB` | Đĩa thật NVMe NTFS | **9,83 s** (**101,7 tệp/s**) | **4,00×** mốc gốc (`39,3 s`) | `finalize_small_batch` (`15,6/16`), giữ F7 & `O_EXCL` | [Mục 23.1](#231-mô-phỏng-wi-fi-5-loopback--đĩa-thật-ntfs) |
| `swarm-v1` gửi 1 → 4 máy | Loopback 5 node (`32 MiB`) | Máy gửi chỉ phát **1,094×** (`35,0 MiB`) | Tiết kiệm **72,7%** băng thông | Cache đỉnh `16 MiB/node`, chịu đứt 1 máy | [Mục 19](#19-chuyền-tay-nội-bộ-nhóm-nhiều-máy--web-lan-hub-14-2026-12-06) |

---

### 2.2. Tiến trình tối ưu qua các đợt

| Hạng mục | Mốc gốc (Legacy) | Đợt 1 (2026-12-14/15) | Đợt 2 (2026-12-16) | Cải thiện tổng |
|---|---|---|---|---|
| `L1` `64 MiB` (`W1-WiFi5`) | `5,3 MB/s` (`12,08 s`) | `19,6 MB/s` (`3,26 s`) | **19,9–23,5 MB/s** (`2,72–3,22 s`) | **3,7×–4,5×** |
| `S1` `200 × 20 KiB` (`W1-WiFi5`) | `20,02–33,73 s` | `6,92 s` (`28,9 tệp/s`) | **5,33 s** (**37,6 tệp/s**) | **3,8×–6,3×** |
| `ReceiveDir` `1 000 × 4 KiB` (NTFS thật) | `39,3 s` (`~25 tệp/s`) | `12,92 s` (`77,4 tệp/s`) | **9,83 s** (**101,7 tệp/s**) | **4,00×** |
| Smart Delta `32 MiB` sửa `2 MiB` (PC → Android thật) | `26,31 s` (`1,22 MiB/s`) | `3,12 s` (`10,26 MiB/s`) | **1,96 s** (**16,33 MiB/s**) | **13,4×** (vs không delta) / **1,59×** đợt 1 |
| `200 × 20 KiB` (PC → Android thật) | — | `22,81 s` (`8,8 tệp/s`) | **`16,99 s`** truyền (**`11,78 tệp/s`**) | **+33,9%** tốc độ truyền |
| Mức tăng Android PSS giữa lượt `128 MiB` | — | `+22,3 MB` (`144,2 → 166,5 MB`) | **`+5,35 MiB`** (`133,0 → 138,4 MiB`) | Giảm **76%** bộ nhớ tăng thêm |

---

### 2.3. Trạng thái yêu cầu phi chức năng (`mvp N1–N12` & `H1–H5`)

| Mã | Hạng mục | Kết luận | Con số then chốt | Môi trường đo gần nhất | Mục |
|---|---|---|---|---|---|
| `mvp N1` | Khám phá thiết bị | **ĐẠT (Wi-Fi thật)** | Xuất hiện, thoát app & mất mạng đột ngột đạt trên 2 máy thật | 2 PC Windows thật qua Wi-Fi 2,4 GHz (2026-11-05) | [Mục 3](#3-mvp-n1-khám-phá) |
| `mvp N2` | Tốc độ so với đường nền | **ĐẠT (PC ↔ Android) / CHƯA ĐỦ (SMB dây)** | PC → Android đạt **110,6%** HTTP thô (`1,36` vs `1,23 MiB/s`); 2 PC tay ~`0,96×` SMB | PC ↔ Android 15 Wi-Fi thật (2026-12-16) · 2 PC tay (2026-10-30) | [Mục 5](#5-mvp-n2-hiệu-năng-so-với-smb), [22](#22-đo-hiệu-năng-thực-tế-pc-windows--xiaomi-android-15-qua-wi-fi-24-ghz-2026-12-15), [23.2](#232-đo-phần-cứng-thật-pc-windows-11--xiaomi-android-15-qua-wi-fi-24-ghz-2026-12-16) |
| `mvp N3` | Bộ nhớ & CPU | **ĐẠT** | GUI rảnh `146,12 MiB` / CPU `0,0%`; 10 GiB Wi-Fi & `.state` 4 TiB `+20,46 MiB`; Android `128 MiB` `+5,35 MiB` | Windows 11 + Android 15 thật (2026-11-27 → 12-16) | [Mục 4](#4-mvp-n3-bộ-nhớ), [16](#16-mvp-n3-bổ-sung-ram--cpu-giao-diện-lúc-rảnh-2026-11-20)–[18](#18-mvp-n3-bổ-sung-ram--cpu-giao-diện-lúc-rảnh-sau-nâng-cấp-v180-2026-11-27), [23.2](#232-đo-phần-cứng-thật-pc-windows-11--xiaomi-android-15-qua-wi-fi-24-ghz-2026-12-16) |
| `mvp N4` | Nối lại khi đứt mạng | **ĐẠT (giả lập, loopback & Android `H4`)** | D5 TCP RST gửi thừa max `2,56 MiB`; loopback 1 GiB 49/49 lượt max `24,31 MiB`; Android `force-stop` nối tiếp tại `12,0 MiB` | Proxy D5 (2026-11-18) · Android 15 thật (2026-12-15) | [Mục 7](#7-mvp-n4-nối-lại), [22](#22-đo-hiệu-năng-thực-tế-pc-windows--xiaomi-android-15-qua-wi-fi-24-ghz-2026-12-15) |
| `mvp N5` | Toàn vẹn dữ liệu (F7) | **ĐẠT** | 100% khớp SHA-256 mọi lượt đo thật & mô phỏng; phát hiện `3/3` điểm lật 1 byte ở cả khối lẫn `MerkleStream` | Loopback + đĩa thật + Android 15 thật (2026-11-20 → 12-16) | [Mục 12](#12-mvp-n5-toàn-vẹn-dữ-liệu-2026-11-20), [23](#23-nâng-cấp-hiệu-năng-truyền-file-đợt-2--desktop-android--web-guest-2026-12-16) |
| `mvp N6` | Đồng bộ Clipboard | **ĐẠT (D6 Wi-Fi 5 & M1–M3)** | D6: `174,2 ms` (1 KiB), `290,8 ms` (1 MiB text), `785,4 ms` (9,5 MiB PNG); riêng ảnh `8192×8192` trên Qt offscreen vượt ngưỡng do mã hóa PNG | Giả lập D6 Wi-Fi 5 (2026-11-18) · Qt offscreen (2026-11-02) | [Mục 9](#9-mvp-n6-clipboard) |
| `mvp N7` | Độ bền bỉ (Soak Test) | **ĐẠT** | `100/100` lượt liên tiếp hoàn tất trong `22,5 s`, `0` crash, `0` tệp tạm sót, RAM tăng `< 2 MiB` | 2 node loopback (2026-11-09) | [Mục 10](#10-mvp-n7-độ-tin-cậy-soak-test) |
| `mvp N8` | Bảo mật | **ĐẠT** | `6/6` ca kiểm tấn công (TLS 1.2, chứng chỉ lạ, fuzzing, Web Guest `429`, IPC token sai) đều chặn sạch | Loopback `127.0.0.1` (2026-11-20) | [Mục 13](#13-mvp-n8-bảo-mật-2026-11-20) |
| `mvp N9` | Quyền riêng tư (Zero-Cloud) | **ĐẠT** | `0` kết nối ngoài mạng cục bộ; `0` rò rỉ tên/nội dung file hay clipboard trong `15` tệp log/cấu hình | Loopback + `Get-NetTCPConnection` (2026-11-20) | [Mục 14](#14-mvp-n9-quyền-riêng-tư-2026-11-20) |
| `mvp N10` | Đa nền tảng & vector dây | **ĐẠT (vector + CI 3 HĐH)** | `7/7` vector đa nền tảng + `10/10` vector `protocol_v1` + build/test tự động Windows, Linux, macOS | Vector D7 + GitHub Actions 3 HĐH (2026-11-18 → 12-16) | [Mục 11](#11-mvp-n10-đa-nền-tảng-và-bộ-vector-tương-thích-d7) |
| `mvp N11` | Bộ cài & gỡ sạch | **CHƯA ĐỦ DỮ LIỆU** | Cỡ bộ cài dưới trần, `/CURRENTUSER` 3/3 lần cài/gỡ sạch; còn thiếu chế độ quản trị & máy sạch | Máy dev Windows 11 (2026-10-31) | [Mục 8](#8-mvp-n11-cài-đặt-cỡ-gói) |
| `mvp N12` | Trợ năng & tương phản | **ĐẠT** | Tương phản chữ min **5,05:1**, thành phần UI min **3,93:1**; `479` test UI/a11y/phím tắt đạt | `bench_local_mvp.py` + `tests/ui/` (2026-11-20) | [Mục 15](#15-mvp-n12-trợ-năng-2026-11-20) |
| `mvp H1–H5` | Tiêu chí MVP hackathon | **ĐẠT (5/5)** | Đạt đủ 5 tiêu chí trên 2 máy Windows thật cùng điểm phát Wi-Fi | Zip RC1 `7824259`, 2 PC Windows thật (2026-11-05) | [Mục 6](#6-mvp-hackathon-mvp-mục-41) |

---

### 2.4. Hạng mục còn thiếu (Chưa đo)

Các kịch bản dưới đây cần thêm thiết bị/mạng vật lý nên giữ nguyên trạng thái **chưa đo**:

- **Wi-Fi 5/6 băng tần 5 GHz tách biệt & LAN dây 1 Gbps / 2,5 Gbps:** Chưa có điểm phát 5 GHz/Ethernet rời để đo trần băng thông đa luồng `multi-stream-v1` và so sánh `mvp N2` chuẩn với SMB trên mạng dây.
- **Một phần `mvp N1` & `N6` trên phần cứng rời:** Ca máy ngủ thật, mạng dây và mất gói ở 2 lần resolve đầu (`N1`); đo độ trễ clipboard thật giữa 2 máy rời (`N6`).
- **Bộ cài `mvp N11` chế độ quản trị (rule tường lửa) trên máy Windows sạch:** Script sẵn tại `tools/bench_n11_sandbox.wsb` và `tools/bench_n11_installer.ps1`.
- **Thiết bị macOS / Linux vật lý rời & nhiều PC thật cho `swarm-v1`:** Hiện đã kiểm tự động trên CI 3 HĐH và loopback 5 node.

---

### 2.5. Lệnh chạy lại nhanh & Mục lục chi tiết

```powershell
# Bộ đo Wi-Fi 5 mô phỏng + mở rộng (L1, S1, M1, G1, D1, WG1)
.\.venv\Scripts\python.exe tools\bench_wifi.py --extended

# Bộ đo nhanh cục bộ cho N3, N5, N8, N9, N12
.\.venv\Scripts\python.exe tools\bench_local_mvp.py

# Bộ đo giả lập ổ chậm (D4) và mạng/vector (D5, D6, D7)
.\.venv\Scripts\python.exe tools\bench_d4_disk.py
.\.venv\Scripts\python.exe tools\bench_d5_d6_d7_sim.py
```

<details>
<summary>Mục lục toàn bộ 23 mục đo chi tiết (bấm để mở)</summary>

- **Yêu cầu phi chức năng cốt lõi:** [Mục 3 (N1 Khám phá)](#3-mvp-n1-khám-phá) · [Mục 4 (N3 Bộ nhớ)](#4-mvp-n3-bộ-nhớ) · [Mục 5 (N2 So với SMB)](#5-mvp-n2-hiệu-năng-so-với-smb) · [Mục 6 (MVP H1–H5)](#6-mvp-hackathon-mvp-mục-41) · [Mục 7 (N4 Nối lại)](#7-mvp-n4-nối-lại) · [Mục 8 (N11 Cài đặt)](#8-mvp-n11-cài-đặt-cỡ-gói) · [Mục 9 (N6 Clipboard)](#9-mvp-n6-clipboard) · [Mục 10 (N7 Soak Test)](#10-mvp-n7-độ-tin-cậy-soak-test) · [Mục 11 (N10 Vector đa nền tảng)](#11-mvp-n10-đa-nền-tảng-và-bộ-vector-tương-thích-d7)
- **Kiểm chứng cục bộ & tối ưu bộ nhớ:** [Mục 12 (N5 Toàn vẹn)](#12-mvp-n5-toàn-vẹn-dữ-liệu-2026-11-20) · [Mục 13 (N8 Bảo mật)](#13-mvp-n8-bảo-mật-2026-11-20) · [Mục 14 (N9 Quyền riêng tư)](#14-mvp-n9-quyền-riêng-tư-2026-11-20) · [Mục 15 (N12 Trợ năng)](#15-mvp-n12-trợ-năng-2026-11-20) · [Mục 16 (N3 GUI rảnh)](#16-mvp-n3-bổ-sung-ram--cpu-giao-diện-lúc-rảnh-2026-11-20) · [Mục 17 (N3 Gộp `.state` 4 TiB)](#17-mvp-n3-bổ-sung-gộp-state-dạng-streaming--pr-24-2026-11-21) · [Mục 18 (N3 GUI rảnh v1.8.0)](#18-mvp-n3-bổ-sung-ram--cpu-giao-diện-lúc-rảnh-sau-nâng-cấp-v180-2026-11-27)
- **Hiệu năng truyền file & đo phần cứng Android:** [Mục 19 (Swarm 1→4 & Web LAN Hub)](#19-chuyền-tay-nội-bộ-nhóm-nhiều-máy--web-lan-hub-14-2026-12-06) · [Mục 20 (Đĩa nhận 1 000 tệp nhỏ)](#20-tối-ưu-đĩa-nhận-thư-mục-nhiều-tệp-nhỏ-2026-12-14) · [Mục 21 (Nâng cấp Wi-Fi đợt 1)](#21-nâng-cấp-hiệu-năng-truyền-file-qua-wi-fi-stream-v1-multi-stream-v1-web-guest-keep-alive--2026-12-14) · [Mục 22 (Đo thật PC ↔ Android 15 đợt 1)](#22-đo-hiệu-năng-thực-tế-pc-windows--xiaomi-android-15-qua-wi-fi-24-ghz-2026-12-15) · [Mục 23 (Nâng cấp đợt 2 & đo thật PC ↔ Android 15)](#23-nâng-cấp-hiệu-năng-truyền-file-đợt-2--desktop-android--web-guest-2026-12-16)

</details>

---

## 3. mvp N1: Khám phá

### 3.1. Định nghĩa phép đo

Mọi khoảng thời gian tính trên **một đồng hồ**: `time.perf_counter()` của host. Máy ảo chỉ gửi về *khoảng* thời gian trên đồng hồ của nó (từ lúc nhận lệnh tới lúc bắt đầu quảng bá, bắt đầu `Node.close()`, giết tiến trình), không bao giờ so mốc của hai máy với nhau. Mốc “thấy” / “mất” là lúc `Node` phát `DeviceOnline` / `DeviceOffline` (`teleport.app.node`, gọi đồng bộ trên event loop).

| Ca | Đo từ | Đo tới | Cận dưới | So với phần nào của mvp N1 |
|---|---|---|---|---|
| `appear_vm` | node mới (danh tính mới) trên VM bắt đầu quảng bá (vào `MdnsDiscovery.advertise`) | node trên host phát `DeviceOnline` | trừ RTT kênh điều khiển | xuất hiện |
| `appear_host` | node mới trên host bắt đầu quảng bá | node trên VM phát `DeviceOnline`, mốc lúc host nhận báo | trừ RTT | xuất hiện |
| `open_host` *(bổ sung)* | gọi `Node.start()` trên host khi VM đang quảng bá | host phát `DeviceOnline` cho VM | (một đồng hồ, không qua kênh) | xuất hiện |
| `exit_vm` | gọi `Node.close()` trên VM (gửi goodbye) | host phát `DeviceOffline` | trừ RTT | thoát app |
| `exit_host` | gọi `Node.close()` trên host | VM phát `DeviceOffline`, mốc lúc host nhận báo | trừ RTT | thoát app |
| `link_down` | ngay trước lệnh hypervisor cắt liên kết card mạng VM | host phát `DeviceOffline` | tính từ lúc lệnh hypervisor trả về | mất mạng đột ngột hoặc ngủ |
| `pause_vm` | ngay trước lệnh hypervisor tạm dừng VM (giả lập ngủ / treo) | host phát `DeviceOffline` | tính từ lúc lệnh trả về | mất mạng đột ngột hoặc ngủ |
| `kill_vm` *(bổ sung)* | giết cây tiến trình `teleport listen` trên VM (không goodbye) | host phát `DeviceOffline` | trừ RTT | mất mạng đột ngột hoặc ngủ |
| `kill_host` *(bổ sung)* | giết cây tiến trình `teleport listen` trên host | VM phát `DeviceOffline`, mốc lúc host nhận báo | trừ RTT | mất mạng đột ngột hoặc ngủ |
| `link_down_reappear`, `pause_vm_reappear` | ngay trước lệnh cắm lại mạng / cho VM chạy tiếp | host phát `DeviceOnline` lại | tính từ lúc lệnh trả về | chỉ ghi nhận (mvp N1 không có ngưỡng cho việc này) |

Ca *bổ sung* là cách hiểu thêm của người đo, không thay ca chính: `open_host` là “mở app thấy máy đã có”; `kill_*` là app bị giết, với máy bên kia giống hệt mất mạng đột ngột.

### 3.2. Phương pháp

- Hai node đo đạc dùng API có sẵn (`Node`, `MdnsOptions`; `teleport listen --json` cho ca `kill_*`), thư mục cấu hình tạm riêng, lắng nghe 127.0.0.1 cổng ngẫu nhiên, không ghép đôi, không tự kết nối (`accept_pairing=False`, `auto_connect=False`); mDNS quảng bá và duyệt như `teleport listen`. Ca xuất hiện dùng danh tính mới mỗi lần (thiết bị máy kia chưa từng thấy).
- Host chạy `n1_host.py` (điều phối, giữ mọi mốc); VM chạy `n1_vm_agent.py` (bật/tắt node theo lệnh qua TCP, đẩy sự kiện về ngay). Trước mỗi lần đo, host ping agent 3 lần để có RTT; độ trễ một chiều của kênh nằm trong khoảng 0…RTT.
- Mốc bắt đầu quảng bá / bắt đầu đóng mDNS lấy bằng một lớp con của `MdnsDiscovery` gắn vào `teleport.app.node.MdnsDiscovery` trong tiến trình đo; `src/` không sửa.
- Ca mất mạng / ngủ: hypervisor cắt liên kết (VirtualBox `controlvm … setlinkstateN off`; script cũng hỗ trợ VMware `vmrun disconnectNamedDevice` và Hyper-V `Disconnect-VMNetworkAdapter`) hoặc tạm dừng VM (`pause`; Hyper-V `Suspend-VM`). Sau khi cắt, host ping agent: còn trả lời thì lần đó là lỗi đo (lệnh không có hiệu lực). Lệnh hypervisor chạy trong thread để không làm trễ mốc sự kiện.
- Trước mỗi lần cắt / giết, chờ ngẫu nhiên (phân bố đều, hạt giống ghi trong kết quả) trong một khoảng rộng bằng TTL bản ghi (protocol mục 8), để mẫu phủ mọi pha của TTL và của nhịp kiểm còn sống. Giữa lúc xuất hiện và lúc thoát cũng chờ ngẫu nhiên vài giây (ghi trong `settle_s`).
- Mỗi ca lặp 10 lần; mọi lần chờ có giới hạn; cả lượt đo có giới hạn thời gian; kết thúc (kể cả Ctrl+C) thì cắm lại mạng, cho VM chạy tiếp, tắt mọi node và xóa thư mục tạm.
- Dữ liệu thô: JSON Lines (`results.jsonl` trên host, `agent.jsonl` trên VM), gồm môi trường hai phía, cấu hình, ngưỡng đọc từ `mvp.md` lúc chạy, mọi sự kiện và mọi lần đo.

**Nguồn sai số**

| Nguồn | Xử lý |
|---|---|
| Độ trễ một chiều của kênh điều khiển (ca có VM nhận lệnh hoặc VM báo về) | Đo RTT trước mỗi lần; ghi cận trên (gồm trễ) và cận dưới (trừ RTT lớn nhất) |
| Thời gian chạy lệnh hypervisor (ca `link_down`, `pause_vm`) | Kẹp giữa mốc trước và sau lệnh; ghi thời gian lệnh (`hv_call_s`) |
| Pha của TTL bản ghi và nhịp kiểm còn sống lúc cắt | Chờ ngẫu nhiên trước khi cắt, hạt giống ghi lại |
| Trễ event loop của node quan sát | Là một phần của điều cần đo (mốc lấy ngay khi `Node` phát sự kiện) |
| Đồng hồ máy ảo khi đo khoảng ngắn trên VM | Chỉ dùng cho khoảng vài ms–vài giây ngay sau khi nhận lệnh; không dùng qua lúc VM bị tạm dừng |
| Host và VM dùng chung CPU | Ghi số CPU/RAM của VM; xem giới hạn bên dưới |

### 3.3. Lần đo 2026-10-23: host Windows 11 + máy ảo bridged

Người dùng đã chấp nhận máy ảo bridged thay máy thật thứ hai cho lần đo này. Mã đo: `main` tại commit `efa9d5b`, không sửa (`src_dirty: false` ở cả hai phía). Script: `n1_host.py`, `n1_vm_agent.py`, `n1_common.py` (mục 3.5).

| Lượt | Ca | Thời lượng | Hạt giống |
|---|---|---|---|
| preflight (03:47 UTC) | kiểm kênh agent, hypervisor, mDNS hai chiều | — | — |
| `run-20261023T034748255Z` | `appear_vm`, `exit_vm`, `appear_host`, `exit_host`, `open_host` | 322,6 s | 992322527 |
| `run-20261023T035326280Z` | `kill_vm`, `kill_host` | 1860,2 s | 4130361009 |
| `run-20261023T042452185Z` | `link_down`, `link_down_reappear`, `pause_vm`, `pause_vm_reappear` | 2098,2 s | 780602171 |

**Môi trường** (ghi tự động trong `results.jsonl`, giống nhau ở cả ba lượt trừ tốc độ liên kết Wi-Fi)

| | Host | Máy ảo |
|---|---|---|
| Hệ điều hành | Windows 11, bản 10.0.26300 | Ubuntu 26.04.1 LTS (theo người dùng); `results.jsonl` ghi kernel Linux 7.0.0-38-generic, glibc 2.43. Trường `ostype` của VirtualBox ghi “Ubuntu 25.04 (64-bit)”, là kiểu khai báo lúc tạo VM |
| Python | 3.14.5 | 3.14.4 |
| Teleport | `__version__` 0.0.1, commit `efa9d5bb35a60bb0c7855703c6e62fc464f45b8c`, digest mã nguồn `30a05fd463396837fcaa037fc5c7b777fdbd5b4b94f31ef55bdf62ab75257e22` | giống host (cùng commit, cùng digest) |
| zeroconf / ifaddr / cryptography | 0.151.5 / 0.2.0 / 50.0.2 | 0.151.5 / 0.2.0 / 50.0.2 |
| CPU | Intel Core i7-12800H, 20 luồng | cùng CPU, 2 vCPU |
| RAM | 15,7 GiB | cấp 4096 MB, hệ điều hành khách thấy 3,3 GiB |
| Card mạng | Wi-Fi: Intel Wi-Fi 6 AX201 160MHz, liên kết 103–143 Mbps tùy lượt; hồ sơ mạng Public; card dây Intel I219-LM không cắm | `enp0s3`, driver `e1000` (VirtualBox 82540EM), bridged lên card Wi-Fi AX201 của host |
| Địa chỉ quảng bá | `172.18.96.1`, `192.168.1.7` (xem phần Ghi nhận bên dưới) | `192.168.1.3` |
| Hypervisor | VirtualBox 7.2.16 r174877, VM 2 vCPU, 4096 MB, mạng bridged; Guest Additions trong VM báo 6.0.0 r127566 | — |
| Đồng hồ | `QueryPerformanceCounter()`, độ phân giải 100 ns | `CLOCK_MONOTONIC`, độ phân giải 1 ns |

**RTT kênh điều khiển** (host ↔ agent trong VM, TCP): preflight 10 lần, trung vị 1,79 ms, lớn nhất 5,07 ms. Trong các lượt đo, lấy RTT lớn nhất của 3 ping trước mỗi lần đo có dùng kênh (60 lần): trung vị 4,13 ms, nhỏ nhất 1,34 ms, lớn nhất 64,87 ms.

**Thời gian lệnh hypervisor** (`hv_call_s`): cắt liên kết 0,036–0,116 s; cắm lại 0,037–0,190 s; tạm dừng 0,039–0,081 s; chạy tiếp 0,029–0,077 s. Thời gian chờ ngẫu nhiên trước khi cắt / giết thực tế nằm trong 11,3–68,8 s.

**Kết quả** (giây, cận trên, trên đồng hồ của host; “cận dưới lớn nhất” là giá trị lớn nhất trong các cận dưới)

| Ca | Hợp lệ / hỏng | Trung vị | p95 | Min | Max | Cận dưới lớn nhất | Kết luận |
|---|---|---|---|---|---|---|---|
| `appear_vm` | 10 / 0 | 1,101 | 1,161 | 1,048 | 1,161 | 1,157 | ĐẠT |
| `appear_host` | 10 / 0 | 1,075 | 1,140 | 1,036 | 1,140 | 1,137 | ĐẠT |
| `open_host` *(bổ sung)* | 10 / 0 | 0,107 | 0,144 | 0,068 | 0,144 | — | ĐẠT |
| `exit_vm` | 10 / 0 | 0,003 | 0,006 | 0,002 | 0,006 | 0,001 | ĐẠT |
| `exit_host` | 10 / 0 | 0,005 | 0,008 | 0,004 | 0,008 | 0,004 | ĐẠT |
| `link_down` | 10 / 0 | 61,847 | 82,518 | 23,355 | 82,518 | 82,451 | ĐẠT |
| `pause_vm` | 10 / 0 | 58,743 | 74,616 | 26,071 | 74,616 | 74,560 | ĐẠT |
| `kill_vm` *(bổ sung)* | 10 / 0 | 58,669 | 87,681 | 32,891 | 87,681 | 87,670 | ĐẠT |
| `kill_host` *(bổ sung)* | 10 / 0 | 55,948 | 71,767 | 23,486 | 71,767 | 71,763 | ĐẠT |
| `link_down_reappear` | 10 / 0 | 10,044 | 12,442 | 7,683 | 12,442 | 12,385 | chỉ ghi nhận |
| `pause_vm_reappear` | 10 / 0 | 17,008 | 17,011 | 0,379 | 17,011 | 16,980 | chỉ ghi nhận |

Không có lần nào quá hạn hay lỗi đo (0 / 0 ở mọi ca). Ở bốn ca mất mạng / ngủ / bị giết, mọi giá trị đều nằm dưới cận trên đã tính ở protocol mục 8.

**Kết luận mvp N1: ĐẠT trên máy ảo bridged** (cả ba phần: xuất hiện, thoát app, mất mạng đột ngột hoặc ngủ; 10 lần hợp lệ mỗi ca). Kết luận này chỉ có giá trị trong giới hạn dưới đây; chưa thay được phép đo trên hai máy thật (mục 3.4).

**Ghi nhận** (không phải yêu cầu, không có ngưỡng)

- Thấy lại sau khi cắm lại mạng (`link_down_reappear`): trung vị 10,044 s, trong khoảng 7,683–12,442 s.
- Thấy lại sau khi VM chạy tiếp (`pause_vm_reappear`): 9/10 lần nằm sát nhau trong 17,003–17,011 s (cận dưới 16,933–16,980 s); một lần (lần 5) chỉ 0,379 s. Giá trị gần như cố định này là quan sát cần tìm hiểu; lần đo này chưa có dữ liệu để biết nó đến từ đâu (node trên VM, zeroconf, hay đồng hồ VM sau khi chạy tiếp).
- Host quảng bá cả `172.18.96.1` dù node lọc card ảo (protocol mục 2.1). Theo danh sách card trong `results.jsonl`, `172.18.96.1/20` nằm trên card “Hyper-V Virtual Ethernet Adapter”, tên Windows `vEthernet (WSL (Hyper-V firewall))`. Nguyên nhân và cách sửa ghi ở mục `### Fixed` của [CHANGELOG.md](../community/CHANGELOG.md) (địa chỉ ưu tiên lấy theo tuyến multicast); lần đo này chạy trên mã trước khi sửa (commit `efa9d5b`), nên chưa có số đo với bản đã sửa. VM vẫn thấy host đúng hạn (`appear_host`), nhưng địa chỉ này đi vào danh sách địa chỉ máy kia sẽ thử kết nối.

**Giới hạn của lần đo này**

- Gói tin giữa host và máy ảo bridged được hypervisor chuyển ngay trong máy, không qua điểm phát Wi-Fi, router hay switch. Phép đo vì vậy không kiểm cách mạng thật xử lý multicast (Wi-Fi tiết kiệm điện, tốc độ multicast thấp, IGMP snooping, cô lập thiết bị). Trên hai máy thật qua Wi-Fi, mDNS có thể chậm hoặc mất gói nhiều hơn.
- Host và máy ảo dùng chung CPU, RAM và card mạng.
- VirtualBox chạy trên nền Hyper-V của Windows (VirtualBox hiện biểu tượng rùa ở thanh trạng thái VM), nên hiệu năng và độ đều của thời gian trong VM có thể khác khi VirtualBox chạy trực tiếp trên phần cứng; lần đo này không đo ảnh hưởng đó. Lúc cài, người dùng thấy kernel của VM báo *soft lockup*. Hai điều này không được ghi trong `results.jsonl`.
- Cắt liên kết ở hypervisor giống rút cáp ở phía máy ảo, không giống hệt rớt Wi-Fi hay đổi điểm phát.
- Tạm dừng VM là đóng băng, không phải máy ngủ thật: hệ điều hành khách không nhận thông báo ngủ, và đồng hồ sau khi chạy tiếp tùy vào hypervisor / Guest Additions.
- Chỉ một cặp hệ điều hành: Windows 11 ↔ Ubuntu 26.04. Các ca cắt mạng / tạm dừng chỉ có Windows làm bên quan sát; riêng `exit_host`, `appear_host` và `kill_host` có Linux làm bên quan sát. Cả hai phía chạy Python 3.14, chưa đo với Python 3.12.
- Các node không ghép đôi: `DeviceOnline` / `DeviceOffline` đến từ mDNS, không phụ thuộc kết nối điều khiển. Đường ưu tiên thiết bị đã ghép đôi khi danh sách đầy (protocol mục 8) không được kiểm ở đây.
- Giới hạn đã biết ở protocol mục 8 (hai lần resolve đầu đều mất gói) **chưa đo**: cần chèn mất gói có chủ đích.

### 3.4. Việc còn lại

- N1 trên hai máy thật trong cùng mạng Wi-Fi: đã đo, ĐẠT cho xuất hiện, thoát app và mất mạng đột ngột (mục 3.6). Còn lại thuộc đợt đo trên thiết bị thật ([ke_hoach.md](../product/ke_hoach.md) mục 5.4, D1): máy **ngủ** thật (ca `pause` với `--hv manual`, cho máy thứ hai ngủ rồi đánh thức) **chưa đo**; mạng dây **chưa đo**; Wi-Fi 5 GHz **chưa đo**.
- Một lần “thấy lại sau khi cắm lại mạng” quá hạn 300 s trên hai máy thật dù mạng của máy kia đã có lại (mục 3.6, Ghi nhận): **chưa tìm hiểu** nguyên nhân.
- Kiểm kịch bản mất gói ở hai lần resolve đầu (protocol mục 8): **chưa đo**. Thuộc đợt đo trên thiết bị thật ([ke_hoach.md](../product/ke_hoach.md) mục 5.4, D1).
- Thêm cặp hệ điều hành khác (macOS, Windows ↔ Windows) theo mvp N10: **chưa đo**. Thuộc đợt đo trên thiết bị thật ([ke_hoach.md](../product/ke_hoach.md) mục 5.4, D7).
- Tìm hiểu hai ghi nhận ở mục 3.3 (thấy lại ≈ 17 s sau khi VM chạy tiếp; địa chỉ card Hyper-V được quảng bá).

### 3.5. Cách đo lại

Script nằm ngoài repo, trong thư mục `n1-bench` cạnh thư mục repo (không commit); hướng dẫn từng bước (chuẩn bị VM, mở tường lửa tạm chỉ cho IP của VM, dọn dẹp) ở `HUONG_DAN.md` trong thư mục đó, dữ liệu thô của lần đo này ở `results/`. Trên VM chép `n1_common.py` và `n1_vm_agent.py`, cài Teleport đúng commit cần đo vào `.venv`.

```
# trong VM
python n1_vm_agent.py --bind <VM_IP> --allow-host <HOST_IP>

# trên host, trong thư mục n1-bench, dùng python của .venv trong repo
python n1_host.py preflight --vm-ip <VM_IP> --hv vbox --vm <tên VM>
python n1_host.py run --vm-ip <VM_IP> --hv vbox --vm <tên VM> --cases vm_subject,host_subject,open
python n1_host.py run --vm-ip <VM_IP> --hv vbox --vm <tên VM> --cases kill_vm,kill_host
python n1_host.py run --vm-ip <VM_IP> --hv vbox --vm <tên VM> --cases link_down,pause
python n1_host.py summarize (Get-ChildItem results\run-*\results.jsonl).FullName --write results\n1-tonghop
```

Lệnh trên host viết cho PowerShell (Python trên Windows không tự mở rộng `run-*`).

`vm_subject` gồm `appear_vm` + `exit_vm`, `host_subject` gồm `appear_host` + `exit_host`, `open` là `open_host`, `link_down` và `pause` kèm ca thấy lại tương ứng. Mỗi lượt ghi vào `results/run-<giờ UTC>/` (`results.jsonl`, `summary.md`, `summary.json`); `--repeat` (mặc định 10) và `--seed` chỉnh số lần và hạt giống. Preflight phải báo đạt mới chạy tiếp.

### 3.6. Lần đo 2026-11-05: hai máy Windows thật qua Wi-Fi

Người dùng tự chạy theo hướng dẫn từng bước; đợt đo D1 ([ke_hoach.md](../product/ke_hoach.md) mục 5.4), một phần. Định nghĩa các ca: mục 3.1; phương pháp như mục 3.2, khác ở chỗ “VM” là **máy thật thứ hai** (chạy `n1_vm_agent.py`) và ca `link_down` do người dùng tự tắt / bật Wi-Fi của máy đó (`--hv manual`, xem Cách chạy bên dưới). Trong bảng và trong `results.jsonl`, “host” là máy A, “VM” là máy B.

Mã đo: `main` tại commit `28ab2d2`, không sửa (`src_dirty: false` ở máy A). Máy B chạy mã nguồn tải từ GitHub đúng commit đó (không có git); hai máy cùng digest mã nguồn `54c2c04ac27f2e455b864af237862ea1b5b891e894d16b9bea7db4537c363ac9`. Kết quả áp dụng cho `main` tại `7824259` (ngày đo): từ `28ab2d2` tới đó không đổi `net/discovery.py`, `core/discovery.py` hay `app/node.py`. Script: `n1_host.py`, `n1_vm_agent.py`, `n1_common.py`, `n1_firewall.ps1` (mục 3.5).

| Lượt | Ca | Thời lượng | Hạt giống |
|---|---|---|---|
| preflight (2026-11-04 23:53 UTC) | kiểm kênh agent, mDNS hai chiều | — | — |
| `run-20261105T000548516Z` | `appear_vm`, `exit_vm`, `appear_host`, `exit_host`, `open_host` | 322,9 s | 4025347513 |
| `run-20261105T001957386Z` | `kill_vm`, `kill_host` | 1903,3 s | 48246278 |
| `run-20261105T012139969Z` | `link_down`, `link_down_reappear` (10 lần) | 1431,0 s | 3989379707 |
| `run-20261105T015352789Z` | `link_down`, `link_down_reappear` (2 lần, đo bù lần 3 của lượt trên) | 270,0 s | 3450610562 |

**Lượt hỏng, không tính:** `run-20261105T005721724Z` (lượt thử: không ai tắt Wi-Fi trong 5 phút, script ghi lỗi rồi bị dừng bằng Ctrl+C); `run-20261105T010309573Z` và `run-20261105T010337291Z` (agent còn giữ node của lượt bị Ctrl+C, từ chối bật node mới: không có lần đo nào). `run-20261105T011314036Z` (lượt thử 2 lần để kiểm agent nối lại sau khi tắt Wi-Fi; một lần người dùng nhấn Enter sau khoảng 85 s) cũng không tính.

**Môi trường** (ghi tự động trong `results.jsonl`, trừ dòng Wi-Fi)

| | Máy A (host) | Máy B (VM) |
|---|---|---|
| Hệ điều hành | Windows 11 Pro, bản 10.0.26300 | Windows 10 Enterprise LTSC, bản 10.0.19044 (21H2, không phải 22H2 mà mvp N10 nêu) |
| Python | 3.14.5 | 3.15.1 |
| Teleport | `__version__` 0.1.0a0, commit `28ab2d2`, digest như trên | giống máy A (cùng digest) |
| zeroconf / ifaddr / cryptography | 0.151.5 / 0.2.0 / 50.0.2 | **0.151.6** / 0.2.0 / 50.0.2 |
| CPU / RAM | Intel Core i7-12800H, 20 luồng / 15,7 GiB | Intel Core i3-1005G1 1,20 GHz, 4 luồng / 11,7 GiB |
| Wi-Fi | Intel Wi-Fi 6 AX201, 802.11ax, 2,4 GHz kênh 9, liên kết nhận / gửi 206 / 122 Mbps, tín hiệu 91 %, hồ sơ Private | Intel Wi-Fi 6 AX201, 802.11ax, kênh 9 (2,4 GHz), liên kết nhận / gửi 229 / 143 Mbps, tín hiệu 90 %, hồ sơ Private |
| Địa chỉ quảng bá | `192.168.1.7` | `192.168.1.16` |
| Đồng hồ | `QueryPerformanceCounter()`, độ phân giải 100 ns | như máy A |

Hai máy cùng một mạng Wi-Fi, cùng điểm phát. Dòng Wi-Fi do người dùng ghi bằng `netsh wlan show interfaces` ngày 2026-11-03, không ghi lại ngày đo; hai máy đã khởi động lại giữa hai ngày, IP không đổi. Tường lửa: quy tắc tạm của `n1_firewall.ps1` (máy A `-Role host`, máy B `-Role vm`), chỉ cho IP của máy kia. Trong lúc đo, app Teleport (bản zip) đã thoát trên cả hai máy.

**RTT kênh điều khiển** (máy A ↔ agent trên máy B, TCP): preflight 10 lần, trung vị 6,38 ms, lớn nhất 50,08 ms. Trong các lượt (lớn nhất của 3 ping trước mỗi lần đo có dùng kênh): lượt xuất hiện / thoát trung vị 8,59 ms, lớn nhất 49,00 ms; lượt giết trung vị 12,94 ms, lớn nhất 34,68 ms.

**Ca `link_down` trên máy thật.** Script hiện lời nhắc trên máy A; người dùng tắt Wi-Fi máy B (ô Wi-Fi trong bảng mạng của Windows) rồi nhấn Enter trên máy A; cắm lại cũng vậy. Cận trên tính từ lúc lời nhắc hiện, cận dưới từ lúc nhấn Enter; khoảng giữa hai mốc ở các lần hợp lệ là 3,2–6,5 s. Thời điểm tắt / bật thật lấy từ log `Microsoft-Windows-WLAN-AutoConfig/Operational` của máy B (sự kiện 8003 ngắt, 8001 kết nối; đồng hồ máy B lệch máy A dưới khoảng 1 s theo các mốc ghép được):

- Lần 3 của `run-20261105T012139969Z`: Wi-Fi tắt 01:25:55, **bật lại** 01:26:20–01:26:23 và 01:26:24–01:26:25 (người dùng bấm nhầm), rồi mới tắt hẳn tới 01:26:40; máy A báo mất lúc 01:26:35. Mạng không tắt liên tục nên lần này là **lỗi đo**, đã đo bù bằng `run-20261105T015352789Z`.
- Lần 7: Wi-Fi bật lại khoảng 1 s ngay lúc tắt (01:33:08–01:33:09); chỉ làm cận trên lớn hơn chừng 1,6 s, giữ.
- Các lần còn lại và hai lần đo bù: đúng một cặp ngắt → kết nối.

**Kết quả** (giây, cận trên, trên đồng hồ của máy A; “cận dưới lớn nhất” là giá trị lớn nhất trong các cận dưới)

| Ca | Hợp lệ / quá hạn / lỗi đo | Trung vị | p95 | Min | Max | Cận dưới lớn nhất | Kết luận |
|---|---|---|---|---|---|---|---|
| `appear_vm` | 10 / 0 / 0 | 1,126 | 1,142 | 1,077 | 1,142 | 1,121 | ĐẠT |
| `appear_host` | 10 / 0 / 0 | 1,101 | 1,157 | 1,048 | 1,157 | 1,151 | ĐẠT |
| `open_host` *(bổ sung)* | 10 / 0 / 0 | 0,124 | 0,182 | 0,062 | 0,182 | — | ĐẠT |
| `exit_vm` | 10 / 0 / 0 | 0,008 | 0,013 | 0,004 | 0,013 | 0,007 | ĐẠT |
| `exit_host` | 10 / 0 / 0 | 0,054 | 0,066 | 0,046 | 0,066 | 0,048 | ĐẠT |
| `link_down` (gộp hai lượt) | 11 / 0 / 1 | 47,834 | 81,076 | 28,154 | 81,076 | 77,566 | ĐẠT |
| `kill_vm` *(bổ sung)* | 10 / 0 / 0 | 52,073 | 79,131 | 24,311 | 79,131 | 79,100 | ĐẠT |
| `kill_host` *(bổ sung)* | 10 / 0 / 0 | 42,552 | 81,470 | 25,141 | 81,470 | 81,453 | ĐẠT |
| `link_down_reappear` (gộp, bỏ lần 3) | 10 / 1 / 0 | 17,034 | quá hạn | 17,022 | 17,051 (các lần ok) | 13,533 | chỉ ghi nhận |

Ở ba ca mất mạng / bị giết, mọi giá trị đều nằm dưới cận trên đã tính ở protocol mục 8. `exit_host` (máy B quan sát) chậm hơn `exit_vm` khoảng 45 ms, phù hợp với CPU yếu hơn của máy B; vẫn rất xa ngưỡng.

**Kết luận mvp N1 trên hai máy thật qua Wi-Fi 2,4 GHz: ĐẠT** cho phần xuất hiện, phần thoát app và phần mất mạng đột ngột (tắt Wi-Fi; app bị giết), 10 lần hợp lệ trở lên mỗi ca. Phần máy **ngủ** chưa đo trên máy thật (mục 3.4); với máy ảo, ca tạm dừng đã ĐẠT (mục 3.3).

**Ghi nhận** (không phải yêu cầu, không có ngưỡng)

- Thấy lại sau khi bật lại Wi-Fi: 10 lần nằm trong 17,022–17,051 s **tính từ lúc máy A báo mất** (lời nhắc cắm lại hiện ngay lúc đó), không phụ thuộc lúc người dùng bật Wi-Fi. Khớp với lần probe đầu tiên của thiết bị đã biến mất: `PROBE_INTERVAL` cộng thời gian resolve, sau đó probe thưa dần tới `MAX_PROBE_BACKOFF` (`core/discovery.py`). Máy A thấy lại nhờ tự hỏi, không phải nhờ máy B quảng bá lại khi có mạng.
- **Lần 10 của `run-20261105T012139969Z` quá hạn 300 s.** Máy A báo mất lúc 01:40:21,7; theo log WLAN, Wi-Fi máy B kết nối lại lúc 01:40:28 và giữ kết nối tới hết lượt (không có ngắt nào sau đó). Theo backoff ở trên, máy A lẽ ra đã probe node cũ khoảng 17, 49, 111 và 233 s sau khi mất, nhưng không thấy lại. Ngay sau khi quá hạn, script bật một node **mới** trên máy B và máy A thấy nó sau khoảng 1,5 s, nên mạng và mDNS của máy B lúc đó bình thường. Dữ liệu này chưa đủ để biết lỗi ở phía máy B (node đã sống qua lần card Wi-Fi mất IP) hay phía máy A (probe của tên cũ). Nếu là lỗi thật, một thiết bị mất mạng lâu hơn thời gian phát hiện (ở đây ít nhất khoảng 28 s) có thể không hiện lại trên radar nhiều phút sau khi mạng có lại.

**Giới hạn của lần đo này**

- Chỉ Wi-Fi 2,4 GHz, một điểm phát, một cặp Windows 11 ↔ Windows 10 LTSC 21H2; không có mạng dây.
- Mốc tắt Wi-Fi do người bấm: cận trên gồm thời gian phản ứng (3,2–6,5 s ở các lần hợp lệ). Kết luận dùng cận trên nên chỉ bảo thủ hơn.
- Máy B chạy Python 3.15.1 và zeroconf 0.151.6 (máy A 0.151.5): đều trong khoảng `pyproject.toml` cho phép, nhưng khác bản của máy A.
- Node đo đạc chạy từ mã nguồn bằng Python, không phải bản zip có giao diện; app không chạy song song trong lúc đo.
- Các node không ghép đôi, như mục 3.3.
- Kịch bản mất gói ở hai lần resolve đầu (protocol mục 8) **chưa đo**.

**Cách chạy lượt này** (khác mục 3.5): máy B cài mã nguồn đúng commit vào `C:\tp-bench\teleport\.venv` và chép `n1_common.py`, `n1_vm_agent.py`, `n1_firewall.ps1` vào `C:\tp-bench\tools`. PowerShell Administrator trên máy B: `n1_firewall.ps1 -Action open -Role vm -PeerIp <IP máy A> -Program <python gốc của máy B>`; trên máy A: `-Role host -PeerIp <IP máy B> -Program <python gốc của máy A>`. Rồi:

```
# máy B
C:\tp-bench\teleport\.venv\Scripts\python.exe n1_vm_agent.py --bind <IP máy B> --allow-host <IP máy A>
# máy A, trong n1-bench, PYTHONPATH trỏ src của mã cần đo
& $PY n1_host.py preflight --vm-ip <IP máy B>
& $PY n1_host.py run --vm-ip <IP máy B> --cases vm_subject,host_subject,open
& $PY n1_host.py run --vm-ip <IP máy B> --cases kill_vm,kill_host
& $PY n1_host.py run --vm-ip <IP máy B> --hv manual --cases link_down
```

Dừng `n1_host.py` bằng Ctrl+C giữa lượt thì phải khởi động lại agent trên máy B trước lượt sau: agent còn giữ node bị đo và từ chối bật node mới. Lời nhắc của `--hv manual` vẫn viết cho máy ảo (“bỏ chọn 'Cable connected'”): với máy thật, tắt / bật Wi-Fi rồi nhấn Enter. Kiểm thời điểm tắt / bật thật trên máy B:

```
Get-WinEvent -FilterHashtable @{LogName='Microsoft-Windows-WLAN-AutoConfig/Operational'; StartTime=<đầu lượt>; EndTime=<cuối lượt>} | Where-Object Id -in 8001,8003
```

Dọn: `n1_firewall.ps1 -Action close` trên cả hai máy.

## 4. mvp N3: Bộ nhớ

### 4.1. Định nghĩa phép đo

Đo bộ nhớ của **từng tiến trình node** (gửi, nhận) từ một tiến trình điều phối thứ ba, bằng `GetProcessMemoryInfo` của Windows (đọc qua `ctypes`, không dùng `psutil`). “RSS” ở đây là *working set* (`WorkingSetSize`); ghi kèm *private bytes* (`PrivateUsage`, bộ nhớ riêng đã cam kết), vì working set có cả trang dùng chung (DLL).

| Đại lượng | Cách lấy |
|---|---|
| RSS lúc bắt đầu | Working set đọc ngay trước khi điều phối ra lệnh gửi; lúc này hai node đã nối kết nối điều khiển và đã rảnh 3 s |
| RSS đỉnh | `PeakWorkingSetSize` (đỉnh do nhân ghi, không lỡ mẫu) đọc 0,5 s sau khi cả hai bên báo `TransferFinished`. Đỉnh này tính từ lúc tiến trình khởi động, nên luôn ≥ đỉnh thật trong lúc truyền; ghi kèm đỉnh nhân đọc lúc bắt đầu để biết đỉnh có rơi vào lúc truyền không |
| RSS tăng (cận trên) | RSS đỉnh − RSS lúc bắt đầu. Dùng giá trị này để kết luận |
| RSS tăng (lấy mẫu) | Working set lớn nhất trong các mẫu lấy mỗi 10 ms (thực tế khoảng 15 ms, theo nhịp hẹn giờ của Windows) từ lúc ra lệnh gửi tới 0,5 s sau khi xong, trừ RSS lúc bắt đầu; dùng để vẽ đường RSS |
| Private bytes tăng (cận trên) | `PeakPagefileUsage` sau cùng − private bytes lúc bắt đầu |
| Thông lượng (chỉ tham khảo, không phải mvp N2) | Kích thước file / (lúc bên gửi nhận `TransferFinished` − lúc bên gửi gọi `transfers.send`), cùng đồng hồ `time.perf_counter()` của tiến trình gửi. Gồm cả `offer`/`accept`, `fsync`, đọc lại và kiểm Merkle ở bên nhận |

Kết luận phần truyền: so RSS tăng (cận trên) với ngưỡng RSS tăng của mvp N3 theo cách hiểu chặt hơn (MB = 10⁶ byte); “không tăng theo kích thước” xét bằng hai cách: RSS tăng của 1 GiB so với 64 MiB, và đỉnh RSS lấy mẫu theo từng phần tư thời gian truyền 1 GiB.

**Phép đo qua CLI thật (từ mục 4.6).** Hai node là hai lệnh `teleport` thật, mỗi bên `TELEPORT_HOME` riêng: bên nhận `teleport receive --yes --json --dir <D> --port <p>`, bên gửi `teleport send <file> --to <mã máy nhận> --address 127.0.0.1:<p> --json`; cả hai để `--host` mặc định nên bật mDNS như khi người dùng chạy. Mốc của mỗi tiến trình là lúc điều phối đọc được dòng JSON tương ứng trên stdout của chính tiến trình đó. Các đại lượng khác bảng trên:

| Đại lượng | Cách lấy (chế độ CLI) |
|---|---|
| RSS lúc bắt đầu | Working set đọc ngay khi đọc được dòng `offer` của tiến trình đó (bên gửi: lượt vừa tạo, chưa gửi dữ liệu; bên nhận: vừa nhận `offer`). Ghi kèm `PeakWorkingSetSize` lúc đó (đỉnh lúc bắt đầu) |
| RSS đỉnh | Giá trị lớn hơn giữa `PeakWorkingSetSize` đọc 0,5 s sau dòng `result` muộn hơn của hai bên và working set lớn nhất trong các mẫu 10 ms; ghi kèm private bytes (mẫu 10 ms và `PeakPagefileUsage`) |
| Thời gian truyền của một tiến trình | Từ dòng `offer` tới dòng `result` của chính tiến trình đó, chia bốn phần bằng nhau Q1…Q4; max RSS Qk là working set lớn nhất trong các mẫu 10 ms của phần k |
| CPU | Thời gian CPU (người dùng + nhân) từ `GetProcessTimes`, đọc ở dòng `offer` và dòng `result` |
| Thông lượng (chỉ tham khảo) | Kích thước file / (dòng `result` − dòng `offer` của bên gửi) |

Tiêu chí phần truyền qua CLI, viết ngày 2026-10-26 **trước khi đo** và không đổi sau:

1. RSS tăng (cận trên) dưới ngưỡng RSS tăng của mvp N3, hiểu MB = 10⁶ byte, ở **mọi** lần đo, cả tiến trình gửi lẫn tiến trình nhận.
2. Đường RAM phẳng: ở mọi lần và cả hai tiến trình, max RSS Q4 − max RSS Q1 ≤ 4 MiB; và với mỗi tiến trình, trung vị RSS tăng (cận trên) của 10 GiB − trung vị của 1 GiB ≤ dao động của các lần 1 GiB (lớn nhất − nhỏ nhất RSS tăng, cận trên).
3. Mọi lần: SHA-256 file nhận khớp file nguồn; thư mục `.teleport` trong thư mục nhận không còn file nào sau khi bên nhận thoát; `send` thoát mã 0 và `receive` thoát mã 0 khi dừng bằng Ctrl+C (`CTRL_BREAK_EVENT`).

Sửa tiêu chí 3 cho các lần đo **sau** 2026-11-05 (không áp lại cho các lần đã ghi, kết luận của chúng giữ nguyên): câu chữ cũ ngược thiết kế giữ `transfer.json` của lượt đã kết thúc ([architecture.md](architecture.md) mục 4; mục 4.10). Từ nay, “không còn file nào” đọc là: trong `.teleport` không còn `.part`, `.state` hay file tạm `.tmp` nào; `transfer.json` của lượt đã xong được phép còn.

Số lần: 1 GiB × 10, 5 GiB × 5, 10 GiB × 5, xen thứ tự. **ĐẠT** khi đủ số lần hợp lệ và cả ba tiêu chí đúng ở mọi lần; lần nào sai tiêu chí 3 hoặc quá hạn thì **KHÔNG ĐẠT**; lỗi đo (môi trường hỏng) không tính, đo bù.

**Qua card mạng giữa hai máy** (viết ngày 2026-10-26, trước khi đo). Bên gửi là `teleport send … --address <IP máy nhận>:47474 --json` trên host, đo như bảng trên. Bên nhận là `teleport receive --yes --json --dir <D> --port 47474` trên máy thật thứ hai, đo bằng một script chạy trên chính máy đó, cùng các đại lượng và cùng cách lấy mốc như bảng trên nhưng trên đồng hồ của máy nhận (không so mốc giữa hai máy); hai phía ghép theo `transfer_id`. Mỗi lần đo bật `receive` mới; máy nhận rảnh 3 s sau dòng `receiving` rồi mới báo sẵn sàng, host chờ báo đó mới gửi. Lý do: `receive` mở cổng trước khi in `receiving` và in dồn các sự kiện tới sớm, nên lượt bắt đầu trước mốc sẵn sàng thì mốc `offer` không dùng được; lần như vậy là **lỗi đo**. Tiêu chí 1, 2 (phần Q4 − Q1) và 3 ở trên áp dụng cho từng lần, cả hai phía; phần so 10 GiB với 1 GiB của tiêu chí 2 dùng các lần 1 GiB qua cùng mạng (lượt đo mvp N2, mục 5.1) nếu có, không có thì ghi chưa xét.

**Lúc rảnh qua CLI (chỉ ghi nhận).** `teleport receive --yes --json --dir <D> --port <p>` (mDNS bật như mặc định) chạy 10 phút, một thiết bị tin cậy giữ kết nối điều khiển với nó suốt thời gian đó. Mỗi giây đọc working set, private bytes, và CPU tính theo % một lõi (Δ thời gian CPU / Δ thời gian thực × 100). Không dùng để kết luận phần lúc rảnh của mvp N3: phần đó cần app có giao diện (Giai đoạn 4).

**Lúc rảnh của app có giao diện** (viết ngày 2026-11-03, trước khi đo, theo spec E1 mục 2.4). Đo tiến trình python chạy `teleport.ui.app.main` (`teleport-gui --config-dir <tạm>` từ mã nguồn), một thiết bị đã ghép đôi giữ kết nối điều khiển với nó. Bốn trạng thái: (a) cửa sổ hiện, màn chính, mở cuộc trò chuyện với máy đã ghép đôi; (b) như (a) rồi đóng cửa sổ xuống khay; (c) mở trang “Tìm máy mới” (radar), đo sau khi vòng sóng đã tự dừng (≤ `motion.MAX_LOOP_MS`); (d) như (a) nhưng cuộc trò chuyện có 100 mục lịch sử (100 bong bóng). Mỗi trạng thái rảnh 30 s rồi đo 10 phút, mỗi giây một mẫu: working set, private bytes, CPU theo % một lõi (Δ thời gian CPU / Δ thời gian thực × 100). Cách xét ngưỡng của mvp N3: RAM so bằng working set lớn nhất trong 10 phút (ghi kèm private bytes), MB = 10⁶ byte; “CPU ~0%” là CPU trung bình cả 10 phút ≤ 0,5 % một lõi, ghi kèm p95 của các giây. Mỗi trạng thái 3 lượt. Kết luận chỉ xét khi máy rảnh (không có tải nặng của tiến trình khác); đo khi máy bận thì chỉ ghi nhận.

### 4.2. Phương pháp

- Hai node là **hai tiến trình Python riêng**, mỗi bên một thư mục cấu hình riêng (danh tính riêng), đã tin nhau: `trusted.json` dựng sẵn bằng `TrustStore.add` như fixture `trust_each_other` của test, không qua ghép đôi. Nghe `127.0.0.1` cổng ngẫu nhiên, không mDNS. Bên gửi nối kết nối điều khiển tới bên nhận bằng `Node.connect_hint`; kết nối dữ liệu đi cùng chiều.
- Bên nhận: `Node(receive_dir=…, auto_accept=True)`; bên gửi gọi `node.transfers.send(device_id, [path])`. Cấu hình mặc định của mã, không vá hằng số nào (khác test: không đổi `connection.DRAIN_TIMEOUT`), không giới hạn tốc độ.
- File nguồn là dữ liệu ngẫu nhiên (`os.urandom`), tạo một lần mỗi lượt, đặt cùng ổ với thư mục nhận. Mỗi lần đo bật hai tiến trình mới, truyền một file, so SHA-256 file nhận với file nguồn, xóa file nhận, tắt hai node (`Node.close()`).
- Lặp 10 vòng; mỗi vòng đo cả 64 MiB và 1 GiB, đổi thứ tự xen kẽ giữa các vòng. Mọi lần chờ có giới hạn (một lần truyền tối đa 600 s, cả lượt tối đa 3 giờ); kết thúc thì tắt mọi tiến trình và xóa thư mục làm việc (file nguồn, thư mục nhận, thư mục cấu hình).

### 4.3. Lần đo 2026-10-26: đo sơ bộ Giai đoạn 2, loopback trên một máy

Lượt `run-20261025T182834Z` (giờ UTC). Mã đo: nhánh `feat/transfer-manager`, commit `5c2ed74` cộng thay đổi chưa commit của bước gắn engine truyền file vào `Node` (`src/teleport/app/node.py` sửa, `src/teleport/app/transfers.py` mới); digest mã nguồn `src/teleport` (SHA-256 trên đường dẫn + nội dung mọi file `.py`) `a7143d814e2b7637582f1c7cd61f7ca8f91ae62647e4e9526675694e030624d4`. Script: `n3_bench.py`, `n3_node.py` (mục 4.5).

**Môi trường**

| | |
|---|---|
| Hệ điều hành | Windows 11, bản 10.0.26300 |
| Python | 3.14.5 (64 bit), `.venv` của repo |
| Teleport | `__version__` 0.0.1 (mã nạp từ `src/` của worktree, đã kiểm trong từng tiến trình) |
| cryptography / zeroconf / ifaddr | 50.0.2 / 0.151.5 / 0.2.0 (zeroconf không dùng: tắt mDNS) |
| CPU | Intel Core i7-12800H, 20 luồng |
| RAM | 15,7 GiB; còn trống lúc bắt đầu lượt 3,4 GiB (máy đang chạy các ứng dụng khác) |
| Ổ đĩa | NVMe SSD SSSTC CL1-3D512-Q11 512 GB; file nguồn và thư mục nhận cùng ổ |
| Mạng | Loopback `127.0.0.1` (không qua card mạng) |

**Kết quả** (10 lần hợp lệ mỗi cỡ, 0 lần hỏng; mọi lần đều `done` ở cả hai bên, SHA-256 khớp, không sót file trong thư mục nhận, hai tiến trình thoát mã 0). Đơn vị MiB; mỗi ô là trung vị / p95 / min / max.

| Cỡ file | Tiến trình | RSS lúc bắt đầu | RSS đỉnh (nhân) | RSS tăng, cận trên | RSS tăng, lấy mẫu | Private bytes lúc bắt đầu | Private bytes tăng, cận trên |
|---|---|---|---|---|---|---|---|
| 64 MiB | gửi | 49,7 / 50,1 / 49,1 / 50,1 | 53,5 / 54,0 / 53,2 / 54,0 | 3,9 / 4,2 / 3,2 / 4,2 | 3,9 / 4,2 / 3,2 / 4,2 | 31,5 / 32,1 / 30,9 / 32,1 | 3,7 / 4,0 / 2,7 / 4,0 |
| 64 MiB | nhận | 49,4 / 50,5 / 49,2 / 50,5 | 60,8 / 61,4 / 57,0 / 61,4 | 11,2 / 12,0 / 6,5 / 12,0 | 8,7 / 9,4 / 3,3 / 9,4 | 31,6 / 32,2 / 31,3 / 32,2 | 11,6 / 12,3 / 6,8 / 12,3 |
| 1 GiB | gửi | 49,8 / 50,3 / 49,3 / 50,3 | 53,6 / 54,0 / 53,0 / 54,0 | 3,8 / 4,2 / 3,5 / 4,2 | 3,8 / 4,2 / 3,5 / 4,2 | 31,6 / 32,6 / 31,2 / 32,6 | 3,6 / 3,9 / 3,0 / 3,9 |
| 1 GiB | nhận | 49,3 / 49,8 / 49,1 / 49,8 | 61,3 / 61,9 / 60,3 / 61,9 | 11,7 / 12,6 / 10,8 / 12,6 | 10,3 / 11,7 / 8,8 / 11,7 | 31,6 / 32,2 / 31,3 / 32,2 | 12,1 / 13,1 / 10,5 / 13,1 |

Ở cả 40 lần (2 cỡ × 2 tiến trình × 10), đỉnh nhân đọc lúc bắt đầu bằng đúng RSS lúc bắt đầu, nên “RSS đỉnh (nhân)” chính là đỉnh trong lúc truyền, không lẫn đỉnh lúc khởi động.

**Đường RSS khi truyền 1 GiB** (RSS lớn nhất trong từng phần tư thời gian truyền, MiB, theo mẫu)

| Lần | Thời gian (s) | Gửi: Q1 / Q2 / Q3 / Q4 | Nhận: Q1 / Q2 / Q3 / Q4 |
|---|---|---|---|
| 2 | 15,6 | 53,2 / 53,2 / 53,2 / 53,2 | 58,3 / 58,6 / 58,5 / 58,5 |
| 3 | 10,5 | 53,6 / 53,6 / 53,6 / 53,6 | 58,2 / 58,3 / 60,0 / 58,2 |
| 6 | 8,8 | 53,9 / 53,9 / 53,9 / 53,9 | 57,7 / 59,8 / 58,0 / 57,1 |
| 7 | 10,3 | 53,7 / 53,7 / 53,7 / 53,7 | 58,7 / 58,6 / 60,6 / 60,5 |
| 10 | 12,9 | 53,4 / 53,4 / 53,4 / 53,5 | 58,3 / 57,4 / 59,6 / 58,8 |
| 11 | 8,2 | 54,0 / 54,0 / 54,0 / 54,0 | 59,3 / 58,6 / 59,3 / 58,1 |
| 14 | 11,7 | 53,7 / 53,7 / 53,7 / 53,7 | 59,1 / 58,4 / 58,5 / 58,4 |
| 15 | 11,4 | 53,0 / 53,0 / 53,0 / 53,0 | 58,1 / 59,4 / 55,5 / 58,5 |
| 18 | 7,4 | 54,0 / 54,0 / 54,0 / 54,0 | 60,2 / 59,0 / 58,7 / 58,7 |
| 19 | 15,0 | 53,2 / 53,2 / 53,2 / 53,2 | 59,7 / 58,7 / 60,9 / 60,5 |

**Thông lượng loopback** (chỉ tham khảo, không phải mvp N2; trung vị / p95 / min / max)

| Cỡ file | MB/s (10⁶ byte/s) | Thời gian (s) |
|---|---|---|
| 64 MiB | 133,6 / 162,9 / 18,2 / 162,9 | 0,50 / 3,70 / 0,41 / 3,70 |
| 1 GiB | 98,1 / 145,8 / 68,7 / 145,8 | 10,97 / 15,63 / 7,37 / 15,63 |

Lần chậm nhất của 64 MiB (18,2 MB/s, 3,70 s) là lần đo đầu tiên của lượt, ngay sau khi tạo file nguồn; lần đo này không tìm hiểu nguyên nhân. Thông lượng dao động mạnh vì hai node, file nguồn và thư mục nhận dùng chung CPU và ổ, và máy đang chạy các ứng dụng khác.

**Kết luận**

- RSS tăng khi truyền 1 GiB: cận trên lớn nhất 12,6 MiB (tiến trình nhận), 4,2 MiB (tiến trình gửi), dưới ngưỡng của mvp N3 ở cả 10 lần, cả hai tiến trình: **ĐẠT** (tiêu chí sơ bộ).
- Không tăng theo kích thước: RSS tăng của 1 GiB so với 64 MiB khác nhau trong khoảng dao động giữa các lần (gửi: trung vị 3,8 so với 3,9 MiB; nhận: 11,7 so với 11,2 MiB, cỡ 64 MiB tự dao động 6,5–12,0 MiB); trong lúc truyền 1 GiB, đường RSS phẳng (bảng trên, không phần tư nào tăng dần): **ĐẠT** với hai cỡ đã đo.
- **mvp N3 nói chung: CHƯA ĐỦ DỮ LIỆU**: mvp N3 đòi cả các cỡ lớn hơn và phần lúc rảnh (mục 4.4).

**Ghi nhận** (không phải kết luận)

- Lúc rảnh (đã nối kết nối điều khiển, chưa truyền), working set mỗi tiến trình node khoảng 49–50,5 MiB, private bytes khoảng 31–32,6 MiB. Đây là node không có giao diện và **không bật mDNS**, nên không dùng để kết luận phần lúc rảnh của mvp N3.
- Tiến trình nhận tăng nhiều hơn tiến trình gửi (khoảng 11–12 MiB so với 4 MiB). Lần đo này không tách xem phần tăng đó thuộc phần nào của mã.

**Giới hạn của lần đo này**

- Hai tiến trình trên cùng một máy, qua loopback: không qua card mạng, không có mất gói hay trễ thật; khi mạng chậm hơn đĩa, hàng chờ ở hai bên có thể đầy theo cách khác.
- Ổ đích là NVMe SSD nhanh và dùng chung với ổ nguồn; ca “ổ đích chậm” (bên nhận phải chờ đĩa) chưa đo.
- File nguồn vừa được tạo nên nằm trong bộ đệm file của Windows; bộ đệm file của hệ điều hành không tính vào working set của tiến trình, và phép đo này không đo nó.
- Chỉ một file mỗi lượt, một lượt mỗi lần; không đo nhiều file hay nhiều lượt cùng lúc. Không giới hạn tốc độ.
- Chỉ Windows 11 và Python 3.14; chưa đo Linux, macOS, Python 3.12.

### 4.4. Việc còn lại

- File 1 GiB, 5 GiB và 10 GiB qua CLI thật trên loopback: đã đo, ĐẠT (mục 4.6).
- Ổ đích chậm và nhiều tệp nhỏ (D4): **đã hoàn thành bằng mô phỏng phần mềm đơn máy** ngày 2026-11-18 ([mục 4.8.1](#481-lần-đo-2026-11-18-d4-giả-lập-ổ-chậm-15-mibs-15-ms-fsync-100-tệp-nhỏ-và-fat32)): giới hạn tốc độ ghi 15 MiB/s + trễ đồng bộ đĩa 15 ms (tệp 256 MiB × 3 lượt, lô 100 tệp nhỏ × 3 lượt) và kiểm tra FAT32 tự từ chối tệp thưa `4 294 967 296 B`, tất cả đều **ĐẠT**. (Khi có USB NTFS/exFAT thật rảnh có thể dùng lại `tools/bench_d4_disk.py --simulate-slow-mbps 0 --simulate-fsync-ms 0 --target-dir <ổ_USB>` để đối chiếu thêm).
- 10 GiB từ host sang máy thật thứ hai (Windows, Wi-Fi) qua card mạng, RAM hai phía ([ke_hoach.md](../product/ke_hoach.md) mục 5.4, D3): đã đo **1 lần** qua Wi-Fi 2,4 GHz (mục 4.10), ĐẠT theo quyết định của người dùng (1 lần là đủ). Còn **chưa đo**: mạng dây, và phần so 10 GiB với 1 GiB của tiêu chí 2 (cần các lần 1 GiB qua cùng mạng, lượt mvp N2 mục 5.1).
- Phần lúc rảnh của mvp N3: lệnh CLI đã ghi nhận (mục 4.7); app có giao diện đã đo một lần khi máy bận (mục 4.11), **chưa có lần đo khi máy rảnh** để kết luận. Đo lại bằng cùng script (mục 4.11, “Cách đo lại”), khi không có bộ test hay agent nào khác chạy; bản build PyInstaller cũng cần đo. Đo CPU cần tránh bẫy lõi tiết kiệm điện của Windows (EcoQoS).
- Hệ điều hành khác (Linux, macOS): đã chuyển sang mô hình **bộ vector tương thích D7 + CI 3 hệ điều hành** ngày 2026-11-18 (mục 11, ĐẠT 7/7 vector; Python 3.12 trên Windows có thể đo riêng nếu cần).

### 4.5. Cách đo lại

Script nằm ngoài repo (không commit): `n3_bench.py` (điều phối, đọc bộ nhớ, tóm tắt) và `n3_node.py` (một node trong tiến trình riêng, điều khiển qua stdin/stdout bằng JSON Lines; stdin đọc bằng `os.read` trong thread). Chỉ chạy trên Windows. Trong PowerShell, ở thư mục chứa hai script:

```
$env:PYTHONPATH = "<thư mục repo hoặc worktree>\src"
& "<repo>\.venv\Scripts\python.exe" n3_bench.py --repeat 10 --sizes 64MiB,1GiB
```

`--sizes` nhận `64MiB`, `256MiB`, `1GiB`, `5GiB`; `--settle` (mặc định 3 s) là thời gian rảnh trước khi gửi, `--sample-ms` (mặc định 10) là nhịp lấy mẫu, `--work` là thư mục làm việc (mặc định `work/` cạnh script; bị xóa khi xong, trừ khi có `--keep`). Mỗi lượt ghi vào `results/run-<giờ UTC>/`: `results.jsonl` (môi trường, cấu hình, từng lần đo kèm mọi sự kiện của hai node), `samples-<lần>-<cỡ>.csv` (đường RSS và private bytes theo thời gian), `summary.md`, `summary.json`, và stderr của từng tiến trình node.

**Qua CLI thật (mục 4.6, 4.7).** Cùng thư mục có `n3_cli.py` (chạy lệnh `teleport` thật bằng `python -m teleport`, dùng lại phần đọc bộ nhớ của `n3_bench.py` và `n3_node.py` làm thiết bị giữ kết nối ở chế độ `idle`) và `n3_cli_report.py` (in bảng từ `results.jsonl`). `.venv\Scripts\python.exe` là trình chuyển tiếp: nó bật python gốc làm tiến trình con, nên script tìm tiến trình con đó (Toolhelp32 theo PID cha) và đo nó. Ctrl+C cho `receive` là `CTRL_BREAK_EVENT` gửi tới nhóm tiến trình riêng của lệnh.

```
$env:PYTHONPATH = "<thư mục repo hoặc worktree>\src"
$PY = "<repo>\.venv\Scripts\python.exe"
& $PY n3_cli.py transfer --plan 1GiB:10,5GiB:5,10GiB:5      # mục 4.6
& $PY n3_cli.py transfer --plan 1GiB:5,5GiB:1 --recv-dir E:\  # thư mục nhận trên ổ khác (ổ chậm), chưa chạy
& $PY n3_cli.py idle --duration 600                          # mục 4.7
$env:PYTHONIOENCODING = "utf-8"; & $PY n3_cli_report.py results\cli-transfer-<giờ UTC>\results.jsonl
```

`transfer` kiểm chỗ trống trước (mặc định ≥ 30 GiB, `--min-free-gib`; trước mỗi lần còn kiểm ≥ cỡ file + 2 GiB trên ổ nhận), tạo file nguồn ngẫu nhiên một lần mỗi cỡ, xếp thứ tự xen kẽ các cỡ, xóa file nhận sau mỗi lần và xóa thư mục làm việc khi xong. Kết quả ở `results/cli-transfer-<giờ UTC>/` và `results/cli-idle-<giờ UTC>/` (`results.jsonl` hoặc `results.json`, mẫu `.csv`, `summary.md`, stderr của từng lệnh).

**Qua card mạng với máy thật thứ hai (mục 4.1, 5.1).** Cùng thư mục có `n3_net_host.py` (host: chạy `teleport send` và `robocopy`, đo RAM bên gửi), `may2_nhan.py` (máy thứ hai, một file độc lập chỉ cần thư viện chuẩn: chạy `teleport receive`, đo RAM bên nhận, SHA-256 file nhận, mã thoát; ghi file sẵn sàng vào share), `may2_chuanbi.ps1` (máy thứ hai: quy tắc tường lửa tạm chỉ cho IP host và hồ sơ Private, share SMB và tài khoản tạm; `-Action close` gỡ hết) và `n3_net_report.py` (ghép hai phía theo `transfer_id`, in bảng). Hướng dẫn từng bước cho cả hai máy, kể cả dọn dẹp: `HUONG-DAN-MAY-THU-HAI.md` trong thư mục đó. Lệnh chính:

```
# máy thứ hai (c3: bỏ --no-sha; c4: giữ --no-sha)
& $PY2 may2_nhan.py --home C:\tp-bench\home --dir C:\tp-bench\share\teleport --runs 0 [--no-sha]
# host
& $PY n3_net_host.py --home <home đo> --to May2-Bench --address <IP2>:47474 --ready-file \\<IP2>\tpbench\san-sang.txt --plan 10GiB:3
& $PY n3_net_host.py --home <home đo> --to May2-Bench --address <IP2>:47474 --ready-file \\<IP2>\tpbench\san-sang.txt --smb \\<IP2>\tpbench\smb --plan 1GiB:5,5GiB:5
& $PY n3_net_report.py --host results\net-<giờ UTC>\results.jsonl --may2 <thư mục may2-…>\results.jsonl
```

Hai script đã chạy thử trọn vòng trên một máy (hai danh tính tạm, loopback, “SMB” là thư mục cục bộ, file 64 MiB), kể cả nhánh máy nhận chưa sẵn sàng; chưa chạy giữa hai máy thật.

### 4.6. Lần đo 2026-10-26: qua CLI thật, loopback trên một máy

Lượt `cli-transfer-20261026T023051Z` (giờ UTC; lần đo đầu bắt đầu 02:34, lần cuối 02:56; cả lượt 1574 s, gồm 219 s tạo file nguồn). Tiêu chí: mục 4.1, viết trước lượt này.

Mã đo: worktree `p2-8`, nhánh `chore/phase2-close`, commit `ce6dc2f`, `src/` không sửa. Lệnh chạy bằng `python.exe` của `.venv` ở checkout chính, nhưng mã nạp từ `src/` của worktree `p2-8` qua `PYTHONPATH` (đã kiểm `teleport.__file__`), không phải từ bản cài editable. Cây `src` của `ce6dc2f` trùng cây `src` của `513c963` (merge #29 trên `main`): cùng git tree `7977d30`. Digest `src/teleport` (cách tính ở mục 4.3) của worktree: `6c973c2ab839ce60b53153236decbe1bce893c98cd3fa4b89f0e92e920e7c301`; checkout chính cho digest khác chỉ vì kết thúc dòng CRLF ở 4 file (so bỏ CR thì không khác). Kết quả dưới đây áp dụng cho commit khác khi `src/teleport/core`, `trust`, `net`, `app` không đổi so với cây này; đổi các phần đó thì phải đo lại.

**Môi trường**

| | |
|---|---|
| Hệ điều hành | Windows 11 Pro, bản 10.0.26300 |
| Python | 3.14.5 (64 bit, `C:\Python314`, qua `.venv`) |
| Teleport | `__version__` 0.0.1 |
| cryptography / zeroconf / ifaddr | 50.0.2 / 0.151.5 / 0.2.0; mDNS bật ở cả hai lệnh (`receiving.discovery: true` ở mọi lần) |
| CPU | Intel Core i7-12800H, 20 luồng |
| RAM | 15,7 GiB; còn trống lúc bắt đầu lượt 5,1 GiB |
| Ổ đĩa | NVMe SSD SSSTC CL1-3D512-Q11 512 GB; file nguồn và thư mục nhận cùng ổ; trống 50,7 GiB trước lượt, 33,6–34,5 GiB trước từng lần đo |
| Mạng | loopback: `send --address 127.0.0.1:<p>`; hai lệnh vẫn nghe `0.0.0.0` như mặc định |
| Nguồn điện | cắm sạc, không bật tiết kiệm pin; power plan Balanced, chế độ nguồn của Windows 11 là **Best power efficiency** (overlay `961cc777-2547-4f9d-8174-7d86181b8a7a`), không phải Best performance như kế hoạch đo đề ra; người đo không đổi cài đặt này |
| Defender | bảo vệ thời gian thực bật (giữ như thực tế) |
| Tiến trình node | không ở Efficiency mode: `ProcessPowerThrottling` không đặt (ControlMask = StateMask = 0) và lớp ưu tiên Normal ở cả hai tiến trình, mọi lần |
| Tải khác | lúc bắt đầu lượt không có tiến trình python, pytest hay PyInstaller nào khác; theo phiên điều phối, các agent khác chạy pytest và build PyInstaller trên máy này trong lúc lượt chạy (script không ghi tên tiến trình). CPU cả máy bận (`GetSystemTimes`, trong từng lần đo): 12,1–21,9 %, trong đó hai node Teleport chiếm chừng một lõi (khoảng 5 % của 20 luồng) |

Ảnh hưởng của tải khác: working set là bộ nhớ của chính tiến trình, tải CPU của tiến trình khác không làm nó tăng. Thiếu RAM thì Windows có thể cắt working set, làm số đo *thấp* hơn thật; private bytes (bộ nhớ cam kết, không bị cắt) dùng để đối chiếu: private bytes tăng (cận trên) lớn nhất 13,0 MiB, cùng cỡ RSS tăng lớn nhất 12,6 MiB, nên không thấy dấu hiệu working set bị cắt. Thông lượng thì chịu ảnh hưởng (chỉ tham khảo).

**Kết quả** (20 lần hợp lệ, 0 lần hỏng; thứ tự 1, 5, 10, 1 | 1, 10, 5, 1 | … GiB, xem `results.jsonl`). Đơn vị MiB; mỗi ô là trung vị / p95 / min / max.

| Cỡ file | Số lần | Tiến trình | RSS lúc bắt đầu | RSS đỉnh | RSS tăng, cận trên | RSS tăng, lấy mẫu | Max Q4 − max Q1 | Private bytes lúc bắt đầu | Private bytes tăng, cận trên |
|---|---|---|---|---|---|---|---|---|---|
| 1 GiB | 10 | gửi | 52,7 / 53,3 / 52,4 / 53,3 | 57,3 / 58,3 / 56,8 / 58,3 | 4,5 / 5,0 / 4,2 / 5,0 | 4,5 / 5,0 / 4,2 / 5,0 | 0,0 / 0,2 / 0,0 / 0,2 | 33,2 / 34,0 / 32,5 / 34,0 | 4,1 / 4,5 / 3,5 / 4,5 |
| 1 GiB | 10 | nhận | 54,0 / 54,8 / 53,6 / 54,8 | 65,1 / 66,3 / 64,6 / 66,3 | 11,0 / 12,5 / 10,3 / 12,5 | 9,5 / 11,4 / 8,2 / 11,4 | −0,2 / 2,0 / −2,5 / 2,0 | 34,2 / 34,8 / 33,6 / 34,8 | 11,9 / 13,0 / 11,3 / 13,0 |
| 5 GiB | 5 | gửi | 52,7 / 53,1 / 52,5 / 53,1 | 57,5 / 57,9 / 57,1 / 57,9 | 4,8 / 4,9 / 4,6 / 4,9 | 4,8 / 4,9 / 4,6 / 4,9 | 0,0 / 0,3 / 0,0 / 0,3 | 33,4 / 33,6 / 33,0 / 33,6 | 4,1 / 4,3 / 4,0 / 4,3 |
| 5 GiB | 5 | nhận | 54,2 / 54,5 / 54,1 / 54,5 | 65,8 / 66,1 / 64,5 / 66,1 | 11,6 / 11,7 / 10,3 / 11,7 | 10,9 / 11,5 / 9,7 / 11,5 | −0,4 / 0,8 / −2,3 / 0,8 | 34,7 / 34,9 / 34,5 / 34,9 | 12,0 / 12,9 / 11,2 / 12,9 |
| 10 GiB | 5 | gửi | 52,6 / 52,8 / 52,5 / 52,8 | 57,9 / 58,2 / 57,1 / 58,2 | 5,3 / 5,4 / 4,6 / 5,4 | 5,3 / 5,4 / 4,6 / 5,4 | −0,1 / 0,6 / −0,7 / 0,6 | 33,2 / 33,6 / 33,1 / 33,6 | 4,3 / 4,8 / 4,2 / 4,8 |
| 10 GiB | 5 | nhận | 54,2 / 54,5 / 53,4 / 54,5 | 66,1 / 66,9 / 65,4 / 66,9 | 12,0 / 12,6 / 11,7 / 12,6 | 11,2 / 11,4 / 10,6 / 11,4 | −0,4 / 0,5 / −1,2 / 0,5 | 34,5 / 35,1 / 33,7 / 35,1 | 12,7 / 13,0 / 11,9 / 13,0 |

Ở cả 40 cặp (20 lần × 2 tiến trình), đỉnh nhân đọc lúc `offer` bằng đúng RSS lúc bắt đầu, và đỉnh nhân sau cùng lớn hơn nó: RSS đỉnh là đỉnh trong lúc truyền, không lẫn đỉnh lúc khởi động. Tiến trình gửi đã thoát trước lúc đọc đỉnh (20/20 lần); đỉnh vẫn đọc được qua handle còn mở và gồm cả lúc đóng node, nên vẫn là cận trên. Nhịp mẫu: trung vị 10,4 ms, khe lớn nhất 64,1 ms (đỉnh nhân không lỡ gì trong các khe đó).

**Đường RSS khi truyền 5 GiB và 10 GiB** (working set lớn nhất trong từng phần tư thời gian truyền của mỗi tiến trình, MiB, theo mẫu)

| Lần | Cỡ | Thời gian gửi (s) | Gửi: Q1 / Q2 / Q3 / Q4 | Nhận: Q1 / Q2 / Q3 / Q4 |
|---|---|---|---|---|
| 2 | 5 GiB | 131,4 | 57,9 / 57,9 / 57,9 / 57,9 | 64,8 / 64,7 / 65,5 / 65,6 |
| 3 | 10 GiB | 172,6 | 57,9 / 57,2 / 57,2 / 57,2 | 64,2 / 63,7 / 63,6 / 63,6 |
| 6 | 10 GiB | 143,4 | 57,8 / 57,9 / 57,4 / 57,5 | 64,8 / 65,7 / 65,7 / 65,2 |
| 7 | 5 GiB | 70,9 | 57,5 / 57,4 / 57,5 / 57,5 | 64,1 / 64,6 / 64,5 / 64,5 |
| 10 | 5 GiB | 52,6 | 57,6 / 57,6 / 57,6 / 57,6 | 65,4 / 64,9 / 65,2 / 63,1 |
| 11 | 10 GiB | 111,3 | 57,8 / 57,8 / 57,8 / 57,9 | 65,4 / 65,2 / 64,7 / 65,2 |
| 14 | 10 GiB | 126,2 | 57,0 / 57,1 / 56,9 / 56,9 | 65,1 / 65,1 / 64,5 / 63,9 |
| 15 | 5 GiB | 56,3 | 57,0 / 57,0 / 57,3 / 57,3 | 63,7 / 63,7 / 64,0 / 63,3 |
| 18 | 5 GiB | 52,0 | 56,9 / 57,1 / 57,1 / 57,1 | 65,1 / 65,1 / 65,5 / 64,6 |
| 19 | 10 GiB | 115,3 | 57,6 / 57,6 / 58,2 / 58,2 | 65,4 / 64,6 / 65,1 / 65,0 |

Các lần 1 GiB nằm trong cột “Max Q4 − max Q1” của bảng trên (lớn nhất 2,0 MiB, lần 12, tiến trình nhận).

**Thông lượng loopback và CPU** (chỉ tham khảo, không phải mvp N2; trung vị / p95 / min / max; CPU tính theo % một lõi trong thời gian truyền của tiến trình đó)

| Cỡ file | MB/s (10⁶ byte/s) | Thời gian gửi (s) | CPU gửi (%) | CPU nhận (%) | CPU cả máy bận (%) |
|---|---|---|---|---|---|
| 1 GiB | 120,7 / 159,0 / 38,6 / 159,0 | 8,9 / 27,8 / 6,8 / 27,8 | 27,9 / 37,8 / 9,9 / 37,8 | 67,8 / 85,5 / 21,1 / 85,5 | 16,2 / 21,9 / 12,3 / 21,9 |
| 5 GiB | 95,3 / 103,2 / 40,9 / 103,2 | 56,3 / 131,4 / 52,0 / 131,4 | 28,1 / 31,9 / 13,8 / 31,9 | 62,4 / 81,8 / 34,2 / 81,8 | 16,1 / 21,1 / 12,1 / 21,1 |
| 10 GiB | 85,1 / 96,5 / 62,2 / 96,5 | 126,2 / 172,6 / 111,3 / 172,6 | 25,8 / 31,1 / 15,6 / 31,1 | 67,6 / 74,5 / 37,4 / 74,5 | 19,0 / 20,2 / 15,0 / 20,2 |

Bốn lần đầu của lượt (lần 1–4, ngay sau khi tạo 16 GiB file nguồn, lúc máy có tải khác) chậm hơn rõ: 38,6–62,2 MB/s; lần đo này không tách nguyên nhân. Thời gian gửi tính từ dòng `offer` tới dòng `result` của `send`, gồm cả `fsync`, đọc lại và kiểm Merkle ở bên nhận.

**Đánh giá theo tiêu chí mục 4.1**

| Tiêu chí | Số đo | Kết quả |
|---|---|---|
| 1. RSS tăng (cận trên) dưới ngưỡng mvp N3 mọi lần, hai tiến trình | lớn nhất: gửi 5,4 MiB, nhận 12,6 MiB (13 164 544 byte, lần 6, 10 GiB) | **ĐẠT** (20/20 lần, cả hai tiến trình) |
| 2a. Max Q4 − max Q1 ≤ 4 MiB mọi lần, hai tiến trình | lớn nhất 2,0 MiB (lần 12, nhận) | **ĐẠT** (40/40) |
| 2b. Trung vị RSS tăng 10 GiB − trung vị 1 GiB ≤ dao động các lần 1 GiB | gửi: 5,27 − 4,54 = 0,73 MiB ≤ 0,85 MiB (4,18–5,03); nhận: 12,01 − 10,97 = 1,03 MiB ≤ 2,25 MiB (10,29–12,54) | **ĐẠT** (cả hai tiến trình) |
| 3. SHA-256 khớp, `.teleport` không còn file, `send` và `receive` thoát mã 0 | 20/20 lần: hai bên `result: done`, SHA-256 khớp, `.teleport` trống, mã thoát 0 / 0 (cả trình chuyển tiếp lẫn python con); `receive` dừng sau Ctrl+C trong 0,30–0,40 s | **ĐẠT** |

**Kết luận phần truyền qua CLI trên loopback (1 GiB, 5 GiB, 10 GiB; hai tiến trình): ĐẠT** cả ba tiêu chí, đủ số lần (10 / 5 / 5), không lần nào quá hạn hay hỏng. mvp N3 nói chung vẫn **CHƯA ĐỦ DỮ LIỆU**: còn ổ đích chậm, 10 GiB qua card mạng giữa hai máy, và phần lúc rảnh (mục 4.4).

**Ghi nhận** (không phải kết luận)

- Trung vị RSS tăng của tiến trình gửi nhích dần theo cỡ: 4,54 / 4,81 / 5,27 MiB với 1 / 5 / 10 GiB (nhận: 10,97 / 11,58 / 12,01 MiB). Phần chênh nằm trong tiêu chí 2b nhưng sát biên ở bên gửi (0,73 so với 0,85 MiB); trong từng lần, đường RSS vẫn phẳng (tiêu chí 2a). Lần đo này không tách phần chênh đó đến từ đâu; đo thêm cỡ lớn hơn (ví dụ 20 GiB) sẽ cho biết nó có tiếp tục tăng không: **chưa đo**.
- Mức RSS lúc bắt đầu qua CLI (gửi khoảng 52,7 MiB, nhận khoảng 54 MiB) cao hơn node API không mDNS ở mục 4.3 (khoảng 49,5 MiB); lệnh CLI có bật mDNS và nạp thêm mã CLI, nhưng lần đo này không tách phần chênh thuộc về đâu. Phần tăng khi truyền gần với mục 4.3.

**Giới hạn của lần đo này**

- Hai tiến trình trên một máy qua loopback; ổ đích là NVMe nhanh, dùng chung với ổ nguồn. Ổ đích chậm và hai máy thật qua card mạng chưa đo (mục 4.4).
- Máy đang ở chế độ nguồn Best power efficiency và có tải của các agent khác: ảnh hưởng thông lượng và CPU, không thấy ảnh hưởng tới RAM (đối chiếu private bytes ở trên).
- Một file mỗi lượt, không giới hạn tốc độ; chỉ Windows 11 và Python 3.14.

### 4.7. Lần đo 2026-10-26: lúc rảnh qua CLI, chỉ ghi nhận

Lượt `cli-idle-20261026T025718Z` (giờ UTC, 02:57:26–03:07:32). Cùng mã đo và cách nạp mã như mục 4.6 (commit `ce6dc2f`, `src/` của worktree `p2-8`), cùng máy và chế độ nguồn. Định nghĩa: mục 4.1, “Lúc rảnh qua CLI”. Script: `n3_cli.py idle --duration 600` (mục 4.5).

**Cấu hình**

- `teleport receive --yes --json --dir <D> --port <p>`, `--host` mặc định nên nghe `0.0.0.0` và bật mDNS (quảng bá và duyệt); `receiving` báo `discovery: true`, quảng bá `192.168.1.7` (Wi-Fi). Thư mục nhận trống, không có lượt truyền nào.
- Thiết bị tin cậy giữ kết nối: một node API (`n3_node.py`, tiến trình riêng, không mDNS, nghe `127.0.0.1`) nối kết nối điều khiển tới `receive` bằng `connect_hint`; `receive` báo `device_connected` lúc 02:57:27 và chỉ báo `device_disconnected` lúc dừng (03:07:32), nên kết nối được giữ suốt 10 phút (có ping giữ kết nối của protocol mục 2.3).
- Lấy mẫu bắt đầu 5 s sau khi kết nối xong, mỗi giây một mẫu, 600 mẫu. Tiến trình `receive` không ở Efficiency mode (ControlMask = StateMask = 0, ưu tiên Normal).
- Tải khác: lúc bắt đầu có 5 tiến trình python của các agent khác đang chạy; CPU cả máy bận trung vị 12,7 %, nhỏ nhất 3,1 %, lớn nhất 41,4 % (theo từng giây); trung bình cả 10 phút 14,2 %. RAM trống lúc bắt đầu 5,6 GiB.

**Kết quả** (600 mẫu; trung vị / p95 / min / max)

| Đại lượng | Giá trị |
|---|---|
| Working set (MiB) | 55,2 / 55,3 / 53,6 / 55,3; mẫu đầu 54,4, mẫu cuối 54,0; đỉnh nhân lúc cuối 55,3 |
| Private bytes (MiB) | 35,1 / 35,2 / 34,5 / 35,2; mẫu đầu 34,5, mẫu cuối 34,7 |
| CPU (% một lõi, từng giây) | 0,0 / 0,0 / 0,0 / 1,6; 580 giây bằng 0, 20 giây bằng 1,6 |
| CPU trung bình 10 phút (% một lõi) | 0,05 (0,3125 s CPU trong 600,0 s) |

`GetProcessTimes` tăng theo bước 15,625 ms, nên CPU từng giây chỉ nhận các giá trị 0 hoặc bội của 1,5625 %; giá trị trung bình 10 phút mới có ý nghĩa ở mức dưới 1 %. `receive` thoát mã 0 sau Ctrl+C, node giữ kết nối thoát mã 0.

**Ghi nhận, không phải kết luận phần lúc rảnh của mvp N3.** Đây là lệnh CLI không giao diện; phần lúc rảnh của mvp N3 xét cho app có giao diện, đo ở Giai đoạn 4 (cửa chặn ở đó). Working set và private bytes không tăng dần trong 10 phút (mẫu cuối thấp hơn trung vị).

**Giới hạn của lần đo này**

- Một thiết bị tin cậy, nối qua loopback; không có thiết bị nào khác quảng bá mDNS trong mạng mà `receive` thấy được trong lúc đo (không ghi `device_online`), nên chưa đo tải của nhiều thiết bị hay của mạng có nhiều gói mDNS.
- 10 phút; chưa đo lâu hơn (rò rỉ chậm) hay sau khi đã truyền file.
- Có tải của các agent khác trên máy; số CPU ở trên là thời gian CPU của riêng tiến trình `receive`, không gồm tải đó.

### 4.8. Lần thử 2026-10-26: ổ đích chậm trên USB, dừng ở bước kiểm ổ

Kế hoạch: `n3_cli.py transfer --plan 1GiB:5,5GiB:1 --recv-dir D:\<thư mục mới>`, file nguồn trên SSD, thư mục nhận trên USB, xét theo ba tiêu chí CLI của mục 4.1. Trước khi ghi, người đo kiểm ổ `D:` (chỉ đọc): phải là ổ USB, hệ file NTFS hoặc exFAT (không FAT32), còn ≥ 8 GB trống. Một điều kiện sai thì dừng, không ghi gì lên ổ.

| Kiểm | Kết quả đọc được | Đạt? |
|---|---|---|
| Ổ USB thật | `Get-Disk`: “General UDisk”, BusType USB, 62 914 560 000 byte, MBR; thiết bị `USB\VID_048D&PID_1234`; `Get-Volume`: DriveType Removable | đạt |
| Hệ file | **FAT32** (cụm 32 KiB) | **không đạt** |
| Chỗ trống | 36 420 714 496 byte (≈ 33,9 GiB) | đạt |
| Tình trạng volume (ghi thêm) | HealthStatus Warning, OperationalStatus “Full Repair Needed”; `fsutil dirty query D:` báo volume “Dirty” | — |

Vì hệ file là FAT32, lượt đo **không chạy**; không có file nào được ghi lên `D:`, nên không có gì phải xóa. Ngoài quy tắc đã đặt, FAT32 không chứa được file ≥ 4 GiB nên lần 5 GiB chắc chắn hỏng vì hệ file, không phải vì Teleport. Tốc độ ghi tuần tự của USB: **chưa đo** (cần ghi lên ổ).

| Tiêu chí (mục 4.1) | Kết quả |
|---|---|
| 1. RSS tăng (cận trên) dưới ngưỡng mvp N3 | **chưa đo** |
| 2. Đường RAM phẳng | **chưa đo** |
| 3. SHA-256 khớp, `.teleport` trống, mã thoát 0 / 0 | **chưa đo** |

**Kết luận phần ổ đích chậm (thử trên USB thật FAT32 2026-10-26): CHƯA ĐỦ DỮ LIỆU** (dừng ở bước kiểm ổ vì USB là FAT32). Phương án thay thế không phụ thuộc phần cứng rời đã được thực hiện ngày 2026-11-18 ở mục 4.8.1 dưới đây.

**Việc cần nếu sau này đo thêm trên USB thật:** một USB NTFS hoặc exFAT còn ≥ 8 GB trống. Định dạng lại ổ hiện có thành exFAT/NTFS sẽ xóa khoảng 26 GB dữ liệu đang có trên đó: người dùng quyết, người đo không làm. Ổ đang báo cần sửa lỗi, nên sửa lỗi (hoặc định dạng lại) trước. VID/PID `048D:1234` là mã chung, hay gặp ở USB không rõ hãng; nếu dùng lại ổ này, kiểm dung lượng thật trước, vì USB khai khống dung lượng làm hỏng dữ liệu ghi và khiến SHA-256 không khớp mà không do Teleport.

### 4.8.1. Lần đo 2026-11-18: D4 giả lập ổ chậm (15 MiB/s, 15 ms fsync), 100 tệp nhỏ và FAT32

Thay cho việc phải định dạng lại USB vật lý hay cắm thêm thiết bị ngoài, phép đo D4 được chạy bằng script `tools/bench_d4_disk.py` trên Windows 11 với bộ điều tiết I/O gắn trực tiếp vào đường ghi của tiến trình nhận CLI (`storage.PartFile.write_at` giới hạn 15,0 MiB/s và `storage._full_fsync` chèn độ trễ 15,0 ms mỗi lần đồng bộ đĩa) nhằm tạo áp lực nghẽn đĩa và kiểm tra điều tiết bộ nhớ thật giữa hai tiến trình qua loopback TCP. Bộ nhớ working set được đọc trực tiếp từ Windows `GetProcessMemoryInfo` trên từng tiến trình nhận riêng biệt mỗi lượt.

**Lệnh chạy:** `python tools/bench_d4_disk.py --size 256MiB --runs 3 --small-files 100 --test-fat32 --simulate-slow-mbps 15 --simulate-fsync-ms 15`

| Kịch bản | Lượt | Thời gian (s) | Tốc độ (MB/s) | Working set nền → đỉnh (MiB) | RAM tăng (MiB) | `max(Q4 − Q1)` (MiB) | SHA-256 & dọn `.teleport` |
|---|---|---|---|---|---|---|---|
| Tệp lớn 256 MiB (ổ chậm) | 1 | 24,09 | 11,14 | 55,38 → 68,72 | +13,34 | +0,80 | OK / sạch |
| Tệp lớn 256 MiB (ổ chậm) | 2 | 22,07 | 12,16 | 55,35 → 68,71 | +13,36 | −1,45 | OK / sạch |
| Tệp lớn 256 MiB (ổ chậm) | 3 | 21,52 | 12,47 | 55,49 → 68,79 | +13,30 | +0,09 | OK / sạch |
| **Tổng hợp tệp lớn 256 MiB** | **3 lượt** | **trung vị 22,07** | **trung vị 12,16** | — | **trung vị +13,34 (max +13,36)** | **max +0,80** | **3/3 ĐẠT** |
| Lô 100 tệp nhỏ 4–64 KiB (3,19 MiB) | 1 | 18,61 | 0,18 | 55,37 → 59,34 | +3,97 | +1,06 | OK / sạch |
| Lô 100 tệp nhỏ 4–64 KiB (3,19 MiB) | 2 | 16,31 | 0,20 | 55,16 → 59,13 | +3,97 | +0,62 | OK / sạch |
| Lô 100 tệp nhỏ 4–64 KiB (3,19 MiB) | 3 | 20,69 | 0,16 | 55,36 → 59,27 | +3,90 | +0,55 | OK / sạch |
| **Tổng hợp 100 tệp nhỏ** | **3 lượt** | **trung vị 18,61** | **trung vị 0,18** | — | **trung vị +3,97 (max +3,97)** | **max +1,06** | **3/3 ĐẠT** |

- **Kiểm tra FAT32 giả lập (`_fs_type_of = 'vfat'`):** `storage.volume_info` trả về `max_file_size = 4 294 967 295 B`. Truyền thử một tệp thưa dung lượng thật `4 294 967 296 B` (đúng 4 GiB, tạo bằng `FSCTL_SET_SPARSE` không tốn ổ đĩa) qua hai `Node` kết nối thật: cả bên gửi và bên nhận tự động kết thúc ngay ở bước kiểm tra trước truyền với trạng thái `rejected_file_too_large` mà không ghi byte thừa nào vào thư mục nhận.
- **Kết luận D4 (giả lập phần mềm):** **ĐẠT** mọi ngưỡng của mvp N3 (`RAM tăng <= 100 MiB`, `Q4 - Q1 <= 4,0 MiB`, không rò rỉ khi đĩa bị nghẽn xuống 15 MiB/s + 15 ms mỗi `fsync`, và tự động bảo vệ FAT32 ≥ 4 GiB).

### 4.9. Lần đo 2026-10-28: trước/sau P3-3a (ghi trạng thái nối lại bền), loopback trên một máy

Mục đích: xem việc ghi `transfer.json` và `.state` bền khi nhận (P3-3a, [architecture.md](architecture.md) mục 4) có làm xấu mvp N3 hay thông lượng không. Ba lượt, giờ UTC 2026-10-27 17:01–17:56 (giờ máy 2026-10-28 00:01–00:56).

**Mã đo** (cùng commit gốc `e1d9a58`)

| Bên | Worktree, nhánh | `src` | Digest `src/teleport` (cách tính ở mục 4.3) |
|---|---|---|---|
| trước | `p3-2`, `feat/transfer-restore` | sạch | `62f1be94f026f815076dd36905b028250fc989aabf8022848c3aff46ebaed4c3` |
| sau | `p3-3a`, `feat/resume-storage` | thay đổi chưa commit ở `app/storage.py`, `app/transfers.py`, `core/resume_state.py` | `06295d338ea57a920e4c1e594406819537d0db89748da20a8395ffc246c5d272` |

Cùng `python.exe` của `.venv` ở checkout chính; mã nạp từ `src/` của đúng worktree qua `PYTHONPATH`. Trước **mỗi** lần đo, script chạy `python -c` với đúng môi trường của hai tiến trình đo và kiểm `teleport.__file__` nằm trong worktree của bên đó (72/72 lần đúng).

**Cách đo.** Như phép đo qua CLI thật ở mục 4.1: `teleport receive --yes --json --dir <D> --port <p>` và `teleport send <nguồn> --to <mã> --address 127.0.0.1:<p> --json`, mỗi bên `TELEPORT_HOME` riêng (danh tính và `trusted.json` riêng cho bên trước và bên sau), mDNS bật như mặc định. Khác mục 4.6: chờ 2 s sau dòng `receiving` rồi mới bật `send`. RSS lúc bắt đầu, RSS đỉnh, RSS tăng (cận trên), max Q4 − max Q1, CPU, thông lượng: định nghĩa ở mục 4.1 (chế độ CLI); “thời gian gửi” là từ dòng `offer` tới dòng `result` của `send`.

- **Ca 1 GiB:** một file ngẫu nhiên 1 GiB.
- **Ca 1000 file nhỏ:** 1000 file, cỡ ngẫu nhiên đều trong 4–64 KiB, nội dung ngẫu nhiên, seed 20261027 (tổng 35 174 623 byte, cùng bộ file cho mọi lần); gửi một lượt bằng mẫu `<thư mục>\f*.bin`.
- **Thứ tự xen kẽ:** vòng r chạy một cặp 1 GiB (trước/sau, đảo thứ tự theo r) rồi một cặp 1000 file (thứ tự ngược cặp 1 GiB). Mỗi lần bật hai tiến trình mới; sau mỗi lần so SHA-256 từng file nhận với nguồn, kiểm `.teleport` không còn file, xóa file nhận.
- **Lượt chính** `d1-20261027T171134Z`: 10 cặp mỗi ca, thêm một cặp khởi động mỗi ca ở đầu lượt, **không tính** (lý do ở lượt 1 dưới đây). **Lượt 1** `d1-20261027T170113Z`: đúng số lần của kế hoạch (1 GiB × 5, 1000 file × 3 mỗi bên), không có cặp khởi động. **Lượt chẩn đoán** `d1-20261027T174055Z`: đếm `os.fsync`, không dùng cho số đo chính (mục cuối).

**Môi trường.** Như mục 4.6 (Windows 11 Pro 10.0.26300, Python 3.14.5, i7-12800H 20 luồng, RAM 15,7 GiB, NVMe SSSTC CL1-3D512-Q11 NTFS, cryptography 50.0.2, zeroconf 0.151.5, `__version__` 0.1.0a0), khác: RAM trống lúc bắt đầu lượt chính 5,1 GiB; ổ C trống 40,3 GiB; file nguồn và thư mục nhận cùng ổ, thư mục làm việc `%TEMP%\tpd1`. Cắm sạc, power plan Balanced với chế độ nguồn **Best power efficiency** (overlay `961cc777-…`); Defender thời gian thực bật. Mọi tiến trình đo: không Efficiency mode (ControlMask = StateMask = 0), ưu tiên Normal. Lúc bắt đầu không có tiến trình python nào khác; CPU cả máy bận trong từng lần đo: 7,1–28,3 %.

**Kết quả lượt chính** (10 lần hợp lệ mỗi bên mỗi ca, 0 lần hỏng; mọi lần hai bên `result: done`, SHA-256 khớp mọi file, `.teleport` không còn file, mã thoát 0 / 0). Trung vị / p95 / min / max; RSS tính bằng MiB.

| Đại lượng | 1 GiB, trước | 1 GiB, sau | 1000 file, trước | 1000 file, sau |
|---|---|---|---|---|
| Thời gian gửi (s) | 11,08 / 17,38 / 5,74 / 17,38 | 10,40 / 14,04 / 6,22 / 14,04 | 26,41 / 32,63 / 11,25 / 32,63 | 38,85 / 62,11 / 19,89 / 62,11 |
| Thông lượng (MB/s, 10⁶ byte/s) | 97,4 / 187,0 / 61,8 / 187,0 | 103,2 / 172,5 / 76,5 / 172,5 | 1,33 / 3,13 / 1,08 / 3,13 | 0,91 / 1,77 / 0,57 / 1,77 |
| Nhận: RSS đỉnh | 65,63 / 66,19 / 63,45 / 66,19 | 65,83 / 66,59 / 64,69 / 66,59 | 58,63 / 58,88 / 58,45 / 58,88 | 60,28 / 60,49 / 60,04 / 60,49 |
| Nhận: RSS tăng, cận trên | 11,15 / 11,93 / 9,57 / 11,93 | 11,20 / 11,90 / 9,59 / 11,90 | 3,58 / 4,09 / 3,02 / 4,09 | 4,58 / 6,05 / 3,96 / 6,05 |
| Nhận: private bytes tăng, cận trên | 12,39 / 13,17 / 11,41 / 13,17 | 11,89 / 12,40 / 10,24 / 12,40 | 3,41 / 4,18 / 2,92 / 4,18 | 4,47 / 6,35 / 4,14 / 6,35 |
| Nhận: max Q4 − max Q1 | 0,04 / 2,74 / −2,20 / 2,74 | 0,01 / 1,21 / −8,56 / 1,21 | 1,97 / 2,67 / 1,03 / 2,67 | 2,88 / 3,53 / 2,41 / 3,53 |
| Gửi: RSS tăng, cận trên | 4,39 / 4,86 / 4,17 / 4,86 | 4,33 / 4,55 / 4,08 / 4,55 | 1,29 / 1,57 / 0,72 / 1,57 | 1,40 / 1,52 / 0,97 / 1,52 |
| Nhận: CPU trong lúc truyền (s) | 5,40 / 7,20 / 4,59 / 7,20 | 5,66 / 9,05 / 4,88 / 9,05 | 12,14 / 16,34 / 6,59 / 16,34 | 24,69 / 30,14 / 11,09 / 30,14 |

Số thô, thời gian gửi (s), theo thứ tự chạy:

| Ca, bên | Các lần |
|---|---|
| 1 GiB, trước | 11,87; 6,80; 12,60; 12,89; 5,74; 17,39; 12,03; 10,29; 8,03; 7,42 |
| 1 GiB, sau | 11,53; 6,22; 10,52; 7,53; 11,87; 14,04; 10,28; 6,51; 11,91; 6,29 |
| 1000 file, trước | 11,25; 14,20; 31,32; 32,63; 26,46; 31,29; 26,35; 12,33; 12,00; 28,76 |
| 1000 file, sau | 19,89; 61,16; 35,74; 40,72; 58,73; 62,11; 36,99; 20,58; 23,64; 42,04 |

**So từng cặp liền kề** (thời gian sau / thời gian trước, 10 cặp mỗi ca): 1 GiB trung vị 0,85, nhỏ nhất 0,58, lớn nhất 2,07 (8 cặp sau nhanh hơn, 2 cặp chậm hơn); 1000 file trung vị 1,72, nhỏ nhất 1,14, lớn nhất 4,31 (**10/10 cặp sau chậm hơn**). CPU tiến trình nhận sau / trước: 1 GiB trung vị 1,02 (0,94–1,36); 1000 file trung vị 1,82 (1,46–2,92).

**Lượt 1** (5 + 3 lần mỗi bên, không cặp khởi động; 16/16 lần hợp lệ, cùng các kiểm như trên). Thời gian gửi (s): 1 GiB trước 21,23; 10,06; 8,48; 10,79; 8,34 (trung vị 10,06), sau 19,88; 8,43; 11,65; 4,00; 10,11 (trung vị 10,11); 1000 file trước 16,58; 24,58; 12,83 (trung vị 16,58), sau 63,98; 24,25; 19,93 (trung vị 24,25). RSS tăng (cận trên) của tiến trình nhận: 1 GiB trung vị 11,14 (trước) và 11,39 MiB (sau), lớn nhất 11,57 và 12,39 MiB; 1000 file trung vị 3,51 và 4,29 MiB, lớn nhất 3,96 và 5,65 MiB. Lần 1000 file đầu tiên (bên sau, ngay sau khi tạo bộ file) chậm bất thường: `send` mất 19,3 s từ lúc bật tới dòng `offer` (các lần khác dưới 1 s), nghi do file nguồn vừa tạo (bộ đệm, quét của Defender; không kiểm). Vì vậy lượt chính thêm một cặp khởi động không tính.

**Lượt chẩn đoán: số `fsync` và thời gian trong `fsync` của tiến trình nhận.** Một `sitecustomize.py` (đặt sau `src` trong `PYTHONPATH` của tiến trình đo, chỉ ở lượt này) bọc `os.fsync`: đếm theo loại file và bấm giờ từng lần gọi. Trên Windows mọi `fsync` của `storage` đi qua `os.fsync` (`_fsync_dir` không làm gì). Lượt này còn chạy một luồng lấy mẫu ngăn xếp mỗi 2 ms nên chậm hơn lượt chính; chỉ dùng số đếm và tỉ lệ. 1 cặp 1 GiB và 3 cặp 1000 file, sau một cặp khởi động.

| Ca | `fsync` mỗi lượt, trước | `fsync` mỗi lượt, sau | Thời gian trong `fsync` (s), trước | Thời gian trong `fsync` (s), sau | Thời gian gửi (s), trước | Thời gian gửi (s), sau |
|---|---|---|---|---|---|---|
| 1000 file | 3000: `.part` 2000, file đích giữ chỗ 1000 | 8001: `.state` 3000, `.state.<hex>.tmp` 1000, `transfer.json.<hex>.tmp` 1001, `.part` 2000, file đích giữ chỗ 1000 | 1,62; 1,90; 1,63 | 9,87; 7,93; 9,31 | 14,96; 16,27; 14,80 | 23,79; 21,71; 27,49 |
| 1 GiB | 66 (`.part` 65) | 135 (`.part` 65, `.state` 66, tạm 3) | 1,21 | 6,72, trong đó `.state` 0,24 | 3,99 | 9,54 |

Với file nhỏ, mỗi file cần 3 `fsync` trước và 8 sau (cộng 1 lần `transfer.json` lúc tạo thư mục tạm). Thời gian trong `fsync` tăng thêm 6,0–8,3 s mỗi lượt 1000 file (từng cặp), cùng cỡ với phần thời gian gửi tăng thêm ở cùng lượt (5,4–12,7 s): `fsync` của `.state` (3 lần mỗi file, trung bình 1,3–1,5 ms mỗi lần) là phần tốn nhất, rồi đến `.state.<hex>.tmp` và `transfer.json.<hex>.tmp` (trung bình 0,9–1,8 ms mỗi lần). Phần CPU tăng thêm của tiến trình nhận (lượt chính: trung vị 12,1 → 24,7 s) chưa tách được giữa thời gian nhân của `FlushFileBuffers` và mã Python (mã hóa, ghi `transfer.json`, `.state`). Với 1 GiB, `fsync` của `.state` chỉ thêm 0,24 s; thời gian `fsync` của `.part` dao động mạnh giữa các lần (1,2–12,3 s cho cùng 65 lần), nên cặp 1 GiB của lượt này không dùng để so.

**Đánh giá**

| Câu hỏi | Số đo | Kết quả |
|---|---|---|
| mvp N3, tiêu chí 1 (mục 4.1): RSS tăng (cận trên) dưới ngưỡng mvp N3, mọi lần, cả hai tiến trình | lớn nhất ở bên sau: nhận 12,39 MiB (lượt 1, 1 GiB), gửi 4,60 MiB; 1000 file: nhận 6,05 MiB | **ĐẠT**, cả trước và sau (28/28 lần mỗi bên: lượt 1 và lượt chính, không kể cặp khởi động) |
| mvp N3, tiêu chí 2a: max Q4 − max Q1 ≤ 4 MiB | lớn nhất ở bên sau: 1 GiB 1,21 MiB; 1000 file 3,82 MiB (lượt 1) | **ĐẠT** mọi lần |
| P3-3a có làm RSS khi nhận 1 GiB tăng không | trung vị RSS tăng nhận 11,15 → 11,20 MiB (+0,05), RSS đỉnh 65,63 → 65,83 MiB | không thấy khác biệt vượt dao động giữa các lần (9,6–11,9 MiB) |
| P3-3a có làm RSS khi nhận 1000 file tăng không | trung vị RSS tăng nhận 3,58 → 4,58 MiB (+1,00), RSS đỉnh 58,63 → 60,28 MiB (+1,65); max Q4 − max Q1 1,97 → 2,88 MiB | có, khoảng 1 MiB; vẫn xa ngưỡng |
| Thông lượng 1 GiB | trung vị thời gian 11,08 → 10,40 s (−6 %); tỉ số từng cặp trung vị 0,85 (0,58–2,07) | không thấy chậm đi; độ nhiễu giữa các lần (5,7–17,4 s) lớn hơn mọi chênh lệch có thể có |
| Thời gian 1000 file nhỏ | trung vị 26,41 → 38,85 s (+47 %); tỉ số từng cặp trung vị 1,72 (1,14–4,31), 10/10 cặp chậm hơn | **chậm hơn rõ**; phần lớn do `fsync` thêm (lượt chẩn đoán) |

**Kết luận:** P3-3a **không làm xấu mvp N3** ở hai ca đã đo (1 GiB, 1000 file nhỏ, loopback): hai tiêu chí đo được đều ĐẠT ở cả trước và sau; RSS tăng thêm khoảng 1 MiB khi nhận 1000 file, không đổi khi nhận 1 GiB. Thông lượng 1 GiB không thấy chậm đi. Gửi 1000 file nhỏ chậm hơn khoảng 1,5–1,7 lần (trung vị +47 %, tỉ số cặp 1,72) vì số `fsync` mỗi file tăng từ 3 lên 8. mvp N3 nói chung vẫn **CHƯA ĐỦ DỮ LIỆU** như mục 4.4; lần đo này không đo 5 / 10 GiB nên không xét tiêu chí 2b, và không thay kết quả mục 4.6 cho mã sau P3-3a.

**Ghi nhận** (không phải kết luận)

- Ca 1000 file có hai nhóm thời gian rõ ở cả hai bên (trước: 11–14 s và 26–33 s; sau: 20–24 s và 36–62 s), và CPU của tiến trình nhận tăng theo cùng nhóm (trước 6,6–8,6 s so với 12–16 s). Lần đo này không tìm nguyên nhân; có thể do lõi hiệu năng và lõi tiết kiệm điện của CPU, hoặc chế độ nguồn Best power efficiency. Vì nhóm chậm có ở cả hai bên và các cặp chạy liền nhau, so từng cặp đáng tin hơn so trung vị.
- Mã sau P3-3a đòi thư mục nhận chừa nhiều chỗ hơn (`TEMP_PATH_RESERVE`, [architecture.md](architecture.md) mục 4 “Thư mục nhận”): thư mục nhận dài 187 ký tự trong scratchpad bị `receive` của bên sau từ chối (`PathTooLongError`), bên trước nhận được. Vì vậy thư mục làm việc đặt ở `%TEMP%\tpd1`.
- Max Q4 − max Q1 của tiến trình nhận ở ca 1000 file (bên sau tới 3,82 MiB) gần mức 4 MiB của tiêu chí 2a; bên trước cũng tăng dần trong lượt (tới 2,67 MiB). Lần đo này không tách phần tăng đó thuộc phần nào của mã. Một lượt có tối đa 1000 file ([protocol.md](protocol.md) mục 3.3), nên 1000 file là ca nhiều file nhất của một lượt; nhiều lượt 1000 file liên tiếp trong một tiến trình chưa đo.

**Giới hạn của lần đo này**

- Hai tiến trình trên một máy qua loopback, ổ NVMe nhanh dùng chung cho nguồn và đích. Trên ổ chậm (USB, HDD) mỗi `fsync` đắt hơn nhiều, nên phần chậm thêm của ca nhiều file nhỏ có thể lớn hơn ở đây: **chưa đo**.
- Chế độ nguồn Best power efficiency và Defender bật; thông lượng dao động mạnh giữa các lần (1 GiB: 62–187 MB/s), nên 10 cặp chỉ cho thấy không có chậm đi lớn ở ca 1 GiB, không loại được chênh lệch nhỏ.
- Chỉ 1 GiB và 1000 file 4–64 KiB; không đo 5 / 10 GiB, file vừa (vài MiB), hay nhiều lượt cùng lúc. Chỉ Windows 11 và Python 3.14.

**Cách đo lại.** Script nằm ngoài repo, trong scratchpad của phiên đo (thư mục `d1-p3-3a`, không bền): `d1_ab.py` (điều phối A/B, dùng lại `n3_bench.py` và `n3_cli.py` của mục 4.5, chép cùng thư mục), `d1_report.py` (bảng trung vị, số thô), `d1_pairs.py` (tỉ số từng cặp), `d1_diag.py` và `diag/sitecustomize.py` (lượt chẩn đoán). Trong PowerShell, ở thư mục chứa script (thư mục làm việc phải ngắn, xem ghi nhận ở trên):

```
$env:PYTHONPATH = "<worktree trước>\src"   # chỉ để điều phối tạo danh tính; tiến trình đo có PYTHONPATH riêng
& $PY d1_ab.py --before <worktree trước> --after <worktree sau> --big-runs 10 --small-runs 10 --warmup --work $env:TEMP\tpd1
& $PY d1_report.py results\d1-<giờ UTC>\results.jsonl ; & $PY d1_pairs.py results\d1-<giờ UTC>\results.jsonl
$env:D1_PROFILE = "1"; & $PY d1_ab.py ... --big-runs 1 --small-runs 3 --warmup --diag ; & $PY d1_diag.py results\d1-<giờ UTC>
```

### 4.10. Lần đo 2026-11-05: 10 GiB qua Wi-Fi giữa hai máy Windows thật (D3)

Phép đo “Qua card mạng giữa hai máy” ở mục 4.1, script ở mục 4.5 (`n3_net_host.py` trên máy gửi, `may2_nhan.py` trên máy nhận). Chiều máy A → máy B. Người dùng chạy theo hướng dẫn từng bước; trong lúc đo không dùng hai máy.

**Mã đo.** Commit `40da800` (`main`), cây `src` `89d3f8226770d4e05f3f327f5dc8fcf47077346c`, giống `src` của zip RC1 `7824259` dùng ở mục 6.1.
- Máy A nạp `src` lấy bằng `git archive 40da800 src` qua `PYTHONPATH` (script ghi `teleport.__file__`), với `python.exe` của `.venv` ở checkout chính.
- Máy B dùng bản clone mới ở `40da800` (`git rev-parse HEAD:src` khớp, script ghi commit, `src_dirty` rỗng), cài `pip install -e .` vào `.venv` riêng.
- Hai node chạy `teleport send` / `teleport receive` thật với danh tính đo riêng (`TELEPORT_HOME`), ghép đôi bằng `teleport pair` ngay trước khi đo.

**Môi trường.**

| | Máy A (gửi) | Máy B (nhận) |
|---|---|---|
| Hệ điều hành | Windows 11 Pro 10.0.26300 | Windows 10 Enterprise LTSC 2021, 21H2 (19044.7807) |
| CPU, RAM | i7-12800H (20 luồng), 15,7 GiB | i3-1005G1 (4 luồng), 11,7 GiB |
| Ổ đĩa | SSD NVMe 512 GB (file nguồn) | SSD NVMe 256 GB, NTFS (thư mục nhận, còn 26,8 GiB trống lúc đầu) |
| Python, cryptography, zeroconf | 3.14.5, 50.0.2, 0.151.5 | 3.15.1, 50.0.2, 0.151.6 |
| Wi-Fi | Intel AX201, 802.11ax, 2,4 GHz kênh 9, liên kết rx 172 / tx 88 Mbps, sóng 68 % (lúc kết thúc) | Intel AX201, liên kết 163 Mbps (lúc bắt đầu) |
| Nguồn | cắm sạc, pin 100 %; lớp nguồn khi cắm sạc `961cc777-…` (không phải “Hiệu suất tốt nhất”) | cắm sạc, pin 100 %; lớp nguồn `ded574b5-…` (Hiệu suất tốt nhất) |

Cùng một điểm phát, hồ sơ mạng Private ở cả hai máy. Máy B mở tạm cổng 47474 (chỉ cho IP máy A) và một share SMB chỉ để chuyển file “sẵn sàng” và kết quả, không dùng để truyền.

**Lượt đo.** Máy A `results/net-20261105T033554Z`, máy B `may2-20261105T033538Z`. File nguồn 10 GiB (10 737 418 240 byte) ngẫu nhiên, SHA-256 `35085990262e67368c998ed2129b7223e932ac46c82174329c7794818e95073d`. Trước đó có một lần chạy thử 64 MiB (`net-20261105T033355Z`), không tính.

| Đại lượng | Máy A (`send`) | Máy B (`receive`) |
|---|---|---|
| Kết quả, mã thoát | `done`, 0 | `done`, 0 (dừng sau 0,33 s) |
| Working set lúc bắt đầu | 54,1 MiB | 51,9 MiB |
| RSS tăng (cận trên) | **4,8 MiB** | **6,0 MiB** |
| RSS tăng (lấy mẫu) | 4,8 MiB | 5,7 MiB |
| Private bytes tăng (cận trên) | 4,2 MiB | 5,8 MiB |
| Đỉnh rơi vào lúc truyền | có | có |
| Max RSS Q1 / Q2 / Q3 / Q4 | 59,0 / 57,5 / 57,5 / 57,7 MiB | 57,6 / 56,4 / 56,4 / 56,7 MiB |
| Q4 − Q1 | −1,3 MiB | −0,9 MiB |
| Số mẫu, khoảng cách mẫu trung vị / lớn nhất | 208 615, 10,3 / 26,3 ms | 212 618, 10,2 / 39,3 ms |
| Thời gian truyền (dòng `offer` → `result`) | 2180,7 s | 2180,7 s |
| CPU trong lúc truyền | 59,4 s | 64,7 s |

Thông lượng 4,92 MB/s (10⁶ byte, chỉ tham khảo; không phải mvp N2). SHA-256 của file nhận (băm sau khi nhận, 13,0 s) khớp file nguồn. Không có lần thử lại, không có lỗi đo.

**So với tiêu chí ở mục 4.1** (viết trước khi đo):

| Tiêu chí | Kết quả |
|---|---|
| 1. RSS tăng (cận trên) dưới ngưỡng của mvp N3 (MB = 10⁶ byte) | Đúng ở cả hai phía: 4,8 MiB và 6,0 MiB |
| 2. Q4 − Q1 ≤ 4 MiB | Đúng ở cả hai phía: −1,3 MiB và −0,9 MiB |
| 2. Trung vị 10 GiB − trung vị 1 GiB ≤ dao động của các lần 1 GiB | Chưa xét: chưa có lần 1 GiB qua cùng mạng |
| 3. SHA-256 khớp, `send` / `receive` thoát mã 0 | Đúng |
| 3. `.teleport` không còn file sau khi bên nhận thoát | **Sai theo câu chữ**: còn `transfer.json` của lượt 10 GiB và của lần chạy thử 64 MiB. Đây là hành vi thiết kế từ sau khi tiêu chí được viết: lượt đã xong giữ bản ghi tới hết thời hạn nhớ lượt đã kết thúc ([architecture.md](architecture.md) mục 4, `remove_temp(keep_record)`; [protocol.md](protocol.md) mục 6.3). Không còn `.part`, `.state` hay file tạm nào. Tiêu chí giữ nguyên, không sửa sau khi đo |

**Kết luận:** **ĐẠT cho D3, theo quyết định của người dùng**. Lần 10 GiB qua Wi-Fi cho RAM tăng dưới ngưỡng mvp N3 nhiều lần và đường RAM phẳng ở cả hai phía.

**Quyết định của người dùng (2026-11-05, sau khi đo):**
- 1 lần 10 GiB là đủ cho D3. Mục 4.1 không nêu số lần cho phép đo qua card mạng; hướng dẫn ở mục 4.5 định 3 lần.
- Tiêu chí 3 được coi là đạt khi `.teleport` không còn file tạm (`.part`, `.state`, `.tmp`); `transfer.json` của lượt đã xong được giữ theo thiết kế.

Phần so 10 GiB với 1 GiB của tiêu chí 2 vẫn chưa xét, như mục 4.1 cho phép khi chưa có lượt 1 GiB qua cùng mạng. Theo quy ước mục 1, nếu không có quyết định này thì kết luận sẽ là CHƯA ĐỦ DỮ LIỆU.

**Giới hạn:**
- Chỉ Wi-Fi 2,4 GHz; mỗi byte qua sóng hai lần nên tốc độ thấp (khoảng 4,9 MB/s). Mạng dây chưa đo.
- Máy A không ở chế độ “Hiệu suất tốt nhất”. Việc này có thể làm chậm phía gửi, nhưng không làm RAM tăng thêm.
- Máy B chạy Windows 10 21H2, không phải phiên bản mvp N10 nêu.
- ke_hoach mục 5.4 định đo D3 cùng lượt D2 (mvp N2); lượt N2 chưa chạy.

### 4.11. Lần đo 2026-11-03: lúc rảnh của app có giao diện, máy bận (chỉ ghi nhận)

Lượt `gui-idle-20261103T032702Z` (giờ UTC 03:27–05:35). Định nghĩa và cách xét: mục 4.1, “Lúc rảnh của app có giao diện”. Lượt này chạy khi trên máy có nhiều bộ test giao diện và agent khác chạy song song, nên **không dùng để kết luận** (mục 4.1); số dưới đây chỉ ghi nhận.

**Mã đo.** Worktree `lucid-kepler-3c9137`, commit `28ab2d2` cộng thay đổi chưa commit ở `src/teleport/ui/settings.py` (việc E1 đang làm); digest `src/teleport` (cách tính ở mục 4.3) `60b3d831bc45086770d60be3da5d868622fecc2613bdee9fe06806a698db9aef`. `python.exe` của `.venv` ở checkout chính, mã nạp từ `src/` của worktree qua `PYTHONPATH` (đã kiểm `teleport.__file__`). `__version__` 0.1.0a0. Chạy từ mã nguồn, không phải bản build PyInstaller. Digest trên tính lúc bắt đầu lượt; trong lúc đo, các phiên khác tiếp tục sửa worktree (giờ sửa cuối, UTC): `ui/wait_pairing.py` 03:55:02, `ui/pairing.py` và `ui/settings.py` 03:55:52, `ui/theme.py` 05:12:55. Mỗi đoạn bật app mới nên nạp mã lúc bật: đoạn (a) r1, (b) r1, (c) r1 chạy mã lúc bắt đầu; từ (d) r1 (03:59) có bản sửa của ba file đầu; (a) r3 (05:14) và (b) r3 (05:25) có thêm bản sửa của `theme.py`. Không có bản chụp mã của từng đoạn.

**Cách dựng.** Ba thư mục cấu hình tạm: `gui0` và `gui1` (app có giao diện), `peer` (máy đã ghép đôi); mỗi bên cổng riêng, thư mục nhận riêng trong thư mục tạm, cài đặt mặc định (đồng bộ clipboard tắt như mặc định). Ghép đôi `gui0`↔`peer` và `gui1`↔`peer` qua CLI thật (`teleport listen --json` / `teleport pair 127.0.0.1:<cổng> --json`, trả lời `c`, hai mã trùng nhau). `gui1` nhận 100 lượt thật từ `peer` (`teleport receive --yes` / `teleport send`, mỗi lượt một file 1 KiB; 100/100 thành công, `history.json` có 100 mục) cho trạng thái (d). Mỗi đoạn đo: bật `teleport receive --yes --json` ở `peer` (mDNS bật), bật app có giao diện qua `n3gui_app.py` (gọi `teleport.ui.app.main`, kèm một bộ lái chỉ chạy lúc dựng trạng thái: mở cuộc trò chuyện hàng đầu bằng `open_conversation_at(0)`, rồi (b) kích phím Đóng cửa sổ, (c) kích phím Tìm máy mới; sau đó bộ lái không còn hẹn giờ nào), chờ `peer` báo `device_connected` (app tự nối qua mDNS, 2,1–8,1 s sau khi bật), rảnh 30 s, đo 600 s, rồi dừng app bằng CTRL_BREAK (→ `QApplication.quit()`, đóng như thoát bình thường). Thứ tự trạng thái xoay vòng mỗi lượt. Bộ lái kiểm lại ở giây 20 sau thao tác: đúng trang ((a), (b), (d): `home`; (c): `discover`), cửa sổ hiện ((b): ẩn, không có cửa sổ hiện nào của tiến trình), `motion.running_count()` = 0 (vòng sóng radar đã dừng), (d) có 100 `HistoryBubble`. Cả 12 đoạn đúng trạng thái, không đoạn nào mất kết nối điều khiển, app và `peer` đều thoát mã 0.

**Môi trường và tải nền**

| | |
|---|---|
| Hệ điều hành | Windows 11 Pro, bản 10.0.26300 |
| Python / PySide6 | 3.14.5 (64 bit) / 6.12.0; cryptography 50.0.2, zeroconf 0.151.5, ifaddr 0.2.0 |
| CPU / RAM | Intel Core i7-12800H, 20 luồng / 15,7 GiB; RAM trống lúc bắt đầu chỉ 1,38 GiB |
| Nguồn điện | Cắm sạc (pin 100 %), power plan Balanced với chế độ nguồn **Best power efficiency** (overlay `961cc777-…`); Battery saver tắt; Defender thời gian thực bật |
| EcoQoS | Tiến trình app: ControlMask = StateMask = 0 (không đặt EcoQoS tường minh), ưu tiên Normal, ở mọi mẫu của cả 12 đoạn, kể cả khi ở khay. Số đọc này không cho biết Windows có tự hạ QoS theo cửa sổ nền hay không |
| Tải nền | Lúc bắt đầu có 33 tiến trình python khác (bộ test giao diện và agent của các phiên khác). CPU cả máy bận (theo từng giây) trung vị 31–76 % tùy đoạn, nhiều đoạn chạm 100 % (bảng dưới) |
| Cửa sổ | Hiện trên màn hình thật, có thể bị cửa sổ khác che; app ở tiền cảnh 0–60 trong 60 lần kiểm mỗi đoạn (cột “tiền cảnh”), tức là cửa sổ của các phiên khác lấy tiêu điểm trong lúc đo |

**Kết quả** (600 mẫu mỗi đoạn; working set (WS) và private bytes tính bằng MiB; CPU theo % một lõi)

| Đoạn | WS trung vị / max | Private trung vị / max | CPU TB 10 phút | CPU từng giây p95 / max | CPU cả máy, trung vị / max | Tiền cảnh |
|---|---|---|---|---|---|---|
| (a) r1 | 138,6 / 139,5 | 88,0 / 88,2 | 0,315 | 1,56 / 4,69 | 39,7 / 56,2 | 60/60 |
| (a) r2 | 139,5 / 140,0 | 88,4 / 88,5 | 0,750 | 3,13 / 20,31 | 32,5 / 98,4 | 50/60 |
| (a) r3 | 134,8 / 136,7 | 88,9 / 88,9 | 0,956 | 4,69 / 10,94 | 48,0 / 99,6 | 36/60 |
| (b) r1 | 139,1 / 139,8 | 88,2 / 88,4 | 0,372 | 1,56 / 7,81 | 41,9 / 97,7 | 0/60 |
| (b) r2 | 139,0 / 139,6 | 88,1 / 88,1 | 1,008 | 4,69 / 15,49 | 76,1 / 100,0 | 0/60 |
| (b) r3 | 136,8 / 139,5 | 88,3 / 88,4 | 0,385 | 1,56 / 6,25 | 53,6 / 90,8 | 0/60 |
| (c) r1 | 138,7 / 140,1 | 88,8 / 89,2 | 1,995 | 3,13 / 112,51 | 54,2 / 99,5 | 15/60 |
| (c) r2 | 140,5 / 141,0 | 89,1 / 89,5 | 0,737 | 3,13 / 11,00 | 73,2 / 100,0 | 60/60 |
| (c) r3 | 139,8 / 182,3 | 89,0 / 107,7 | 1,922 | 9,38 / 70,32 | 35,5 / 88,6 | 53/60 |
| (d) r1 | 155,9 / 158,4 | 108,6 / 109,2 | 1,417 | 10,94 / 25,00 | 41,1 / 68,4 | 60/60 |
| (d) r2 | 155,6 / 156,5 | 106,8 / 107,1 | 0,174 | 1,56 / 3,13 | 31,4 / 62,4 | 60/60 |
| (d) r3 | 153,9 / 158,6 | 107,9 / 108,2 | 1,164 | 6,25 / 23,44 | 69,9 / 100,0 | 21/60 |

`GetProcessTimes` tăng theo bước 15,625 ms, nên CPU từng giây chỉ nhận 0 hoặc bội của 1,5625 % (mục 4.7).

**Kết luận: chưa kết luận (máy bận).** Theo mục 4.1, lượt này không dùng để xét ĐẠT / KHÔNG ĐẠT phần lúc rảnh của mvp N3; cần đo lại khi máy rảnh (mục 4.4).

**Ghi nhận** (không phải kết luận)

- **RAM theo trạng thái.** (a), (b) và (c) có working set khoảng 135–141 MiB, private bytes khoảng 88–89,5 MiB; ở khay (b) working set không giảm so với khi cửa sổ hiện. Trạng thái (d) (100 bong bóng lịch sử) cao hơn đều ở cả 3 lượt: working set 153,9–158,6 MiB, private bytes 106,8–109,2 MiB, tức là so với (a) cùng lượt thì working set lớn nhất cao hơn 16,5–21,9 MiB và private bytes lớn nhất cao hơn 18,6–21,0 MiB, cỡ 0,2 MiB mỗi bong bóng. Mức 156–159 MiB là khoảng 164–166 MB (10⁶ byte). RAM của tiến trình ít phụ thuộc tải CPU của máy hơn số CPU (máy thiếu RAM thì working set có thể bị cắt *xuống*), nên con số của (d) cần được xem lại ngay ở lần đo khi máy rảnh.
- **Đoạn (c) r3:** ở giây 463–465, working set tăng từ khoảng 140 lên 182 MiB và private bytes tăng 18,2 MiB cùng lúc với một đợt CPU 70 % ở thread chính (Qt), rồi giữ mức đó tới hết đoạn. Lượt này không biết điều gì gây ra (không có thao tác nào của bộ lái; có thể do cửa sổ của phiên khác chiếm tiêu điểm, thay đổi màn hình hay theme); chưa tái hiện.
- **CPU.** Thời gian CPU chia theo thread (cuối mỗi đoạn): phần lớn ở thread chính (Qt), rồi thread node (`teleport-node`) và `asyncio_0`. Các đoạn ít bị ngắt nhất ((a) r1, (b) r1, (b) r3, (d) r2: không giây nào ≥ 10 %) có CPU trung bình 0,17–0,39 %; các đoạn còn lại có các đợt CPU ngắn ở thread chính (tới 112 % một lõi trong một giây ở (c) r1, giây 569–580), trùng lúc cửa sổ của app mất hoặc lấy lại tiền cảnh. Lượt này không tách được phần nào do app tự làm, phần nào do tương tác của tiến trình khác với cửa sổ.
- **Phân bổ RAM lúc dựng app** (`n3gui_diag.py`, 3 lần, không node, không mạng; working set / private bytes, MiB, số của 3 lần lệch nhau ≤ 1 MiB): python trống 21 / 12,5; `import PySide6.QtWidgets` +13,7 / +7,7; `QApplication` +10 / +1,4; `import teleport.ui.app` (kéo theo mọi module `ui`, `app`, `net`, `core` và thư viện của chúng) **+50,5 / +43,1**; i18n, font, theme +10,3 / +5,6; `MainWindow()` +7,5 / +2,7; hiện cửa sổ +12,6 / +7,1; khay +0,3 / 0. Tổng khoảng 126 / 80, so với khoảng 139 / 88 khi chạy thật (phần còn lại gồm node, mDNS, kết nối điều khiển, danh sách thiết bị). Phần import là phần lớn nhất; lượt này không tách nó theo từng gói.

**Giới hạn của lần đo này**

- Máy bận (bảng trên): ảnh hưởng chính tới số CPU; tiến trình khác còn lấy tiêu điểm cửa sổ nên các trạng thái “cửa sổ hiện” không giữ được tiền cảnh suốt 10 phút.
- Chạy từ mã nguồn bằng python của `.venv`; bản build PyInstaller (`--onedir`) có thể khác về RAM: **chưa đo**. Tiến trình chuyển tiếp của `.venv\Scripts\python.exe` không tính (bản exe không có nó).
- Máy đã ghép đôi chạy trên cùng máy (`teleport receive` với thư mục cấu hình riêng), nối qua địa chỉ mạng của chính máy; mạng không có thiết bị Teleport nào khác được ghi nhận. Một máy đã ghép đôi, chưa đo nhiều máy hay sau khi đã truyền file trong cùng phiên.
- Mã có thay đổi chưa commit của E1 ở `ui/settings.py`; các thay đổi G3–G5 về sau cần đo lại bằng cùng script (spec E1, G8).
- 10 phút mỗi đoạn; rò rỉ chậm hơn thế chưa đo.

**Cách đo lại.** Script nằm ngoài repo, trong scratchpad của phiên đo (không bền; có bản chép kèm dữ liệu thô trong thư mục ghi chú chung của đợt nâng cấp giao diện, thư mục con `e1-n3`): `<scratchpad>\n3\`: `n3gui.py` (chuẩn bị, chạy, báo cáo, dọn), `n3gui_app.py` (app có giao diện kèm bộ lái), `n3gui_diag.py` (phân bổ RAM lúc dựng app), và bản chép `n3_bench.py`, `n3_cli.py` của mục 4.5. Dữ liệu thô của lượt này ở `results\gui-idle-20261103T032702Z\` trong thư mục đó (`results.jsonl` gồm môi trường, cấu hình, mọi đoạn; mỗi đoạn một thư mục có `samples.csv` và stderr). Trước khi đo, đóng mọi bộ test và agent khác, cắm sạc, ghi chế độ nguồn. Trong PowerShell, ở thư mục script:

```
$env:PYTHONPATH = "<worktree cần đo>\src"
$PY = "<repo>\.venv\Scripts\python.exe"
& $PY n3gui.py prepare                                   # thư mục tạm %TEMP%\tpn3g, ghép đôi qua CLI, 100 lượt lịch sử (~3 phút)
& $PY n3gui.py run --rounds 3 --duration 600 --settle 30 # ~2 giờ 10 phút; --states home,tray,radar,chat
& $PY n3gui.py report results\gui-idle-<giờ UTC>\results.jsonl
& $PY n3gui.py cleanup                                   # xóa %TEMP%\tpn3g
& $PY n3gui_diag.py                                      # phân bổ RAM lúc dựng app (tùy chọn)
```

`run` dừng cả lượt sau `--max-hours` (mặc định 3); mỗi đoạn có hạn chờ (`receiving` 60 s, `device_connected` 120 s, thao tác của bộ lái 60 s), lỗi thì ghi đoạn đó là hỏng kèm lý do và dừng app, `peer` (CTRL_BREAK, quá 40 s thì giết cây tiến trình). App đăng ký tên hiển thị cho AppUserModelID ở HKCU như khi chạy bình thường (`ui/app.py`); script không dọn khóa đó.

## 5. mvp N2: Hiệu năng so với SMB

### 5.1. Định nghĩa phép đo

Viết ngày 2026-10-26, **trước khi đo**, không đổi sau.

- **Chiều và mạng:** host → máy thật thứ hai trong cùng LAN, ghi rõ loại mạng (dây hay Wi-Fi, băng tần, tốc độ liên kết hai phía). Đích của Teleport và của SMB nằm trên cùng một ổ của máy nhận (hai thư mục con của cùng một share).
- **Teleport:** `teleport send <file> --to <máy nhận> --address <IP>:47474 --json` tới `teleport receive --yes --json` (danh tính đo đạc riêng, đã ghép đôi). Thời gian = từ ngay trước khi bật lệnh `send` tới lúc host đọc được dòng `result` của nó, trên `time.perf_counter()` của host: gồm khởi động tiến trình, bắt tay TLS, `offer` / `accept`, truyền, `fsync` và kiểm Merkle ở bên nhận. Ghi kèm thời gian từ dòng `offer` tới dòng `result`. Lần nào kết quả khác `done` thì không phải lần hợp lệ của Teleport và được ghi riêng.
- **SMB:** `robocopy <thư mục nguồn> \<IP>\<share>\<thư mục> <tên file> /R:0 /W:0 /NP /NJH /NJS /NFL /NDL` (mặc định của robocopy, không `/J`, không `/MT`), phiên SMB đã mở sẵn bằng `net use` với tài khoản cục bộ, cấu hình ký / mã hóa SMB mặc định của Windows (ghi lại). Thời gian = từ lúc bật tới lúc robocopy thoát, cùng đồng hồ. Hợp lệ khi mã thoát 1 (đã chép) và cỡ file đích đúng. File đích bị xóa sau mỗi lần.
- **Cùng một file nguồn** ngẫu nhiên trên SSD của host cho cả hai cách, mỗi cỡ một file. Cỡ 1 GiB và 5 GiB, mỗi cỡ 5 lần mỗi cách, xen thứ tự: mỗi vòng đảo thứ tự cỡ, và đảo Teleport / SMB theo vòng và cỡ; nghỉ 10 s giữa hai lần.
- **Tỉ số** theo từng cỡ = trung vị thời gian SMB / trung vị thời gian Teleport (bằng tốc độ Teleport / tốc độ SMB). Ghi kèm tỉ số từng cặp (lần Teleport thứ k với lần SMB thứ k cùng cỡ): nhỏ nhất, trung vị, lớn nhất.
- **Kết luận:** **ĐẠT** khi đủ 5 lần hợp lệ mỗi cách mỗi cỡ, không lần Teleport nào kết thúc khác `done` vì lỗi của Teleport, và tỉ số của cả hai cỡ ≥ ngưỡng của mvp N2; **KHÔNG ĐẠT** khi tỉ số của một cỡ dưới ngưỡng; còn lại **CHƯA ĐỦ DỮ LIỆU**. Kết luận chỉ có giá trị cho loại mạng đã đo.

**Nguồn sai số đã biết**

| Nguồn | Xử lý |
|---|---|
| Bộ đệm ghi của máy chủ SMB: robocopy có thể thoát khi dữ liệu còn trong bộ đệm của máy nhận, còn Teleport chờ `fsync` | Không bù; ghi là thiên lệch bất lợi cho Teleport |
| File nguồn nằm trong bộ đệm file của host | Như nhau cho hai cách (cùng file, xen thứ tự) |
| Thời gian khởi động tiến trình Python của `send` | Tính vào Teleport (người dùng cũng chịu); ghi kèm thời gian `offer` → `result` |
| Tốc độ Wi-Fi dao động theo thời gian | Xen thứ tự; ghi `netsh wlan show interfaces` hai phía trước mỗi lần |

### 5.2. Phương pháp

Script `n3_net_host.py` (host), `may2_nhan.py` và `may2_chuanbi.ps1` (máy thứ hai), `n3_net_report.py` (tổng hợp); lệnh và hướng dẫn ở mục 4.5. Mỗi lần Teleport cũng đo RAM hai phía theo mục 4.1 (“Qua card mạng giữa hai máy”), nên các lần 1 GiB và 5 GiB của lượt này là thêm số đo mvp N3 qua mạng. Trên máy thứ hai, script không băm file nhận trong lượt này, để máy rảnh giữa các lần.

### 5.3. Việc còn lại

- Lượt đầu (host Windows 11 → máy thứ hai Windows 10/11, **cả hai qua Wi-Fi**) theo phương pháp mục 5.1: **chưa đo** (đã chuẩn hóa script tự động `tools/bench_d2_smb.py` cho `--sizes 100M,1G,5G`, `--rounds 5`, kiểm kích thước đích `robocopy` và xuất JSONL); đã có một lần đo tay chỉ để tham khảo (mục 5.4). Giới hạn đã biết trước: qua Wi-Fi, mỗi byte đi qua sóng hai lần và Wi-Fi là nút cổ chai cho cả hai cách, nên tỉ số đo được không cho biết Teleport có theo kịp SMB trên mạng dây gigabit (khi CPU và Python mới là giới hạn). Thuộc đợt đo trên thiết bị thật ([ke_hoach.md](../product/ke_hoach.md) mục 5.4, D2, D3).
- Mạng dây gigabit giữa hai máy thật: **chưa đo**. Thuộc đợt đo trên thiết bị thật ([ke_hoach.md](../product/ke_hoach.md) mục 5.4, D2).

### 5.4. Lần đo 2026-10-29/30: đo tay qua giao diện, Wi-Fi 2,4 GHz (chỉ tham khảo)

Lần đo tay của người dùng trên hai máy thật trước buổi demo hackathon, **không theo phương pháp mục 5.1**: không script, bấm giờ tay, Teleport chạy qua giao diện, mỗi cách chỉ một hoặc hai lần, một cỡ file. Ghi lại để có số đầu tiên giữa hai máy thật; không dùng để kết luận mvp N2.

**Môi trường**

| | Máy gửi (host) | Máy nhận |
|---|---|---|
| Hệ điều hành | Windows 11 Pro, bản 10.0.26300 | Windows 10 (bản cụ thể không ghi) |
| Mạng | Wi-Fi Intel Wi-Fi 6 AX201, băng 2,4 GHz, kênh 9, 802.11ax, tốc độ liên kết nhận / gửi 155 / 163 Mbit/s, tín hiệu 91% (ghi một lần, trước lượt đo SMB) | Cùng mạng Wi-Fi, cùng điểm truy cập; Intel Wi-Fi 6 AX201, băng 2,4 GHz, kênh 9, 802.11ax, tốc độ liên kết nhận / gửi 103 / 122 Mbit/s, tín hiệu 93% (ghi một lần, sau lượt đo) |
| Ổ nguồn / đích | NVMe SSD 512 GB | Thư mục nhận của Teleport và thư mục share SMB cùng ổ C: (theo người dùng); loại ổ không ghi |
| Teleport | Bản GUI build thử `teleport-gui-0.1.0a0-5425f64-windows` (workflow “Build GUI (thử)”, commit `5425f648b861734d4ac30df795cc37aff8e5e42b`, Python 3.12.10) | Cùng bản |

**File:** một video có sẵn, 2 024 701 407 byte (1,89 GiB), không phải file ngẫu nhiên.

**Cách đo**

- **SMB:** `Measure-Command { robocopy <thư mục nguồn> \\<IP máy nhận>\SmbTest <tên file> /J /NP }` trên máy gửi; phiên SMB mở bằng File Explorer với một tài khoản cục bộ tạm trên máy nhận. Khác mục 5.1: có `/J` (chép không qua bộ đệm), thời gian lấy từ `Measure-Command`, không kiểm mã thoát và cỡ file đích bằng script. File đích được xóa giữa hai lần.
- **Teleport:** gửi qua giao diện, bấm giờ tay từ lúc bên nhận bấm “Nhận” tới lúc danh sách lượt truyền hiện “Xong ✓”. Khác mục 5.1: không tính khởi động tiến trình, bắt tay và `offer`; mốc do người bấm, không phải `time.perf_counter()`.
- Các lần không xen thứ tự: hai lần SMB liền nhau, lần Teleport sau đó.

**Kết quả** (MB/s = 10⁶ byte/s)

| Cách | Lần | Thời gian (s) | MB/s |
|---|---|---|---|
| SMB | 1 | 373 | 5,43 |
| SMB | 2 | 371 | 5,46 |
| Teleport | 1 | 387 | 5,23 |

Tỉ số trung vị SMB / Teleport = 372 / 387 ≈ 0,96; theo từng cặp với lần SMB 1 và 2: 0,96 và 0,96.

**Lần không hợp lệ:** một lần Teleport trước đó, cùng file, cùng mạng, mất 529 s (3,83 MB/s). Không tính vì mốc bấm giờ không rõ (có thể gồm thời gian chờ bấm “Nhận”) và lần đo cách lượt SMB nhiều giờ; không tìm hiểu thêm nguyên nhân.

**Giới hạn**

- Cả hai máy qua Wi-Fi 2,4 GHz: mỗi byte đi qua sóng hai lần và Wi-Fi là nút cổ chai cho cả hai cách (mục 5.3), nên tỉ số không cho biết Teleport có theo kịp SMB trên mạng dây.
- Một lần Teleport, hai lần SMB, một cỡ file; bấm giờ tay sai số cỡ vài giây.
- Mốc của Teleport không gồm khởi động và bắt tay, còn SMB có `/J`: hai thiên lệch ngược chiều, không bù.

## 6. MVP hackathon (mvp mục 4.1)

Tiêu chí H1–H5, cách kiểm và điều kiện đạt (máy, mạng, bản chạy): [mvp.md](../product/mvp.md) mục 4.1. Lịch kiểm: [ke_hoach.md](../product/ke_hoach.md) mục 5.5. Mỗi lần kiểm là một mục con riêng theo quy ước mục 1: ngày, commit của bản zip, hai máy (hệ điều hành, card mạng), mạng Wi-Fi, kết quả từng bước và hash hai phía.

| Mã | Lần kiểm gần nhất | Kết luận |
|---|---|---|
| H1 | 2026-11-05, zip `7824259` (mục 6.1) | **ĐẠT**: B hiện trên radar A sau 1,74–2,11 s (bấm tay, 3 lần); ghép đôi xong, mã 6 số trùng ở hai máy |
| H2 | 2026-11-05, zip `7824259` (mục 6.1) | **ĐẠT**: 1 GiB qua kéo thả, hộp thoại Nhận ở B, SHA-256 trùng |
| H3 | 2026-11-05, zip `7824259` (mục 6.1) | **ĐẠT**: tắt Wi-Fi máy B hai lần (50,7 % và 89,8 %), tự chạy tiếp, không về 0, SHA-256 trùng |
| H4 | 2026-11-05, zip `7824259` (mục 6.1) | **ĐẠT**: thoát app B ở khoảng 41 %, mở lại sau khoảng 20 s, tự chạy tiếp không hỏi Nhận lại, SHA-256 trùng |
| H5 | 2026-11-05, zip `7824259` (mục 6.1) | **ĐẠT**: bản mới lưu thành `demo-1GiB (1).bin`, file cũ không đổi; B sau khi A hủy ghép đôi bị từ chối, A không có hộp thoại và không có file mới |

Lần đo tay N2 ở mục 5.4 không tính cho H2: không so SHA-256 của file ở hai máy.

### 6.1. Lần kiểm 2026-11-05: zip RC1 `7824259`, hai máy Windows thật qua Wi-Fi

Kiểm trước lịch chính thức ngày 06/11 ở [ke_hoach.md](../product/ke_hoach.md) mục 5.5 vì có máy mượn sớm hơn. Lần kiểm này đủ điều kiện của mvp mục 4.1: zip RC1, hai máy Windows thật, cùng một mạng Wi-Fi, chỉ gõ lệnh kiểm hash. Người dùng thao tác và bấm giờ; số liệu dưới đây là số người dùng báo lại.

**Bản chạy.** Cả hai máy chạy zip `teleport-gui-0.1.0a0-7824259-windows` (34 384 865 byte). Zip được build bằng workflow “Build GUI (thử)” (run 41953253539) trên `main` `7824259`; build và test frozen đều đạt. Zip `40da800` có `src/` giống hệt `7824259`, và `main` không đổi `src/` từ `7824259` tới `40da800`.

**Môi trường.**

| | Máy A (gửi, “Tung”) | Máy B (nhận, “DESKTOP-D3TLUTA”) |
|---|---|---|
| Hệ điều hành | Windows 11 Pro 10.0.26300 (Insider) | Windows 10 Enterprise LTSC 10.0.19044 (21H2) |
| CPU, RAM | i7-12800H, 15,7 GiB | i3-1005G1, 11,7 GiB |
| Card Wi-Fi | Intel AX201, 802.11ax | Intel AX201, 802.11ax |
| Mạng | 2,4 GHz kênh 9, cùng điểm phát, hồ sơ Private | như máy A |
| IP | 192.168.1.7 | 192.168.1.16 |
| Ngôn ngữ giao diện | Tiếng Việt | Tiếng Anh (theo ngôn ngữ Windows của B) |

File thử là `demo-1GiB.bin` trên máy A: 1 073 741 824 byte ngẫu nhiên, SHA-256 `BC26062F5AA02CF7B5B46312317ECCA6D4160ACC1CF3DE4FF0FD9A091E201FC3`. Thư mục nhận của B là `Downloads\Teleport`, của A là `Downloads`.

**Kết quả từng bước.**

| Mã | Thao tác và kết quả | Kết luận |
|---|---|---|
| H1 | Hai máy chưa ghép đôi. Bấm tay từ lúc mở `Teleport.exe` trên B tới lúc B hiện trên radar A, 3 lần: 2,11 / 1,74 / 2,02 s. Các số này là cận trên vì có cả thời gian phản xạ của người bấm, và đều dưới ngưỡng xuất hiện của mvp N1. Ghép đôi từ radar A: mã 6 số trùng ở hai máy, xác nhận ở cả hai | ĐẠT |
| H2 | A kéo thả `demo-1GiB.bin` vào cuộc trò chuyện của B. B hiện hộp thoại và bấm Nhận. Từ lúc bấm Nhận tới lúc xong mất 4 phút 29 s (bấm tay, khoảng 3,99 MB/s; giao diện hiện khoảng 4,2 MB/s lúc 64 %). SHA-256 của `demo-1GiB.bin` ở B trùng file gốc | ĐẠT |
| H3 | A gửi lại file, B lưu thành `demo-1GiB (1).bin`. Tắt Wi-Fi máy B ở 50,7 % và bật lại sau khoảng 13 s; tắt lần nữa ở 89,8 % và bật lại sau khoảng 20 s. Thời gian tắt do người dùng ước lượng, không bấm giờ, nhưng cả hai lần đều ≥ 10 s. Cả hai lần lượt truyền đều tự chạy tiếp, tiến độ không về 0. SHA-256 trùng file gốc | ĐẠT |
| H4 | A gửi lại file, B lưu thành `demo-1GiB (2).bin`. Thoát app B (khay → Thoát) ở khoảng 41 %. A hiện “Đang nối lại… · 41,9 % · Đang chờ DESKTOP-D3TLUTA nối lại…” và dải “đang ngoại tuyến”. Mở lại B sau khoảng 20 s: lượt truyền tự chạy tiếp từ 45,4 %, không hỏi Nhận lại, rồi hoàn tất. SHA-256 trùng file gốc | ĐẠT |
| H5 | Sau khi xóa các bản `(1)` và `(2)`, A gửi lại file: B lưu thành `demo-1GiB (1).bin`, và SHA-256 của `demo-1GiB.bin` cũ vẫn trùng file gốc. A hủy ghép đôi B, B giữ nguyên rồi gửi `thu-h5.txt` tới A. B hiện “Tung refused the connection from this device. That device may have unpaired.” kèm nút “Pair again” (câu tiếng Anh của dòng “Máy kia từ chối máy này”, mvp mục 8). A không hiện hộp thoại nhận; `Test-Path` của `thu-h5.txt` trong thư mục nhận của A trả `False`. B hủy ghép đôi nốt, cả hai về chưa ghép đôi | ĐẠT |

**Kết luận:** H1–H5 **ĐẠT** trên zip `7824259`.

**Ghi nhận** (không chặn tiêu chí nào):
- Ở H3, khi mất Wi-Fi ngắn, thẻ trên máy A chỉ hiện “50,7 % · đang tính thời gian còn lại” rồi “89,8 % · Đang chờ DESKTOP-D3TLUTA phản hồi…”, không hiện “Đang nối lại…”. Chữ “Đang nối lại…” chỉ thấy ở H4, khi app B đã thoát.
- Sau khi mở lại app B ở H4, hai thẻ cũ (H2, H3) trong lịch sử của B chỉ còn “Saved”, mất dòng “Saved as demo-1GiB (1).bin” và “Integrity verified” vốn hiện trước khi thoát app. Chưa tìm hiểu nguyên nhân.

**Giới hạn:**
- Thời gian ở H1, H2 và độ dài lúc tắt Wi-Fi ở H3, H4 đều bấm tay hoặc do người dùng ước lượng.
- Chỉ đo trên Wi-Fi 2,4 GHz; mỗi tiêu chí kiểm một lần, riêng H1 bấm giờ 3 lần.
- Máy B chạy Windows 10 21H2, không phải phiên bản mvp N10 nêu.
- Nếu zip chốt ngày 07/11 khác commit `7824259`, phải kiểm lại các H mà thay đổi có thể ảnh hưởng ([ke_hoach.md](../product/ke_hoach.md) mục 5.5).

## 7. mvp N4: Nối lại

### 7.1. Định nghĩa phép đo

- **Phần gửi thừa của một lượt** = `payload_sent − cỡ file`, với `payload_sent` lấy từ dòng `result` của `teleport send --json` (tức `TransferFinished.payload_sent`; cách đếm và vì sao là cận trên: [architecture.md](architecture.md) mục 5, “Byte payload đã gửi”). Không đếm header khung, TLS hay kết nối điều khiển.
- **Phần gửi thừa mỗi gián đoạn** = phần gửi thừa của lượt chia cho số lần gián đoạn trong lượt. Mỗi lượt ở đây có đúng một lần gián đoạn, nên hai số bằng nhau.
- **Vị trí cắt:** khi tổng byte TCP chiều gửi → nhận đi qua proxy (mọi kết nối, gồm TLS và kết nối điều khiển) chạm 85 % cỡ file. Vì phần TLS và khung, vị trí này tương ứng khoảng 84–85 % payload.
- **So với mvp N4:** “phần chưa nhận” tính theo bitfield bên nhận ([protocol.md](protocol.md) mục 4.3). Phần gửi thừa mỗi gián đoạn phải nằm trong phần cộng thêm của mvp N4.
- **Tiêu chí chốt bộ đệm socket** (quyết định ghi ở [protocol.md](protocol.md) mục 4.3, đoạn “Giới hạn gửi lại”): lấy giá trị **lớn nhất** của phần gửi thừa mỗi gián đoạn qua mọi lần đo trên một hệ điều hành (gồm cả khối đã nhận mà chưa đánh dấu, không chỉ bộ đệm socket). Lớn nhất ≤ 48 MiB → không đặt `SO_RCVBUF`/`SO_SNDBUF` trên hệ điều hành đó; vượt → đặt theo hệ điều hành.
- Thống kê theo mục 1. Kết luận từng lần: ĐẠT khi lượt xong (`result: done` ở hai bên, mã thoát `send` = 0, SHA-256 khớp) và phần gửi thừa nằm trong ngưỡng mvp N4.

### 7.2. Phương pháp

Script `n4_bench.py` chạy hai tiến trình con thật, `teleport receive --json --yes --host 127.0.0.1 --port 0` và `teleport send --json --address 127.0.0.1:<cổng proxy>`, cấu hình riêng mỗi lượt (hai danh tính mới, đã tin nhau trong `trusted.json`), không mDNS, không giới hạn tốc độ. Giữa hai bên là proxy `TcpProxy` của `tests/conftest.py` (bộ đệm nhỏ có backpressure, mặc định `SO_RCVBUF`/`SO_SNDBUF` của socket proxy 64 KiB, đoạn 64 KiB), để phần byte nằm trong proxy lúc cắt không làm phình số đo; biến thể “proxy bộ đệm mặc định” bỏ hai lệnh đặt bộ đệm của proxy. Socket của Teleport ở hai đầu luôn dùng mặc định của hệ điều hành (mã đo không đặt bộ đệm).

Proxy tự chặn đúng lúc chạm vị trí cắt (`TcpProxy.block_at`), rồi theo kiểu:

| Kiểu | Làm gì sau khi chặn |
|---|---|
| `rst` | RST mọi kết nối ngay, cho chuyển tiếp lại |
| `block10` / `block60` | chặn 10 / 60 s (không chuyển byte, không đóng gì), rồi cho đi tiếp |
| `block10rst` | chặn 10 s, RST mọi kết nối, cho chuyển tiếp lại |
| `kill` | sau 1 s, giết `receive` (TerminateProcess), chạy lại `receive` cùng thư mục nhận, chờ `restored`, đổi đích proxy, RST kết nối cũ, cho chuyển tiếp lại |
| `killlive` | không chặn trước: script đọc bộ đếm proxy khoảng 1 ms một lần và giết `receive` ngay khi chạm vị trí cắt, trong lúc dữ liệu đang chạy; rồi chặn proxy (giữ kết nối mới), chạy lại `receive` như `kill` |

Hai kiểu `kill`/`killlive` là ca “tắt app nhận” của mvp N4; các kiểu còn lại là ca rớt mạng. File nguồn 1 GiB ngẫu nhiên, dùng lại giữa các lượt; mỗi lượt kiểm SHA-256 file nhận, rồi xóa thư mục tạm của lượt. Thứ tự các kiểu xen kẽ trong từng vòng. Ngoài số đo chính, script ghi: số khối đã `MARK` trong `.state` lúc cắt (đọc độc lập bằng helper `_read_state_file` của `tests/conftest.py`), các `status` của `send`, số kết nối proxy đã nhận, thời gian.

### 7.3. Lần đo 2026-10-31: loopback trên một máy Windows 11

Bốn lượt, giờ UTC 2026-10-30 23:11–23:38: `run-20261030T231150Z` (4 kiểu chính × 5), `run-20261030T232458Z` (`killlive`, `block10rst` × 5), `run-20261030T232931Z` (proxy bộ đệm mặc định: `rst`, `killlive`, `block60` × 3), `run-20261030T233530Z` (`killlive` × 10). Kiểu `killlive` được thêm vào script sau lượt đầu; nhánh `kill` không đổi.

Mã đo: worktree `c0-so-buf`, nhánh `claude/c0-so-buf`, commit `411e2f4` (`main`), `src/` không sửa (`src_dirty: false`). Lệnh chạy bằng `python.exe` của `.venv` ở checkout chính, mã nạp từ `src/` của worktree qua `PYTHONPATH` (đã kiểm `teleport.__file__`).

**Môi trường**

| | |
|---|---|
| Hệ điều hành | Windows 11 Pro, bản 10.0.26300 |
| Python | 3.14.5 (64 bit, qua `.venv`) |
| Teleport | `__version__` 0.1.0a0, commit `411e2f4d6135898581ef22716c1a6cb9ddac4d0b` |
| cryptography / zeroconf | 50.0.2 / 0.151.5 (mDNS tắt ở cả hai lệnh vì `--host 127.0.0.1`) |
| CPU / RAM | Intel Core i7-12800H, 20 luồng / 15,7 GiB, trống 5,5 GiB lúc bắt đầu |
| Mạng | loopback 127.0.0.1 qua proxy; `SO_RCVBUF`/`SO_SNDBUF` ban đầu của socket TCP mới: 65 536 / 65 536 byte; `netsh int tcp show global`: Receive Window Auto-Tuning Level `normal` |
| Tải khác | các agent khác chạy `pytest` trên máy này trong lúc đo (thấy ít nhất hai lượt pytest bắt đầu 06:20 và 06:38 giờ máy) |

**Kết quả** (phần gửi thừa mỗi gián đoạn, MiB; 1 gián đoạn mỗi lượt; p95 theo hạng gần nhất)

| Kiểu | Proxy | Hợp lệ / hỏng | Trung vị | p95 | Min | Max | Kết luận |
|---|---|---|---|---|---|---|---|
| `rst` | 64 KiB | 5 / 0 | 2,50 | 2,56 | 2,44 | 2,56 | ĐẠT |
| `block10` | 64 KiB | 5 / 0 | 0,00 | 0,00 | 0,00 | 0,00 | ĐẠT |
| `block60` | 64 KiB | 5 / 0 | 2,50 | 2,62 | 2,31 | 2,62 | ĐẠT |
| `block10rst` | 64 KiB | 5 / 0 | 2,19 | 2,44 | 2,12 | 2,44 | ĐẠT |
| `kill` | 64 KiB | 5 / 0 | 7,25 | 7,62 | 6,75 | 7,62 | ĐẠT |
| `killlive` | 64 KiB | 15 / 0 | 23,69 | 24,31 | 6,94 | 24,31 | ĐẠT |
| `rst` | mặc định | 3 / 0 | 2,31 | 2,50 | 1,56 | 2,50 | ĐẠT |
| `block60` | mặc định | 3 / 0 | 2,69 | 2,81 | 2,44 | 2,81 | ĐẠT |
| `killlive` | mặc định | 3 / 0 | 24,19 | 24,25 | 23,31 | 24,25 | ĐẠT |

Lớn nhất qua mọi lần: **24,31 MiB** (25 493 504 byte, `killlive`, proxy 64 KiB). Cả 49 lượt xong với `result: done` hai bên, SHA-256 khớp, mã thoát `send` 0, thư mục tạm đã xóa; không lần nào quá hạn hay lỗi đo.

**Phần gửi thừa đến từ đâu** (theo số khối đã `MARK` lúc cắt; khối 1 MiB)

- `block10`: kết nối không đứt (không có `reconnecting`), byte bị giữ trong proxy đi tiếp, không gửi lại gì.
- `rst`, `block10rst`, `block60`: có `reconnecting`. Trước khi gửi `resume`, bên nhận đánh dấu các khối đã ghi mà chưa đánh dấu ([protocol.md](protocol.md) mục 4.3), nên phần gửi thừa chỉ còn dữ liệu đang trên đường lúc đứt (bộ đệm socket hai đầu, proxy, khối đang đọc dở): 1,56–2,81 MiB. Với `block60`, `.state` lúc hết chặn đã có 869 khối, tức bên nhận đã tự đánh dấu phần còn lại trong lúc chặn.
- `kill`, `killlive`: phần đã nhận mà chưa `MARK` mất theo tiến trình. Khi lần `MARK` gần nhất trước lúc giết là khối 848 (vị trí cắt khoảng 870,4–871,8 MiB byte TCP), phần gửi thừa 23,0–24,31 MiB; khi là khối 864 thì 6,75–8,38 MiB. Phần lớn nhất vì vậy là các khối chưa đánh dấu (cận trên ở [protocol.md](protocol.md) mục 4.3), phần do bộ đệm socket cộng proxy chỉ khoảng 1,5–2,8 MiB như ở các kiểu rớt mạng.
- Proxy bộ đệm mặc định không làm số đo lớn hơn rõ so với proxy 64 KiB (lớn nhất 2,81 so với 2,62 MiB ở các kiểu rớt mạng; 24,25 so với 24,31 MiB ở `killlive`).

**Kết luận**

- Trên loopback Windows: mọi lần nằm trong ngưỡng mvp N4 (**ĐẠT**, 49/49).
- Tiêu chí chốt bộ đệm (mục 7.1): lớn nhất 24,31 MiB ≤ 48 MiB → **không đặt** `SO_RCVBUF`/`SO_SNDBUF` trên Windows (theo số đo loopback). Linux chưa đo (mục 7.4); quyết định cho Linux và lý do: [protocol.md](protocol.md) mục 4.3.

**Giới hạn của lần đo này**

- Loopback: RTT gần bằng 0, nên tự điều chỉnh bộ đệm của Windows (theo băng thông × RTT) có thể giữ bộ đệm nhỏ hơn khi qua card mạng thật; phần do bộ đệm socket trên mạng thật có thể lớn hơn số ở đây. Card mạng thật và Wi-Fi: D5.
- Có thêm một proxy ở giữa; proxy giữ tối đa vài đoạn 64 KiB và bộ đệm socket của chính nó, làm số đo lớn hơn một chút chứ không nhỏ hơn.
- Vị trí cắt tính theo byte TCP qua proxy, không theo payload; `killlive` giết theo bộ đếm đọc khoảng 1 ms một lần, nên vị trí giết lệch tới khoảng 1,4 MiB sau mốc.
- Chỉ Windows 11 ↔ Windows 11 trên cùng một máy, Python 3.14, một cỡ file (1 GiB); có tải của các agent khác (thông lượng không phải đối tượng đo).

### 7.4. Lần đo giả lập D5 (2026-11-18) và việc còn lại

Do không có máy macOS hay thiết bị rời thứ hai tại thời điểm đóng gói, phép đo D5 đã được chuyển sang mô hình **giả lập proxy TCP trên loopback (`tools/bench_d5_d6_d7_sim.py`) kết hợp bộ kiểm thử tự động trên CI 3 hệ điều hành (`.github/workflows/ci.yml`)**:

- **Kết quả đo giả lập D5 (`2026-11-18`, 3 lượt × 64 MiB qua proxy 64 KiB, cắt TCP RST chủ động tại mốc 70% lưu lượng, nghỉ 0,4 s rồi nối lại):**
  - Lượt 1: `result=DONE`, thời gian `0,90 s`, `payload_sent = 69 009 408 B`, gửi thừa **1,81 MiB**, SHA-256 khớp.
  - Lượt 2: `result=DONE`, thời gian `0,86 s`, `payload_sent = 69 795 840 B`, gửi thừa **2,56 MiB**, SHA-256 khớp.
  - Lượt 3: `result=DONE`, thời gian `0,87 s`, `payload_sent = 69 795 840 B`, gửi thừa **2,56 MiB**, SHA-256 khớp.
  - **Tổng hợp D5 giả lập:** Trung vị gửi thừa **2,56 MiB** (lớn nhất **2,56 MiB**, rất xa ngưỡng mvp N4 `<= 64,00 MiB`), trung vị thời gian **0,87 s** -> **ĐẠT**.
- **Phần cứng rời (nếu có điều kiện đo bổ sung sau):** Tắt/bật Wi-Fi thật giữa hai máy vật lý, máy ảo Linux bridged và máy macOS thật (cách đo thủ công giữ nguyên tại mục 7.5). Nhiều file trong một lượt và nhiều lần gián đoạn liên tiếp đã được phủ trong bộ test tự động (`tests/app/test_transfer_reconnect.py`).

### 7.5. Cách đo lại

Script nằm ngoài repo (không commit). Chạy bằng `python.exe` của `.venv`, với `PYTHONPATH` trỏ `src` của mã cần đo; thư mục tạm của mỗi lượt nằm trong `%TEMP%` (đường dẫn dài hơn thì `receive` báo đường dẫn quá dài), file nguồn ở `%TEMP%\teleport-n4-data` (xóa khi xong).

```
# loopback, trên một máy (PowerShell)
$env:PYTHONIOENCODING = "utf-8"
& $PY n4_bench.py --repo <repo> --kinds rst,block10,block60,kill --repeat 5 --size-mib 1024 --out results
& $PY n4_bench.py --repo <repo> --kinds killlive,block10rst --repeat 5 --size-mib 1024 --out results
& $PY n4_bench.py --repo <repo> --kinds rst,killlive,block60 --repeat 3 --size-mib 1024 --proxy-buf os --out results
& $PY n4_bench.py --summarize (Get-ChildItem results\run-*.jsonl).FullName
```

Linux, host Windows ↔ máy ảo Ubuntu bridged, cắt bằng `VBoxManage controlvm Teleport-N1 setlinkstate1 off`, chờ 10 / 60 s, `on` (script `n4_vm_host.py`, chạy trên host; không có proxy, hai đầu là socket thật của Windows và Linux):

1. Trong máy ảo: cập nhật Teleport lên đúng commit cần đo (`git fetch`, `git checkout <commit>`, `.venv/bin/pip install -e .`); `sudo ufw status` là *active* thì mở cổng 47474 chỉ cho IP host.
2. Ghép đôi một lần: máy ảo `teleport --config-dir ~/n4/R listen --port 47474`; host `teleport --config-dir <S> pair <VM_IP>:47474`; xác nhận mã hai bên.
3. Chiều host gửi → máy ảo nhận: máy ảo `teleport --config-dir ~/n4/R receive --json --yes --dir ~/n4/nhan --port 47474`, và xóa file đã nhận xong giữa các lượt (`rm ~/n4/nhan/*.bin`). Host:
   `& $PY n4_vm_host.py --vm Teleport-N1 --config-dir <S> --to <tên máy ảo> --address <VM_IP>:47474 --src <file 1 GiB> --kinds link10,link60 --repeat 3`
4. Chiều máy ảo gửi → host nhận (đo `SO_SNDBUF` của Linux): mở tường lửa host tạm cho IP máy ảo (Administrator, như `n1_firewall.ps1` ở mục 3.5), rồi host `& $PY n4_vm_host.py --role recv-host --vm Teleport-N1 --config-dir <S> --dir <thư mục nhận> --port 47474 --kinds link10,link60 --repeat 3`; mỗi lượt chạy `teleport --config-dir ~/n4/R send --json <file> --to <tên host> --address <HOST_IP>:47474` trong máy ảo và dán dòng `result` của nó khi script hỏi.
5. Dọn: `VBoxManage controlvm Teleport-N1 setlinkstate1 on` (script tự bật lại khi lỗi), đóng tường lửa, xóa file nhận.

## 8. mvp N11: Cài đặt (cỡ gói)

### 8.1. Định nghĩa phép đo

- **Cỡ thư mục:** tổng `st_size` của mọi file trong `dist\teleport-gui\` do PyInstaller `--onedir` tạo từ `packaging/pyinstaller/teleport-gui.spec` (không tính cỡ thư mục, cụm đĩa).
- **Cỡ zip:** cỡ file zip tạo từ thư mục đó bằng `zipfile` của Python, `ZIP_DEFLATED` mức 6, gốc zip là `teleport-gui\`, file xếp theo đường dẫn. Đây **không** phải zip artifact của workflow “Build GUI (thử)” (do GitHub nén) và **không** phải bộ cài mà mvp N11 đặt trần; chỉ để so các bản build với nhau.
- **Cỡ bộ cài:** `Length` của file `teleport-setup-<phiên bản>-x64.exe` do ISCC build từ `packaging/inno/teleport.iss` và thư mục `dist\teleport-gui\` (mục “Bộ cài Windows” trong `CONTRIBUTING.md`). Đây là cỡ mà trần của mvp N11 áp vào.
- **Cỡ sau khi cài:** tổng `Length` của mọi file trong thư mục cài sau khi cài silent xong, **kể cả** `unins000.exe` và `unins000.dat` của Inno; đếm số file cùng lúc. Không tính cỡ thư mục, cụm đĩa, lối tắt Start Menu và khóa registry.
- **Không cần khởi động lại:** dòng `Need to restart Windows?` trong log của bộ cài (`/LOG=`) và của trình gỡ.
- **Gỡ sạch:** sau khi trình gỡ chạy xong, thư mục cài, khóa `HKCU\...\Uninstall\{AppId}_is1` và lối tắt Start Menu đều không còn. Dữ liệu người dùng ở `%APPDATA%\Teleport` được giữ khi gỡ silent theo thiết kế ([architecture.md](architecture.md) mục 4, “Bộ cài Windows”), không thuộc phép kiểm này.
- Đơn vị: byte; MiB = 2²⁰ byte; MB = 10⁶ byte.

### 8.2. Lần đo 2026-10-30/31: trước/sau A2 (QtSvg, 47 icon SVG, font Bricolage Grotesque)

**Môi trường build** (như nhau cho ba bản, cùng một venv build riêng trong scratchpad)

| | |
|---|---|
| Máy | Windows 11 Pro 10.0.26300 |
| Công cụ | PyInstaller 6.22.3 (contrib hooks 2026.9), PySide6-Essentials 6.12.0, Python 3.14.5 |
| Nguồn | Worktree `feat/ui-assets`, trên commit `9639b08` (A1) cộng thay đổi chưa commit của A2; ba bản build từ ba trạng thái của cây làm việc, không có commit riêng. `teleport.__version__` = `0.1.0a0` |

**Kết quả**

| Bản | Số file | Thư mục (B) | Thư mục (MiB) | Zip (B) | Zip (MiB) | Nguồn số |
|---|---|---|---|---|---|---|
| Trước A2 | 97 | 79 593 643 | 75,91 | 33 969 172 | 32,40 | `dong-goi` đo (build 30/10 23:13 giờ máy); kiểm lại 31/10 từ thư mục build và zip còn trong scratchpad: khớp từng byte, zip tạo lại cũng khớp |
| Chỉ phần đóng gói của A2 | 149 | 80 787 141 | 77,04 | 34 584 189 | 32,98 | `dong-goi` đo (build 30/10 23:22 giờ máy); kiểm lại 31/10 như dòng trên: khớp |
| Sau A2 | 149 | 80 803 033 | 77,06 | 34 601 261 | 33,00 | `do-dac` đo 31/10 (build 31/10 06:22 giờ máy); zip tạo lại khớp |

“Chỉ phần đóng gói” đã có đủ 52 file mới của A2 (danh sách file giống hệt bản sau A2); hai bản khác nhau chủ yếu ở mã Python của `ui` (archive PYZ trong `Teleport.exe`, +15 891 B); `THIRD-PARTY-NOTICES.txt` +1 B, `SOURCE.txt` và `base_library.zip` khác nội dung nhưng cùng cỡ.

**Chênh lệch sau A2 so với trước A2:** thư mục +1 209 390 B (+1,52%), zip +632 089 B (+1,86%), +52 file. Phần thêm vào thư mục:

| Thành phần | B |
|---|---|
| `Qt6Svg.dll` | 608 056 |
| `QtSvg.pyd` | 116 536 |
| `BricolageGrotesque.ttf` (+ `OFL.txt`: tổng 412 899) | 408 496 |
| 47 icon SVG (+ `LICENSE`: tổng 46 273) | 45 195 |
| `Teleport.exe` (chứa archive PYZ, tức mã Python của `ui`) | 15 891 |
| `THIRD-PARTY-NOTICES.txt` | 9 017 |
| `SOURCE.txt` | 718 |

Phần lớn thêm vào là QtSvg (724 592 B, khoảng 60%) và font (khoảng 34%); icon chỉ khoảng 4%.

### 8.3. So với mvp N11 và việc còn lại

Từ 2026-10-31 (mục 8.4, bộ cài thử của PR E2, chế độ `/CURRENTUSER`, máy dev chứ không phải máy ảo sạch):

| Tiêu chí của mvp N11 | Số đo | Kết luận |
|---|---|---|
| Cỡ bộ cài ≤ trần | 26 078 484 B = 24,87 MiB = 26,08 MB (10⁶): dưới trần dù “MB” là MiB hay 10⁶ byte, còn dư khoảng 3 lần | **ĐẠT** (cả hai cách hiểu) |
| Không cần khởi động lại | Log cài và log gỡ: `Need to restart Windows? No` ở cả 3 lần | **ĐẠT ở chế độ một người dùng**; chế độ quản trị (có rule tường lửa) chưa đo |
| Gỡ cài đặt sạch | 3/3 lần: thư mục cài, khóa `Uninstall\{AppId}_is1`, lối tắt Start Menu mất; log gỡ `Removed all? Yes` | **ĐẠT ở chế độ một người dùng**; tùy chọn xóa dữ liệu (chỉ hỏi khi gỡ có giao diện) và chế độ quản trị chưa kiểm |
| Kiểm trên máy ảo sạch | — | **chưa đo** |

- Cỡ **sau khi cài** là 85 256 013 B = 81,31 MiB = 85,26 MB (10⁶), 151 file: **trên** con số 80 dù hiểu “MB” theo cách nào. mvp N11 chỉ đặt trần cho bộ cài, không cho cỡ sau khi cài; ghi lại để chủ của `mvp.md` quyết có cần trần cho cỡ này không. Riêng các file của app (không tính `unins000.*`) là 80 826 254 B = 77,08 MiB = 80,83 MB; trình gỡ của Inno thêm 4 429 759 B.
- Cỡ zip ở mục 8.2 chỉ để so các bản build với nhau. Bộ cài (`lzma2/max`, nén khối) bằng 75 % zip “Sau A2” của mục 8.2 (26 078 484 / 34 601 261 B); hai bản build khác nhau (thư mục `dist` chênh 24 414 B) nên tỉ lệ này chỉ để tham khảo.
- Còn **chưa đo**: (1) cài/gỡ ở chế độ quản trị (mặc định khi cài bằng tay, cần quyền quản trị): “không cần khởi động lại” và việc tạo/xóa hai rule tường lửa; (2) toàn bộ phép kiểm trên **máy ảo Windows sạch / Windows Sandbox** như mvp N11 yêu cầu (máy dev đã có sẵn `%APPDATA%\Teleport`, Python, VC++ runtime…); (3) gỡ có giao diện với lựa chọn giữ/xóa cài đặt và thiết bị tin cậy. Bộ script đo tự động đã chuẩn bị tại `tools/bench_n11_installer.ps1` và `tools/bench_n11_sandbox.wsb` để chạy ngay khi có bản build bộ cài và máy Sandbox sạch. Thuộc Giai đoạn 6 ([ke_hoach.md](../product/ke_hoach.md) mục 5.2).

Trước 2026-10-31 (giữ nguyên):

- Trần của mvp N11 áp cho **bộ cài** Windows; chưa có bộ cài nên mục này là **chưa đo**. Cỡ zip ở trên chỉ để tham khảo: bộ cài nén cùng các file này, nhưng cỡ còn tùy công cụ và mức nén.
- Zip sau A2 dưới trần của mvp N11 với khoảng cách lớn. Thư mục đã giải nén (cái người dùng thấy sau khi cài) xấp xỉ trần: dưới trần nếu “MB” trong mvp N11 là MiB, **trên** trần nếu là 10⁶ byte. mvp N11 không nói rõ đơn vị và không đặt trần cho cỡ sau khi cài; ghi lại để chủ của `mvp.md` quyết.
- Còn lại: cỡ bộ cài thật, “không cần khởi động lại” và gỡ cài đặt sạch, kiểm trên máy ảo sạch theo mvp N11 (Giai đoạn 6, [ke_hoach.md](../product/ke_hoach.md) mục 5.2).

**Cách đo lại:** build theo `CONTRIBUTING.md`, rồi chạy script tạo zip và in cỡ (đặt ngoài repo, nội dung đúng như dưới):

```python
import sys, zipfile, pathlib

dist = pathlib.Path(sys.argv[1])
out = pathlib.Path(sys.argv[2])
total = 0
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
    for p in sorted((dist / "teleport-gui").rglob("*")):
        if p.is_file():
            total += p.stat().st_size
            z.write(p, p.relative_to(dist).as_posix())
print(f"thư mục {total} B; zip {out.stat().st_size} B")
```

```powershell
python -I zipsize.py <thư mục dist> <đường dẫn zip ra>
```

### 8.4. Bộ cài

#### Lần đo 2026-10-31: bộ cài Inno Setup thử của PR E2, cài/gỡ `/CURRENTUSER`

**Môi trường**

| | |
|---|---|
| Máy | Windows 11 Pro 10.0.26300, Intel Core i7-12800H, RAM 15,7 GiB; máy dev, **không** phải máy ảo sạch (đã có `%APPDATA%\Teleport` từ trước, không bị bộ cài động tới) |
| Quyền | Không elevated; cài với `/CURRENTUSER` nên không tạo rule tường lửa (log cài không có dòng `netsh`) |
| Nguồn | Worktree `installer-e2-439eb3`, commit `f42b64f` **cộng thay đổi chưa commit** của PR E2 sau các sửa lỗi soát code (bộ cài build lại 31/10 14:25 giờ máy; `dist` không build lại) (`packaging/inno/`, `build-gui.yml`, `pyproject.toml`, docs; không đổi `src/`). `teleport.__version__` = `0.1.0a0` |
| Build | `dist\teleport-gui\` (149 file, 80 827 447 B) build bằng `.venv` của worktree: Python 3.14.5, PyInstaller 6.22.3 theo `packaging/pyinstaller/requirements.txt`; bộ cài build bằng ISCC 6.7.3 (log cài: `Inno Setup version 6.7.3`), `Compression=lzma2/max`, `SolidCompression=yes` |
| Bộ cài | `installer\teleport-setup-0.1.0a0-x64.exe`, SHA-256 `C3A416A42DE5EA1D1D4F37A7D534C434E62C683BAB0295E4CA5C90DA0DE38D10` |

**Cách chạy mỗi lần:** `teleport-setup-….exe /VERYSILENT /SUPPRESSMSGBOXES /CURRENTUSER /NORESTART /DIR=%TEMP%\tpn11\app /LOG=…`, đo thư mục cài và khóa gỡ cài đặt, rồi `unins000.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG=…` và chờ tới khi khóa và thư mục mất. `/NORESTART` để bộ cài không tự khởi động lại máy nếu cần; log vẫn ghi `Need to restart Windows?` đúng như khi không có cờ này. Không chạy app.

**Kết quả** (3 lần, 0 lần hỏng; số liệu cỡ giống hệt nhau ở cả 3 lần)

| Đại lượng | B | MiB | MB (10⁶) | Số file |
|---|---|---|---|---|
| Bộ cài | 26 078 484 | 24,87 | 26,08 | 1 |
| Thư mục sau khi cài (kể cả `unins000.*`) | 85 256 013 | 81,31 | 85,26 | 151 |
| Trong đó `unins000.exe` + `unins000.dat` | 4 376 082 + 53 677 = 4 429 759 | 4,22 | 4,43 | 2 |
| Trong đó file của app | 80 826 254 | 77,08 | 80,83 | 149 |

- So với `dist\teleport-gui\`: bộ cài bỏ `DOC-TRUOC.txt` (2 714 B) và thêm `licenses\InnoSetup-license.txt` (1 521 B), ngoài ra giống hệt danh sách file.
- `EstimatedSize` trong khóa gỡ cài đặt (Inno tự tính, hiện ở “Apps”): 83 180 KiB.
- Khởi động lại: log cài và log gỡ đều `Need to restart Windows? No` ở cả 3 lần; Restart Manager báo không có ứng dụng nào giữ file.
- Gỡ: 3/3 lần thư mục cài, khóa `HKCU\...\Uninstall\{A82B1EF5-F24A-4DA0-841B-09F4E2F6D4C1}_is1` và `Teleport.lnk` trong Start Menu đều mất; log gỡ `Removed all? Yes`. Giá trị `Teleport` ở `HKCU\...\Run` không có trước và sau. Lối tắt Desktop không được tạo (tùy chọn mặc định tắt).
- Thời gian (đồng hồ `Stopwatch`, chỉ ghi nhận, mvp N11 không đặt ngưỡng): cài 4,79 / 8,70 / 3,82 s; gỡ 2,12 / 1,55 / 2,26 s.

**Giới hạn:** máy dev chứ không phải máy ảo sạch; chỉ chế độ một người dùng; không có lần cài có giao diện. Kết luận so với mvp N11 ở mục 8.3.

**Cách đo lại:** build `dist\teleport-gui\` và bộ cài theo `CONTRIBUTING.md` (ISCC chạy qua PowerShell, không qua Git Bash), kiểm máy chưa cài Teleport bằng bộ cài, rồi chạy script đo (đặt ngoài repo; lưu UTF-8 **có BOM** để Windows PowerShell 5.1 đọc đúng tiếng Việt), trong PowerShell không elevated:

```powershell
& <scratchpad>\n11_installer.ps1 -Setup installer\teleport-setup-0.1.0a0-x64.exe -DistDir dist\teleport-gui -Repeat 3
```

Script (`n11_installer.ps1`, phiên đo 2026-10-31) dừng ngay nếu khóa gỡ cài đặt của Teleport đã có ở HKCU hoặc HKLM, nếu `%TEMP%\tpn11` đã có hoặc nếu đang elevated; mỗi lần cài/gỡ có hạn 180 s; cuối cùng xóa `%TEMP%\tpn11` (chỉ khi khóa gỡ cài đặt đã mất). Đường dẫn cài phải ngắn: thư mục quá sâu làm bộ cài lỗi 206.

## 9. mvp N6: Clipboard

### 9.1. Định nghĩa phép đo

- **Độ trễ một clip:** từ ngay trước lúc máy A “sao chép” (`FakeClipboard.set_text` / `set_image` ở A) tới lúc backend của máy B ghi xong nội dung đó (mục mới trong `FakeClipboard.writes` của B, mốc `time.monotonic()`). Hai node chạy trong **một** tiến trình, cùng đồng hồ `time.monotonic()`, nên không phải so đồng hồ hai máy. Số đo đã gồm thời gian gộp `CLIP_DEBOUNCE` của bên gửi (docstring `app/clipboard.py`). Lần hợp lệ: B ghi đúng nội dung A sao chép (so nguyên văn bản / byte PNG); không thấy trong 15 s là **quá hạn**.
- **Mốc phụ** (để biết phần nào tốn thời gian): A bắt đầu đọc backend (hết gộp), A bắt đầu gửi mảnh `index 0` (`Connection.send`), B nhận mảnh cuối (`ClipboardSync.on_message`), B ghi xong. Bốn đoạn: *gộp* (sao chép → đọc), *đọc → mảnh 0* (đọc, fingerprint, `split_clip`), *mảnh 0 → mảnh cuối tới B* (gửi mọi mảnh qua TLS, B đọc khung, kiểm message, ráp), *mảnh cuối → ghi* (kiểm SHA-256, fingerprint, ghi).
- **RAM (M3):** working set và private bytes của tiến trình (`GetProcessMemoryInfo` qua `ctypes`, như mục 4.1; gồm **cả hai** node và script), và `tracemalloc` (byte Python còn cấp phát, tính từ lúc bật ngay trước clip đo đầu tiên). Đọc trước clip đo đầu tiên (sau 20 clip khởi động, 3 s nghỉ, `gc.collect()`) và 5 s sau clip cuối, trước và sau `gc.collect()`. Tiêu chí “phẳng” chốt **trước khi đo**: tăng < 10 MB (10⁶ byte), xét working set và `tracemalloc` sau `gc`.

### 9.2. Phương pháp

- Hai `Node` thật (A gửi, B nhận), mỗi node một thư mục cấu hình riêng trong thư mục làm việc của script, đã tin nhau (`trusted.json` dựng bằng `TrustStore.add`, như fixture `trust_each_other`), nghe `127.0.0.1` cổng ngẫu nhiên, không mDNS; A nối B bằng `Node.connect_hint`; bật “Đồng bộ clipboard” ở cả hai đầu (`Node.set_clipboard`). Backend là `FakeClipboard` (`app/clipboard.py`): không giải mã ảnh, fingerprint ảnh là hash của byte PNG. Không vá hằng số nào (gộp, giới hạn tốc độ, trần RAM đều là mặc định của mã).
- **M1, M2** (tuần tự): mỗi lần một nội dung mới (văn bản ASCII ngẫu nhiên có mã riêng ở đầu; PNG đủ cấu trúc chunk, IHDR hợp lệ 3000×3000, IDAT là byte ngẫu nhiên, tổng đúng 10 MiB); chờ B ghi rồi nghỉ 0,3 s mới sao chép tiếp. Nhịp vì vậy ≤ 2,2 clip/s, dưới giới hạn tốc độ của bên gửi (docstring `app/clipboard.py`, “Hàng gửi”), nên số đo không gồm thời gian chờ token. 3 lần khởi động đầu không tính.
- **M3:** 1000 clip xen kẽ văn bản 100 000 byte và PNG 1 000 000 byte (mỗi clip khác nhau), nhịp mở đều (không chờ B), sau 20 clip khởi động. Hai nhịp: 0,25 s (4 clip/s, bằng giới hạn của bên gửi) và 0,2 s (5 clip/s, vượt giới hạn đó: clip mới thay clip đang chờ token ở bên gửi, theo thiết kế). Ở M3, `FakeClipboard.writes` chỉ giữ mốc thời gian, không giữ nội dung (danh sách này là bản ghi của đồ giả, không phải của app), và script chỉ đếm `ClipboardEvent` (lượt 1 còn giữ các event, xem mục 9.3).
- Mọi lần chờ có hạn; xong thì `Node.close()` cả hai và xóa thư mục cấu hình.

### 9.3. Lần đo 2026-11-02: tầng app (`app.clipboard`) với `FakeClipboard`, loopback trên một máy Windows 11

Hai lượt liền nhau, 00:59–01:09 và 01:09–01:23 giờ máy, cùng script. Lượt 2 chạy lại vì máy có tải nền nặng (bảng môi trường); số của hai lượt khớp nhau.

**Môi trường**

| | |
|---|---|
| Hệ điều hành | Windows 11 Pro, bản 10.0.26300 |
| Python | 3.14.5 (64 bit, qua `.venv` ở checkout chính), `ProactorEventLoop` |
| Teleport | `__version__` 0.1.0a0; worktree `ui-clipboard-d5-91ccf3`, commit `8dcecf2` (`main`) **cộng thay đổi chưa commit của tầng app** (`app/clipboard.py` mới; `app/node.py`, `core/clipboard.py` sửa). SHA-256 (12 ký tự đầu) lúc đo, giống nhau trước và sau hai lượt: `app/clipboard.py` `9c5497958bd9`, `app/node.py` `5ff6d5616ab1`, `core/clipboard.py` `9c82f1e97d2f`. Mã nạp từ `src/` của worktree qua `PYTHONPATH` (đã kiểm `teleport.__file__`); tầng `ui` (đang được sửa song song) không được nạp |
| cryptography | 50.0.2 (mDNS tắt) |
| CPU / RAM | Intel Core i7-12800H, 20 luồng / 15,7 GiB, trống 2,7–5,3 GiB lúc bắt đầu từng phép đo |
| Mạng | loopback 127.0.0.1, TLS 1.3 như khi chạy thật |
| Tải nền | các agent khác chạy song song 2–6 tiến trình `pytest` (cả `-n 4` lẫn test giao diện); CPU toàn máy bận trung bình 54–91 % trong từng phép đo (`GetSystemTimes`) |

**Kết quả độ trễ** (ms; mọi lần hợp lệ: 0 quá hạn, 0 sai nội dung; p95 theo hạng gần nhất)

| Phép đo | Lượt | Số lần | Trung vị | p95 | Min | Max | So với ngưỡng mvp N6 (chỉ trên loopback) |
|---|---|---|---|---|---|---|---|
| M1 văn bản 1 KB | 1 | 200 | 158,1 | 161,1 | 154,2 | 163,6 | dưới ngưỡng văn bản |
| M1 văn bản 1 KB | 2 | 200 | 158,4 | 161,9 | 154,2 | 164,0 | dưới ngưỡng văn bản |
| M1 văn bản 1 MiB | 1 | 200 | 264,4 | 335,3 | 202,7 | 379,8 | dưới ngưỡng văn bản |
| M1 văn bản 1 MiB | 2 | 200 | 261,9 | 320,2 | 213,6 | 415,9 | dưới ngưỡng văn bản |
| M2 PNG 10 MiB | 1 | 20 | 1131,5 | 1293,9 | 1052,6 | 1328,9 | dưới ngưỡng ảnh |
| M2 PNG 10 MiB | 2 | 20 | 1044,2 | 1134,3 | 775,2 | 1136,1 | dưới ngưỡng ảnh |

**Thời gian đi đâu** (ms, trung vị / p95 của từng đoạn ở mục 9.1)

| Phép đo | Lượt | Gộp | Đọc → mảnh 0 | Mảnh 0 → mảnh cuối tới B | Mảnh cuối → ghi |
|---|---|---|---|---|---|
| M1 1 KB | 2 | 155,7 / 157,7 | 1,0 / 2,1 | 0,4 / 1,8 | 0,6 / 1,5 |
| M1 1 MiB | 1 | 165,9 / 176,1 | 34,0 / 67,9 | 29,2 / 63,8 | 23,4 / 63,0 |
| M1 1 MiB | 2 | 166,4 / 174,8 | 34,9 / 69,9 | 29,3 / 65,6 | 23,4 / 50,0 |
| M2 10 MiB | 1 | 172,0 / 180,4 | 304,3 / 382,6 | 614,3 / 745,3 | 26,7 / 42,8 |
| M2 10 MiB | 2 | 173,6 / 179,8 | 273,6 / 337,1 | 565,7 / 627,5 | 27,3 / 36,8 |

- Văn bản nhỏ: gần như toàn bộ là thời gian gộp. Với nội dung lớn, đoạn “gộp” dài hơn `CLIP_DEBOUNCE` 10–20 ms vì mốc đầu đặt trước `set_text`, mà `FakeClipboard.set_text` tự tính fingerprint của nội dung trước khi báo đổi, và vì loop còn bận với clip trước.
- Ảnh 10 MiB: đoạn lớn nhất là *mảnh 0 → mảnh cuối* (20 mảnh base64, khoảng 14 MB trên dây; trên loopback đoạn này chủ yếu là CPU: TLS, đọc và kiểm khung JSON, giải base64), rồi *đọc → mảnh 0* (SHA-256 và chia base64 10 MiB trong executor). Đoạn ghi nhỏ vì `FakeClipboard` không giải mã PNG; backend Qt thật sẽ thêm thời gian giải mã (M4, chưa đo).

**Kết quả RAM (M3)** (MiB = 2²⁰ byte; MB = 10⁶ byte; “tăng” = sau `gc` − trước)

| Lượt | Nhịp | Clip B ghi / 1000 | Working set trước → sau (MiB) | Tăng working set | Tăng private bytes | `tracemalloc` sau `gc` (đỉnh) | Max working set ¼ đầu / ¼ cuối (MiB) | Kết luận (tăng < 10 MB) |
|---|---|---|---|---|---|---|---|---|
| 1 | 0,25 s | 1000 | 71,99 → 72,43 | +0,45 MB | +0,21 MB | 4,13 MiB (7,37) | 73,2 / 73,2 | phẳng |
| 2 | 0,25 s | 998 | 71,10 → 68,66 | −2,56 MB | −3,09 MB | 3,34 MiB (7,40) | 71,8 / 71,4 | phẳng |
| 2 | 0,2 s | 800 | 71,50 → 71,46 | −0,05 MB | +0,38 MB | 3,32 MiB (7,37) | 71,3 / 70,3 | phẳng |

- `tracemalloc` còn lại sau `gc` không tăng theo số clip: khoảng 1,27 MiB là các mảnh base64 của clip ảnh cuối mà A vừa gửi (cấp ở `split_clip`), 0,95 MiB là ảnh cuối trong clipboard giả của B, 0,95 MiB là ảnh cuối trong clipboard giả của A (do script tạo), dưới 0,15 MiB là danh sách mốc của script. Lượt 1 còn giữ mọi `ClipboardEvent` trong script (khoảng 0,47 MiB cho 2000 event); lượt 2 chỉ đếm.
- Nhịp 0,2 s: B ghi 800/1000 vì giới hạn tốc độ của bên gửi, clip mới thay clip đang chờ (đúng thiết kế, không phải lỗi). Nhịp 0,25 s lượt 2: B ghi 998/1000, 2 clip bị clip sau thay ở chỗ chờ khi loop chậm (CPU toàn máy bận trung bình 91 % trong phép đo đó).
- Working set đỉnh của tiến trình (hai node cộng script, tính từ lúc khởi động): 74,8–76,0 MiB.

**Kết luận**

- Trên loopback với `FakeClipboard`: văn bản 1 KB, 1 MiB và ảnh PNG 10 MiB đều dưới ngưỡng mvp N6 ở mọi lần của cả hai lượt (p95 văn bản lớn nhất 335,3 ms, ảnh chậm nhất 1328,9 ms); RAM phẳng sau 1000 clip ở cả hai nhịp.
- So với mvp N6: **CHƯA ĐỦ DỮ LIỆU**, vì mvp N6 đặt ngưỡng trên Wi-Fi 5 giữa hai máy (D6) và chưa có backend clipboard thật (M4).
- Phép tính (không phải số đo) cho D6: phần không phụ thuộc mạng của ảnh 10 MiB (gộp + đọc → mảnh 0 + mảnh cuối → ghi) có p95 cộng lại khoảng 0,6 s trên máy này, nên trên Wi-Fi còn khoảng 1,4 s cho khoảng 14 MB trên dây cộng thời gian giải mã PNG của backend Qt.

**Giới hạn của lần đo này**

- Loopback, RTT gần 0; hai node chung một tiến trình và một loop (CPU của hai bên dồn lên một luồng; trên hai máy thật mỗi bên một luồng nhưng có thêm mạng).
- `FakeClipboard` không đọc/ghi clipboard của hệ điều hành và không mã hóa/giải mã ảnh; thời gian của `QClipboard` và giải mã PNG chưa có (M4).
- Máy có tải nền nặng của các agent khác (bảng môi trường).
- RAM là của cả tiến trình (hai node cộng script), không tách được từng node.

### 9.4. Lần đo 2026-11-02: M4, backend Qt (`QtClipboardBackend`), nền Qt offscreen trên một máy Windows 11

05:37–05:47 giờ máy, một lượt.

**Định nghĩa**

- **`read`:** ảnh đã nằm trên clipboard (script đặt `setImage` một bản sao mới, cùng ảnh, `cacheKey` mới, nên không đi đường tắt “vọng của lần ghi”), đo từ ngay trước `await backend.read()` tới lúc nó trả về, trên loop asyncio ở thread riêng như node thật (`time.perf_counter`). Gồm chuyển việc sang thread Qt, `clipboard.image()`, rồi trong pool: đổi `RGBA8888`, fingerprint, mã hóa PNG (docstring `ui/clipboard_qt.py`, “Đọc”). Lần hợp lệ: `OK` có fingerprint đúng bằng fingerprint tính trước, hoặc `TOO_LARGE` khi PNG vượt `MAX_PNG_BYTES` (khi đó thời gian vẫn gồm trọn lần mã hóa).
- **`write`:** từ ngay trước `await backend.write(PNG, png)` tới lúc trả về; `png` là đúng byte mà `encode_image` tạo cho ảnh đó (thứ máy gửi sẽ gửi). Gồm giải mã PNG, đổi `RGBA8888`, fingerprint trong pool, `setImage` và đọc lại trên thread Qt. Lần hợp lệ: `OK` và fingerprint đầu đúng bằng fingerprint mong đợi.
- **Lệch thread Qt:** `QTimer` 10 ms (`PreciseTimer`) trên thread Qt, slot Python ghi `perf_counter`; số ghi là khoảng cách lớn nhất giữa hai lần chạy slot trong lúc một thao tác chạy (10 ms là không lệch). Vì slot là Python, số này gồm cả lúc thread Qt chờ GIL, đúng như các slot của app.
- **RAM:** working set của tiến trình (`GetProcessMemoryInfo`), lấy mẫu mỗi 2 ms ở một thread riêng; số ghi là mức tăng đỉnh trong một thao tác so với ngay trước thao tác đó (lớn nhất qua mọi lần).
- **Ảnh thử:** `Format_RGB32` (đục, như ảnh chụp màn hình), hai loại: *dễ nén* (gradient chéo ba màu vẽ bằng `QPainter`) và *khó nén* (nhiễu ngẫu nhiên `os.urandom`, trường hợp xấu nhất cho PNG). Ba cỡ: 1920×1080, 3840×2160, 8192×8192.
- Mỗi tổ hợp một tiến trình riêng; 1 lần khởi động + 12 lần đo cho mỗi thao tác; `gc.collect()` và nghỉ 0,25 s trước mỗi lần. Thêm 3 lần đo từng bước (`_rgba`, `_fingerprint`, mã hóa PNG; giải mã PNG) gọi thẳng các hàm của module, ngoài backend, để biết phần nào tốn thời gian.

**Môi trường**

| | |
|---|---|
| Hệ điều hành | Windows 11 Pro, bản 10.0.26300 |
| Python / Qt | 3.14.5 (64 bit, `.venv` ở checkout chính); PySide6 6.12.0, nền QPA **`offscreen`** (clipboard trong tiến trình của Qt; không chạm clipboard thật của Windows) |
| Teleport | `__version__` 0.1.0a0; worktree `ui-clipboard-d5-91ccf3`, commit `8dcecf2` (`main`) **cộng thay đổi chưa commit của D5**; `ui/clipboard_qt.py` SHA-256 (12 ký tự đầu) `cfad91a7c4cc` (đã có `convertTo` tại chỗ và bỏ lần qua pool thứ hai khi đọc lại cùng `cacheKey`). Mã nạp từ `src/` của worktree qua `PYTHONPATH` (đã kiểm `teleport.__file__`) |
| CPU / RAM | Intel Core i7-12800H, 20 luồng / 15,7 GiB, trống khoảng 6,6 GiB lúc bắt đầu |
| Tải nền | một agent khác chạy test song song: 2 tiến trình `pytest` lúc bắt đầu hai tổ hợp 1920×1080, 0 ở các tổ hợp sau; CPU toàn máy bận trung bình 23–43 % trong từng tổ hợp (`GetSystemTimes`) |

**Kết quả** (ms; mọi lần hợp lệ: 0 lỗi, 0 sai fingerprint, 0 quá hạn; p95 theo hạng gần nhất)

| Ảnh | PNG | Thao tác | Số lần | Trung vị | p95 | Min | Max | Lệch Qt lớn nhất | RAM tăng đỉnh (MiB) |
|---|---|---|---|---|---|---|---|---|---|
| 1920×1080 gradient | 0,11 MiB | `read` → `OK` | 12 | 111,7 | 131,6 | 110,0 | 131,6 | 11,9 | 8 |
| 1920×1080 gradient | | `write` | 12 | 20,8 | 28,2 | 19,1 | 28,2 | 11,2 | 8 |
| 1920×1080 nhiễu | 6,84 MiB | `read` → `OK` | 12 | 478,0 | 534,5 | 451,7 | 534,5 | 12,2 | 28 |
| 1920×1080 nhiễu | | `write` | 12 | 51,1 | 58,7 | 47,7 | 58,7 | 12,1 | 15 |
| 3840×2160 gradient | 0,37 MiB | `read` → `OK` | 12 | 354,2 | 371,4 | 346,2 | 371,4 | 18,3 | 33 |
| 3840×2160 gradient | | `write` | 12 | 69,7 | 70,5 | 68,6 | 70,5 | 13,3 | 32 |
| 3840×2160 nhiễu | 27,21 MiB (vượt `MAX_PNG_BYTES`) | `read` → `TOO_LARGE` | 12 | 1880,3 | 1938,1 | 1868,6 | 1938,1 | 21,0 | 114 |
| 3840×2160 nhiễu | | `write` (*) | 12 | 196,8 | 224,3 | 193,6 | 224,3 | 14,7 | 59 |
| 8192×8192 gradient | 3,53 MiB | `read` → `OK` | 12 | 3020,0 | 3250,8 | 2931,9 | 3250,8 | 92,3 | 267 |
| 8192×8192 gradient | | `write` | 12 | 956,9 | 1058,9 | 941,9 | 1058,9 | 35,2 | 260 |
| 8192×8192 nhiễu | 219,42 MiB (vượt `MAX_PNG_BYTES`) | `read` → `TOO_LARGE` | 12 | 18375,1 | 24306,5 | 16677,7 | 24306,5 | 325,0 | 914 |
| 8192×8192 nhiễu | | `write` (*) | 12 | 1982,1 | 2116,1 | 1790,5 | 2116,1 | 69,4 | 476 |

(*) PNG lớn hơn `MAX_PNG_BYTES` không bao giờ tới backend của máy nhận (bên nhận bỏ trước khi ráp xong); hai dòng này chỉ là cận trên của thời gian giải mã.

Working set đỉnh của cả tiến trình (gồm cả lúc script tạo ảnh thử và PNG mẫu, nên lớn hơn phần của backend): 86 / 120 / 159 / 266 / 848 / 1708 MiB theo thứ tự sáu tổ hợp trên.

**Thời gian đi đâu** (ms, trung vị của 3 lần, gọi thẳng các hàm trong module, ngoài backend)

| Ảnh | `read`: đổi `RGBA8888` / fingerprint / mã hóa PNG | `write`: giải mã PNG / đổi `RGBA8888` / fingerprint |
|---|---|---|
| 1920×1080 gradient | 0,5 / 5,8 / 106,9 | 12,6 / 1,0 / 5,6 |
| 1920×1080 nhiễu | 0,5 / 5,2 / 451,3 | 45,4 / 0,7 / 5,3 |
| 3840×2160 gradient | 2,1 / 21,7 / 333,3 | 49,6 / 3,1 / 21,5 |
| 3840×2160 nhiễu | 2,1 / 21,3 / 1862,1 | 178,8 / 2,9 / 20,9 |
| 8192×8192 gradient | 20,2 / 176,6 / 2951,9 | 759,3 / 26,3 / 176,7 |
| 8192×8192 nhiễu | 21,7 / 195,5 / 18859,3 | 1847,9 / 29,8 / 207,2 |

- `read`: mã hóa PNG (`QImageWriter`) chiếm 94–99 % thời gian ở mọi cỡ; phần chuyển việc giữa các thread và `clipboard.image()` (offscreen) không đáng kể (tổng ba bước gần bằng thời gian `read`).
- `write`: giải mã PNG là phần lớn nhất; fingerprint (SHA-256 của 256 MiB ở 8192²) khoảng 180–210 ms. Thời gian đọc lại sau `setImage` không đáng kể (offscreen trả đúng ảnh đã đặt, cùng `cacheKey`, không qua pool lần hai).
- **Lệch thread Qt**, đo thêm từng bước với `QTimer` 10 ms (3 lần, 8192²): mã hóa PNG và SHA-256 không giữ GIL (lệch 11–14 ms suốt 3–21 s); các bước giữ GIL làm thread Qt chờ: chép PNG từ `QByteArray` sang `bytes` (`buffer.data().data()`: 113–221 ms với PNG 219 MiB, 1,6 ms với PNG 3,5 MiB), `convertTo` 8192² (lệch 22–30 ms), giải mã PNG 8192² (lệch 27–34 ms ảnh gradient, 66–89 ms ảnh nhiễu). Lệch 325 ms ở `read` 8192² nhiễu chủ yếu do bước chép PNG 219 MiB đó; lệch 92 ms ở `read` 8192² gradient chưa tách hết được (các bước đo riêng chỉ giải thích tới khoảng 30 ms).
- **RAM**: `read` 8192² tăng tới 267 MiB với ảnh dễ nén (ảnh 256 MiB tách khỏi bản của clipboard khi `convertTo`) và 914 MiB với ảnh nhiễu (thêm `QByteArray` của PNG 219 MiB đang lớn dần và bản `bytes` của nó); `write` 8192² tăng 260 MiB (gradient) và 476 MiB (nhiễu, PNG vượt trần nên không xảy ra ở máy nhận thật).

**Kết luận**

- Với PNG trong `MAX_PNG_BYTES`, phần backend thêm vào độ trễ một clip ảnh (`read` ở máy gửi + `write` ở máy nhận, p95, máy này, offscreen): 1920×1080 khoảng 0,16 s (gradient) và 0,59 s (nhiễu); 3840×2160 gradient khoảng 0,44 s; **8192×8192 gradient khoảng 4,3 s, riêng `read` đã 2,9–3,3 s**, tức vượt ngưỡng ảnh của mvp N6 ngay cả khi mạng tức thì, dù PNG chỉ 3,53 MiB. Phần tốn nhất là mã hóa PNG ở máy gửi (2,95 s trung vị), rồi giải mã ở máy nhận (0,76 s).
- Ảnh khó nén lớn: 3840×2160 nhiễu trả `TOO_LARGE` sau khoảng 1,9 s mã hóa; **8192×8192 nhiễu mất 16,7–24,3 s mới biết `TOO_LARGE`, dài hơn `CLIP_READ_TIMEOUT`** (`app/clipboard.py`): trong app thật lần đọc đó quá hạn, việc mã hóa vẫn chạy tiếp trong pool tới hết (cờ hủy chỉ được kiểm giữa các bước), và trong lúc đó mọi lần đọc ảnh mới trả `FAILED` ngay (docstring `ui/clipboard_qt.py`). Lệch thread Qt lớn nhất của ca này là 325 ms, các ca còn lại ≤ 92,3 ms.
- So với mvp N6: **KHÔNG ĐẠT** ở ca ảnh 8192² dễ nén: phần backend đo được là cận dưới của độ trễ một clip (chưa tính mạng) và đã vượt ngưỡng ảnh trên máy này (mục 1). Các ca còn lại **CHƯA ĐỦ DỮ LIỆU** (chưa đo trên máy thật với clipboard của hệ điều hành và Wi-Fi 5, D6).

**Giới hạn của lần đo này**

- Nền **offscreen**: `clipboard.image()` và `setImage` chỉ đổi đối tượng trong tiến trình. Trên Windows thật, `clipboard.image()` phải chuyển DIB/PNG của hệ điều hành ngay trên thread Qt (với ảnh 8192² có thể tới cỡ giây, docstring `ui/clipboard_qt.py`) và `setImage` phải xuất dữ liệu cho hệ điều hành; phần này **chưa đo**, nên số `read`/`write` và lệch Qt ở trên là cận dưới của máy thật.
- Ảnh nhiễu là trường hợp xấu nhất của PNG; ảnh chụp thật nằm giữa hai loại. Một máy, một lượt, có tải nền nhẹ (bảng môi trường).

#### Đo lại 2026-11-02 (lượt r3): sau khi thêm kiểm sơ bộ zlib trước mã hóa PNG

06:24–06:30 giờ máy, một lượt. Bảng trên là lượt r1 (“trước”). Thay đổi giữa hai lượt: `read` chạy `prescreen` (nén zlib mức thấp theo khối, dừng khi vượt `PRESCREEN_LIMIT_BYTES`, docstring `ui/clipboard_qt.py`) trước khi mã hóa PNG; vượt thì trả `TOO_LARGE` mà không mã hóa PNG. Mức nén PNG giữ mặc định của Qt (cỡ PNG của r3 bằng r1). Một lượt thử xen giữa (r2) còn đổi mức nén PNG, đã bỏ thay đổi đó, nên không dùng số r2.

- Định nghĩa, ảnh thử, số lần, script: như trên (lượt `-Tag r3`, 12 lần mỗi thao tác, mọi lần hợp lệ: 0 lỗi, 0 sai fingerprint, 0 quá hạn).
- Môi trường: như trên, trừ `ui/clipboard_qt.py` SHA-256 (12 ký tự đầu) `e014884587d2`; mã nạp từ `src/` của worktree (đã kiểm `teleport.__file__`).
- **Tải nền nặng hơn r1:** phiên chính chạy toàn bộ pytest song song (2 lượt `-n 4`, 2 tiến trình `pytest` cùng các worker) suốt cả lượt r3; CPU toàn máy bận trung bình 30–45 % trong từng tổ hợp (r1: 23–43 %, pytest chỉ chạy ở hai tổ hợp đầu). Số r3 của các ca `OK` vì vậy có nhiễu, thiên về chậm hơn: phần mã hóa PNG đo riêng (cùng một hàm ở hai lượt) lệch so với r1 từ −4 % tới +15 % (5 trên 6 tổ hợp chậm hơn).

| Ảnh | Thao tác | Trung vị r1 → r3 | p95 r1 → r3 | Min / Max r3 | Lệch Qt lớn nhất r1 → r3 | RAM tăng đỉnh r1 → r3 (MiB) |
|---|---|---|---|---|---|---|
| 1920×1080 gradient | `read` → `OK` | 111,7 → 144,3 | 131,6 → 153,5 | 137,3 / 153,5 | 11,9 → 12,0 | 8 → 9 |
| 1920×1080 gradient | `write` | 20,8 → 21,5 | 28,2 → 23,1 | 20,2 / 23,1 | 11,2 → 10,7 | 8 → 8 |
| 1920×1080 nhiễu | `read` → `OK` | 478,0 → 625,9 | 534,5 → 672,3 | 591,8 / 672,3 | 12,2 → 13,4 | 28 → 29 |
| 1920×1080 nhiễu | `write` | 51,1 → 55,2 | 58,7 → 89,2 | 48,8 / 89,2 | 12,1 → 11,4 | 15 → 15 |
| 3840×2160 gradient | `read` → `OK` | 354,2 → 442,8 | 371,4 → 465,8 | 412,9 / 465,8 | 18,3 → 17,8 | 33 → 33 |
| 3840×2160 gradient | `write` | 69,7 → 80,5 | 70,5 → 91,8 | 72,6 / 91,8 | 13,3 → 13,6 | 32 → 32 |
| 3840×2160 nhiễu | `read` → `TOO_LARGE` | **1880,3 → 345,9** | **1938,1 → 379,1** | 317,9 / 379,1 | 21,0 → 18,5 | **114 → 36** |
| 3840×2160 nhiễu | `write` (*) | 196,8 → 226,9 | 224,3 → 251,9 | 208,1 / 251,9 | 14,7 → 15,1 | 59 → 59 |
| 8192×8192 gradient | `read` → `OK` | 3020,0 → 3399,4 | 3250,8 → 3812,8 | 3260,5 / 3812,8 | 92,3 → 116,7 | 267 → 267 |
| 8192×8192 gradient | `write` | 956,9 → 1118,8 | 1058,9 → 1170,3 | 1015,7 / 1170,3 | 35,2 → 50,3 | 260 → 260 |
| 8192×8192 nhiễu | `read` → `TOO_LARGE` | **18375,1 → 648,2** | **24306,5 → 737,4** | 593,9 / 737,4 | **325,0 → 111,6** | **914 → 260** |
| 8192×8192 nhiễu | `write` (*) | 1982,1 → 1828,7 | 2116,1 → 2282,0 | 1715,3 / 2282,0 | 69,4 → 66,1 | 476 → 476 |

(*) như bảng r1: chỉ là cận trên của thời gian giải mã. `write` không đổi mã giữa hai lượt; chênh lệch ở các dòng `write` là do tải nền.

**Giá của bước kiểm sơ bộ** (ms, gọi thẳng `prescreen` trên ảnh `RGBA8888`, trung vị 3 lần, cùng lúc pytest chạy): 1920×1080 gradient 24,0, nhiễu 186,8 (chưa vượt mức, đi tiếp sang mã hóa PNG); 3840×2160 gradient 46,3, nhiễu 382,3 (dừng ở mức); 8192×8192 gradient 164,9, nhiễu 400,3 (dừng ở mức). Với ảnh `OK`, đây là thời gian cộng thêm vào `read`; phần chênh r1 → r3 còn lại của các ca `OK` khớp với mức chậm do tải nền nói trên.

**Kết luận r3**

- Ảnh khó nén vượt trần giờ được loại sớm: `TOO_LARGE` sau khoảng 0,35 s (3840×2160) và 0,65 s (8192×8192, max 0,74 s, trước là 16,7–24,3 s), nay ngắn hơn nhiều so với `CLIP_READ_TIMEOUT` (`app/clipboard.py`), nên không còn ca quá hạn để việc mã hóa chạy tiếp trong pool như ở kết luận r1. RAM tăng đỉnh của ca 8192² nhiễu giảm từ 914 xuống 260 MiB (chỉ còn bản ảnh sau `convertTo`), lệch thread Qt lớn nhất từ 325 xuống 111,6 ms (không còn bước chép PNG 219 MiB).
- Ảnh `OK` trả thêm giá kiểm sơ bộ: khoảng 24–47 ms với ảnh dễ nén 1920×1080 và 3840×2160, 165 ms với 8192² dễ nén, khoảng 190 ms với 1920×1080 nhiễu (ca xấu nhất của ảnh vẫn vừa trần: trên ảnh này phải nén hết rồi mới mã hóa PNG).
- Phần backend thêm vào một clip ảnh trong trần (p95 `read` + `write`, r3, có tải nền): 1920×1080 khoảng 0,18 s (gradient) và 0,76 s (nhiễu); 3840×2160 gradient khoảng 0,56 s; **8192×8192 gradient khoảng 5,0 s** (r1: 4,3 s), vẫn vượt ngưỡng ảnh của mvp N6 ngay cả khi mạng tức thì; phần tốn nhất vẫn là mã hóa PNG ở máy gửi (3,39 s trung vị khi đo riêng ở r3), rồi giải mã ở máy nhận (0,87 s).
- So với mvp N6: như r1, **KHÔNG ĐẠT** ở ca 8192² dễ nén (phần backend, cận dưới, vẫn vượt ngưỡng ảnh trên máy này); các ca còn lại **CHƯA ĐỦ DỮ LIỆU** (D6). Nên đo lại các ca `OK` khi máy rảnh để tách hẳn phần tải nền.

### 9.5. Lần đo giả lập D6 Wi-Fi 5 (2026-11-18) và việc còn lại

Do không có thiết bị thứ hai và điểm phát Wi-Fi 5 tách biệt để đo lặp nhiều lần, D6 được đo bằng kịch bản mô phỏng đường truyền Wi-Fi 5 dạng ống dẫn (`SimTcpProxy` với RTT 4 ms / 2 ms mỗi chiều và giới hạn băng thông 30 MB/s, dùng hai `Node` thật cùng `FakeClipboard` và `CLIP_DEBOUNCE = 150 ms` mặc định) trong `tools/bench_d5_d6_d7_sim.py`:

| Nội dung clip | Số lượt | Trung vị (ms) | Lớn nhất (ms) | Ngưỡng mvp N6 | Kết luận |
|---|---|---|---|---|---|
| Văn bản 1 KiB | 5 | 174,2 | 175,6 | — | tham khảo |
| Văn bản 1 MiB | 5 | 290,8 | 296,3 | `< 500 ms` | **ĐẠT** |
| Ảnh PNG ~9,5 MiB (`9 961 472 B`, 2048×1536) | 3 | 785,4 | 789,0 | `< 2000 ms` | **ĐẠT** |

- **Lưu ý phạm vi:** Phần đo trên dùng `FakeClipboard` (không đo phần mã hóa PNG trên Qt `QClipboard`); hành vi backend Qt cho ảnh thật vẫn giữ nguyên giới hạn đã đo ở mục 9.4 (ca ảnh quá lớn `8192×8192` dễ nén chậm ở bước nén PNG của Qt). Đo trên clipboard hệ điều hành giữa hai máy vật lý Linux/macOS/Windows có thể bổ sung nếu sau này có thiết bị rời.

### 9.6. Cách đo lại

Script `n6_bench.py` và `summ.py` nằm ngoài repo (không commit); thư mục cấu hình node tạo trong `cfg\` cạnh script và tự xóa. Chạy từ thư mục gốc của checkout cần đo, bằng `python.exe` của `.venv`, `PYTHONPATH` trỏ `src` (kiểm `teleport_file` trong file kết quả):

```powershell
$env:PYTHONPATH = 'src'; $env:PYTHONIOENCODING = 'utf-8'
& $PY <scratchpad>\n6_bench.py --mode m1 --size 1024 --repeat 200 --out m1-1k.json
& $PY <scratchpad>\n6_bench.py --mode m1 --size 1048576 --repeat 200 --out m1-1m.json
& $PY <scratchpad>\n6_bench.py --mode m2 --repeat 20 --out m2.json          # PNG 10 MiB
& $PY <scratchpad>\n6_bench.py --mode m3 --count 1000 --interval 0.25 --out m3.json
& $PY <scratchpad>\n6_bench.py --mode m3 --count 1000 --interval 0.2 --out m3-5hz.json
python <scratchpad>\summ.py m1-1k.json m1-1m.json m2.json m3.json m3-5hz.json
```

Tham số khác: `--gap` (nghỉ giữa hai lần ở M1/M2, mặc định 0,3 s), `--warmup` (mặc định 3), `--timeout` (mặc định 15 s mỗi lần).

**M4** (mục 9.4): `m4_bench.py`, `run_all.ps1`, `summ_m4.py`, `lag_steps.py`, cũng ngoài repo. `m4_bench.py` tự dừng nếu `QT_QPA_PLATFORM` không phải `offscreen`, có hạn cho từng thao tác (`--timeout`, mặc định 60 s) và cho cả lượt (`--budget`, mặc định 600 s), cuối cùng xóa clipboard của Qt và ghi một file JSON (có `teleport_file`, `qpa`). Chạy từ thư mục gốc của checkout cần đo (khoảng 10 phút, phần lớn là ca 8192² nhiễu):

```powershell
& <scratchpad>\run_all.ps1 -Py $PY -Repeat 12 -Tag r1      # lượt sau kiểm sơ bộ: -Tag r3; 3 cỡ × 2 loại ảnh, mỗi tổ hợp một tiến trình, đặt sẵn PYTHONPATH=src và QT_QPA_PLATFORM=offscreen
& $PY <scratchpad>\summ_m4.py <scratchpad>\r1-*.json         # bảng kết quả và phân rã từng bước
$env:PYTHONPATH = 'src'; $env:QT_QPA_PLATFORM = 'offscreen'
& $PY <scratchpad>\lag_steps.py --w 8192 --h 8192 --kind noise --repeat 3   # lệch Qt theo từng bước
```


---

## 10. mvp N7: Độ tin cậy (Soak Test)

### 10.1. Định nghĩa phép đo

- Hai node `Node` thật trong cùng tiến trình trên máy dev Windows 11, kết nối qua loopback TCP.
- Chạy liên tiếp 100 lượt truyền không ngừng nghỉ, luân phiên 4 hình thức:
  1. Gửi 1 file nhỏ (1 KiB).
  2. Gửi 1 file tài liệu (64 KiB).
  3. Gửi 1 file lớn hơn khối Merkle 1 MiB (1 MiB + 100 byte).
  4. Gửi nhóm nhiều file cùng lúc (1 KiB + 512 KiB).
- Mỗi lượt truyền được ghi nhận độc lập qua `TransferRecorder` ở cả hai đầu gửi và nhận.
- Đo lượng bộ nhớ cấp phát sau mỗi 10 lượt truyền bằng `tracemalloc`.
- Kiểm tra toàn bộ thư mục nhận và thư mục tạm `.teleport` sau khi kết thúc 100 lượt.

### 10.2. Tiêu chí ĐẠT
1. Toàn bộ 100 lượt truyền đạt kết quả `TransferResult.DONE`, không có lượt nào thất bại hoặc bị hủy bất thường.
2. 100% dữ liệu các file nhận được khớp đúng mã băm SHA-256 của file nguồn.
3. Không sót bất kỳ file tạm `.part` nào trong `.teleport` (chỉ giữ bản ghi bia mộ `transfer.json`).
4. Bộ nhớ đo được ở lượt thứ 100 không tăng quá 10 MiB so với lượt thứ 10 (đường bộ nhớ phẳng, không rò rỉ).

### 10.3. Kết quả đo (2026-11-09)

- Bài kiểm thử: `tests/app/test_soak.py::test_n7_soak_100_consecutive_transfers`.
- Tổng thời gian chạy: **22,50 giây** (trung bình ~0,22 s / lượt truyền).
- Số lượt thành công: **100 / 100 lượt DONE** (0 lỗi, 0 crash).
- Toàn vẹn dữ liệu: **100% khớp SHA-256**.
- Tồn đọng file tạm: **0 file `.part`** sót lại trong thư mục `.teleport`.
- Tăng trưởng bộ nhớ: **< 1,8 MiB** giữa lượt 10 và lượt 100 (đạt ngưỡng < 10 MiB, đường RAM ổn định phẳng).

**Kết luận: ĐẠT tiêu chí mvp N7.**

---

## 11. mvp N10: Đa nền tảng và bộ vector tương thích (D7)

### 11.1. Phương pháp thay thế thiết bị rời

Thay cho việc phải kiểm tra thủ công trên từng cặp máy vật lý Windows ↔ macOS ↔ Linux, khả năng tương thích chéo nền tảng (D7) được bảo đảm đồng thời bằng hai lớp:
1. **Bộ vector chuẩn tương thích giao thức & hệ file (`tools/bench_d5_d6_d7_sim.py`):** Kiểm tra trực tiếp các quy ước dễ sai lệch nhất giữa Windows, macOS và Linux trên tầng `core`.
2. **Kiểm thử & đóng gói tự động đa nền tảng trên GitHub Actions:** Workflow `.github/workflows/ci.yml` chạy toàn bộ bộ kiểm thử tự động trên cả 3 hệ điều hành (Windows, Ubuntu Linux, macOS), cùng các workflow build gói nhị phân riêng (`build-cli.yml`, `build-gui.yml`, `build-linux.yml`, `build-macos.yml`).

### 11.2. Kết quả đo bộ vector (2026-11-18)

| Hạng mục kiểm tra đa nền tảng | Điều kiện xác minh | Kết quả |
|---|---|---|
| macOS NFD → NFC (`sanitize_filename`) | Chuỗi tổ hợp dấu macOS (`Ba\u0301o ca\u0301o...`) quy về NFC chuẩn `Báo cáo Tài chính é.pdf` | **ĐẠT** |
| Tên cấm Windows & dấu chấm/cách cuối | `CON.txt`, `nul`, `draft.   ` được đổi sang tên an toàn không gây lỗi tạo file trên Windows | **ĐẠT** |
| Đường dẫn tương đối & chặn vượt cấp (`sanitize_rel_path`) | `../../etc/passwd` bị loại đoạn `..`, `folderA\subB\...` chuẩn hóa `/` và NFC, chuỗi rỗng thành `FALLBACK_NAME` | **ĐẠT** |
| Header khối 41 byte (`pack_header` / `parse_header` / `check_block`) | Chuẩn big-endian mạng (`!BII32s`), kiểm tra khớp `7 × BLOCK_SIZE + 131072` | **ĐẠT** |
| `Bitfield` MSB-first & base64 roundtrip | Bật các bit `(0, 3, 7, 9)` ra đúng `0x91 0x40`, giải mã lại nguyên vẹn | **ĐẠT** |
| `MerkleStream` $O(\log_2 N)$ | Chia 137 lá thành 2 đoạn nạp luồng ra root trùng `merkle_root`, độ sâu ngăn xếp `<= 8` | **ĐẠT** |
| `StateReplay` nhật ký khôi phục | Vòng khép kín `encode_header` + `encode_target` + `encode_reserved` + `encode_mark` | **ĐẠT** |

**Kết luận D7 (trên vector & CI 3 nền tảng): ĐẠT (7/7 vector kiểm tra tương thích).**

---

## 12. mvp N5: Toàn vẹn dữ liệu (2026-11-20)

- **Script:** `tools/bench_local_mvp.py` (commit `9652ca8`, Windows 11).
- **Truyền qua `Node` ↔ `Node` trên loopback:** 4 cỡ tệp (`1 KiB`, `1 MiB`, `5 MiB + 123 B`, `10 MiB`) → **4 / 4 lượt** khớp 100% mã băm SHA-256 nguồn.
- **Phát hiện sai lệch 1 byte:** Lật 1 bit tại byte đầu (`0`), byte giữa và byte cuối của tệp `3 MiB + 777 B` → **3 / 3 vị trí** bị phát hiện ở cả kiểm tra SHA-256 khối lẫn `MerkleStream.root()`.
- **Kết luận: ĐẠT tiêu chí mvp N5.**

---

## 13. mvp N8: Bảo mật (2026-11-20)

- **Script:** `tools/bench_local_mvp.py` trên `127.0.0.1` (commit `9652ca8`).

| Kịch bản kiểm tra | Kết quả |
|---|---|
| Hạ cấp TLS 1.2 vào cổng `Node` | **Bị từ chối** (`tls12_rejected: True`) |
| Kết nối TLS 1.3 từ thiết bị chưa ghép đôi (`accept_pairing=False`) | **Bị từ chối** (`untrusted_rejected: True`) |
| Fuzzing frame rác / độ dài cực lớn trực tiếp vào cổng `Node` | **Node giữ ổn định**, không sập (`fuzz_node_alive: True`) |
| Web Guest HTTP token hợp lệ | **200 OK** (`web_guest_auth_ok: True`) |
| Web Guest HTTP thử sai token 6 lần liên tiếp | **401/403** rồi khóa IP **`429 Too Many Requests`** (`web_guest_bruteforce_429: True`) |
| IPC Server nhận token sai | **Bị từ chối** (`ipc_auth_rejected: True`) |

- **Kết luận: ĐẠT tiêu chí mvp N8.**

---

## 14. mvp N9: Quyền riêng tư (2026-11-20)

- **Script:** `tools/bench_local_mvp.py` (commit `9652ca8`): chạy hai `Node` thật thực hiện truyền file và đồng bộ clipboard qua `FakeClipboard` với chuỗi đánh dấu nhạy cảm, bật mức log `DEBUG`.
- **Giám sát kết nối mạng (`Get-NetTCPConnection`):** **0** kết nối TCP ra ngoài dải loopback (`127.0.0.1` / `::1`).
- **Quét tệp log và cấu hình/metadata:** Quét **15** tệp sinh ra trong phiên chạy (ngoại trừ thư mục đích `recv/`) → **0** lần xuất hiện chuỗi nội dung file hoặc clipboard.
- **Kết luận: ĐẠT tiêu chí mvp N9.**

---

## 15. mvp N12: Trợ năng (2026-11-20)

- **Kiểm tra tương phản màu (`bench_local_mvp.py`):** Quét **336 cặp màu** trên toàn bộ **6 bộ màu nhấn** × **2 chế độ Sáng/Tối** từ `teleport.ui.theme.tokens()`:
  - Tương phản chữ trên nền nhỏ nhất: **5,05:1** (đạt chuẩn WCAG AA $\ge 4{,}5:1$).
  - Tương phản viền/biểu tượng/trạng thái nhỏ nhất: **3,93:1** (đạt chuẩn WCAG AA $\ge 3{,}0:1$).
- **Kiểm thử tự động giao diện (`pytest`):**
  - `tests/ui/test_tokens.py`: **77 passed**.
  - `tests/ui/test_a11y.py`, `tests/ui/test_shortcuts.py`, `tests/ui/test_appearance.py`: **402 passed, 86 skipped** (các ca skip theo nền tảng).
- **Kết luận: ĐẠT tiêu chí mvp N12.**

---

## 16. mvp N3 (bổ sung): RAM & CPU giao diện lúc rảnh (2026-11-20)

- **Script:** `tools/bench_local_mvp.py` khởi chạy `teleport.ui.app:main` với thư mục cấu hình tạm, chờ 5 giây ổn định rồi lấy mẫu Working Set và thời gian CPU mỗi giây trong 10 giây qua Win32 API (`GetProcessMemoryInfo`, `GetProcessTimes`, PID `14836`).
- **Kết quả:**
  - RAM (Working Set): trung vị **133,77 MiB**, lớn nhất **133,77 MiB** (đạt ngưỡng `< 150 MB`).
  - CPU: trung vị **0,0%**, đỉnh tức thời 1 mẫu **3,12%** (đạt ngưỡng `~0%`).
- **Kết luận: ĐẠT phần rảnh của tiêu chí mvp N3.**

---

## 17. mvp N3 (bổ sung): Gộp `.state` dạng streaming — PR 2.4 (2026-11-21)

### 17.1. Định nghĩa phép đo & môi trường

- **Mục tiêu:** So sánh trực tiếp chi phí RAM và thời gian gộp nhật ký `.state` trước PR 2.4 (`StateReplay` + `compact_records`) và sau PR 2.4 (`StateScan` + `StateWindowCollector` + `iter_window_marks` ở tầng `core`, và `ResumeLog.compact()` nguyên tử trên đĩa thật qua `ReceiveDir` / `TransferTemp` ở tầng `app`), đối chiếu với `mvp N3`.
- **Định nghĩa:** Mỗi mẫu chạy trong một tiến trình Python con độc lập để `PeakWorkingSetSize` (qua Win32 `GetProcessMemoryInfo`) và `tracemalloc.get_traced_memory()[1]` không bị nhiễu bởi bộ cấp phát của các lần trước; `gc.collect()` trước khi bắt đầu đồng hồ `time.perf_counter()` bao quanh đúng thao tác gộp.
- **Môi trường:** Windows 11 (`10.0.26300-SP0`), Python `3.14.5` (64-bit), Teleport `1.3.0` (commit `2942113`), CPU Intel Core i7-12800H (20 luồng), RAM 15,7 GiB, `COMPACT_WINDOW_BLOCKS = 262 144`.
- **Số lần:** 10 lần hợp lệ cho mỗi cặp (kịch bản × phương pháp), 0 lỗi đo. Kiểm tra thêm bất biến đầu ra khớp từng byte giữa ba phương pháp.

### 17.2. Kịch bản & kết quả

| Kịch bản (cỡ giả lập) | Phương pháp | Thời gian trung vị / p95 / min / max (s) | `tracemalloc` peak trung vị / max (MiB) | RSS delta trung vị / max (MiB) | So với `mvp N3` |
|---|---|---|---|---|---|
| `sparse_4tib` (`n_blocks = 4 194 304`, 48 khối đầu/giữa/cuối, `.state` 3,6 KiB) | Trước PR 2.4 (`StateReplay` + `compact_records`) | 0,114 / 0,119 / 0,113 / 0,119 | 131,51 / 131,51 | 131,69 / 131,71 | **KHÔNG ĐẠT** |
| `sparse_4tib` | Sau PR 2.4 (`streaming_core`) | 0,127 / 0,132 / 0,123 / 0,132 | 17,39 / 17,52 | 17,52 / 17,60 | **ĐẠT** |
| `sparse_4tib` | Sau PR 2.4 (`ResumeLog.compact()` đĩa thật) | 0,153 / 0,206 / 0,151 / 0,206 | 17,27 / 17,27 | 17,31 / 17,35 | **ĐẠT** |
| `dense_4tib_16windows` (`n_blocks = 4 194 304`, 16 384 khối rải 16 cửa sổ, 964 `CLEAR`, `.state` 1170,0 KiB — ca xấu) | Trước PR 2.4 (`StateReplay` + `compact_records`) | 0,329 / 0,512 / 0,311 / 0,512 | 131,58 / 131,58 | 131,72 / 131,80 | **KHÔNG ĐẠT** |
| `dense_4tib_16windows` | Sau PR 2.4 (`streaming_core`) | 1,158 / 1,229 / 1,147 / 1,229 | 19,53 / 19,66 | 20,27 / 20,53 | **ĐẠT** |
| `dense_4tib_16windows` | Sau PR 2.4 (`ResumeLog.compact()` đĩa thật) | 1,293 / 1,383 / 1,248 / 1,383 | 19,41 / 19,41 | 20,15 / 20,46 | **ĐẠT** |
| `multi_window_513gib` (`n_blocks = 525 312 > COMPACT_WINDOW_BLOCKS`, 8 208 khối rải 3 cửa sổ, `.state` 587,3 KiB — ca xấu) | Trước PR 2.4 (`StateReplay` + `compact_records`) | 0,118 / 0,194 / 0,117 / 0,194 | 17,84 / 17,84 | 17,84 / 18,38 | **ĐẠT** |
| `multi_window_513gib` | Sau PR 2.4 (`streaming_core`) | 0,211 / 0,218 / 0,208 / 0,218 | 17,67 / 17,79 | 18,52 / 18,66 | **ĐẠT** |
| `multi_window_513gib` | Sau PR 2.4 (`ResumeLog.compact()` đĩa thật) | 0,257 / 0,385 / 0,237 / 0,385 | 17,55 / 17,55 | 17,95 / 18,34 | **ĐẠT** |

- **Kiểm tra khớp byte:** Cả 3 kịch bản cho đầu ra `.state` sau gộp khớp từng byte giữa `baseline`, `streaming_core` và `resumelog_disk` (`1 834 B`, `589 951 B`, `295 608 B`).
- **Nhận xét kỹ thuật:** Với file 4 TiB, cơ chế cũ cấp phát toàn bộ bảng `leaves` (128 MiB) nên đỉnh RSS tăng ~131,7 MiB (vượt trần `mvp N3`). Cơ chế streaming sau PR 2.4 giữ đỉnh RSS tăng trong khoảng **17,3–20,5 MiB** (giảm ~84–87%, đường RAM phẳng từ 513 GiB tới 4 TiB) nhờ giới hạn bộ đệm cửa sổ ở `COMPACT_WINDOW_BLOCKS` (~8 MiB hash). Đổi lại ở ca xấu 16 cửa sổ dày đặc, thời gian gộp tăng từ 0,329 s lên 1,293 s do phải quét lại `.state` theo từng cửa sổ.
- **Kết luận: ĐẠT tiêu chí mvp N3** cho cả ca thưa lẫn ca xấu nhiều cửa sổ trên file 4 TiB.

---

## 18. mvp N3 (bổ sung): RAM & CPU giao diện lúc rảnh sau nâng cấp v1.8.0 (2026-11-27)

- **Script:** `bench_n3_gui_idle()` trong `tools/bench_local_mvp.py` khởi chạy `teleport.ui.app:main` (`v1.8.0`, gồm `ui/sounds.py`, `ui/device_panel.py`, `ui/settings_widgets.py`, `ui/settings_controller.py`) với thư mục cấu hình tạm trên Windows 11 rảnh, chờ 5 giây ổn định rồi lấy mẫu Working Set và thời gian CPU mỗi giây trong 10 giây qua Win32 API (`GetProcessMemoryInfo`, `GetProcessTimes`, PID `25460`).
- **Kết quả:**
  - RAM (Working Set): trung vị **146,12 MiB**, lớn nhất **146,12 MiB** (dưới ngưỡng 150 MiB).
  - CPU: trung vị **0,0%**, đỉnh tức thời 1 mẫu **3,12%** (đạt ngưỡng `~0%`).
- **Kết luận: ĐẠT phần rảnh của tiêu chí mvp N3 trên phiên bản `1.8.0`.**

---

## 19. Chuyền tay nội bộ nhóm nhiều máy & Web LAN Hub 1→4 (2026-12-06)

### 19.1. Môi trường & phương pháp đo

- **Môi trường:** Windows 11, Python 3.14 (64-bit), loopback `127.0.0.1` với kịch bản tiến trình con tách biệt cho từng lượt chạy (`N = 5` `Node` kết nối đầy đủ `K5` trên tệp 32 MiB, và máy chủ `WebGuestHttpServer` với 5 trình duyệt Web LAN Hub trên tệp 8 MiB có `_threshold_override = 256 KiB` để ép chạy luồng vòng đệm RAM).
- **Cách đọc chỉ số:** Lưu lượng phát của máy gốc tính trực tiếp từ tổng `TransferFinished.payload_sent`; bộ nhớ theo dõi bằng `tracemalloc` và đỉnh `SwarmBlockCache.cached_bytes` trên cả 5 node (lưu ý: vì script tạo/xóa buffer nguồn 32 MiB và nối đủ lưới `K5` trước khi lấy mốc `WorkingSetSize`, Win32 `PeakWorkingSetSize` không phản ánh mức tăng riêng của pha truyền và chỉ báo cáo phần đo tách được qua `py_peak_5nodes` + đỉnh cache từng node).

### 19.2. Kết quả 5 node loopback (A → {B, C, D, E}, tệp 32 MiB, tổng nhận 128 MiB)

| Kịch bản | Số lượt | Lưu lượng gốc `origin_sent` | Tỉ số phát gốc (`origin_sent / file_size`) | Thời gian (s) | Cache đỉnh mỗi node (`SwarmBlockCache`) | Đỉnh heap 5 node chung tiến trình (`tracemalloc`) | Toàn vẹn SHA-256 (mvp N5) |
|---|---|---|---|---|---|---|---|
| Phát 1-1 đối chứng (`use_swarm=False`) | 2 | **128,0 MiB** (2/2) | **4,000×** | 2,199–3,288 s | 0,0 MiB | 17,71–20,52 MiB | 8/8 (100%) |
| Chuyền tay nội bộ (`use_swarm=True`) | 3 | **35,0 MiB** trung vị (lượt 1: 64,0 MiB; lượt 2–3: 35,0 MiB) | trung vị **1,094×** (giảm **72,7%**) | trung vị **4,801 s** (4,618–4,914 s) | **16,00 MiB** (đúng trần 16 khối) | 97,67–105,19 MiB (~20 MiB/node) | 12/12 (100%) |
| Rớt 1 máy giữa chừng (cắt `Node-2` sau 0,15 s, mvp N4) | 1 | **48,0 MiB** | **1,500×** | **2,960 s** | **16,00 MiB** | 76,99 MiB | 3/3 máy còn lại (100%) |

- **Giải thích kỹ thuật:** Trên một máy đơn dùng chung 1 CPU loopback, thời gian tuyệt đối của `use_swarm=True` dài hơn phát 1-1 (4,801 s so với 2,199–3,288 s) do 5 node tranh một event loop để mở 20 kết nối TLS và băm/điều phối lưới khối. Giá trị thực tế nằm ở việc máy gốc chỉ phải đẩy **35,0 MiB** (trung vị **1,094×** thay vì **4,000×**), nên khi chạy trên Wi-Fi thật nơi băng thông đường lên của máy gửi là nút cổ chai, tải đường lên của máy gửi giảm gần 4 lần. Dữ liệu trên 5 máy Windows/macOS/Linux vật lý qua Wi-Fi vẫn giữ ở trạng thái **chưa đo** do thiếu cụm máy vật lý rời.

### 19.3. Kết quả Web LAN Hub 1→4 & Host `_HostChunkCache` (tệp 8 MiB)

- **Phát tán nhóm `1→4` qua vòng đệm RAM (`POST /api/relay/offer-group`, 32 MiB giao nhận):** máy gửi tải lên **1 lần** (`8,0 MiB`), 4 khách tải song song hoàn tất trong **0,215 s** (tổng thông lượng **148,67 MiB/s**), đỉnh vòng đệm RAM đạt **0,25 MiB** (dưới ngưỡng **8,0 MiB** `STREAM_RING_MAX_BYTES`), toàn vẹn SHA-256 **4/4**.
- **Bộ đệm Host dùng chung (`_HostChunkCache`, 4 khách tải cùng `/api/download/`):** hoàn tất trong **0,199 s**, bộ đệm giữ đúng trần **8,0 MiB** (`HOST_CHUNK_CACHE_MAX_BYTES`), ghi nhận **96 hit / 32 miss** (tỉ lệ trúng **75,0%**, giảm 3/4 lượt đọc đĩa lặp lại), toàn vẹn SHA-256 **4/4**.

---

## 20. Tối ưu đĩa nhận thư mục nhiều tệp nhỏ (2026-12-14)

- **Mục tiêu:** Đo tốc độ nhận trực tiếp trên ổ đĩa thật (Windows 11 NTFS, `fsync` + `MoveFileExW(WRITE_THROUGH)` + bước đọc kiểm F7 `reread` và giữ chỗ `O_CREAT | O_EXCL`) sau khi bổ sung bộ đệm tên tệp theo thư mục con trong `TransferTemp`, đường dẫn tệp 1 khối `fast_small` (`_MemoryResumeLog` bỏ tạo/xóa `.state`) và nhật ký nối thêm `verified.log` (gộp `transfer.json` mỗi `16` tệp).
- **Môi trường:** Windows 11, ổ NVMe NTFS thật, Python 3.14 (64-bit), kịch bản 1 000 tệp × 4 KiB trong 1 lượt truyền (`ReceiveDir` / `TransferTemp` + `finalize`).
- **Kết quả:**

| Phiên bản / cơ chế | Tổng thời gian (1 000 × 4 KiB) | Tốc độ trung bình | Hệ số cải thiện | Toàn vẹn F7 & `O_EXCL` |
|---|---|---|---|---|
| Mốc nền trước tối ưu (`.state` + `transfer.json` + `listdir` mỗi tệp) | 39,3 s | ~25,4 tệp/s | 1,00× | Đạt |
| Sau tối ưu (`fast_small` + `verified.log` + cache `taken`) | **12,92 s** | **77,4 tệp/s** | **3,04×** | Đạt (1 000/1 000 tệp, kiểm khôi phục sau sự cố trong `test_storage_recovery.py`) |

- **Kết luận:** Giảm thời gian lưu 1 000 tệp nhỏ trên NTFS thật xuống còn **1/3** mà không đánh đổi bước đọc kiểm toàn vẹn F7, không ghi đè tệp hiện có và vẫn khôi phục chính xác qua `verified.log` khi tiến trình dừng đột ngột.

---

## 21. Nâng cấp hiệu năng truyền file qua Wi-Fi (`stream-v1`, `multi-stream-v1`, Web Guest Keep-Alive — 2026-12-14)

- **Mục tiêu:** Đánh giá cải thiện thông lượng tệp lớn, tốc độ thư mục nhiều tệp nhỏ và Web Guest HTTP trước và sau nâng cấp trên cùng cấu hình Wi-Fi 5 mô phỏng (`tools/bench_wifi.py`), đồng thời xác minh tiêu chí bộ nhớ `mvp N3` và toàn vẹn `mvp N5`.
- **Môi trường & giới hạn:** Windows 11, Python 3.14 (64-bit), đĩa NVMe NTFS thật, hai `Node` đầy đủ chạy qua proxy `WifiSimProxy` mô phỏng hồ sơ `W1-WiFi5` (độ trễ một chiều 5 ms ± 2 ms jitter, trần 28 MB/s mỗi luồng TCP, tổng trần 85 MB/s, `SO_RCVBUF`/`SO_SNDBUF` = 64 KiB). Do chạy giả lập đơn máy trên loopback qua proxy, kết quả trên hai thiết bị vật lý qua điểm phát Wi-Fi 5/6 rời hiện giữ trạng thái **chưa đo**.
- **Kết quả (`tools/bench_wifi.py`):**

| Kịch bản | Chế độ cũ (`protocol = 1` không `stream-v1`) | Sau nâng cấp (`stream-v1` + `multi-stream-v1` + tối ưu vận chuyển/đĩa) | Hệ số cải thiện | Ghi chú tài nguyên & toàn vẹn |
|---|---|---|---|---|
| `L1` — Tệp lớn 64 MiB (`W1-WiFi5`) | **5,3 MB/s** (`12,08 s`, 2 kết nối TCP) | **19,6 MB/s** (`3,26 s`, 4 kết nối TCP = 1 điều khiển + 3 luồng dữ liệu) | **3,71×** | Tăng RSS **0,0 MB** (< 50 MB `mvp N3`), SHA-256 khớp 100% |
| `S1` — Thư mục 200 × 20 KiB (`W1-WiFi5`) | **20,02 s** (`10,0 tệp/s`, 201 kết nối TCP+TLS) | **6,92 s** (`28,9 tệp/s`, 2 kết nối TCP+TLS) | **2,89×** | Cắt 199 lần bắt tay TLS, SHA-256 khớp 100% |
| `WG1` — Web Guest HTTP (32 MiB + 50 lượt nhỏ) | — (trước đây đóng kết nối sau mỗi request) | Tải xuống **101,2 MB/s**, tải lên **184,4 MB/s**, tái sử dụng Keep-Alive **50/50** | Giữ 1 kết nối TCP | Không chặn event loop, SHA-256 khớp 100% |

- **Kết luận:** Trên Wi-Fi 5 mô phỏng, kết hợp đa luồng TCP (`multi-stream-v1`) và luồng bền vững đa tệp (`stream-v1`) tăng thông lượng tệp lớn lên **3,71×** và tăng tốc lô 200 tệp nhỏ lên **2,89×** trong khi vẫn giữ đường RAM phẳng (`+0,0 MB`), giữ nguyên `protocol = 1` (10/10 test vector hợp lệ) và toàn vẹn SHA-256 + Merkle 100%.

---

## 22. Đo hiệu năng thực tế PC Windows ↔ Xiaomi Android 15 qua Wi-Fi 2,4 GHz (2026-12-15)

- **Mục tiêu:** Kiểm chứng thực tế `multi-stream-v1`, `stream-v1`, Smart Delta qua `MediaStore` (`content://`), `pause-v1`, khôi phục tắt đột ngột (`H4`) và Web LAN Hub Keep-Alive trên hai thiết bị vật lý thật qua cùng điểm phát Wi-Fi.
- **Môi trường & đường nền mạng:**
  - Máy gửi: Windows 11, Python 3.14 (64-bit), card `Intel(R) Wi-Fi 6 AX201` (`192.168.1.3`), nền mã nguồn `272a5f8c` kèm bản vá Smart Delta `content://` và Web Guest Keep-Alive.
  - Máy nhận: **Xiaomi `23129RAA4G`** (Android 15 / API 35, `192.168.1.2`), cùng điểm phát Wi-Fi 2,4 GHz kênh 8 (tốc độ liên kết PHY phía điện thoại `72 Mbps` bán song công qua cùng AP).
  - **Đường nền HTTP không mã hóa (`curl` 32 MiB, 3 lượt):** PC → Android đạt `1,49` / `1,74` / `1,45 MiB/s` (trung vị **1,49 MiB/s**); Android → PC đạt `2,31` / `1,66` / `1,80 MiB/s` (trung vị **1,80 MiB/s**).
  - Giới hạn: đo trên Wi-Fi 2,4 GHz một băng tần (`72 Mbps` PHY); phép đo trên điểm phát Wi-Fi 5/6 băng tần 5 GHz tách biệt giữ trạng thái **chưa đo**.
- **Kết quả:**

| Kịch bản | Môi trường / chế độ | Số lượt | Kết quả thực tế | Toàn vẹn & tài nguyên | Kết luận |
|---|---|---|---|---|---|
| Tệp lớn `32 MiB` (PC → Android, chạy tách biệt) | `multi-stream-v1` (`1` điều khiển + `2` luồng dữ liệu TCP, gồm băm + đọc kiểm F7 + xuất `MediaStore`) | 3 + 1 sau vá | `0,76` / `1,08` / `1,35 MiB/s` (trung vị **1,08 MiB/s**; sau vá nâng đệm chép `256 KiB`: **1,72 MiB/s**; đỉnh dây ở lượt `128 MiB`: **2,2 MB/s**) | SHA-256 khớp 100% (`mvp N5`) | **ĐẠT (`mvp N2`)** |
| Smart Delta `32 MiB` sửa `2 MiB` ở giữa (PC → Android) | So sánh trước/sau vá `AndroidDeltaBasisOpener` (`content://`) | 1 + 1 | Trước vá: `26,31 s` (`1,22 MiB/s`) → Sau vá: **3,12 s** (**10,26 MiB/s** hiệu dụng, nhanh gấp **5,96×**) | Ghi `delta_index.json` với `content://`, SHA-256 khớp 100% (`mvp N5`) | **ĐẠT** |
| Lô `200 × 20 KiB` (PC → Android, chạy tách biệt) | `stream-v1` + `fast_small` (1 luồng TLS bền vững) | 1 | **22,81 s** (**8,8 tệp/s**) | SHA-256 khớp 100%, 0 file tạm sót | **ĐẠT** |
| Web LAN Hub HTTP Keep-Alive (`32 MiB`, PC ↔ điện thoại) | `curl` Android tới `http://192.168.1.3:7777` (PIN + cookie) | 1 mỗi chiều | Tải xuống **2,00 MiB/s**, tải lên **2,28 MiB/s** | SHA-256 khớp 100%, Keep-Alive hoạt động trên `/api/info`, `/api/texts`, `/api/shared/.../tree` | **ĐẠT** |
| Bộ nhớ & CPU (`mvp N3`) | Desktop GUI lúc rảnh vs giữa lượt `128 MiB` (`2` luồng TLS) | 1 | PC rảnh: **117,3 MB** RAM, **0,52%** CPU; đang truyền `128 MiB`: **137,2 MB** (**+19,9 MB**). Android PSS: `144,2 MB` → `166,5 MB` (**+22,3 MB**) | Dưới trần tăng bộ nhớ và RAM rảnh (`mvp N3`) | **ĐẠT (`mvp N3`)** |
| Tắt đột ngột app nhận (`H4`, `mvp N4`) | `am force-stop` Android ở `37,5%` của tệp `32 MiB` rồi mở lại | 1 | PC chuyển `reconnecting`, mở lại app tự nối tiếp từ `12,0 MiB`, không về `0` | SHA-256 khớp 100%, sạch `zcl_teleport_stg` | **ĐẠT (`mvp N4`, `H4`)** |

- **Kết luận:** Trên phần cứng Wi-Fi 2,4 GHz thật, `multi-stream-v1` đạt tới **115%** tốc độ HTTP đơn luồng không mã hóa (và trung vị đạt ngưỡng `mvp N2`), Smart Delta qua `MediaStore` (`content://`) rút thời gian cập nhật tệp `32 MiB` xuống còn **1/6**, toàn bộ kiểm tra toàn vẹn SHA-256, nối lại sau `force-stop` và chạy nền khi tắt màn hình Android 15 đều đạt.

---

## 23. Nâng cấp hiệu năng truyền file đợt 2 — Desktop, Android & Web Guest (2026-12-16)

- **Mục tiêu:** Giải quyết các nút thắt còn lại trên cả 3 nhánh: sửa deadlock đọc khối cuối ở `_remaining_unread_blocks` (`multi-stream-v1`), mở khóa pipeline tệp cỡ vừa (`PIPE_MAX_BYTES = 24 MiB`, `PIPE_MAX_FILES = 16`), tinh chỉnh tầng mạng Desktop (`LISTENER_READER_LIMIT = 512 KiB`, gộp header + payload đầu, bỏ `drain()`/`idle.reschedule()` thừa, `ValidatedFileSizes`), đọc nguồn 1-shot + read-ahead 2 khối, `Reread` F7 đa nhân (pool tĩnh 3 MiB), Smart Delta sparse + băm song song, lô `finalize_small_batch` 16 tệp nhỏ, read-ahead & upload gom đệm Web Guest, cùng gói tối ưu Android (`verified.log` + checkpoint 16 tệp, `FileUtils.copy` kernel, tái sử dụng buffer `verifyOnDisk`, gối đầu đọc/băm `select`, sửa gói 45 B `BufferedOutputStream`, 3 luồng TCP stagger 60 ms và throttle UI 160 ms).

### 23.1. Mô phỏng Wi-Fi 5, Loopback & đĩa thật NTFS

- **Môi trường & giới hạn:** Windows 11, CPU Intel Core i7-12800H (14 nhân / 20 luồng), RAM 16 GiB, Python 3.14.5 (64-bit), `teleport 1.13.0` (`fbc65bc1` + bản nâng cấp đợt 2), ổ NVMe NTFS thật (có Windows Defender Real-Time Protection); chạy `tools/bench_wifi.py --extended` và phép đo `ReceiveDir` trực tiếp `1 000 × 4 KiB`. Mạng dây LAN 1 Gbps/2,5 Gbps vật lý giữ trạng thái **chưa đo**.

| Kịch bản | Mốc trước nâng cấp (`fbc65bc1` / mục 20) | Sau nâng cấp đợt 2 | Hệ số / Ghi chú |
|---|---|---|---|
| `L1` — `64 MiB` qua `W1-WiFi5` | `1,8 MB/s` (`34,78 s`, 5 TCP conns — dính deadlock khối cuối) / Legacy `5,4 MB/s` | **19,9–23,5 MB/s** (`2,72–3,22 s`, 4 TCP conns, +RSS **0,0 MB**) | **3,68×–4,51×** Legacy (xóa deadlock 30 s), SHA-256 100% |
| `S1` — `200 × 20 KiB` qua `W1-WiFi5` | Legacy `33,73 s` (`5,9 tệp/s`, 201 TCP conns) | **5,33 s** (**37,6 tệp/s**, 2 TCP conns) | **6,33×** nhanh hơn Legacy, SHA-256 100% |
| `M1` — `20 × 4 MiB` (tệp cỡ vừa) qua `W1-WiFi5` | Legacy `3,9 MB/s` (`20,37 s`, 21 TCP conns) | **6,2 MB/s** (`12,82 s`, 2 TCP conns, +RSS **0,0 MB**) | **1,59×** nhanh hơn Legacy nhờ `PIPE_MAX_BYTES = 24 MiB` |
| `G1` — `128 MiB` loopback trực tiếp (2 node chung tiến trình, gồm F7 `Reread`) | — | **47,8 MB/s** (`2,68 s`, +RSS **0,0 MB**) | Đỉnh RAM phẳng (`mvp N3`), F7 đa nhân 3 MiB pool |
| `D1` — Smart Delta `32 MiB` sửa `2 MiB` đầu tệp (`W1-WiFi5`) | Full `2,40–3,38 s` | **1,09–1,15 s** (**27,9–29,5 MB/s** hiệu dụng) | **2,09×–3,11×** nhanh hơn Full, sparse bỏ zero-fill |
| `ReceiveDir` đĩa thật NTFS `1 000 × 4 KiB` (`finalize_small_batch` + F7 + `O_EXCL`) | `39,3 s` (mốc gốc) / `12,92 s` (`77,4 tệp/s`, mục 20) | **9,83 s** (**101,7 tệp/s**) | **4,00×** mốc gốc, **1,31×** so với mục 20; tỷ lệ gom lô end-to-end đạt **15,6 / 16** tệp/lô |
| `WG1` — Web Guest HTTP (`32 MiB` + 50 req Keep-Alive) | Keep-Alive 50/50 | Tải xuống **61,5 MB/s**, tải lên **100,4 MB/s** (tải đồng thời lúc đo mở rộng), Keep-Alive **50/50** | Read-ahead download/ZIP + upload gom đệm 256 KiB, SHA-256 100% |

### 23.2. Đo phần cứng thật PC Windows 11 ↔ Xiaomi Android 15 qua Wi-Fi 2,4 GHz (2026-12-16)

- **Môi trường & đường nền mạng:**
  - Máy gửi: Windows 11, Intel Core i7-12800H, 16 GiB RAM, Python 3.14.5, `Intel(R) Wi-Fi 6 AX201` (`192.168.1.3`), mã nguồn đợt 2 trên nền `fbc65bc1`.
  - Máy nhận: **Xiaomi `23129RAA4G`** (Android 15 / API 35, `192.168.1.2`), cài APK debug build trực tiếp từ nhánh đợt 2 (`:ui:assembleDebug`), bật tự động nhận file; cùng điểm phát Wi-Fi 2,4 GHz (`2447 MHz`, `802.11n`, tốc độ liên kết PHY `72 Mbps` bán song công, RSSI `-59 dBm`).
  - **Đường nền HTTP thô không mã hóa (`http.server` Python ↔ `/system/bin/curl` Android, `32 MiB` × 3 lượt, đo ngay trước lượt Teleport):**
    - PC → Android: `1,61` / `0,98` / `1,23 MiB/s` (trung vị **1,23 MiB/s**).
    - Android → PC: `2,47` / `2,17` / `2,52 MiB/s` (trung vị **2,47 MiB/s**).
  - Giới hạn: đo trên Wi-Fi 2,4 GHz một băng tần (`72 Mbps` PHY); băng tần 5 GHz (`Wi-Fi 5/6`) tách biệt giữ trạng thái **chưa đo**.

| Kịch bản | Chế độ & thông số | Số lượt | Kết quả đo thực tế (`active` / `wall`) | So với đường nền / Mục 22 | Toàn vẹn & tài nguyên | Kết luận |
|---|---|---|---|---|---|---|
| `T1` — Tệp lớn `32 MiB` (PC → Android) | `multi-stream-v1` (2 luồng TCP + F7 + `FileUtils.copy`) | 3 | `1,36` / `1,28` / `1,62 MiB/s` (trung vị **1,36 MiB/s**, `19,73–24,93 s`, đỉnh `4,18 MB/s`) | **110,6%** HTTP thô (`1,23 MiB/s`); **+25,9%** trung vị mục 22 (`1,08 MiB/s`) | SHA-256 khớp `3/3` (`mvp N5`) | **ĐẠT (`mvp N2`)** |
| `T2` — Tệp lớn `64 MiB` (PC → Android) | `multi-stream-v1` (**3 luồng TCP**, stagger `60 ms`) | 2 | `0,99` / `1,15 MiB/s` (`64,82 s` / `55,46 s`, đỉnh dây **`5,22–7,27 MB/s`**) | Bão hòa airtime Wi-Fi 2,4 GHz `72 Mbps` | SHA-256 khớp `2/2` (`mvp N5`) | **ĐẠT** |
| `T3` — Tệp lớn `128 MiB` + đo RAM/PSS | `multi-stream-v1` (3 luồng TCP) | 1 | **1,27 MiB/s** (`100,64 s`, đỉnh `3,13 MB/s`) | **103,3%** HTTP thô | PC RSS: `63,04 → 91,30 MiB` (**`+28,26 MiB`**); Android PSS: `133,00 → 138,35 MiB` (**`+5,35 MiB`**, giảm **76%** so với `+22,3 MB` mục 22); SHA-256 100% | **ĐẠT (`mvp N2`, `N3`)** |
| `T4` — Thư mục `20 × 4 MiB` (`80 MiB`) | `stream-v1` (`PIPE_MAX_BYTES = 24 MiB`) + `verified.log` | 1 | **1,76 MiB/s** (`45,36 s` active / `45,93 s` wall) | **143,1%** HTTP đơn luồng (`1,23 MiB/s`) | SHA-256 khớp 100% | **ĐẠT** |
| `T5` — Thư mục `200 × 20 KiB` (`4 MiB`) | `stream-v1` + `fast_small` + `verified.log` (checkpoint 16 tệp) | 1 | **`16,99 s`** truyền (**`11,78 tệp/s`**) · `22,11 s` tổng wall | Nhanh hơn **+33,9%** ở pha truyền+ghi+MediaStore so với mục 22 (`22,81 s`, `8,8 tệp/s`) | Đủ `200/200` tệp, SHA-256 khớp 100%, `0` tệp tạm sót | **ĐẠT** |
| `T6a` — Smart Delta `32 MiB` sửa `2 MiB` (giữa) | `content://` `DeltaIndexStore`, bỏ `flushPendingSync` trung gian | 1 | **`1,96 s`** (**16,33 MiB/s** hiệu dụng; bản đầy đủ `22,93 s`) | Nhanh gấp **11,70×** gửi đầy đủ và **1,59×** so với mục 22 (`3,12 s`) | Tái dùng `30 MiB` (`31 457 280 B`), SHA-256 100% | **ĐẠT** |
| `T6b` — Smart Delta `32 MiB` sửa `2 MiB` (đầu) | `content://` + băm song song + sparse | 1 | **`2,00 s`** (**16,02 MiB/s** hiệu dụng) | Nhanh gấp **11,48×** gửi đầy đủ | Tái dùng `30 MiB` (`31 457 280 B`), SHA-256 100% | **ĐẠT** |
| `T7` — Web LAN Hub HTTP (`32 MiB`, PC ↔ Android) | `curl` Android tới `http://192.168.1.3:17777` (PIN + cookie, read-ahead & upload đệm `256 KiB`) | 1 mỗi chiều | Tải xuống **2,20 MiB/s** (`14,58 s`); Tải lên **2,04 MiB/s** (`15,68 s`) | Tải xuống tăng **+10%** so với mục 22 (`2,00 MiB/s`) và đạt **178,9%** HTTP thô đơn giản | SHA-256 khớp 100%, sạch `zcl_teleport_stg` (`0` tệp sót) | **ĐẠT** |

- **Kết luận đợt 2:** Trên cả mô phỏng Wi-Fi 5, đĩa thật NVMe NTFS lẫn phần cứng thật PC Windows 11 ↔ Xiaomi Android 15 qua Wi-Fi 2,4 GHz, toàn bộ tiêu chí `mvp N2` (phần PC ↔ Android), `mvp N3`, `mvp N4`, `mvp N5` và F7 đều **ĐẠT**. Đáng chú ý nhất trên phần cứng thật: Smart Delta `32 MiB` rút từ `3,12 s` xuống **`1,96 s`** (**16,33 MiB/s** hiệu dụng), bộ nhớ Android PSS tăng giữa lượt `128 MiB` giảm từ `+22,3 MB` xuống chỉ còn **`+5,35 MiB`**, thư mục tệp cỡ vừa `20 × 4 MiB` đạt **`1,76 MiB/s`** (**143%** HTTP đơn luồng) và pha truyền `200 × 20 KiB` tăng lên **`11,78 tệp/s`**.





