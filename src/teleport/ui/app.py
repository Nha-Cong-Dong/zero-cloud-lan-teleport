"""Điểm vào `teleport-gui`: tham số, một bản mỗi thư mục cấu hình, ráp cửa sổ + khay + node.

Luồng khởi động (spec P4-3 mục 4): phân tích tham số (`--config-dir D`, `--background`,
`--selftest`, `--send FILE…`); thư mục cấu hình = `--config-dir` › `TELEPORT_HOME` ›
`paths.config_dir()`, tuyệt đối; dựng `QApplication` (`setQuitOnLastWindowClosed(False)`); i18n theo
ngôn ngữ đã lưu, font điểm nhấn (`ui.fonts.install`, lỗi thì dùng font hệ thống), chế độ màu và màu
nhấn đã lưu (`theme.set_preference`, trước khi dựng cửa sổ nào nên không nháy màu); kiểm `--send`
(“Gửi từ File Explorer”, bên dưới); `SingleInstance.acquire`;
log ra file (bên dưới); `GuiApp` dựng cửa sổ, khay, rồi chạy node trong `bridge.NodeHost` nếu máy
đã có `device.crt`. Áp hình học cửa sổ đã lưu (bên dưới), rồi hiện cửa sổ trừ khi `--background`, có
khay và node đang khởi động; `app.exec()`.

**Lần chạy đầu** (mvp F1, spec D1; form ở `ui.first_run`):
- Màn lần chạy đầu (WELCOME) chỉ hiện khi `<config_dir>/device.crt` chưa có (`_setup_done`), không
  đọc `first_run_done`: máy đã có danh tính (từ CLI hay bản trước) không bao giờ đi lại màn này. Chưa
  bấm “Bắt đầu” thì không chạy node, không lấy `node.lock`, không quảng bá gì; `--background` khi chưa
  có danh tính vẫn hiện cửa sổ (và khay).
- Giá trị gợi ý (`_show_first_run`, đọc trên thread Qt, chỉ đọc): tên `suggested_device_name` (tên
  đã lưu, không thì hostname, tên dự phòng `Teleport-????` thì rỗng); thư mục nhận đã lưu, không thì
  `paths.default_receive_dir()`; công tắc tự khởi động chỉ khi `autostart.supported()`, bật sẵn trừ
  khi registry ở OTHER/BLOCKED (tắt sẵn, kèm câu `ui.settings.autostart_state_hint`); đọc registry
  lỗi thì bật sẵn, không câu thêm.
- “Đổi…” → `ReceiveDirController.choose_initial` (không node, không lưu); `initial_selected` →
  `first_run.set_receive_dir`; `failed` khi đang WELCOME → lỗi dưới hàng thư mục (không dải thông báo).
- “Bắt đầu” hợp lệ (`start_requested(FirstRunChoice)`, chỉ khi WELCOME) → `_first_run = choice` rồi
  `start_node()`: `NodeOptions` có `name` (None khi trùng gợi ý), `save_args=True`, và thư mục đã chọn
  (khi khác gợi ý; không thì giữ `make_options`). `Node.start` tạo danh tính, lưu tên trước khi quảng
  bá và lưu gốc thật của thư mục khi mở được. “Thử lại”, phím Thử lại (`ui.shortcuts`) hay lệnh
  `show` khi đang ERROR dùng lại `_first_run` (lần trước có thể chưa lưu gì).
- `start_failed(RECEIVE_DIR)` khi thư mục do người dùng chọn: về WELCOME (giữ chữ đã gõ, gợi ý tính
  lại), câu UNAVAILABLE dưới hàng thư mục, tiêu điểm ở “Đổi…”; lỗi khác → màn ERROR như cũ.
- `started`: áp tự khởi động trên thread Qt **trước** `SettingsController.on_started` (rồi
  `_reconcile_autostart` của Cài đặt sửa `settings.autostart` theo registry): bật mà registry khác ON
  → `autostart.enable`; tắt mà registry đang ON → `autostart.disable` (BLOCKED để nguyên); đọc registry
  lỗi coi như OFF. Bật lỗi (và không có dải thư mục nhận hỏng) → dải `first_run.autostart_failed_text`
  kèm nút “Mở Cài đặt” (trang SETTINGS); tắt lỗi chỉ ghi log. Rồi xóa `_first_run`. Mỗi lần
  `started` (cả máy cũ) ghi `first_run_done=True` qua `host.call(_mark_first_run_done)` khi còn
  False: chỉ ghi nhận giao diện đã chạy node được một lần, không quyết định việc hiện màn.
- **Chỗ hở chấp nhận được**: lần bấm đầu thất bại sau khi `Node.start` đã tạo danh tính (cổng bận,
  thư mục hỏng…) rồi người dùng thoát thay vì sửa và bấm lại → lần mở sau không còn màn lần chạy đầu
  (đã có `device.crt`). Tên khác gợi ý thì đã được lưu (cả khi lỗi là RECEIVE_DIR: tên đã lưu, danh
  tính đã tạo); thư mục không mở được thì không lưu (lần sau dùng thư mục mặc định); lựa chọn tự khởi
  động mất (đổi lại được trong Cài đặt).

**Thiết bị** (`MainWindow.devices`, `ui.radar.DeviceListModel`): `NodeHost.node_event` →
`devices.apply`; lúc `started` lấy ảnh chụp `Node.devices()` qua `NodeHost.call` rồi `devices.reset`.
Sự kiện và kết quả của host cũ bị bỏ; dựng host mới (“Thử lại”) thì `devices.clear()` trước. Danh sách
cuộc trò chuyện ở cột trái (`MainWindow.conversations`) và trang “Tìm máy mới” (`MainWindow.discover`,
`ui.discover.DiscoverPage`) dùng chung model đó. Trang “Tìm máy mới”: `pair_requested` →
`pair_device`, `manual_address_entered` → `pair_address`, `notice` của ghép đôi cũng hiện ở thanh
thông báo của trang; bấm máy đã ghép đôi → `MainWindow.open_conversation` (về HOME, chọn cuộc trò
chuyện của máy đó); lựa chọn dạng hiển thị đọc từ
`Node.settings.radar_view` lúc `started` (kết quả của host cũ, lúc đang thoát, hay về sau khi người
dùng đã bấm đổi dạng thì bỏ) và lưu bằng `Node.set_ui_preferences(radar_view=…)`, cả hai qua
`NodeHost.call`; lỗi → WARNING (tên loại lỗi), lựa chọn vẫn giữ trong RAM.

**Cài đặt** (spec D2): trang `ui.settings.SettingsPage` đăng ký ở đây (`window.add_page(SETTINGS)`,
nên ⚙ và phím Cài đặt chỉ có khi chạy qua `GuiApp`), model thiết bị truyền vào đúng một chỗ (`_device_model`);
`SettingsController` (`GuiApp.settings`) nhận host mới (`attach`), `started` (`on_started`), Thoát
(`close_all`) và `shutdown`. “Hủy ghép đôi…” của trang → hộp xác nhận của `PairingController` như ở
danh sách cuộc trò chuyện; “Tìm máy mới” → trang DISCOVER; hàng Thư mục nhận theo
`receive_dir_controller` (`state_changed` →
`page.set_receive_dir(thư mục, thư mục hỏng, đang đổi sang)`, “Mở” như chân “Lưu vào”, “Đổi…” →
`choose(cửa sổ)`, `failed` khi trang Cài đặt đang mở thì thêm câu lỗi ở thanh thông báo của trang);
`name_changed` → `MainWindow.set_device_name` và `NodeHost.set_node_name`; huy hiệu “Đang ẩn” của thẻ
máy này theo `Node.visible` đọc lúc `started` và `visibility_changed`. `history_cleared` (None: xóa
toàn bộ) của trang và của `PairingController` (theo `device_id`, khi hủy ghép đôi có xóa lịch sử) →
`TransfersController.view.invalidate_history` (gỡ lịch sử đang hiện, nạp lại luồng đang mở; spec B3
mục 9.14). “Mở Cài đặt” của gợi ý khi dán không phải file ở luồng chat
(`ChatView.clipboard_settings_requested(id)`) → mở trang SETTINGS, mục Thiết bị tin cậy, tiêu điểm vào
“Đồng bộ clipboard” của máy đó (`_open_clipboard_settings`). Ngôn ngữ, chế độ màu và màu
nhấn đã lưu (`settings.json`) được áp lúc khởi động (`_saved_settings`: `Settings.load` một lần,
chỉ đọc, lỗi gì cũng về `Settings()`: theo hệ điều hành, màu nhấn mặc định); màn “Bắt đầu” cũng dùng
chủ đề đọc lúc này. Cùng `Settings` đó được đưa cho `GuiApp(saved=...)` (nhớ trạng thái, bên dưới).

**Nhớ trạng thái cửa sổ** (`ui.placement`): `GuiApp` nhận `saved` (`Settings` đọc lúc khởi động; None =
mặc định). Dòng đầu `start()` gọi `placement.restore(window, saved.window)` khi cửa sổ còn ẩn, cả khi
`--background` (trước `tray.show()` và `start_node()`). `current_changed` của danh sách cuộc trò chuyện
(id khác None) cập nhật `_last_conversation`; `start_node` đặt `_restore_conversation` = máy đó trước
`devices.clear()`, rồi `_on_devices` của host hiện tại (chụp và xóa nó; kết quả của host cũ không đụng
tới) sau `devices.reset` chọn lại máy đó bằng `select_device` (không đổi trang, không đổi tiêu điểm; máy
không còn thì giữ hàng 0). `_save_ui_state` lưu qua `NodeHost.call` → `Node.set_ui_preferences` chỉ các
trường khác mốc (giá trị đọc lúc đầu, cập nhật khi lưu xong): `window` (`placement.capture`, None thì
không gửi), `last_conversation`, `tray_hint_shown=True` khi đã báo câu khay; không có gì đổi hay node
không chạy thì không gọi. Gọi ở: ẩn xuống khay, Thoát (ngay sau `_quitting = True`, trước khi ẩn cửa sổ
và `NodeHost.stop()`; `call` và `stop` cùng đi `call_soon_threadsafe` nên lần lưu chạy trước
`Node.close()`), `commitDataRequest` và dòng đầu `shutdown()`; gọi lặp không sao. `on_done` coi mọi kết
quả không phải `BaseException` là thành công (cả None, False) rồi cập nhật mốc; lỗi → WARNING (tên loại
lỗi), giữ mốc nên lần sau gửi lại; không bỏ kết quả khi đang thoát. `on_done` có thể không chạy khi
`exec()` đã trả về, nhưng việc ghi vẫn xảy ra vì `shutdown` `join` thread node. Lưu lúc tắt máy / đăng
xuất là best-effort: không chặn và không trì hoãn việc tắt máy.

**Gửi/nhận file**: `ui.transfers.TransfersController` (`GuiApp.transfers`) giữ luồng chat, hộp
hỏi nhận file và việc gửi; `GuiApp` chỉ báo host mới (`attach`), `started`, `NodeEvent` và
`TransferUpdate` của host hiện tại cho nó. Lời mời nhận file (spec B4 mục 3.6): “Đổi…” của hộp hỏi
và bong bóng (`change_receive_dir_requested`) → `receive_dir_controller.choose(cửa sổ khi đang hiện và
không thu nhỏ, không thì None)` (không lấy hộp hỏi làm cha: hộp `WA_DeleteOnClose` có thể bị xóa khi
hộp chọn còn mở); `always_accept_saved` khi đang ở trang Cài đặt → `settings.refresh()`.

**Thư mục nhận** (`ui.receive_dir.ReceiveDirController`, `GuiApp.receive_dir_controller`; spec B1b):
node chạy với thư mục nhận đã lưu (`ReceiveDirChoice.SAVED`). Host mới → `attach`; `started` →
`on_started` rồi `show_running(tên, thư mục nhận, thư mục đã lưu hỏng)`. `state_changed` → cửa sổ
(`set_receive_dir`, `set_receive_dir_pending`) và `TransfersController.set_receive_dir`,
`set_receive_dir_pending` (hộp hỏi, panel lời mời tắt “Nhận” khi đang đổi); đã ổn thì
`show_receive_dir_error(None)`. “Đổi…” ở
chân “Lưu vào” (`change_receive_dir_requested`) → `choose(cửa sổ)`. `failed` → thanh thông báo của
luồng chat (`ChatView`) và `TransfersController.show_receive_dir_error` (các hộp hỏi đang mở);
UNAVAILABLE và RESERVED kèm nút “Chọn thư mục khác”. Thư mục đã lưu hỏng lúc
`started`: node vẫn chạy (không màn lỗi), dải `unavailable_text` kèm nút “Chọn thư mục nhận”, và
cửa sổ không hiện (chạy nền) thì thêm bóng thoại khay `unavailable_tray_text`. App nhớ câu cuối nó
hiện ở dải (`_receive_dir_notice`); `state_changed` mà thư mục nhận đã ổn (có thư mục nhận, hết
hỏng, không đang đổi) và dải vẫn hiện đúng câu đó thì ẩn dải. Đang thoát thì không hiện dải, không
bóng thoại, bỏ `failed`. Thoát và `shutdown` gọi `close_all` (đóng hộp chọn).

**Chờ ghép đôi** (spec D3, mvp F3, mục 7.5): `_wire_wait_pairing` dựng `ui.wait_pairing.WaitPairingController`
(`GuiApp.wait_pairing`; đăng ký trang WAIT_PAIRING, nối nút “Chờ ghép đôi” của trang “Tìm máy mới”);
host mới → `attach`; địa chỉ đọc được ở `_on_addresses` cũng chuyển cho trang, mở trang thì đọc lại
ngay (`refresh_addresses_requested` → `_refresh_addresses`); `visibility_changed` của Cài đặt → câu
“đang ẩn”; `notice` của ghép đôi → thanh thông báo của trang khi trang mở. “Đang mở” và việc bật/tắt
`accept_pairing` qua `NodeHost.set_wait_pairing_open`: docstring của `ui.wait_pairing`.

**Ghép đôi** (`ui.pairing.PairingController`): ghép đôi máy mới và nhập IP chỉ ở trang “Tìm máy
mới” (trên); `conversations.unpair_requested` (menu “Hủy ghép đôi…”, nút của dải thông báo) → hộp xác
nhận hủy ghép đôi; `devices_changed` (đọc lại `devices()` sau ghép đôi / hủy ghép đôi) →
`devices.reset`. Mỗi host mới
gọi `set_host` (đóng mọi hộp của host cũ); Thoát gọi `close_all`.

**Ghép rồi gửi**: `TransfersController.pair_needed` → `pair_device`; `PairingController.job_done`
(việc ghép chủ động kết thúc mà không PAIRED, hay `pair_device` không bắt đầu được) và `paired`
→ `TransfersController.on_pairing_finished` (từ B2 giao diện không còn đường vào luồng này; gỡ ở
B2c). Nút “Ghép đôi lại” (`repair_requested`) → `pair_device`; không bắt đầu được vì không thấy máy
kia trong mạng (không bận, có host) thì `MainWindow.open_address_entry(repair_offline_text(…))`: mở
trang “Tìm máy mới”, câu ở thanh thông báo của trang, tiêu điểm ở ô “Nhập IP…”, không điền sẵn IP.

**Log ra file** (spec hackathon Q7, mục 9.10): `<config_dir>/logs/teleport.log`, xoay khi đầy
`LOG_MAX_BYTES`, giữ thêm `LOG_BACKUPS` bản cũ; mức WARNING như log ra stderr. Chỉ gắn **sau**
`SingleInstance.acquire` thành công (chỉ một tiến trình ghi và xoay file), gỡ và đóng khi `main` trả
về. Theo mvp N9: chỉ ghi loại lỗi và mã kết quả, không ghi nội dung file hay clipboard; file log
dùng `errorlog.RedactingFormatter` nên traceback không kèm nội dung lỗi. Cùng lúc gắn file log,
`errorlog.install_excepthooks` cài hook ghi ERROR mọi lỗi không bắt được (thread chính, slot Qt,
thread khác), gỡ khi `main` trả về; lỗi lan ra khỏi `main` được ghi trước khi gỡ. Không tạo được
thư mục hay file log thì chỉ ghi WARNING ra stderr (nếu có), app vẫn chạy.

**Một bản mỗi thư mục cấu hình** (`SingleInstance`): bản GUI giữ `<config_dir>/gui.lock` suốt đời
tiến trình (không giữ trước `node.lock` được: trên Windows hai fd cùng tiến trình chặn nhau). Mỗi lần
lấy được khóa, bản đó tạo một `<config_dir>/gui.key` **mới** (`GUI_KEY_BYTES` byte của `secrets`, ghi
bằng `write_atomic`, POSIX 0o600) rồi mới `QLocalServer.listen(server_name(config_dir, key))`: tên
server đổi mỗi lần chạy và chứa bí mật nằm trong thư mục cấu hình của chính người dùng, nên tiến trình
không đọc được thư mục đó không đoán trước được tên để chiếm chỗ. Tên vẫn liệt kê được (named pipe
trên Windows) sau khi bản thật đã mở instance đầu của pipe, với quyền truy cập chỉ của người dùng
(`UserAccessOption`). Trước `listen`, bản giữ khóa thử nối tới tên đó: nối được (có kẻ chiếm sẵn) thì
tạo khóa mới và thử lại, tối đa `_LISTEN_ATTEMPTS` lần; hết thì WARNING, xóa `gui.key` và không mở
server (vẫn chỉ một bản nhờ `gui.lock`). Nhờ giữ `gui.lock` nên được phép `removeServer` socket cũ (Unix).
`acquire(config_dir, wait, *, message=SHOW_COMMAND)` lặp tới `wait` giây: lấy được `gui.lock` (thử
trước) thì mở server; khóa bị giữ thì đọc `gui.key` (chưa có, không đọc được, sai độ dài → coi như
chưa nối được, thử lại), nối được server thì gửi `message` (lệnh `show`; `--send` thì lệnh `send`).
Lệnh chỉ coi là đã tới khi server **đóng** kết nối trong `IPC_ACK_TIMEOUT_MS` (server luôn đóng sau
khi quyết định, hạn đọc `IPC_READ_TIMEOUT_MS` ngắn hơn); không thì thử nối lại tới hết `wait`. Tới
rồi thì trả None (bản kia xử lý); hết hạn → TimeoutError (`main` báo “đang tắt hoặc chưa phản hồi”).
Bản khác đời (tên server tính khác, hay chưa có `gui.key`) thì không nối được, nên cũng ra hộp “chưa
phản hồi”. Trước khi gửi lệnh, trên Windows bên gửi gọi `AllowSetForegroundWindow(ASFW_ANY)` để bản
đang chạy được đưa cửa sổ lên trước (lỗi chỉ ghi DEBUG).
Server coi dữ liệu từ tiến trình khác là không tin cậy: mỗi kết nối một `ipc.IpcReader` (định
dạng, trần, luật đường dẫn ở docstring `ui.ipc`), bộ đệm đọc của socket `IPC_MAX_BYTES + 1`, hạn
`IPC_READ_TIMEOUT_MS` cho **cả lệnh** tính từ lúc nhận kết nối; kết nối đã đóng (hay lỗi) lúc nhận
hoặc trong lúc đọc thì quyết định ngay (dữ liệu còn trong bộ đệm vẫn được đọc), không giữ chỗ trọn
hạn. Có quyết định thì đóng kết nối trước rồi mới phát `show_requested` hay
`send_requested(tuple[Path, ...])`. Lệnh sai luật bị bỏ cả lệnh và chỉ ghi DEBUG mã lý do
(`ipc.DropReason`; hết hạn là `timeout`), không bao giờ ghi byte hay đường dẫn nhận được (mvp N9; lệnh
`send` chỉ ghi số file). Tối đa `IPC_MAX_CONNECTIONS` kết nối cùng lúc. `listen()` lỗi thì chỉ ghi
WARNING (vẫn chỉ một bản nhờ `gui.lock`).

**Gửi từ File Explorer** (đợt F, mục F5, mở rộng mvp F4; Gửi tới › ZCL Teleport chạy
`Teleport.exe --send <file>…`): `--send` rỗng thì như mở bình thường. Có đường dẫn thì `_run`, sau
`i18n.install` và **trước** `SingleInstance.acquire`, chạy `ipc.prepare_send(…, cwd=os.getcwd())` rồi
`ipc.encode_send`; sai → hộp lỗi `send_args_head` + `send_args_hint` (chữ thuần, đúng ngôn ngữ đã
lưu) và `EXIT_USAGE`, không lấy khóa, không nối bản đang chạy. Đã có bản đang chạy: gửi lệnh `send`
rồi thoát 0. Chưa: bản này chạy như thường (`--send` luôn hiện cửa sổ, kể cả khi có `--background`)
và gọi `GuiApp.open_send_picker` ngay sau `start()`. Phía bản đang chạy, `send_requested` →
`_on_send_requested`: như lệnh `show` (đưa cửa sổ lên; đang ERROR thì chạy lại node) rồi
`open_send_picker`; đang có hộp gửi hay yêu cầu chờ thì không đưa cửa sổ lên nữa (hộp tự đưa lên,
có giới hạn tần suất, `ui.send_picker`). Hộp và luật yêu cầu chờ ở `ui.send_picker` (`GuiApp.send_picker`):
`set_ready(True)` ở `_on_devices` của host hiện tại (sau `devices.reset`, cả khi đọc lỗi),
`set_ready(False)` ngay trước khi dựng `NodeHost` mới, `start_failed` → `discard_pending` +
`set_ready(False)`, Thoát và `shutdown` → `close_all`. Bấm Gửi (`send_confirmed`) → `_on_picker_send`:
đưa cửa sổ lên, `open_conversation(máy)`, rồi `TransfersController.request_send(máy, file)` (cùng
đường gửi của “Gửi file…” ở khay: kiểm chưa ghép đôi / bị chặn, bong bóng “Đang chuẩn bị…”, kiểm file
trên `DiskExecutor`); máy vừa bị hủy ghép đôi (`open_conversation` False) → câu
`send.not_paired_message` ở thanh thông báo của luồng chat, không gửi. “Tìm máy mới” của hộp rỗng →
trang DISCOVER như mục cùng tên ở khay.

**Địa chỉ máy này** (dòng “Địa chỉ: …” của cửa sổ chính): lúc `started` đọc ngay một lần
`(Node.local_addresses(), Node.port)` bằng `NodeHost.submit` (không chạm Node trên thread Qt), rồi
`address_timer` đọc lại mỗi `ADDRESS_REFRESH_MS` (đổi mạng, đổi Wi-Fi). Lần đọc trước chưa xong thì
lần hẹn sau bỏ qua; kết quả của host cũ hay về lúc đang thoát bị bỏ; lỗi → WARNING (tên loại lỗi),
giữ địa chỉ cũ. Timer dừng khi dựng host mới, `start_failed`, Thoát và `shutdown`.

**GC chỉ trên thread Qt** (`ui.gcguard.GcGuard`): ngay sau khi có `QApplication` (trừ `--selftest`),
`main` tắt GC tự động và thu gom định kỳ trên thread Qt, để đối tượng PySide trong vòng tham chiếu
không bị hủy ở thread node hay thread đĩa; khôi phục sau `shutdown()`.

**Thoát** (`GuiApp.request_quit(confirm=True)`, từ “Thoát” ở khay, phím Thoát, hay đóng cửa sổ khi
không có khay): còn lượt **gửi** chưa kết thúc (`TransfersController.active_sends()`) thì đưa cửa
sổ lên trước và mở hộp hỏi lại không chặn (`quit_box`, objectName `quitConfirmBox`, `open()`;
nút mặc định và Esc là “Không”; mờ dần khi hiện, `motion.fade_in_on_show`); đang mở rồi thì chỉ đưa
hộp lên trước. Chọn “Thoát” mới thoát.
Không hỏi khi `confirm=False` (Ctrl+C), khi chỉ có lượt nhận dở, hay khi phiên hệ điều hành đang
kết thúc (`commitDataRequest` tới trong `SESSION_END_GRACE_MS` vừa qua — còn chạy sau đó tức là
tắt máy bị hủy —, hay `isSavingSession()`): `commitDataRequest` còn đóng hộp
đang mở, và không bao giờ gọi `QSessionManager.cancel()` (không chặn tắt máy, đăng xuất).
Luồng thoát thật (`_quit_now`): dừng `address_timer`, đóng hộp hỏi lại, đóng server IPC
(`stop_listening`, `gui.lock` giữ tới `shutdown`), đóng các hộp hỏi và hộp chọn file
(`TransfersController.close_all`, `ReceiveDirController.close_all`), ẩn cửa sổ và khay,
`NodeHost.stop()` (không chặn), `stopped` → `quit()`; kèm `QTimer` dự phòng
`close_time_limit() + QUIT_GRACE` giây. Sau `exec()` (trong `finally`): `stop()` lần nữa (không
sao), đóng `SingleInstance`, `join(JOIN_TIMEOUT)`; thread node vẫn sống thì ghi log,
`logging.shutdown()`, `os._exit(1)`.

**Bóng thoại khay**: bấm vào bóng thoại (`Tray.message_clicked(folder)`): `shell.Reveal` (“Đã
nhận…”, gộp ở `ui.notify`) → `shell.show_in_folder(files, root, folder=…)`, Explorer chọn sẵn file vừa
nhận, dự phòng mở thư mục cha bằng seam cấp module `open_url` (mặc định `QDesktopServices.openUrl`, đọc
lúc gọi); `Path` → mở thư mục đó bằng `open_url`; None → đưa cửa sổ chính và mọi hộp đang hiện của
app lên trước. “Mở thư mục” ở chân “Lưu vào” của cửa sổ chính (`open_receive_dir_requested`) mở thư
mục nhận bằng `open_url`; mở không được (cả ở đây lẫn bóng thoại) thì chỉ ghi log, không hiện hộp
nào. Bóng thoại “có yêu cầu
ghép đôi” (qua `PairingController(window_visible=...)`) và “có file đang chờ” (qua
`TransfersController(app_active=...)`) chỉ hiện khi app không được dùng (`GuiApp._app_active()`:
không cửa sổ nào của app đang active).

**Khay** (`ui.tray.Tray`, mvp F9): `set_running(True)` lúc `started`, False khi dựng host mới,
`start_failed` và Thoát (kèm bỏ tạm dừng: tạm dừng nhận chỉ trong phiên). “Gửi file…” → máy chọn
trong menu con (danh sách từ `ConversationModel`, đọc lúc menu sắp hiện) → `bring_to_front`,
`open_conversation`, rồi `TransfersController.pick_and_send` (đường gửi của luồng chat); máy vừa mất
thì chỉ hiện cửa sổ. “Tạm dừng nhận” → `host.call` chạy `pause_receiving` trên thread node; mỗi yêu
cầu có số thứ tự `_pause_seq`: chỉ kết quả của yêu cầu mới nhất được áp lên khay và huy hiệu thẻ
máy này, kết quả cũ chỉ cập nhật `_paused_confirmed`; lỗi thì áp lại giá trị đã xác nhận và ghi
một WARNING. Bóng thoại “vẫn chạy ở khay” (`texts.still_running()`, đang tạm dừng nhận thì
`texts.still_running_paused()`) chỉ hiện lần đầu cửa sổ thu xuống khay trong suốt đời thư mục cấu
hình: đã báo (`Settings.tray_hint_shown`, hay đã báo trong phiên này) thì không báo lại, kể cả ở các
lần mở app sau.

**Clipboard** (mvp F8): `GuiApp` chạy GUI thật (không `make_options`) thì mỗi host mới
có một `ui.clipboard_qt.QtClipboardBackend` (dựng trên thread Qt, cha là `GuiApp`) qua
`NodeOptions.clipboard`; test truyền `clipboard_factory` để bật (mặc định khi có `make_options`: không
đồng bộ clipboard). Backend do factory dựng được dọn khi host của nó phát `stopped`
(`QtClipboardBackend.dispose`; QObject khác: `deleteLater`), nên chạy lại node (“Thử lại”) không để lại
backend cũ. `NodeHost.clipboard_event` của host hiện tại (bỏ khi đang thoát): `RECEIVED` /
`WRITE_FAILED` → `Tray.flash_clipboard` (tên máy qua `texts.peer_label`; khay tự qua `tray_safe`) và
`ChatView.show_clipboard`; `TOO_LARGE` → chỉ `Tray.flash_clipboard`; `SENT` không hiện gì. “Thử lại”
của note (`ChatView.retry_clipboard_requested`) → `host.submit(_retry_clipboard)`: đọc `node.clipboard`
trên thread node (không có → `NOTHING_TO_RETRY`), rồi `ChatView.finish_clipboard_retry` (`NOTHING_TO_RETRY`
→ câu “không còn để chép lại”; lỗi khác chỉ DEBUG và bật lại nút). Không bóng thoại.

Ctrl+C ở cửa sổ dòng lệnh (khi chạy `python -m teleport.ui`): handler SIGINT hẹn luồng Thoát không
hỏi lại (`request_quit(confirm=False)`) bằng `QTimer.singleShot(0, …)` (không gọi thẳng giữa
chừng một slot Qt); một `QTimer` rỗng 200 ms cho Python có dịp chạy handler trong lúc Qt giữ vòng lặp.

**`--selftest`** (cho CI và bản exe): dựng mọi thứ ở trên mà không hiện, không lấy khóa, không mở
mạng; thêm kiểm tài sản đóng gói: lỗi (mã 1) khi thiếu file font điểm nhấn hay Qt từ chối nó
(`fonts.last_error()` là `MISSING`/`REJECTED`; nạp được mà không thấy tên family thì vẫn qua, vì
nền `offscreen` khác nhau giữa các hệ điều hành), khi icon `checkmark_circle` vẽ ra rỗng và khi một
bản dịch có trong `i18n.available_languages()` (khác chuỗi nguồn) không nạp được. Selftest còn dựng
mục “Giao diện” (`ui.appearance.AppearanceSection`) và đổi chủ đề một vòng (tối rồi theo hệ điều
hành) bằng `theme.set_preference`, chạy khay một vòng (`_tray_ok`: các setter trạng thái, một
thông báo clipboard (dấu CLIPBOARD), mỗi `TrayBadge` vẽ ra pixmap 32 px không rỗng, menu con với một
máy giả, đủ bốn mục), dựng `OfferBook`, một `OfferPanel` và một hộp hỏi nhận file có `offerAlways`
(`OfferPrompts.preview`: dựng, không hiện; không quyết định), dựng một `SendPickerDialog` với hai
file giả và một máy giả (không hiện; Gửi chưa bật) và chạy một vòng `ipc.encode_send` →
`ipc.IpcReader`. `--selftest` bỏ qua `--send`. Khi
chạy từ bản đóng gói (`sys.frozen`) thì kiểm thêm `QFontInfo(font_for(SECTION)).styleName()` là
“Medium” và của TITLE là “Bold” (instance thật của font variable, không đậm giả).

**Danh tính trên Windows** (`APP_USER_MODEL_ID`): chạy từ mã nguồn (`python`/`pythonw`, không
`sys.frozen`), `main` gọi `SetCurrentProcessExplicitAppUserModelID` trước khi dựng `QApplication`;
không có thì Windows gộp cửa sổ và bóng thoại khay vào `python.exe` (icon Python ở taskbar, toast ghi
“Python”). Đặt rồi thì taskbar dùng icon cửa sổ (logo). Không lối tắt nào mang định danh này, nên
đầu toast sẽ hiện nguyên chuỗi định danh; vì vậy `_register_app_user_model_id` (sau khi giữ được
`gui.lock`) ghi `DisplayName` = `texts.APP_NAME` và `IconUri` = `aumid-icon.png` (logo 256 px trong thư mục
cấu hình, ghi nguyên tử khi nội dung khác) vào khóa `AUMID_REGISTRY_KEY` của HKCU, cách
Windows dùng cho app không đóng gói; không cần quyền admin, giá trị đã đúng thì không ghi lại. Bản exe
không đặt và không đăng ký: Windows nhận danh tính theo `Teleport.exe` (icon, FileDescription nhúng
trong exe; lối tắt của bộ cài trỏ đúng exe đó), nên đầu toast là FileDescription. Lỗi → DEBUG, app
vẫn chạy.

Khi `sys.stderr is None` (exe windowed) thì không in gì và không lỗi: argparse tự bỏ qua, log
không có handler ra stderr.
"""

from __future__ import annotations

import argparse
import contextlib
import functools
import logging.handlers
import os
import sys
import threading as threading
import time
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QFileOpenEvent
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu, QMessageBox, QWidget

from teleport import paths
from teleport.app import node as app_node
from teleport.app.clipboard import ClipboardBackend, LocalClipboardHistory
from teleport.app.devices import DeviceView
from teleport.app.firewall import FirewallIssue, check_firewall_status
from teleport.app.node import NodeEvent
from teleport.app.settings import Settings, WindowGeometry
from teleport.app.transfers import TransferUpdate
from teleport.ui import (
    app_actions as _actions,
)
from teleport.ui import (
    app_bubble as _bubble,
)
from teleport.ui import (
    app_clipboard as _clipboard,
)
from teleport.ui import errorlog, fonts, ipc, motion, placement, receive_dir, send, sounds, texts, widgets
from teleport.ui import i18n as i18n
from teleport.ui import theme as theme
from teleport.ui import tray as ui_tray
from teleport.ui.app_instance import (
    SingleInstance as SingleInstance,
)
from teleport.ui.app_instance import (
    _allow_foreground as _allow_foreground,
)
from teleport.ui.app_instance import (
    _current_dir as _current_dir,
)
from teleport.ui.app_instance import (
    _middle_cut as _middle_cut,
)
from teleport.ui.app_instance import (
    _name_taken as _name_taken,
)
from teleport.ui.app_instance import (
    _new_key as _new_key,
)
from teleport.ui.app_instance import (
    _pause as _pause,
)
from teleport.ui.app_instance import (
    _send_command as _send_command,
)
from teleport.ui.app_instance import (
    _send_show as _send_show,
)
from teleport.ui.app_instance import (
    read_key as read_key,
)
from teleport.ui.app_instance import (
    send_args_head as send_args_head,
)
from teleport.ui.app_instance import (
    send_args_hint as send_args_hint,
)
from teleport.ui.app_instance import (
    server_name as server_name,
)
from teleport.ui.app_selftest import (
    _FALLBACK_NAME as _FALLBACK_NAME,
)
from teleport.ui.app_selftest import (
    _LOG_FORMAT as _LOG_FORMAT,
)
from teleport.ui.app_selftest import (
    _assets_ok as _assets_ok,
)
from teleport.ui.app_selftest import (
    _attach_file_log as _attach_file_log,
)
from teleport.ui.app_selftest import (
    _default_options as _default_options,
)
from teleport.ui.app_selftest import (
    _detach_file_log as _detach_file_log,
)
from teleport.ui.app_selftest import (
    _first_run_autostart as _first_run_autostart,
)
from teleport.ui.app_selftest import (
    _install_sigint as _install_sigint,
)
from teleport.ui.app_selftest import (
    _mark_first_run_done as _mark_first_run_done,
)
from teleport.ui.app_selftest import (
    _NoIdentityYet as _NoIdentityYet,
)
from teleport.ui.app_selftest import (
    _offer_selftest as _offer_selftest,
)
from teleport.ui.app_selftest import (
    _peer_name_key as _peer_name_key,
)
from teleport.ui.app_selftest import (
    _push_clipboard as _push_clipboard,
)
from teleport.ui.app_selftest import (
    _qt_clipboard as _qt_clipboard,
)
from teleport.ui.app_selftest import (
    _register_app_user_model_id as _register_app_user_model_id,
)
from teleport.ui.app_selftest import (
    _retry_clipboard as _retry_clipboard,
)
from teleport.ui.app_selftest import (
    _saved_settings as _saved_settings,
)
from teleport.ui.app_selftest import (
    _selftest as _selftest,
)
from teleport.ui.app_selftest import (
    _send_chat_text as _send_chat_text,
)
from teleport.ui.app_selftest import (
    _send_picker_ok as _send_picker_ok,
)
from teleport.ui.app_selftest import (
    _set_app_user_model_id as _set_app_user_model_id,
)
from teleport.ui.app_selftest import (
    _set_receiving_paused as _set_receiving_paused,
)
from teleport.ui.app_selftest import (
    _setup_logging as _setup_logging,
)
from teleport.ui.app_selftest import (
    _suggested_receive_dir as _suggested_receive_dir,
)
from teleport.ui.app_selftest import (
    _tray_ok as _tray_ok,
)
from teleport.ui.app_selftest import (
    log_files as log_files,
)
from teleport.ui.app_selftest import (
    planned_device_name as planned_device_name,
)
from teleport.ui.app_selftest import (
    suggested_device_name as suggested_device_name,
)
from teleport.ui.bridge import NodeHost, NodeOptions, StartError, SubmitJob
from teleport.ui.clipboard_history import ClipboardHistoryDialog
from teleport.ui.clipboard_qt import QtClipboardBackend
from teleport.ui.firewall import open_firewall_guide
from teleport.ui.first_run import FirstRunChoice
from teleport.ui.floating_bubble import FloatingBubble
from teleport.ui.gcguard import GcGuard
from teleport.ui.main_window import MainWindow, Page, ViewState
from teleport.ui.pairing import PairingController as PairingController
from teleport.ui.pairing import repair_offline_text
from teleport.ui.radar import DeviceListModel
from teleport.ui.receive_dir import ChangeError, ReceiveDirController
from teleport.ui.send_picker import SendPickerController
from teleport.ui.settings import SettingsController, SettingsPage
from teleport.ui.transfers import TransfersController
from teleport.ui.tray import Tray, make_icon
from teleport.ui.wait_pairing import WaitPairingController
from teleport.ui.web_guest_page import WebGuestPage

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2

# AppUserModelID khi chạy từ mã nguồn trên Windows (docstring module). Giữ cố định: đổi là ghim taskbar và
# cài đặt thông báo của Windows cho bản chạy từ nguồn mất theo.
APP_USER_MODEL_ID = "NhaCongDong.Teleport"
AUMID_REGISTRY_KEY = rf"Software\Classes\AppUserModelId\{APP_USER_MODEL_ID}"  # trong HKCU
AUMID_ICON_FILE = "aumid-icon.png"
AUMID_ICON_SIZE = 256

GUI_LOCK_FILE = "gui.lock"
GUI_KEY_FILE = "gui.key"  # bí mật trong tên server IPC (docstring module)
GUI_KEY_BYTES = 32
SHOW_COMMAND = ipc.SHOW_COMMAND
IPC_MAX_BYTES = ipc.MAX_BYTES  # trần cả lệnh (định dạng ở `ui.ipc`)
IPC_READ_TIMEOUT_MS = 1000  # hạn đọc cả lệnh, tính từ lúc nhận kết nối
IPC_ACK_TIMEOUT_MS = 2500  # client chờ server đóng kết nối (lệnh đã tới); > IPC_READ_TIMEOUT_MS
IPC_MAX_CONNECTIONS = 4
SEND_PATH_HINT_MAX = 120  # ký tự tối đa của đường dẫn trong câu lỗi `--send` (cắt giữa)
JOIN_TIMEOUT = 5.0  # giây chờ thread node sau `exec()`
QUIT_GRACE = 5.0  # giây cộng thêm `close_time_limit()` cho QTimer dự phòng lúc thoát
LOG_DIR = "logs"
LOG_FILE = "teleport.log"
LOG_MAX_BYTES = 1024 * 1024  # một file log tối đa 1 MiB
LOG_BACKUPS = 1  # giữ thêm một bản cũ: tối đa 2 file
ADDRESS_REFRESH_MS = 10_000  # chu kỳ đọc lại địa chỉ máy này (đọc lúc hẹn, test chỉnh được)
FIREWALL_RECHECK_INTERVAL = 60.0  # giây tối thiểu giữa hai lần kiểm tra tường lửa khi mạng không đổi
# Sau `commitDataRequest` không hỏi lại khi Thoát trong từng này ms. Phiên kết thúc thật thì tiến trình
# đã bị đóng trước đó; còn chạy tức là tắt máy bị hủy (app khác chặn), nên hỏi lại như thường.
SESSION_END_GRACE_MS = 30_000

# Seam: mở URL (thư mục nhận) bằng ứng dụng mặc định của hệ điều hành; đọc lúc gọi.
open_url: Callable[[QUrl], object] = QDesktopServices.openUrl
check_firewall_status_fn: Callable[[], FirewallIssue] = check_firewall_status
open_firewall_guide_fn: Callable[[QWidget | None], object] = open_firewall_guide
_monotonic: Callable[[], float] = time.monotonic

_CONNECT_TIMEOUT_MS = 200
_LISTEN_ATTEMPTS = 3  # số khóa mới thử khi tên server đã bị chiếm (docstring module)
_ACQUIRE_RETRY_MS = 100
_SIGNAL_POLL_MS = 200
_ASFW_ANY = -1  # `AllowSetForegroundWindow(ASFW_ANY)`: (DWORD)-1

log = logging.getLogger(__name__)


def quit_confirm_title() -> str:
    """Tiêu đề hộp hỏi lại khi Thoát còn lượt gửi dở."""
    return QCoreApplication.translate("GuiApp", "Thoát Teleport?")


def quit_confirm_text(names: Sequence[str]) -> str:
    """Câu hỏi lại khi Thoát còn lượt gửi dở; `names` đã qua `texts.peer_label`, không rỗng."""
    t = QCoreApplication.translate
    if len(names) == 1:
        return texts.fill(
            t("GuiApp", "Đang gửi file tới {name}. Thoát bây giờ sẽ hủy lượt gửi."), name=names[0]
        )
    return t("GuiApp", "Đang gửi file tới %n máy. Thoát bây giờ sẽ hủy các lượt gửi.", None, len(names))


def quit_cancel_text() -> str:
    """Nút “Không” của hộp hỏi lại khi Thoát (nút mặc định, Esc)."""
    return QCoreApplication.translate("GuiApp", "Không")


async def _read_addresses(node: app_node.Node) -> tuple[tuple[str, ...], int | None]:
    """Chạy trên loop của node: địa chỉ IPv4 của máy này và cổng đang lắng nghe."""
    return (await node.local_addresses(), node.port)


class GuiApp(QObject):
    """Cửa sổ, khay, gửi/nhận file (`transfers`) và node của một tiến trình `teleport-gui`.

    `make_options` (test) dựng `NodeOptions` cho mỗi lần chạy node; mặc định: thư mục nhận đã lưu
    (`ReceiveDirChoice.SAVED`; chưa lưu thì `paths.default_receive_dir()`), mọi địa chỉ, mDNS quảng bá.
    Ở lần chạy đầu (`_first_run`), `start_node` thêm `name`, `save_args=True` và thư mục người dùng
    chọn; `make_options` trả `Path` tường minh mà người dùng không đổi thư mục thì đường dẫn đó cũng
    được lưu (vì `save_args`).
    """

    def __init__(
        self,
        app: QApplication,
        config_dir: Path,
        instance: SingleInstance | None = None,
        *,
        background: bool = False,
        make_options: Callable[[Path], NodeOptions] | None = None,
        saved: Settings | None = None,
        clipboard_factory: Callable[[QObject], ClipboardBackend | None] | None = None,
    ) -> None:
        import teleport.ui.app as _app

        super().__init__()
        saved = Settings() if saved is None else saved
        self._app = app
        self._config_dir = config_dir
        self._instance = instance
        self._background = background
        self._make_options = make_options or _default_options
        if clipboard_factory is None and make_options is None:
            clipboard_factory = _qt_clipboard  # GUI thật: đồng bộ clipboard (docstring module)
        self._clipboard_factory = clipboard_factory
        self._quitting = False
        # Nhớ trạng thái cửa sổ (docstring module): hình học đã lưu, câu khay đã báo, cuộc trò chuyện
        # gần nhất; `_mark_*` là giá trị đã có trong `settings.json` (chỉ gửi trường khác mốc).
        self._saved_window = saved.window
        self._told_tray = saved.tray_hint_shown
        self._last_conversation = saved.last_conversation
        self._restore_conversation: str | None = None  # máy cần chọn lại ở ảnh chụp `devices()` tới
        self._mark_window: WindowGeometry | None = saved.window
        self._mark_conversation: str | None = saved.last_conversation
        self._mark_tray_hint = saved.tray_hint_shown
        self._floating_bubble_enabled = bool(getattr(saved, "floating_bubble", False))
        self._floating_bubble_always_visible = False
        self._floating_bubble_pos: tuple[int, int] | None = getattr(saved, "floating_bubble_pos", None)
        self._floating_bubble_device: str | None = getattr(saved, "floating_bubble_device", None)
        self._devices_ready = False
        # Lựa chọn ở màn lần chạy đầu, giữ tới `started` (“Thử lại” dùng lại); None: chưa bấm “Bắt đầu”.
        self._first_run: FirstRunChoice | None = None
        self._session_ending = False  # hệ điều hành đang tắt máy / đăng xuất (`commitDataRequest`)
        self._quit_box: QMessageBox | None = None
        self._clear_device_history_box: QMessageBox | None = None
        self._receipt_dialog: QFileDialog | None = None
        self._temp_clip_files: list[Path] = []
        self.clipboard_history = LocalClipboardHistory()
        self._clipboard_history_dialog: ClipboardHistoryDialog | None = None
        self._multi_menu: QMenu | None = None
        self._multi_dialog: QFileDialog | None = None
        self._address_job: SubmitJob | None = None
        self._receive_dir_notice: texts.Text | None = None  # câu cuối app hiện ở dải về thư mục nhận
        self._firewall_notice: texts.Text | None = None
        self._firewall_issue: FirewallIssue | None = None
        self._firewall_dismissed = False
        self._firewall_checking = False
        self._firewall_checked_at = 0.0
        self._last_net_signature: tuple[tuple[str, ...], int | None] | None = None
        self._settings_dir_notice: str | None = None  # câu lỗi thư mục nhận đang ở trang Cài đặt
        self._view_chosen = False  # người dùng đã bấm đổi dạng hiển thị kể từ lần `started` gần nhất
        self.host: NodeHost | None = None
        self._old_hosts: list[NodeHost] = []
        self.window = MainWindow()
        self.window.installEventFilter(self)
        self.tray = Tray(self)
        self.floating_bubble = FloatingBubble()
        self.tray.set_floating_bubble(self._floating_bubble_enabled)
        self.transfers = TransfersController(
            self.window, self.tray, self, app_active=lambda: self._app_active()
        )
        self.transfers.progress_changed.connect(self.floating_bubble.set_progress)
        self.receive_dir_controller = ReceiveDirController(self)
        self.pairing = _app.PairingController(
            self,
            notify=lambda _title, text: self.tray.show_message(text),
            window_visible=lambda: self._app_active(),
            message_parent=lambda: self.window,
            device_lookup=lambda device_id: self.window.devices.device(device_id),
        )
        # Tạm dừng nhận (spec D4 mục 4.3, 14.10): số thứ tự yêu cầu gần nhất và giá trị node đã xác nhận.
        self._pause_seq = 0
        self._paused_confirmed = False
        self._quit_timer = QTimer(self)  # dự phòng: `quit()` dù node chưa báo `stopped`
        self._quit_timer.setSingleShot(True)
        self._quit_timer.timeout.connect(self._app.quit)
        self._session_timer = QTimer(self)  # tắt `_session_ending` sau `SESSION_END_GRACE_MS`
        self._session_timer.setSingleShot(True)
        self._session_timer.timeout.connect(self._end_session_grace)
        self.address_timer = QTimer(self)  # đọc lại địa chỉ máy này mỗi `ADDRESS_REFRESH_MS`
        self.address_timer.timeout.connect(self._refresh_addresses)
        self._file_open_paths: list[Path] = []
        self._file_open_timer = QTimer(self)
        self._file_open_timer.setSingleShot(True)
        self._file_open_timer.setInterval(150)
        self._file_open_timer.timeout.connect(self._flush_file_open_paths)
        self._app.installEventFilter(self)

        self.window.retry_requested.connect(self._on_retry)
        self.window.start_requested.connect(self._on_start_requested)
        self.window.quit_requested.connect(self.request_quit)
        self.window.hidden_to_tray.connect(self._on_hidden_to_tray)
        self.window.open_receive_dir_requested.connect(self._on_open_receive_dir)
        self.window.change_receive_dir_requested.connect(self._choose_receive_dir)
        self.window.change_first_run_dir_requested.connect(self._choose_first_run_dir)
        self.window.web_guest_requested.connect(self._open_web_guest)
        self.window.quick_pair_requested.connect(self._on_quick_pair_requested)
        self.window.empty_drop_files_requested.connect(self._on_empty_drop_files)
        self.window.onboarding_dismissed_requested.connect(self._on_onboarding_dismissed)
        self.window.set_onboarding_dismissed(bool(getattr(saved, "onboarding_dismissed", False)))
        self.window.set_machine_status_menu_enabled(True)
        self.window.machine_pause_toggled.connect(self._on_pause_toggled)
        self.window.machine_hidden_toggled.connect(self._on_machine_hidden_toggled)
        self.window.clipboard_history_requested.connect(self._open_clipboard_history)
        self.receive_dir_controller.state_changed.connect(self._on_receive_dir_state)
        self.receive_dir_controller.failed.connect(self._on_receive_dir_failed)
        self.receive_dir_controller.initial_selected.connect(self._on_first_run_dir_selected)
        self.tray.open_requested.connect(self.window.bring_to_front)
        self.tray.quit_requested.connect(self.request_quit)
        self.tray.message_clicked.connect(self._on_message_clicked)
        self.tray.set_send_targets_provider(self._send_targets)
        self.tray.send_to_requested.connect(self._on_tray_send)
        self.tray.discover_requested.connect(self._on_tray_discover)
        self.tray.pause_toggled.connect(self._on_pause_toggled)
        self.tray.quick_receive_toggled.connect(self._on_quick_receive_toggled)
        self.tray.web_guest_requested.connect(self._open_web_guest)
        self.tray.open_receive_dir_requested.connect(self._on_tray_open_receive_dir)
        self.tray.floating_bubble_toggled.connect(self._on_floating_bubble_toggled)
        self.floating_bubble.files_dropped.connect(self._on_bubble_files_dropped)
        self.floating_bubble.open_requested.connect(self._on_bubble_open_requested)
        self.floating_bubble.hide_requested.connect(self._on_floating_bubble_hide_requested)
        self.floating_bubble.position_changed.connect(self._on_bubble_position_changed)
        self.floating_bubble.switch_device_requested.connect(self._on_bubble_switch_device)
        self.floating_bubble.pause_receiving_toggled.connect(self._on_pause_toggled)
        self.floating_bubble.always_visible_toggled.connect(self._on_bubble_always_visible_toggled)
        self.floating_bubble.set_targets_provider(self._bubble_targets)
        self.window.devices.dataChanged.connect(self._sync_floating_bubble_device)
        self.window.devices.modelReset.connect(self._sync_floating_bubble_device)
        self.window.devices.rowsInserted.connect(self._sync_floating_bubble_device)
        self.window.devices.rowsRemoved.connect(self._sync_floating_bubble_device)
        self.transfers.view.change_receive_dir_requested.connect(self._choose_receive_dir)
        self.transfers.view.retry_clipboard_requested.connect(self._on_clipboard_retry)
        self.transfers.view.push_clipboard_requested.connect(self._on_push_clipboard)
        self.transfers.view.clipboard_picker_requested.connect(self._open_clipboard_history)
        self.transfers.view.send_text_requested.connect(self._on_send_chat_text)
        self.transfers.view.retry_text_requested.connect(self._on_retry_chat_text)
        self.transfers.view.delete_text_requested.connect(self._on_delete_chat_text)
        self.transfers.view.delete_transfer_requested.connect(self._on_delete_transfer)
        self.transfers.view.delete_transfer_item_requested.connect(self._on_delete_transfer_item)
        self.transfers.view.clipboard_settings_requested.connect(self._open_clipboard_settings)
        self.transfers.view.notice_dismissed.connect(self._on_chat_notice_dismissed)
        self.transfers.view.set_quick_actions_available(True)
        # Ẩn nút “Xuất biên lai…” trên từng bong bóng mặc định; gom biên lai trong Cài đặt ▸ Nâng cao.
        self.transfers.view.set_receipt_export_available(False)
        self.transfers.view.header_clipboard_toggled.connect(self._on_header_clipboard_toggled)
        self.transfers.view.header_auto_accept_toggled.connect(self._on_header_auto_accept_toggled)
        self.transfers.view.header_connect_ip_requested.connect(self._on_header_connect_ip)
        self.transfers.view.header_retry_connect_requested.connect(self._on_header_retry_connect)
        self.transfers.view.header_send_clipboard_image_requested.connect(self._on_send_clipboard_image)
        self.transfers.view.header_device_settings_requested.connect(self._open_device_settings)
        self.transfers.view.header_clear_history_requested.connect(self._on_header_clear_history)
        self.transfers.view.header_floating_bubble_toggled.connect(self._on_header_floating_bubble_toggled)
        self.transfers.view.header_receive_dir_changed.connect(self._on_header_receive_dir_changed)
        self.transfers.view.set_floating_bubble_device(
            self._floating_bubble_device if self._floating_bubble_enabled else None
        )
        self.transfers.view.unpair_requested.connect(self._on_unpair_requested)
        self.transfers.view.export_receipt_requested.connect(self._on_export_receipt)
        app.commitDataRequest.connect(self._on_commit_data)
        self.window.conversations.unpair_requested.connect(self._on_unpair_requested)
        self.window.conversations.pin_toggled.connect(self._on_device_pin_toggled)
        self.window.conversations.nickname_requested.connect(self._on_device_nickname_requested)
        self.window.conversations.current_changed.connect(self._on_conversation_changed)
        self.pairing.devices_changed.connect(self._on_devices_changed)
        self.transfers.pair_needed.connect(self._on_pair_needed)
        self.transfers.repair_requested.connect(self._on_repair_requested)
        self.transfers.change_receive_dir_requested.connect(self._choose_receive_dir_for_offer)
        self.transfers.always_accept_saved.connect(self._on_always_accept_saved)
        self.pairing.job_done.connect(self._on_pair_job_done)
        self.pairing.paired.connect(self._on_paired)
        self.pairing.notice.connect(self.transfers.view.show_notice)
        settings_page = SettingsPage(self._device_model(), self.window.pages)
        self._settings_page = settings_page
        self.window.add_page(Page.SETTINGS, settings_page)
        settings_page.header.back_requested.connect(self.window.go_back)
        self.settings = SettingsController(
            settings_page,
            config_dir,
            self,
            message_parent=lambda: self.window,
            open_url=lambda url: _app.open_url(url),
            log_files=lambda: log_files(self._config_dir),
        )
        settings_page.unpair_requested.connect(self._on_unpair_requested)
        settings_page.discover_requested.connect(lambda: self.window.open_page(Page.DISCOVER))
        settings_page.open_receive_dir_requested.connect(self._on_open_receive_dir)
        settings_page.change_receive_dir_requested.connect(self._choose_receive_dir)
        settings_page.open_pending_chat_requested.connect(self._on_open_device)
        settings_page.set_change_available(True)
        self.settings.name_changed.connect(self._on_name_changed)
        self.settings.visibility_changed.connect(self._on_visibility_changed)
        self.settings.history_cleared.connect(self.transfers.clear_history_view)
        self.settings.device_settings_changed.connect(self._on_device_settings_synced)
        self.pairing.history_cleared.connect(self.transfers.clear_history_view)
        discover = self.window.discover
        discover.pair_requested.connect(self.pairing.pair_device)
        discover.manual_address_entered.connect(self.pairing.pair_address)
        discover.open_device_requested.connect(self._on_open_device)
        discover.send_files_requested.connect(self._on_discover_drop_files)
        discover.rescan_requested.connect(self._on_discover_rescan)
        discover.view_preference_changed.connect(self._on_view_preference)
        discover.direct_link_requested.connect(self._open_direct_link_dialog)
        self._direct_link_dialog: Any = None
        self.pairing.notice.connect(discover.show_notice)
        self._wire_wait_pairing()
        self.web_guest_page = WebGuestPage(self.window.pages)
        self.window.add_page(Page.WEB_GUEST, self.web_guest_page)
        self.web_guest_page.header.back_requested.connect(self.window.go_back)
        self.web_guest_page.clipboard_picker_requested.connect(self._open_clipboard_history)
        self.send_picker = SendPickerController(self.window, self)
        self.send_picker.send_confirmed.connect(self._on_picker_send)
        self.send_picker.send_many_confirmed.connect(self._on_picker_send_many)
        self.send_picker.discover_requested.connect(self._on_tray_discover)
        self.send_picker.web_guest_requested.connect(self._on_picker_web_guest)
        self.transfers.view.send_multi_requested.connect(self._open_multi_send_menu)
        self.window.conversations.send_multi_requested.connect(self._open_multi_send_menu)
        if instance is not None:
            instance.show_requested.connect(self._on_show_requested)
            instance.send_requested.connect(self._on_send_requested)

    @property
    def quitting(self) -> bool:
        return self._quitting

    def _wire_wait_pairing(self) -> None:
        """Trang “Chờ ghép đôi” (spec D3; docstring module, “Chờ ghép đôi”)."""
        self.wait_pairing = WaitPairingController(self.window, self, quitting=lambda: self._quitting)
        self.settings.visibility_changed.connect(self.wait_pairing.set_visible)
        self.pairing.notice.connect(self.wait_pairing.show_notice)
        self.wait_pairing.refresh_addresses_requested.connect(self._refresh_addresses)

    def _open_direct_link_dialog(self) -> None:
        """Mở hộp thoại kết nối trực tiếp không cần Wi-Fi chung và xem trạng thái cáp USB."""
        host = self.host
        if host is None:
            return
        import shiboken6

        from teleport.ui.direct_link_dialog import DirectLinkDialog

        dlg = self._direct_link_dialog
        if dlg is None or not shiboken6.isValid(dlg):
            dlg = DirectLinkDialog(host, self.window)
            self._direct_link_dialog = dlg
        else:
            dlg.refresh_usb_status()
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _device_model(self) -> DeviceListModel:
        """Model thiết bị dùng chung cho trang Cài đặt (một chỗ duy nhất; B2 đổi nguồn ở đây)."""
        return self.window.devices

    @property
    def quit_box(self) -> QMessageBox | None:
        """Hộp hỏi lại khi Thoát còn lượt gửi dở, khi đang mở (objectName `quitConfirmBox`)."""
        return self._quit_box

    def start(self) -> None:
        """Hiện khay, chạy node (hoặc hiện màn lần chạy đầu), hiện cửa sổ trừ khi `--background`, có
        khay và node đang khởi động. Hình học đã lưu được áp trước tiên, khi cửa sổ còn ẩn."""
        placement.restore(self.window, self._saved_window)
        self.tray.show()
        self.start_node()
        if (
            not self._background
            or not Tray.is_available()
            or self.window.view_state is not ViewState.STARTING
        ):
            self.window.bring_to_front()
        self._sync_floating_bubble_visibility()

    def start_node(self) -> None:
        """Dựng một `NodeHost` mới (lần đầu, “Bắt đầu” và “Thử lại”).

        Chưa có `device.crt` và người dùng chưa bấm “Bắt đầu” → màn lần chạy đầu, không chạy node.
        Có `_first_run` thì node chạy với lựa chọn đó (docstring module, “Lần chạy đầu”).
        """
        if self._quitting:
            return
        if self.host is not None:
            if self.host.running or self.window.view_state is ViewState.STARTING:
                return  # node đang chạy hay đang khởi động
            self._old_hosts.append(self.host)  # đã lỗi; thread có thể chưa xong, `shutdown` chờ
            self.host = None
        choice = self._first_run
        if choice is None and not self._setup_done():
            self._show_first_run()
            return
        self._stop_addresses()
        self._devices_ready = False
        self._restore_conversation = self._last_conversation
        self.window.devices.clear()
        options = self._make_options(self._config_dir)
        if choice is not None:
            options = replace(
                options,
                name=choice.name,
                save_args=True,
                receive_dir=choice.receive_dir if choice.receive_dir_chosen else options.receive_dir,
            )
        backend: ClipboardBackend | None = None
        if options.clipboard is None and self._clipboard_factory is not None:
            backend = self._clipboard_factory(self)
            options = replace(options, clipboard=backend)
        self._settings_page.set_clipboard_background_limited(
            bool(getattr(options.clipboard, "background_limited", False))
        )
        self.send_picker.set_ready(False)  # node mới: hộp gửi chờ ảnh chụp `devices()` của nó
        host = NodeHost(options, self)
        if isinstance(backend, QtClipboardBackend):  # backend riêng của host này: dọn khi host dừng
            host.stopped.connect(backend.dispose)
        elif isinstance(backend, QObject):
            host.stopped.connect(backend.deleteLater)
        host.started.connect(functools.partial(self._on_started, host))
        host.start_failed.connect(functools.partial(self._on_start_failed, host))
        host.transfer_event.connect(functools.partial(self._on_transfer, host))
        host.node_event.connect(functools.partial(self._on_node_event, host))
        host.clipboard_event.connect(functools.partial(self._on_clipboard_event, host))
        host.watch_event.connect(functools.partial(self._on_watch_event, host))
        host.quick_receive_changed.connect(functools.partial(self._on_quick_receive_changed, host))
        self.host = host
        self._receive_dir_notice = None
        self._settings_dir_notice = None
        self.receive_dir_controller.attach(host)
        self.transfers.attach(host)
        self.pairing.set_host(host)
        self.settings.attach(host)
        self.wait_pairing.attach(host)
        self.web_guest_page.attach_host(host)
        self.window.set_machine_hidden(False)
        self._reset_pause()
        self.window.show_starting()
        host.start()

    def request_quit(self, confirm: bool = True) -> None:
        """Thoát; còn lượt gửi dở và `confirm` thì hỏi lại trước bằng hộp không chặn.

        Không hỏi khi phiên hệ điều hành đang kết thúc (tắt máy, đăng xuất). Đang thoát → bỏ qua.
        """
        if self._quitting:
            return
        if confirm and not self._session_is_ending():
            names = self.transfers.active_sends()
            if names:
                self._confirm_quit(names)
                return
        self._quit_now()

    def _quit_now(self) -> None:
        """Luồng Thoát: dừng node không chặn, `quit()` khi node dừng xong hoặc khi hết hạn dự phòng."""
        import teleport.ui.app as _app

        if self._quitting:
            return
        self._quitting = True
        self._save_ui_state()  # trước khi ẩn cửa sổ và trước `host.stop()` (FIFO trên loop của node)
        self._stop_addresses()
        self._reset_pause()
        self._close_quit_box()
        if self._instance is not None:
            self._instance.stop_listening()  # bản mở sau không “show” vào app đang tắt
        self.transfers.close_all()
        self.receive_dir_controller.close_all()
        self.pairing.close_all()
        self.settings.close_all()
        self.send_picker.close_all()
        self.web_guest_page.stop_session()
        self.web_guest_page.close_dialogs()
        if self._direct_link_dialog is not None:
            import shiboken6

            if shiboken6.isValid(self._direct_link_dialog):
                self._direct_link_dialog.close()
            self._direct_link_dialog = None
        self._close_multi_send()
        if self._clipboard_history_dialog is not None:
            self._clipboard_history_dialog.close()
            self._clipboard_history_dialog.deleteLater()
            self._clipboard_history_dialog = None
        self.clipboard_history.clear()
        self._cleanup_ui_wave1()
        self.floating_bubble.dispose()
        self.window.hide()
        self.tray.hide()
        self._quit_timer.start(int((app_node.close_time_limit() + _app.QUIT_GRACE) * 1000))
        hosts = self._live_hosts()
        if not hosts:
            QTimer.singleShot(0, self._app.quit)
            return
        for host in hosts:
            host.stopped.connect(self._quit_when_stopped)
            host.stop()

    def shutdown(self) -> None:
        """Sau `exec()`: dừng node, đóng `SingleInstance`, chờ thread node có hạn; kẹt → `os._exit(1)`."""
        import teleport.ui.app as _app

        self._save_ui_state()  # trước `host.stop()`
        self._quit_timer.stop()
        self._stop_addresses()
        self._close_quit_box()
        # Dừng phiên Web Guest và hộp thoại kết nối trực tiếp TRƯỚC `host.stop()`
        # để lệnh đóng socket/Wi-Fi tạm chạy FIFO trên vòng lặp node trước khi dừng.
        self.web_guest_page.stop_session()
        self.web_guest_page.close_dialogs()
        self.web_guest_page.shutdown_thumbnails()
        if self._direct_link_dialog is not None:
            import shiboken6

            if shiboken6.isValid(self._direct_link_dialog):
                self._direct_link_dialog.close()
            self._direct_link_dialog = None
        hosts = [h for h in (self.host, *self._old_hosts) if h is not None]
        for host in hosts:
            host.stop()
        self.transfers.close_all()
        self.receive_dir_controller.close_all()
        self.pairing.close_all()
        self.settings.shutdown()
        self.send_picker.close_all()
        self._close_multi_send()
        if self._clipboard_history_dialog is not None:
            self._clipboard_history_dialog.close()
            self._clipboard_history_dialog.deleteLater()
            self._clipboard_history_dialog = None
        self.clipboard_history.clear()
        self._cleanup_ui_wave1()
        self.window.removeEventFilter(self)
        self._app.removeEventFilter(self)
        self._file_open_timer.stop()
        self.floating_bubble.dispose()
        self.floating_bubble.deleteLater()
        self.transfers.view.shutdown_thumbnails()
        if self._instance is not None:
            self._instance.stop_listening()
        deadline = time.monotonic() + _app.JOIN_TIMEOUT
        stuck = [h for h in hosts if not h.join(max(0.0, deadline - time.monotonic()))]
        # Nhả `gui.lock` chỉ sau khi thread node đã nhả `node.lock`: bản mở ngay sau đó không gặp M2
        # vì chính bản đang tắt này. Thread kẹt thì `os._exit` nhả cả hai khóa.
        if self._instance is not None:
            self._instance.close()
        self.tray.dispose()
        sounds.shutdown()
        if stuck:
            log.error("thread node không dừng sau %.0f s, thoát cứng", _app.JOIN_TIMEOUT)
            logging.shutdown()
            os._exit(_app.EXIT_ERROR)

    def _session_is_ending(self) -> bool:
        return self._session_ending or self._app.isSavingSession()

    def _confirm_quit(self, names: list[str]) -> None:
        """Mở hộp hỏi lại (không chặn); đang mở rồi thì chỉ đưa nó lên trước."""
        self.window.bring_to_front()
        box = self._quit_box
        if box is not None:
            box.raise_()
            box.activateWindow()
            return
        title = quit_confirm_title()
        box = QMessageBox(self.window)
        motion.fade_in_on_show(box)
        box.setObjectName("quitConfirmBox")
        box.setWindowTitle(title)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(quit_confirm_text(names))
        box.setAccessibleName(title)
        quit_button = box.addButton(texts.menu_quit(), QMessageBox.ButtonRole.DestructiveRole)
        no_button = box.addButton(quit_cancel_text(), QMessageBox.ButtonRole.RejectRole)
        widgets.style_confirm_box(box, self.window, action_button=quit_button, danger=True)
        box.setDefaultButton(no_button)
        box.setEscapeButton(no_button)
        box.finished.connect(functools.partial(self._on_quit_box_finished, box))
        self._quit_box = box
        box.open()

    def _on_quit_box_finished(self, box: QMessageBox, _result: int) -> None:
        """Hộp hỏi lại đóng: chỉ khi người dùng chọn “Thoát” trên hộp đang hiện mới thoát."""
        current = self._quit_box is box
        if current:
            self._quit_box = None
        clicked = box.clickedButton()
        box.deleteLater()
        if (
            current
            and clicked is not None
            and box.buttonRole(clicked) == QMessageBox.ButtonRole.DestructiveRole
        ):
            self._quit_now()

    def _close_quit_box(self) -> None:
        box, self._quit_box = self._quit_box, None
        if box is not None:
            box.close()
            box.deleteLater()

    def _on_commit_data(self, _manager: object = None) -> None:
        """Hệ điều hành sắp tắt máy / đăng xuất: không hỏi lại nữa, đóng hộp đang mở.

        Không bao giờ gọi `QSessionManager.cancel()`: Teleport không chặn tắt máy.
        """
        import teleport.ui.app as _app

        self._session_ending = True
        self._close_quit_box()
        self._save_ui_state()  # best-effort, không chờ
        self._session_timer.start(_app.SESSION_END_GRACE_MS)  # tới lần nữa thì tính lại từ đầu

    def _end_session_grace(self) -> None:
        self._session_ending = False

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        etype = event.type()
        if etype == QEvent.Type.FileOpen and watched is getattr(self, "_app", None):
            file_event = cast(QFileOpenEvent, event)
            file_path = file_event.file()
            if file_path:
                self._file_open_paths.append(Path(file_path))
                self._file_open_timer.start()
                return True
        if watched is getattr(self, "window", None) and not getattr(self, "_quitting", True):
            if etype == QEvent.Type.Hide:
                self._sync_floating_bubble_visibility(window_shown=False)
            elif etype == QEvent.Type.Show:
                self._sync_floating_bubble_visibility(window_shown=not self.window.isMinimized())
            elif etype == QEvent.Type.WindowStateChange:
                self._sync_floating_bubble_visibility(window_shown=self._main_window_shown())
        return super().eventFilter(watched, event)

    def _live_hosts(self) -> list[NodeHost]:
        return [h for h in (self.host, *self._old_hosts) if h is not None and not h.is_stopped]

    def _quit_when_stopped(self) -> None:
        if not self._live_hosts():
            self._app.quit()

    def _on_started(self, host: NodeHost) -> None:
        import teleport.ui.app as _app

        if host is not self.host:
            return
        choice, self._first_run = self._first_run, None
        autostart_failed = False
        if choice is not None and choice.autostart is not None and not self._quitting:
            # Trước `settings.on_started`: Cài đặt đối chiếu `settings.autostart` theo registry mới.
            autostart_failed = self._apply_first_run_autostart(choice.autostart)
        controller = self.receive_dir_controller
        controller.on_started(host)
        self.window.show_running(host.node_name, controller.receive_dir, controller.unavailable)
        self.tray.set_receiving_unavailable(
            controller.receive_dir is None and controller.unavailable is not None
        )
        self.tray.set_has_receive_dir(controller.receive_dir is not None)
        self.tray.set_running(not self._quitting)
        self.tray.set_quick_receive(False)
        host.call(lambda node: node.devices(), functools.partial(self._on_devices, host))
        self._view_chosen = False
        host.call(lambda node: node.settings.radar_view, functools.partial(self._on_radar_view, host))
        self.transfers.on_started(host)
        if controller.unavailable is not None:
            self._show_receive_dir_unavailable(controller.unavailable)
        elif autostart_failed:
            self._show_autostart_failed()
        self.settings.on_started(host)
        host.call(_mark_first_run_done, self._on_first_run_marked)
        host.call(lambda node: node.visible, functools.partial(self._on_visible_read, host))
        if not self._quitting:
            self._stop_addresses()
            self._refresh_addresses()
            self.address_timer.start(_app.ADDRESS_REFRESH_MS)

    def _on_devices(self, host: NodeHost, result: tuple[DeviceView, ...] | BaseException) -> None:
        """Ảnh chụp `Node.devices()` lúc `started` (sự kiện tới trước đó đã nằm trong ảnh chụp); chọn lại
        cuộc trò chuyện gần nhất nếu máy đó còn trong danh sách."""
        if host is not self.host or self._quitting:
            return  # kết quả của host cũ không lấy mất lần khôi phục của host mới
        wanted, self._restore_conversation = self._restore_conversation, None
        if isinstance(result, BaseException):
            log.warning("không đọc được danh sách thiết bị: %s", type(result).__name__)
            self.send_picker.set_ready(True)  # hộp gửi vẫn mở được (danh sách cập nhật sống)
            return
        self._devices_ready = True
        self.window.devices.reset(result)
        if wanted is not None:
            self.window.conversations.select_device(wanted)  # không còn → False, hàng 0 giữ nguyên
        self._sync_floating_bubble_device()
        self.send_picker.set_ready(True)

    def _on_radar_view(self, host: NodeHost, result: str | BaseException | None) -> None:
        """`radar_view` đã lưu; bỏ nếu host cũ, đang thoát, hay người dùng vừa tự chọn dạng."""
        if host is not self.host or self._quitting:
            return
        if isinstance(result, BaseException):
            log.warning("không đọc được cài đặt dạng hiển thị: %s", type(result).__name__)
            return
        if not self._view_chosen:
            self.window.discover.set_view_preference(result)

    def _on_view_preference(self, value: str) -> None:
        """Người dùng bấm đổi dạng hiển thị: lưu `radar_view` (lỗi thì vẫn giữ trong RAM)."""
        self._view_chosen = True
        host = self.host
        if host is None or self._quitting:
            return
        host.call(lambda node: node.set_ui_preferences(radar_view=value), self._on_view_saved)

    @staticmethod
    def _on_view_saved(result: object) -> None:
        if isinstance(result, BaseException):
            log.warning("không lưu được cài đặt dạng hiển thị: %s", type(result).__name__)

    def _on_visible_read(self, host: NodeHost, result: object) -> None:
        """`Node.visible` lúc `started`: huy hiệu “Đang ẩn” của thẻ máy này."""
        if host is not self.host or self._quitting:
            return
        if isinstance(result, BaseException):
            log.warning("không đọc được chế độ ẩn: %s", type(result).__name__)
            return
        self.window.set_machine_hidden(result is False)

    def _on_visibility_changed(self, visible: bool) -> None:
        """Đổi ẩn/hiện trong Cài đặt xong: huy hiệu “Đang ẩn”."""
        self.window.set_machine_hidden(not visible)

    def _on_name_changed(self, name: str) -> None:
        """Đổi tên trong Cài đặt xong: thẻ máy này và tên host nhớ."""
        self.window.set_device_name(name)
        host = self.host
        if host is not None:
            host.set_node_name(name)

    def _on_open_device(self, device_id: str) -> None:
        """Bấm máy đã ghép đôi ở trang “Tìm máy mới”: về HOME, mở cuộc trò chuyện của máy đó."""
        self.window.open_conversation(device_id)

    def _on_discover_drop_files(self, view: DeviceView, paths: list[Path]) -> None:
        """Kéo thả file trực tiếp lên bong bóng máy trên radar."""
        if not paths:
            return
        if view.paired:
            self.window.open_conversation(view.device_id)
        self.transfers.request_send(view.device_id, paths)

    def _on_discover_rescan(self) -> None:
        host = self.host
        if host is not None:
            host.call(lambda node: node.rescan_mdns())

    def _on_devices_changed(self, views: tuple[DeviceView, ...]) -> None:
        """Danh sách đọc lại sau ghép đôi / hủy ghép đôi (kho tin cậy đổi không phát NodeEvent)."""
        if not self._quitting:
            self.window.devices.reset(views)

    def _on_pair_needed(self, view: DeviceView) -> None:
        """“Ghép rồi gửi”: không bắt đầu được (offline, đang bận) thì bỏ ngay việc chờ gửi."""
        busy = self.pairing.busy  # bận thì `pair_device` tự báo câu “đang bận”
        if not self.pairing.pair_device(view):
            self.transfers.on_pairing_finished(view.device_id, False)
            if not busy:
                self.transfers.view.show_notice(
                    send.not_paired_message(texts.peer_label(view.name, view.device_id))
                )

    def _on_repair_requested(self, view: DeviceView) -> None:
        """Nút “Ghép đôi lại”: không thấy máy kia trong mạng (mDNS bị chặn) thì mời nhập IP ở trang
        “Tìm máy mới”.

        Bận thì `pair_device` tự báo câu “đang bận”; chưa có host thì không làm gì. Không điền sẵn
        IP (địa chỉ cũ có thể đã thuộc máy khác).
        """
        busy = self.pairing.busy
        if self.pairing.pair_device(view) or busy or self.host is None or self._quitting:
            return
        peer = texts.peer_label(view.name, view.device_id)
        self.window.open_address_entry(functools.partial(repair_offline_text, peer))

    def _on_pair_job_done(self, device_id: str | None, paired: bool) -> None:
        """Việc ghép chủ động kết thúc; PAIRED thì chờ `paired` (sau khi đã đọc lại `devices()`)."""
        if not paired:
            self.transfers.on_pairing_finished(device_id, False)

    def _on_paired(self, device_id: str) -> None:
        self.transfers.on_pairing_finished(device_id, True)
        if self.window.current_page in (Page.DISCOVER, Page.WAIT_PAIRING):
            self.window.open_conversation(device_id)
        view = self.window.devices.device(device_id)
        if view is None or not view.name.strip():
            return
        target_key = _peer_name_key(view.name)
        stale = [
            other
            for other in self.window.devices.devices()
            if other.paired and other.device_id != device_id and _peer_name_key(other.name) == target_key
        ]
        if stale:
            old = stale[0]
            label = texts.peer_label(view.name, view.device_id)
            old_short = old.device_id[:8]
            self.transfers.view.show_notice(
                lambda: texts.fill(
                    QCoreApplication.translate(
                        "GuiApp",
                        "Có mục đã ghép đôi cũ trùng tên “{name}” ({id}). Nếu máy đó vừa cài lại, "
                        "bạn có thể xóa mục cũ để tránh nhầm.",
                    ),
                    name=label,
                    id=old_short,
                ),
                lambda: QCoreApplication.translate("GuiApp", "Xóa mục cũ…"),
                functools.partial(self.pairing.request_unpair, old.device_id, old.name),
            )

    def _on_unpair_requested(self, device_id: str) -> None:
        view = self.window.devices.device(device_id)
        self.pairing.request_unpair(device_id, None if view is None else view.name)

    def _on_node_event(self, host: NodeHost, event: NodeEvent) -> None:
        if host is self.host and not self._quitting:
            if isinstance(event, app_node.ChatTextReceived):
                self.transfers.view.add_text_message(
                    event.device_id,
                    event.text,
                    outgoing=False,
                    msg_id=event.msg_id,
                )
                win_active = self.window.isVisible() and not self.window.isMinimized()
                viewing = win_active and self.transfers.view.device_id() == event.device_id
                if not viewing:
                    self.window.conversations.model.increment_unread(event.device_id)
                cur_vol = sounds.current_volume()
                in_chat_vol = max(1, round(cur_vol * 0.55)) if (viewing and cur_vol > 0) else None
                sounds.play(
                    sounds.SoundCue.MESSAGE_INCOMING,
                    window_visible=win_active,
                    volume_override=in_chat_vol,
                )
                if not win_active:
                    preview = event.text.replace("\n", " ").strip()
                    if len(preview) > 80:
                        preview = preview[:79] + "…"
                    self.tray.show_message(f"{self._peer_label(event.device_id)}: {preview}")
                return
            if isinstance(event, app_node.ChatTextStatusChanged):
                self.transfers.view.update_text_status(event.device_id, event.msg_id, event.status)
                return
            self.window.devices.apply(event)
            self.transfers.on_node_event(event)

    def _on_start_failed(self, host: NodeHost, code: str, detail: str) -> None:
        if host is not self.host:
            return
        self._devices_ready = False
        self._stop_addresses()
        self._reset_pause()
        self.web_guest_page.stop_session()
        self.web_guest_page.close_dialogs()
        self.send_picker.discard_pending()  # yêu cầu gửi đang chờ node bị bỏ, không báo
        self.send_picker.set_ready(False)
        if code != StartError.LOCKED:
            log.warning("node không khởi động được: %s", code)
        choice = self._first_run
        if code == StartError.RECEIVE_DIR and choice is not None and choice.receive_dir_chosen:
            # Lần chạy đầu, thư mục người dùng vừa chọn không mở được: sửa ngay trên màn đó.
            self._show_first_run(
                choice,
                functools.partial(receive_dir.change_error_text, ChangeError.UNAVAILABLE, choice.receive_dir),
            )
            if not self._quitting:
                self.window.bring_to_front()
            return
        self.window.show_error(code, detail)
        if not self._quitting:
            self.window.bring_to_front()  # kể cả khi `--background`: người dùng phải biết

    def _on_transfer(self, host: NodeHost, update: TransferUpdate) -> None:
        if host is self.host and not self._quitting:
            self.transfers.on_transfer(update)
            if self.window.pages.current_page is Page.SETTINGS:
                self.settings.refresh_pending()

    def _on_watch_event(self, host: NodeHost, event: object) -> None:
        if host is not self.host or self._quitting:
            return
        from teleport.app.watch import WatchPortalEvent
        from teleport.ui.widgets import InfoLevel

        if not isinstance(event, WatchPortalEvent):
            return
        count = len(event.paths)
        peer = self._peer_label(event.device_id)
        t = QCoreApplication.translate
        if event.error is not None:
            self.transfers.view.show_notice(
                lambda: texts.fill(
                    t("GuiApp", "Cổng đẩy tự động không gửi được %n file tới {name}.", None, count),
                    name=peer,
                ),
                level=InfoLevel.WARNING,
            )
            return
        self.transfers.view.show_notice(
            lambda: texts.fill(
                t("GuiApp", "Cổng đẩy tự động đã gửi %n file tới {name}.", None, count),
                name=peer,
            ),
            level=InfoLevel.INFO,
        )

    def _on_retry(self) -> None:
        if self.window.view_state is ViewState.ERROR:
            self.start_node()

    def _on_show_requested(self) -> None:
        """Mở Teleport lần nữa: hiện cửa sổ; đang lỗi thì thử chạy lại (màn lần chạy đầu vẫn chờ bấm)."""
        if self._quitting:
            return
        self.window.bring_to_front()
        if self.window.view_state is ViewState.ERROR:
            self.start_node()

    def _on_hidden_to_tray(self) -> None:
        """Thu cửa sổ xuống khay: chưa từng báo thì bóng thoại “vẫn chạy ở khay” (đang tạm dừng nhận thì
        câu riêng), rồi lưu trạng thái cửa sổ."""
        if not self._told_tray:
            self._told_tray = True
            if self._paused_confirmed:
                self.tray.show_message(texts.still_running_paused())
            else:
                self.tray.show_message(texts.still_running())
        self._save_ui_state()

    def _on_conversation_changed(self, device_id: object) -> None:
        if isinstance(device_id, str):
            self._last_conversation = device_id
            self.window.conversations.model.clear_unread(device_id)

    def _save_ui_state(self) -> None:
        """Lưu các trường nhớ trạng thái khác mốc qua node; node không chạy hay không có gì đổi → thôi."""
        host = self.host
        if host is None or not host.running:
            return
        changes: dict[str, Any] = {}
        window = placement.capture(self.window, fallback=self._mark_window)
        if window is not None and window != self._mark_window:
            changes["window"] = window
        conversation = self._last_conversation
        if conversation is not None and conversation != self._mark_conversation:
            changes["last_conversation"] = conversation
        if self._told_tray and not self._mark_tray_hint:
            changes["tray_hint_shown"] = True
        if not changes:
            return
        host.call(
            lambda node: node.set_ui_preferences(**changes),
            functools.partial(self._on_ui_state_saved, changes),
        )

    def _on_ui_state_saved(self, changes: dict[str, Any], result: object) -> None:
        """Mọi kết quả không phải `BaseException` là đã lưu (cả None, False): cập nhật mốc."""
        if isinstance(result, BaseException):
            log.warning("không lưu được trạng thái cửa sổ: %s", type(result).__name__)
            return
        if "window" in changes:
            self._mark_window = changes["window"]
        if "last_conversation" in changes:
            self._mark_conversation = changes["last_conversation"]
        if "tray_hint_shown" in changes:
            self._mark_tray_hint = True

    # ---- Gắn từ _bubble ----
    _main_window_shown = _bubble._main_window_shown
    _sync_floating_bubble_visibility = _bubble._sync_floating_bubble_visibility
    _apply_floating_bubble = _bubble._apply_floating_bubble
    _default_bubble_device = _bubble._default_bubble_device
    _sync_floating_bubble_device = _bubble._sync_floating_bubble_device
    _save_bubble_prefs = _bubble._save_bubble_prefs
    _on_floating_bubble_toggled = _bubble._on_floating_bubble_toggled
    _on_header_floating_bubble_toggled = _bubble._on_header_floating_bubble_toggled
    _on_floating_bubble_hide_requested = _bubble._on_floating_bubble_hide_requested
    _on_bubble_switch_device = _bubble._on_bubble_switch_device
    _on_bubble_always_visible_toggled = _bubble._on_bubble_always_visible_toggled
    _bubble_targets = _bubble._bubble_targets
    _on_bubble_open_requested = _bubble._on_bubble_open_requested
    _on_bubble_position_changed = _bubble._on_bubble_position_changed
    _on_bubble_pref_saved = staticmethod(_bubble._on_bubble_pref_saved)
    _on_bubble_files_dropped = _bubble._on_bubble_files_dropped
    open_send_picker = _bubble.open_send_picker
    _on_send_requested = _bubble._on_send_requested
    _on_picker_send = _bubble._on_picker_send
    _on_picker_send_many = _bubble._on_picker_send_many
    _on_picker_web_guest = _bubble._on_picker_web_guest
    _open_multi_send_menu = _bubble._open_multi_send_menu
    _pick_multi_send = _bubble._pick_multi_send
    _on_multi_dialog_finished = _bubble._on_multi_dialog_finished
    _close_multi_send = _bubble._close_multi_send
    # ---- Gắn từ _actions ----
    _stop_addresses = _actions._stop_addresses
    _refresh_addresses = _actions._refresh_addresses
    _on_addresses = _actions._on_addresses
    _check_firewall = _actions._check_firewall
    _on_chat_notice_dismissed = _actions._on_chat_notice_dismissed
    _on_firewall_checked = _actions._on_firewall_checked
    _app_active = _actions._app_active
    _on_message_clicked = _actions._on_message_clicked
    _on_open_receive_dir = _actions._on_open_receive_dir
    _on_tray_open_receive_dir = _actions._on_tray_open_receive_dir
    _on_quick_receive_toggled = _actions._on_quick_receive_toggled
    _on_quick_receive_changed = _actions._on_quick_receive_changed

    def _flush_file_open_paths(self) -> None:
        if not self._file_open_paths or self._quitting:
            self._file_open_paths.clear()
            return
        paths_batch = tuple(self._file_open_paths)
        self._file_open_paths.clear()
        self.window.bring_to_front()
        self.send_picker.request(paths_batch)

    _on_machine_hidden_toggled = _actions._on_machine_hidden_toggled
    _choose_receive_dir = _actions._choose_receive_dir
    _choose_receive_dir_for_offer = _actions._choose_receive_dir_for_offer
    _on_always_accept_saved = _actions._on_always_accept_saved
    _on_receive_dir_state = _actions._on_receive_dir_state
    _on_receive_dir_failed = _actions._on_receive_dir_failed
    _show_receive_dir_unavailable = _actions._show_receive_dir_unavailable
    _show_first_run = _actions._show_first_run
    _on_start_requested = _actions._on_start_requested
    _choose_first_run_dir = _actions._choose_first_run_dir
    _on_first_run_dir_selected = _actions._on_first_run_dir_selected
    _apply_first_run_autostart = _actions._apply_first_run_autostart
    _show_autostart_failed = _actions._show_autostart_failed
    _open_settings_page = _actions._open_settings_page
    _open_clipboard_settings = _actions._open_clipboard_settings
    _open_device_settings = _actions._open_device_settings
    _on_device_settings_synced = _actions._on_device_settings_synced
    _on_header_clipboard_toggled = _actions._on_header_clipboard_toggled
    _on_header_auto_accept_toggled = _actions._on_header_auto_accept_toggled
    _on_device_pin_toggled = _actions._on_device_pin_toggled
    _on_device_nickname_requested = _actions._on_device_nickname_requested
    _on_header_receive_dir_changed = _actions._on_header_receive_dir_changed
    _on_header_setting_done = _actions._on_header_setting_done
    _on_header_connect_ip = _actions._on_header_connect_ip
    _on_header_retry_connect = _actions._on_header_retry_connect
    _on_header_clear_history = _actions._on_header_clear_history
    _clear_device_history_now = _actions._clear_device_history_now
    _on_clear_device_history_done = _actions._on_clear_device_history_done
    _on_export_receipt = _actions._on_export_receipt
    _on_receipt_checked = _actions._on_receipt_checked
    _export_receipt_to = _actions._export_receipt_to
    _on_receipt_exported = _actions._on_receipt_exported
    _on_receipt_dialog_finished = _actions._on_receipt_dialog_finished
    _on_send_clipboard_image = _actions._on_send_clipboard_image
    _cleanup_ui_wave1 = _actions._cleanup_ui_wave1
    _open_web_guest = _actions._open_web_guest
    _on_quick_pair_requested = _actions._on_quick_pair_requested
    _on_empty_drop_files = _actions._on_empty_drop_files
    _on_onboarding_dismissed = _actions._on_onboarding_dismissed
    _on_first_run_marked = _actions._on_first_run_marked
    _setup_done = _actions._setup_done
    # ---- Gắn từ _clipboard ----
    _peer_label = _clipboard._peer_label
    _on_clipboard_event = _clipboard._on_clipboard_event
    _open_clipboard_history = _clipboard._open_clipboard_history
    _on_clipboard_insert_text = _clipboard._on_clipboard_insert_text
    _on_clipboard_insert_image = _clipboard._on_clipboard_insert_image
    _on_clipboard_insert_paths = _clipboard._on_clipboard_insert_paths
    _on_clipboard_retry = _clipboard._on_clipboard_retry
    _on_clipboard_retry_done = _clipboard._on_clipboard_retry_done
    _on_push_clipboard = _clipboard._on_push_clipboard
    _on_push_clipboard_done = _clipboard._on_push_clipboard_done
    _on_send_chat_text = _clipboard._on_send_chat_text
    _on_send_chat_text_done = _clipboard._on_send_chat_text_done
    _on_retry_chat_text = _clipboard._on_retry_chat_text
    _on_retry_chat_text_done = _clipboard._on_retry_chat_text_done
    _on_delete_chat_text = _clipboard._on_delete_chat_text
    _on_delete_transfer = _clipboard._on_delete_transfer
    _on_delete_transfer_item = _clipboard._on_delete_transfer_item
    _send_targets = _clipboard._send_targets
    _on_tray_send = _clipboard._on_tray_send
    _on_tray_discover = _clipboard._on_tray_discover
    _on_pause_toggled = _clipboard._on_pause_toggled
    _on_pause_done = _clipboard._on_pause_done
    _apply_paused = _clipboard._apply_paused
    _reset_pause = _clipboard._reset_pause


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="teleport-gui", description="Teleport: gửi file trong mạng LAN.")
    parser.add_argument(
        "--config-dir",
        metavar="D",
        help="thư mục cấu hình (mặc định: TELEPORT_HOME hoặc thư mục của hệ điều hành)",
    )
    parser.add_argument(
        "--background", action="store_true", help="chỉ hiện ở khay hệ thống (khi khởi động cùng máy)"
    )
    parser.add_argument(
        "--selftest", action="store_true", help="dựng giao diện rồi thoát (kiểm tra bản build)"
    )
    parser.add_argument(
        "--send",
        nargs="*",
        metavar="FILE",
        help="mở hộp gửi các file này tới một máy đã ghép đôi (không tự gửi)",
    )
    parser.add_argument(
        "--send-list",
        metavar="MANIFEST",
        help="tệp UTF-8 chứa danh sách đường dẫn cần gửi (mỗi dòng một đường dẫn, dùng cho shell extension)",
    )
    parser.add_argument(
        "--delete-send-list",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    return parser


def _read_send_list(manifest_path: str, *, delete_after: bool) -> list[str]:
    """Đọc danh sách đường dẫn từ tệp `--send-list` (UTF-8, mỗi dòng một đường dẫn)."""
    path = Path(manifest_path)
    try:
        raw = path.read_text(encoding="utf-8-sig")
    finally:
        if delete_after:
            with contextlib.suppress(OSError):
                path.unlink()
    return [line.strip() for line in raw.splitlines() if line.strip()]


def _application() -> QApplication:
    existing = QApplication.instance()
    if existing is not None:
        return cast(QApplication, existing)
    return QApplication([sys.argv[0] if sys.argv and sys.argv[0] else "teleport-gui"])


def _error_box(head: str, hints: list[str]) -> None:
    """Hộp báo lỗi lúc khởi động (trước khi có cửa sổ chính): không cha, chữ thuần."""
    box = QMessageBox(QMessageBox.Icon.Critical, texts.APP_NAME, "\n\n".join([head, *hints]))
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.exec()


def main(argv: list[str] | None = None) -> int:
    """`teleport-gui`: trả mã thoát (0 bình thường, 1 lỗi, 2 sai tham số)."""
    _setup_logging()
    raw = list(sys.argv[1:] if argv is None else argv)
    try:
        args = _parser().parse_args(raw)
    except SystemExit as e:  # argparse: sai tham số (2) hoặc --help (0)
        return e.code if isinstance(e.code, int) else EXIT_USAGE
    config_dir = Path(os.path.abspath(args.config_dir if args.config_dir else paths.config_dir()))

    _set_app_user_model_id()  # trước khi có cửa sổ nào (taskbar đọc lúc cửa sổ hiện)
    app = _application()
    # Không đặt applicationDisplayName: Qt sẽ nối “ - ZCL Teleport” vào tiêu đề mọi hộp thoại.
    app.setApplicationName(texts.APP_NAME)
    app.setWindowIcon(make_icon())
    app.setQuitOnLastWindowClosed(False)
    if args.selftest:
        return _selftest(app)

    # GC vòng tham chiếu chỉ chạy trên thread Qt (`ui.gcguard`): bật trước khi có node, `SingleInstance`
    # và widget; tắt sau `controller.shutdown()` (đã `join` thread node).
    gc_guard = GcGuard()
    gc_guard.start()
    try:
        return _run(app, args, config_dir)
    finally:
        gc_guard.stop()


def _run(
    app: QApplication,
    args: argparse.Namespace,
    config_dir: Path,
    send_paths: tuple[Path, ...] | None = None,
) -> int:
    """Phần của `main` sau khi có `QApplication` (ngoài `--selftest`), chạy trong `GcGuard`.

    `send_paths`: đường dẫn `--send` đã kiểm sẵn; None thì kiểm `args.send` ở đây, sau `i18n.install`
    và trước khi lấy khóa (docstring module, “Gửi từ File Explorer”)."""
    saved = _saved_settings(config_dir)
    i18n.install(app, saved.language)
    fonts.install()  # lỗi thì `theme.font_for` rơi về font hệ thống
    theme.set_preference(app, theme.mode_from_setting(saved.theme), saved.accent)
    sounds.set_preference(saved.sound_mode, sounds.volume_from_setting(saved.sound_volume))
    widgets.set_auto_dismiss_enabled(saved.auto_dismiss_notices)
    ui_tray.set_notifications_enabled(saved.tray_notifications)
    message: bytes | None = None  # None: lệnh `show` mặc định của `acquire`
    try:
        if send_paths is None:
            raw_send: list[str] = list(getattr(args, "send", None) or ())
            send_list_file = getattr(args, "send_list", None)
            if send_list_file:
                try:
                    raw_send.extend(
                        _read_send_list(
                            send_list_file,
                            delete_after=bool(getattr(args, "delete_send_list", False)),
                        )
                    )
                except OSError:
                    raise ipc.SendArgsError(ipc.SendArgsErrorKind.BAD_PATH, send_list_file) from None
            if raw_send:
                send_paths = ipc.prepare_send(raw_send, cwd=_current_dir())
        if send_paths:
            message = ipc.encode_send(send_paths)
    except ipc.SendArgsError as e:
        log.debug("tham số --send không dùng được: %s", e.kind.value)  # không ghi đường dẫn (mvp N9)
        _error_box(send_args_head(), [send_args_hint(e.kind, e.path)])
        return EXIT_USAGE
    try:
        if message is None:
            instance = SingleInstance.acquire(config_dir)
        else:
            instance = SingleInstance.acquire(config_dir, message=message)
    except TimeoutError:  # trước OSError: TimeoutError là lớp con của OSError
        log.error("một bản Teleport khác đang chạy với %s nhưng không trả lời", config_dir)
        _error_box(*texts.not_responding())
        return EXIT_ERROR
    except OSError as e:
        _error_box(*texts.config_dir_unusable_at_launch(f"{config_dir}\n{e.strerror or e}"))
        return EXIT_ERROR
    if instance is None:
        return EXIT_OK  # bản đang chạy đã hiện cửa sổ (và mở hộp gửi khi có `--send`)

    file_log = _attach_file_log(config_dir)  # sau `acquire`: chỉ bản duy nhất ghi và xoay file
    _register_app_user_model_id(config_dir)  # cũng chỉ bản duy nhất, trước bóng thoại đầu tiên
    restore_excepthooks = errorlog.install_excepthooks()
    try:
        background = bool(args.background) and not send_paths  # `--send` luôn hiện cửa sổ
        controller = GuiApp(app, config_dir, instance, background=background, saved=saved)
        restore_sigint = _install_sigint(controller)
        try:
            controller.start()
            if send_paths:
                controller.open_send_picker(send_paths)
            app.exec()
        finally:
            restore_sigint()
            controller.shutdown()
    except Exception as e:  # ghi trước khi gỡ hook và file log; lỗi vẫn lan ra như cũ
        errorlog.log_uncaught(type(e), e, e.__traceback__)
        raise
    finally:
        restore_excepthooks()
        _detach_file_log(file_log)
    return EXIT_OK
