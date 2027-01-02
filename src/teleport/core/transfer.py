"""Máy trạng thái truyền file (sans-IO): gửi, nhận, đồng bộ lại, gửi lại khối lỗi.

Đặc tả ở docs/protocol.md mục 3.3 (kiểm so với `offer`), 4.1–4.4 và 6.2–6.3. Module không
mở socket, không đọc/ghi file, không xem đồng hồ: tầng `app` đưa sự kiện (kết nối điều khiển
lên/mất, message truyền file, kết nối dữ liệu, kết quả đọc khối, ghi đĩa, đọc lại, đổi tên,
quyết định của người dùng, hẹn giờ) cùng thời gian monotonic `now` vào **một**
`TransferEngine` cho cả node, rồi thực hiện các hành động nó trả về. Payload không bao giờ đi
qua đây, chỉ `(index, sha256)`. Engine giữ mọi chính sách (kiểm `data_open`, `seq`, lịch thử
lại, nhịp `fsync`, dung lượng đã hứa, luật khối sai, bia mộ, chờ nối lại); `app` chỉ thực thi.

Hợp đồng thực thi (bên gọi, kể cả bộ mô phỏng của test, phải theo đúng):

1. Gọi engine đồng bộ ngay khi sự kiện xảy ra và thực hiện danh sách hành động **theo đúng
   thứ tự**, không `await` xen giữa lời gọi và các hành động quyết định. **Không gọi lồng
   nhau:** trong lúc đang thực hiện một danh sách thì không gọi phương thức nào của engine;
   kết quả của `AskUser` (kể cả tự nhận), `CheckSpace`, `CheckSource`, thao tác đĩa và
   `OpenData` được giao sau (`loop.call_soon` hoặc một hàng sự kiện).
2. `OpenData` thành công → `outgoing_data`; thất bại, kể cả hết hạn mở → `outgoing_data_failed`.
   Kết nối dữ liệu đi vào đã qua kiểm tin cậy → `incoming_data`, gọi trước `await` đầu tiên.
3. `SendBlocks`: với mỗi `i` trong `have.missing()`, đọc khối và băm trong luồng riêng, gọi
   `block_read`; kết quả có `CloseData` của kết nối đó (hay kết nối đã đóng) → dừng, không ghi
   khung; không thì ghi khung (qua giới hạn tốc độ, `teleport.core.ratelimit`). Hết danh sách →
   đóng gọn → `data_closed(finished=True)`; đứt hay lỗi ghi → `data_closed(finished=False)`;
   lỗi đọc nguồn → `source_failed(changed=False)`; đọc thiếu byte hay không còn là file thường
   → `source_failed(changed=True)`.
4. `ReceiveBlocks`: lặp đọc khung; header sai → `block_bad` rồi dừng; hash payload sai →
   `block_bad`, đóng, dừng; khớp → `block_received`, và chỉ ghi payload khi kết quả có
   `WriteBlock` đúng chỉ số đó; đứt → `data_closed`.
5. Hành động đĩa của một lượt chạy theo **một hàng FIFO** (`CreateTemp`, `OpenPart`,
   `WriteBlock`, `SyncPart`, `ClearBlocks`, `Reread`, `Finalize`, `SuspendTemp`, `RemoveTemp`);
   kết quả báo lại đúng thứ tự (`temp_created`, `synced`, `reread_done`, `finalized`):
   `CreateTemp` thành công → `temp_created`, báo trước kết quả của mọi thao tác đứng sau nó trong
   hàng; `CreateTemp` quá hạn rồi xong muộn thì không báo. Thao tác lỗi →
   `storage_failed(op)` (`CreateTemp` gặp thư mục tạm đã có → `storage_failed(CREATE_TEMP,
   detail=TEMP_EXISTS)`; thư mục nhận đã mất, không tạo lại được → `detail=RECEIVE_DIR_MISSING`)
   rồi bỏ các thao tác còn lại của lượt, trừ `SuspendTemp` và `RemoveTemp`.
   Gặp `RemoveTemp`: bỏ mọi thao tác chưa bắt đầu (kể cả `CreateTemp`, `Finalize`), đặt `stop`
   cho `Reread` đang chạy, chờ thao tác đang chạy xong rồi mới xóa thư mục tạm mà **chính lượt
   đó** đã tạo (đối tượng `CreateTemp` trả về, không suy lại đường dẫn từ `transfer_id`: thiết bị
   khác có thể dùng cùng `transfer_id`); chưa có thư mục tạm (`CreateTemp` lỗi hay chưa chạy) thì
   không làm gì; `keep_record` thì giữ lại `transfer.json`. Gặp `SuspendTemp`: `Finalize` và
   `Reread` chưa bắt đầu bị bỏ (lượt báo tạm dừng không được xong ngầm trên đĩa); các thao tác
   khác đứng trước (`CreateTemp`, `OpenPart`, `WriteBlock`, `SyncPart`, `ClearBlocks`) chạy xong;
   `Reread` đang chạy được dừng như với `RemoveTemp` (đọc lại không đổi gì trên đĩa); rồi chỉ
   đóng handle, không xóa gì. Thao tác bị bỏ hay bị dừng không báo gì. `Finalize` đang chạy thì
   chạy tới cùng.
6. `Reread`: app đọc lại `.part` trong luồng riêng, so hash từng khối với `leaves` để ra `bad`
   (các chỉ số khác nhau, tăng dần); `bad` rỗng thì `root = merkle_root(leaves)`, không thì
   `root = None`; báo `reread_done(bad, root)`. `CheckSource`: `stat` file nguồn (file thường)
   và `merkle_root(leaves)` → `source_checked(size, mtime_ms(st_mtime_ns), root)` hoặc
   `source_failed`. `CheckSpace` → `space_checked(free, max, check_id=CheckSpace.check_id)` trên
   thư mục nhận chụp lúc giao việc, lỗi → `space_checked(None, None, check_id=...)`. `AskUser` →
   `decide`. Đổi thư mục nhận (chỉ khi không `has_accepted_receives()`) → `recheck_space`.
7. Gọi `tick(now)` lúc `next_wakeup()`; gọi sớm hay thừa đều vô hại.
8. Message của một kết nối điều khiển chỉ được giao sau `control_up` của kết nối đó.

Bất biến bên gọi cho phần bền vững (engine không ghi đĩa: `app` lưu trạng thái và đưa lại khi
khởi động bằng `restore`; định dạng ở docs/architecture.md mục 4):

9. `OpenPart` tạo `.part` rỗng **và** header `.state` của file đó. `CreateTemp` ghi `transfer.json`
   từ `CreateTemp.offer` cùng thư mục tạm. `RemoveTemp(keep_record=True)` (lượt DONE) giữ lại
   `transfer.json` của lượt (protocol §6.3), xóa phần còn lại.
10. `synced` chỉ được báo sau khi bản ghi `MARK` của lô đã bền: `fsync` `.part` → nối `MARK`
    (từ `SyncPart.blocks`) → `fsync` `.state` → `synced`. `ClearBlocks` nối `CLEAR` (hay
    `CLEAR_ALL` khi `indices` là None), không cần `fsync` riêng; nó đứng trong hàng FIFO trước
    `SyncPart` kế tiếp nên `fsync` của `MARK` sau làm nó bền theo.
11. `restore` là lời gọi **đầu tiên** của engine (trước mọi `control_up`), đúng một lần, kể cả khi
    không có gì để khôi phục; gọi sau lời gọi khác → RuntimeError. Lượt khôi phục sở hữu thư mục
    tạm mà app đã mở lúc khôi phục (không có `CreateTemp`): `RemoveTemp`/`SuspendTemp` của nó áp
    vào thư mục đó, kể cả `RemoveTemp` mà `restore` phát cho lượt nhận trùng một bia mộ còn hạn
    (lượt đó không có trong engine). `RestoredReceive.leaves` là `bytearray` thì engine giữ chính
    nó: app trao quyền sở hữu và không dùng lại sau `restore`.
12. `TombstonesChanged`: chụp `export_tombstones(now)` **ngoài** lúc đang thực hiện danh sách
    hành động (hẹn bằng `loop.call_soon` hay hàng `_deferred`), rồi mới ghi; gộp nhiều lần báo
    thành một lần ghi được.

Thứ tự hành động được bảo đảm (chỉ những thứ tự này):

- G1: `SendMessage` theo đúng thứ tự gửi. Trong `control_up`: `cancel` của bia mộ chưa gửi →
  `offer` của mọi lượt → `complete`; `accept` trước `resume` của cùng lượt (kể cả trong
  `temp_created`); `cancel` trước
  `CloseData` khi từ chối `data_open` của lượt có bia mộ hay lượt không biết.
- G2: `CreateTemp` trước `OpenPart`; `WriteBlock` trước `SyncPart` chứa nó; `ClearBlocks` (phát
  trong `reread_done`) trước `SyncPart` kế tiếp của file đó; `SuspendTemp` và `RemoveTemp` sau mọi
  hành động đĩa khác của lượt.
- G3: `OpenData` của một `resume` đứng sau `SendMessage(resume)` đó.
- G4: `CloseData` của kết nối dữ liệu cũ đứng trước `SendBlocks`/`ReceiveBlocks` trên kết nối
  mới của cùng lượt.
- G5: các `Report` đứng cuối danh sách; trong đó `StatusChanged` đứng sau mọi `Report` khác.

Kiểm tham số theo thứ tự: kiểu và miền tĩnh (sai → ném, kể cả khi sự kiện nhắc tới thứ engine
không biết) → tra trạng thái (không khớp → `[]`; riêng sự kiện khối với `data_id` không còn
theo dõi → `[CloseData]`) → ràng buộc phụ thuộc trạng thái (sai → ValueError) → ghi `now` rồi
đổi trạng thái. Ném lỗi thì trạng thái giữ nguyên, kể cả mốc `now`.

Bẫy:

- Hash lần đọc đầu của mỗi khối ở bên gửi là **bất biến**: đọc lại ra hash khác →
  `cancel{source_changed}`. Nhờ vậy `leaves` đưa thẳng sang luồng khác là an toàn.
- `Reread.leaves` và `CheckSource.leaves` là **chính** `bytearray` của engine, không phải bản
  chép: engine không sửa nó trong lúc VERIFYING hay sau khi đã ghi (bên gửi), app không được sửa.
- `fsync` trước `resume`: bit chỉ bật ở `synced`, và bên nhận đẩy lô còn lại rồi chờ `synced`
  trước khi gửi `resume`, nên `resume` không bao giờ xin lại khối đã ghi. Từ lúc xin `resume`
  mới, `resume` cũ hết hiệu lực: kết nối dữ liệu của nó bị từ chối, kể cả trong lúc chờ `fsync`.
- Bên nhận là server không có hẹn giờ nào khác để biết bên gửi đã ghi vào một kết nối bị cắt
  trước khi tới đây: nó chờ `data_open` khớp `resume` tới `DATA_OPEN_WAIT`, quá hạn thì hẹn
  `resume` mới theo lịch thử lại. Lần quá hạn đó không tăng `open_failures` (chỉ client mở kết
  nối dữ liệu nên chỉ client báo `DataUnreachable` và sang RECONNECTING, protocol §4.1).
- `RemoveTemp` chỉ khi lượt sở hữu thư mục tạm: `CreateTemp` lỗi thì không bao giờ xóa thư mục
  (có thể là của lượt khác mang cùng `transfer_id`).
- Bên nhận chỉ gửi `accept` và `resume` đầu tiên của một lượt sau `temp_created` (thư mục tạm và
  `transfer.json` đã bền). Trước đó `offer` gửi lại → im lặng, `complete` → `cancel{error}` + bia
  mộ (như `complete` của lượt chưa chấp nhận), `data_open` → `CloseData`; `resume` đã xin được giữ
  tới `temp_created` (hay `control_up` sau đó). Nhờ vậy sập trước lúc đó thì máy gửi chưa có gì
  của lượt, và `offer` gửi lại sau khi khởi động lại được xét như `offer` mới.
- Hạn chót chỉ được xử lý trong `tick` (hạn ≤ `now`); lời gọi khác không tự xử lý, kể cả khi
  đã quá hạn. Ngoại lệ duy nhất: `control_up` cho hết hạn trước (như `tick`) các lượt khôi phục
  có tuổi ≥ `RECONNECT_GRACE` của thiết bị đó, để Q3 không phụ thuộc thứ tự gọi. TTL của bảng nhớ
  được kiểm lười lúc tra.
- Chờ nối lại (protocol §6.2): còn lượt với một máy mà không có kết nối điều khiển (mất kết nối,
  hoặc `send` khi chưa có) thì ghi mốc `offline_since`; `tick` lúc `now ≥ offline_since +
  RECONNECT_GRACE` (24 h) kết thúc mọi lượt với máy đó bằng `expired`, không sớm hơn. `control_up`
  hay hết lượt thì xóa mốc, nên mỗi lần mất kết nối được chờ đủ hạn từ đầu. Hạn đo bằng đồng hồ
  monotonic của node (`loop.time()`): trên Linux/macOS đồng hồ này không chạy khi máy ngủ, nên
  tính theo giờ thật lượt có thể chờ lâu hơn 24 h. `REMEMBER_TTL` dài hơn hạn này (comment ở hằng).
- Trên đường đi của từng khối (`block_received`, `synced`, `block_read`) và khi tính trạng thái
  không gọi `Bitfield.count()`/`all_set()`/`missing()`: dùng bộ đếm O(1). O(n) chỉ một lần mỗi
  `resume` (file 4 TiB có 4 194 304 khối) và một lần mỗi lượt nhận được `restore`.
- Engine chỉ biết thời gian monotonic; `app` đổi mốc giờ tường trên đĩa ra **tuổi** (giây, ≥ 0)
  trước khi `restore`, và `export_tombstones` trả tuổi. Mục nhớ khôi phục được xếp theo tuổi giảm
  dần với `written_at = now − tuổi`, vì bảng nhớ coi thứ tự chèn là thứ tự `written_at`.
- Lượt nhận khôi phục có `offline_since = now − tuổi`: tuổi ≥ `RECONNECT_GRACE` thì hết hạn ở
  `tick` đầu tiên hay `control_up` đầu tiên của thiết bị đó, cái nào tới trước (`RemoveTemp` +
  bia mộ `expired` chưa gửi; trong `control_up` thì `cancel{expired}` được gửi ngay sau đó).
- Tạm dừng (`suspend_receiving`, lúc đóng node có trật tự) không phải hủy: không `cancel`, không
  bia mộ, thư mục tạm còn nguyên cho lần chạy sau; engine thôi nhận `offer` mới (`receiving` =
  False). Engine nhớ khóa của lượt tạm dừng tới hết đời
  của nó để im lặng với `offer`, `complete`, `cancel` và `data_open` của lượt đó (máy gửi phải
  thấy mất kết nối rồi nối lại, không phải `reject{not_receiving}` hay `cancel{unknown_transfer}`).
- Bia mộ và lượt đã xong được lưu xuống đĩa (`tombstones.json`, `transfer.json`); `reject` đã nhớ
  chỉ nằm trong RAM (protocol §6.3).
"""

from __future__ import annotations

from teleport.core import (
    transfer_data as _data,
)
from teleport.core import (
    transfer_receiver as _receiver,
)
from teleport.core import (
    transfer_restore as _restore,
)
from teleport.core import (
    transfer_sender as _sender,
)
from teleport.core import (
    transfer_stream as _stream,
)
from teleport.core.messages import (
    Accept,
    Cancel,
    CancelReason,
    Complete,
    DataOpen,
    DeltaMatch,
    DeltaProbe,
    Offer,
    Reject,
    RejectReason,
    Resume,
    TransferPause,
    TransferResume,
    Verified,
    validate_device_id,
    validate_transfer_id,
)
from teleport.core.transfer_types import (
    _CREATE_TEMP_DETAILS as _CREATE_TEMP_DETAILS,
)
from teleport.core.transfer_types import (
    _MAX_RETRY_EXPONENT as _MAX_RETRY_EXPONENT,
)
from teleport.core.transfer_types import (
    _TRANSFER_MESSAGE_TYPES as _TRANSFER_MESSAGE_TYPES,
)
from teleport.core.transfer_types import (
    DATA_FAIL_REPORT_AFTER as DATA_FAIL_REPORT_AFTER,
)
from teleport.core.transfer_types import (
    DATA_OPEN_WAIT as DATA_OPEN_WAIT,
)
from teleport.core.transfer_types import (
    DATA_RETRY_BASE as DATA_RETRY_BASE,
)
from teleport.core.transfer_types import (
    DATA_RETRY_MAX as DATA_RETRY_MAX,
)
from teleport.core.transfer_types import (
    DEFAULT_LARGE_STREAMS as DEFAULT_LARGE_STREAMS,
)
from teleport.core.transfer_types import (
    DELTA_MIN_FILE_SIZE as DELTA_MIN_FILE_SIZE,
)
from teleport.core.transfer_types import (
    MAX_BAD_BLOCKS as MAX_BAD_BLOCKS,
)
from teleport.core.transfer_types import (
    MAX_PENDING_DATA as MAX_PENDING_DATA,
)
from teleport.core.transfer_types import (
    MAX_QUEUED_OFFERS as MAX_QUEUED_OFFERS,
)
from teleport.core.transfer_types import (
    MAX_REMEMBERED as MAX_REMEMBERED,
)
from teleport.core.transfer_types import (
    MAX_REORDER_WINDOW as MAX_REORDER_WINDOW,
)
from teleport.core.transfer_types import (
    MAX_VERIFY_FAILURES as MAX_VERIFY_FAILURES,
)
from teleport.core.transfer_types import (
    MULTI_STREAM_LARGE_BYTES as MULTI_STREAM_LARGE_BYTES,
)
from teleport.core.transfer_types import (
    MULTI_STREAM_MIN_BYTES as MULTI_STREAM_MIN_BYTES,
)
from teleport.core.transfer_types import (
    PIPE_MAX_BYTES as PIPE_MAX_BYTES,
)
from teleport.core.transfer_types import (
    PIPE_MAX_FILES as PIPE_MAX_FILES,
)
from teleport.core.transfer_types import (
    RECONNECT_GRACE as RECONNECT_GRACE,
)
from teleport.core.transfer_types import (
    REMEMBER_TTL as REMEMBER_TTL,
)
from teleport.core.transfer_types import (
    STREAM_OPEN_STAGGER as STREAM_OPEN_STAGGER,
)
from teleport.core.transfer_types import (
    STREAM_STALL_TIMEOUT as STREAM_STALL_TIMEOUT,
)
from teleport.core.transfer_types import (
    SYNC_EVERY as SYNC_EVERY,
)
from teleport.core.transfer_types import (
    TOTAL_INFLIGHT_BLOCKS as TOTAL_INFLIGHT_BLOCKS,
)
from teleport.core.transfer_types import (
    AskUser as AskUser,
)
from teleport.core.transfer_types import (
    CheckDelta as CheckDelta,
)
from teleport.core.transfer_types import (
    CheckSource as CheckSource,
)
from teleport.core.transfer_types import (
    CheckSpace as CheckSpace,
)
from teleport.core.transfer_types import (
    ClearBlocks as ClearBlocks,
)
from teleport.core.transfer_types import (
    CloseData as CloseData,
)
from teleport.core.transfer_types import (
    CloseDataStreams as CloseDataStreams,
)
from teleport.core.transfer_types import (
    CreateTemp as CreateTemp,
)
from teleport.core.transfer_types import (
    DataUnreachable as DataUnreachable,
)
from teleport.core.transfer_types import (
    DeltaMatched as DeltaMatched,
)
from teleport.core.transfer_types import (
    Direction as Direction,
)
from teleport.core.transfer_types import (
    DiskOp as DiskOp,
)
from teleport.core.transfer_types import (
    FailureDetail as FailureDetail,
)
from teleport.core.transfer_types import (
    FileVerified as FileVerified,
)
from teleport.core.transfer_types import (
    Finalize as Finalize,
)
from teleport.core.transfer_types import (
    OpenData as OpenData,
)
from teleport.core.transfer_types import (
    OpenDataStream as OpenDataStream,
)
from teleport.core.transfer_types import (
    OpenPart as OpenPart,
)
from teleport.core.transfer_types import (
    Outcome as Outcome,
)
from teleport.core.transfer_types import (
    PrepareDelta as PrepareDelta,
)
from teleport.core.transfer_types import (
    ReceiveBlocks as ReceiveBlocks,
)
from teleport.core.transfer_types import (
    RemoveTemp as RemoveTemp,
)
from teleport.core.transfer_types import (
    Report as Report,
)
from teleport.core.transfer_types import (
    Reread as Reread,
)
from teleport.core.transfer_types import (
    RestoredDone as RestoredDone,
)
from teleport.core.transfer_types import (
    RestoredReceive as RestoredReceive,
)
from teleport.core.transfer_types import (
    RestoredSend as RestoredSend,
)
from teleport.core.transfer_types import (
    RestoredTombstone as RestoredTombstone,
)
from teleport.core.transfer_types import (
    SendBlocks as SendBlocks,
)
from teleport.core.transfer_types import (
    SendMessage as SendMessage,
)
from teleport.core.transfer_types import (
    StatusChanged as StatusChanged,
)
from teleport.core.transfer_types import (
    StreamRecvReady as StreamRecvReady,
)
from teleport.core.transfer_types import (
    StreamSendFile as StreamSendFile,
)
from teleport.core.transfer_types import (
    SuspendTemp as SuspendTemp,
)
from teleport.core.transfer_types import (
    SyncPart as SyncPart,
)
from teleport.core.transfer_types import (
    TombstonesChanged as TombstonesChanged,
)
from teleport.core.transfer_types import (
    TransferAction as TransferAction,
)
from teleport.core.transfer_types import (
    TransferEnded as TransferEnded,
)
from teleport.core.transfer_types import (
    TransferEvent as TransferEvent,
)
from teleport.core.transfer_types import (
    TransferIdInUse as TransferIdInUse,
)
from teleport.core.transfer_types import (
    TransferInfo as TransferInfo,
)
from teleport.core.transfer_types import (
    TransferKey as TransferKey,
)
from teleport.core.transfer_types import (
    TransferMessage as TransferMessage,
)
from teleport.core.transfer_types import (
    TransferStatus as TransferStatus,
)
from teleport.core.transfer_types import (
    WriteBlock as WriteBlock,
)
from teleport.core.transfer_types import (
    _block_len as _block_len,
)
from teleport.core.transfer_types import (
    _check_age as _check_age,
)
from teleport.core.transfer_types import (
    _check_bad as _check_bad,
)
from teleport.core.transfer_types import (
    _check_bool as _check_bool,
)
from teleport.core.transfer_types import (
    _check_digest as _check_digest,
)
from teleport.core.transfer_types import (
    _check_id as _check_id,
)
from teleport.core.transfer_types import (
    _check_items as _check_items,
)
from teleport.core.transfer_types import (
    _check_optional_size as _check_optional_size,
)
from teleport.core.transfer_types import (
    _check_range as _check_range,
)
from teleport.core.transfer_types import (
    _clean_offer_names as _clean_offer_names,
)
from teleport.core.transfer_types import (
    _ConnKind as _ConnKind,
)
from teleport.core.transfer_types import (
    _copy_bitfield as _copy_bitfield,
)
from teleport.core.transfer_types import (
    _DataConn as _DataConn,
)
from teleport.core.transfer_types import (
    _Default as _Default,
)
from teleport.core.transfer_types import (
    _DoneMemo as _DoneMemo,
)
from teleport.core.transfer_types import (
    _finite_float as _finite_float,
)
from teleport.core.transfer_types import (
    _Latest as _Latest,
)
from teleport.core.transfer_types import (
    _manifest_digest as _manifest_digest,
)
from teleport.core.transfer_types import (
    _Memo as _Memo,
)
from teleport.core.transfer_types import (
    _Memory as _Memory,
)
from teleport.core.transfer_types import (
    _Peer as _Peer,
)
from teleport.core.transfer_types import (
    _Phase as _Phase,
)
from teleport.core.transfer_types import (
    _Recv as _Recv,
)
from teleport.core.transfer_types import (
    _RejectMemo as _RejectMemo,
)
from teleport.core.transfer_types import (
    _retry_delay as _retry_delay,
)
from teleport.core.transfer_types import (
    _Send as _Send,
)
from teleport.core.transfer_types import (
    _SendFile as _SendFile,
)
from teleport.core.transfer_types import (
    _Tombstone as _Tombstone,
)
from teleport.core.transfer_types import (
    _Transfer as _Transfer,
)
from teleport.core.transfer_types import (
    check_offer as check_offer,
)
from teleport.core.transfer_types import (
    mtime_ms as mtime_ms,
)


class TransferEngine:
    """Máy trạng thái truyền file của một node (sans-IO). Hợp đồng: docstring của module.

    Mọi phương thức sự kiện trả `list[TransferAction]`. `now` là thời gian monotonic (giây),
    không được nhỏ hơn mốc của lời gọi thành công trước đó. Sự kiện nhắc tới thứ engine không
    biết hay đã kết thúc (lượt, token, kết nối điều khiển cũ, `device_id` của chính máy này)
    trả `[]`: đó là chuyện đua bình thường. `restore` phải là lời gọi đầu tiên (hợp đồng mục 11).
    """

    def __init__(
        self,
        own_device_id: str,
        *,
        receiving: bool,
        delta_enabled: bool = False,
        swarm_enabled: bool = True,
        stream_enabled: bool = True,
        multi_stream_enabled: bool = True,
        max_data_streams: int = DEFAULT_LARGE_STREAMS,
    ) -> None:
        self._own_id = validate_device_id(own_device_id)
        self._receiving = _check_bool("receiving", receiving)
        self._delta_enabled = _check_bool("delta_enabled", delta_enabled)
        self._swarm_enabled = _check_bool("swarm_enabled", swarm_enabled)
        self._stream_enabled = _check_bool("stream_enabled", stream_enabled)
        self._multi_stream_enabled = _check_bool("multi_stream_enabled", multi_stream_enabled)
        self._max_data_streams = max(1, min(int(max_data_streams), 4))
        self._peers: dict[str, _Peer] = {}
        self._transfers: dict[TransferKey, _Transfer] = {}  # lượt chưa kết thúc, thứ tự tạo
        self._conns: dict[int, _DataConn] = {}  # mọi kết nối dữ liệu đang theo dõi
        self._suspended: set[TransferKey] = set()  # lượt nhận đã `suspend_receiving`: im lặng với chúng
        self._last_now: float | None = None  # None: chưa có lời gọi thành công nào (`restore` còn gọi được)
        self._next_token = 1
        self._next_order = 1
        self._next_check_id = 1
        self._actions: list[TransferAction] = []
        self._reports: list[TransferAction] = []
        self._tombstones_changed = False  # lời gọi này đã đổi tập bia mộ → `TombstonesChanged`

    @property
    def receiving(self) -> bool:
        """Máy này có nhận file không (A3); chỉ áp cho `offer` mới."""
        return self._receiving

    @receiving.setter
    def receiving(self, value: bool) -> None:
        self._receiving = _check_bool("receiving", value)

    @property
    def delta_enabled(self) -> bool:
        """Bật/tắt chế độ dò và tái sử dụng khối bản nền (Smart Delta)."""
        return self._delta_enabled

    @delta_enabled.setter
    def delta_enabled(self, value: bool) -> None:
        self._delta_enabled = _check_bool("delta_enabled", value)

    @property
    def swarm_enabled(self) -> bool:
        """Bật/tắt chế độ Chuyền tay nội bộ (LAN Swarm) cho lượt nhiều máy."""
        return self._swarm_enabled

    @swarm_enabled.setter
    def swarm_enabled(self, value: bool) -> None:
        self._swarm_enabled = _check_bool("swarm_enabled", value)

    def info(self, key: TransferKey) -> TransferInfo | None:
        """Bản chụp lượt `key`; None nếu không biết hoặc đã kết thúc."""
        if not isinstance(key, TransferKey):
            return None
        t = self._transfers.get(key)
        if t is None:
            return None
        return self._info(t, self._status(t, self._has_older_send(t)))

    def offer_of(self, key: TransferKey) -> Offer | None:
        """`Offer` gốc của lượt chưa kết thúc `key`, hoặc None."""
        if not isinstance(key, TransferKey):
            return None
        t = self._transfers.get(key)
        return None if t is None else t.offer

    def selected_indices_of(self, key: TransferKey) -> tuple[int, ...] | None:
        """Danh sách chỉ số tệp được chọn (`selective-v1`) của lượt nhận `key`, hoặc None."""
        if not isinstance(key, TransferKey):
            return None
        t = self._transfers.get(key)
        if not isinstance(t, _Recv):
            return None
        return t.selected_indices

    def first_selected_index_of(self, key: TransferKey) -> int:
        """Chỉ số tệp đầu tiên cần nhận của lượt nhận `key`."""
        if not isinstance(key, TransferKey):
            return 0
        t = self._transfers.get(key)
        if not isinstance(t, _Recv):
            return 0
        return t.first_selected_index()

    def next_selected_index_of(self, key: TransferKey, after: int) -> int | None:
        """Chỉ số tệp tiếp theo cần nhận sau `after` của lượt nhận `key`, hoặc None nếu hết."""
        if not isinstance(key, TransferKey):
            return None
        t = self._transfers.get(key)
        if not isinstance(t, _Recv):
            return None
        return t.next_selected_index(after)

    def transfers(self) -> tuple[TransferInfo, ...]:
        """Mọi lượt chưa kết thúc, theo thứ tự tạo."""
        result: list[TransferInfo] = []
        seen_send: set[str] = set()
        for t in self._transfers.values():
            older = False
            if isinstance(t, _Send):
                older = t.key.device_id in seen_send
                seen_send.add(t.key.device_id)
            result.append(self._info(t, self._status(t, older)))
        return tuple(result)

    def promised_bytes(self) -> int:
        """Số byte đã hứa nhận: lượt đang hỏi người dùng (cả lượt) và lượt đang chạy (phần còn lại)."""
        total = 0
        for t in self._transfers.values():
            if isinstance(t, _Recv):
                if t.phase is _Phase.ASKING:
                    total += t.total_size
                elif t.phase is _Phase.RUNNING:
                    total += t.total_size - t.verified_bytes - t.have_bytes - t.pending_bytes
        return total

    def has_accepted_receives(self) -> bool:
        """Còn lượt nhận đã chấp nhận (kể cả lượt khôi phục, đang nối lại, chưa `temp_created`).

        Lượt nhận đang xếp hàng, đang kiểm chỗ trống hay đang hỏi người dùng không tính: đổi thư
        mục nhận lúc chỉ còn chúng thì gọi `recheck_space`.
        """
        return any(
            isinstance(t, _Recv) and t.phase not in (_Phase.QUEUED, _Phase.CHECKING, _Phase.ASKING)
            for t in self._transfers.values()
        )

    def next_wakeup(self) -> float | None:
        """Hạn sớm nhất cần `tick`; None nếu không có. TTL của bảng nhớ không được tính."""
        import teleport.core.transfer as _transfer

        times: list[float] = []
        for peer in self._peers.values():
            times.extend(conn.deadline for conn in peer.pending)
            for t in peer.transfers.values():
                if t.paused:
                    continue
                if isinstance(t, _Send):
                    if t.retry_at is not None:
                        times.append(t.retry_at)
                    continue
                if t.resume_at is not None:
                    times.append(t.resume_at)
                if t.open_wait_at is not None:
                    times.append(t.open_wait_at)
            if (
                peer.control is None
                and peer.offline_since is not None
                and any(not t.paused for t in peer.transfers.values())
            ):
                times.append(peer.offline_since + _transfer.RECONNECT_GRACE)
        return min(times) if times else None

    def control_up(
        self,
        device_id: str,
        control_id: int,
        client: bool,
        now: float,
        *,
        peer_caps: frozenset[str] = frozenset(),
    ) -> list[TransferAction]:
        """Có kết nối điều khiển `control_id` (đầu tiên hay thay thế): đồng bộ lại (protocol §6.3).

        `client`: máy này đã mở kết nối đó (kết nối dữ liệu đi theo chiều này, protocol §4.1).
        Trước khi đồng bộ lại, lượt khôi phục có tuổi ≥ `RECONNECT_GRACE` của thiết bị này hết hạn
        như ở `tick` (Q3 không phụ thuộc thứ tự gọi), nên `cancel{expired}` của nó đi ngay sau đó.
        Lượt nhận chưa `temp_created` không được gửi `accept`/`resume`.
        """
        validate_device_id(device_id)
        _check_id("control_id", control_id)
        _check_bool("client", client)
        now = self._check_now(now)
        self._accept_now(now)
        if device_id == self._own_id:
            return []
        peer = self._peers.get(device_id)
        if peer is not None and peer.control is not None and peer.control[0] == control_id:
            return []
        if peer is None:
            peer = self._peers[device_id] = _Peer(device_id)
        for t in list(peer.transfers.values()):
            if t.expire_restored:
                self._expire(t, now)
        self._drop_data(peer)
        peer.control = (control_id, client)
        peer.caps = frozenset(peer_caps)
        peer.max_seq = 0
        peer.next_seq = 1
        for t in peer.transfers.values():
            if isinstance(t, _Send):
                t.latest = None
                t.stream_seq = 0
                t.stream_files_sent.clear()
            else:
                t.sent_resume = False
                t.last_resume = None
                t.stream_seq = 0
        peer.offline_since = None
        peer.open_failures = 0
        peer.unreachable_reported = False
        for transfer_id, reason in peer.memory.take_unsent(now):
            self._send(peer, Cancel(transfer_id, reason))
            self._tombstones_changed = True  # cờ `unsent` đã đổi
        sends = [t for t in peer.transfers.values() if isinstance(t, _Send)]
        for s in sends:
            self._send(peer, s.offer)
        for s in sends:
            for index in sorted(s.states):
                state = s.states[index]
                if state.root is not None and not s.verified[index]:
                    self._send(peer, Complete(s.key.transfer_id, index, state.root.hex()))
        running = peer.running
        if running is not None and running.created:
            self._send(peer, running.make_accept())
            if not running.swarm_active and _stream.peer_supports_stream(self, peer):
                if not running.stream_mode:
                    _stream.stream_adopt_restored_recv(self, peer, running, now)
                if not running.paused:
                    _stream.stream_resync_recv(self, peer, running, now)
            elif (
                not running.paused
                and not running.delta_pending
                and (not running.swarm_active or running.n_f == 0 or running.have_count == running.n_f)
            ):
                self._request_resume(peer, running, now)
        return self._finish()

    def control_lost(self, device_id: str, control_id: int, now: float) -> list[TransferAction]:
        """Kết nối điều khiển `control_id` đã mất; là kết nối hiện tại thì chờ nối lại (protocol §6.2)."""
        validate_device_id(device_id)
        _check_id("control_id", control_id)
        now = self._check_now(now)
        self._accept_now(now)
        peer = self._current_peer(device_id, control_id)
        if peer is None:
            return []
        peer.control = None
        self._drop_data(peer)
        running = peer.running
        if running is not None:
            if running.stream_mode:
                _stream.stream_suspend_flush(self, peer, running)
            elif running.unbatched:
                self._push_batch(peer, running)
        if peer.transfers:
            peer.offline_since = now
        return self._finish()

    def message(
        self, device_id: str, control_id: int, msg: TransferMessage, now: float
    ) -> list[TransferAction]:
        """Message truyền file (đã qua `parse_message`) tới trên kết nối điều khiển `control_id`."""
        validate_device_id(device_id)
        _check_id("control_id", control_id)
        if not isinstance(msg, _TRANSFER_MESSAGE_TYPES):
            raise TypeError(f"không phải message truyền file: {type(msg).__name__}")
        now = self._check_now(now)
        self._accept_now(now)
        peer = self._current_peer(device_id, control_id)
        if peer is None:
            return []
        if (
            isinstance(msg, Offer | Complete | Cancel | DeltaMatch | TransferPause | TransferResume)
            and TransferKey(device_id, Direction.RECEIVE, msg.transfer_id) in self._suspended
        ):
            return []  # S1: lượt nhận đã tạm dừng, máy gửi phải thấy mất kết nối rồi nối lại
        if (
            isinstance(
                msg,
                Accept | Reject | Resume | Verified | Cancel | DeltaProbe | TransferPause | TransferResume,
            )
            and TransferKey(device_id, Direction.SEND, msg.transfer_id) in self._suspended
        ):
            return []  # lượt gửi đã tạm dừng, không gửi `cancel` hay xử lý message đến muộn
        if isinstance(msg, Offer):
            self._on_offer(peer, msg, now)
        elif isinstance(msg, Complete):
            self._on_complete(peer, msg, now)
        elif isinstance(msg, Accept):
            self._on_accept(peer, msg)
        elif isinstance(msg, Reject):
            self._on_reject(peer, msg)
        elif isinstance(msg, Resume):
            self._on_resume(peer, msg, now)
        elif isinstance(msg, Verified):
            self._on_verified(peer, msg, now)
        elif isinstance(msg, DeltaProbe):
            self._on_delta_probe(peer, msg, now)
        elif isinstance(msg, DeltaMatch):
            self._on_delta_match(peer, msg)
        elif isinstance(msg, TransferPause):
            self._on_pause(peer, msg)
        elif isinstance(msg, TransferResume):
            self._on_resume_transfer(peer, msg, now)
        else:
            self._on_cancel(peer, msg, now)
        return self._finish()

    def pause_transfer(
        self, key: TransferKey, now: float, *, notify_peer: bool = True
    ) -> list[TransferAction]:
        """Tạm dừng thủ công một lượt đang truyền (`pause-v1`, hoặc tạm dừng cục bộ với peer cũ)."""
        if not isinstance(key, TransferKey):
            raise TypeError("key phải là TransferKey")
        validate_device_id(key.device_id)
        if not isinstance(key.direction, Direction):
            raise ValueError("direction phải là Direction")
        validate_transfer_id(key.transfer_id)
        _check_bool("notify_peer", notify_peer)
        now = self._check_now(now)
        self._accept_now(now)
        t = self._transfers.get(key)
        if t is None or t.paused:
            return []
        if isinstance(t, _Recv) and t.phase is not _Phase.RUNNING:
            return []
        peer = self._peers[key.device_id]
        self._apply_pause(peer, t)
        if notify_peer and peer.control is not None:
            self._send(peer, TransferPause(key.transfer_id))
        return self._finish()

    def resume_transfer(
        self, key: TransferKey, now: float, *, notify_peer: bool = True
    ) -> list[TransferAction]:
        """Tiếp tục một lượt đang ở trạng thái `PAUSED`."""
        if not isinstance(key, TransferKey):
            raise TypeError("key phải là TransferKey")
        validate_device_id(key.device_id)
        if not isinstance(key.direction, Direction):
            raise ValueError("direction phải là Direction")
        validate_transfer_id(key.transfer_id)
        _check_bool("notify_peer", notify_peer)
        now = self._check_now(now)
        self._accept_now(now)
        t = self._transfers.get(key)
        if t is None or not t.paused:
            return []
        peer = self._peers[key.device_id]
        self._apply_resume(peer, t, now, notify_peer=notify_peer)
        return self._finish()

    def prioritize_queued(self, key: TransferKey, now: float) -> list[TransferAction]:
        """Đẩy một lượt gửi đang xếp hàng (`QUEUED`) lên đầu hàng chờ sau lượt đang chạy."""
        if not isinstance(key, TransferKey):
            raise TypeError("key phải là TransferKey")
        validate_device_id(key.device_id)
        if not isinstance(key.direction, Direction):
            raise ValueError("direction phải là Direction")
        validate_transfer_id(key.transfer_id)
        now = self._check_now(now)
        self._accept_now(now)
        t = self._transfers.get(key)
        if not isinstance(t, _Send) or t.accepted or not self._has_older_send(t):
            return []
        peer = self._peers[key.device_id]
        # Giữ nguyên lượt gửi đầu tiên (đang chạy/đang chờ nhận), đưa `t` ngay sau nó.
        first_send_seen = False
        reordered_peer: dict[tuple[Direction, str], _Transfer] = {}
        inserted = False
        target_pkey = (key.direction, key.transfer_id)
        for pkey, item in peer.transfers.items():
            if pkey == target_pkey:
                continue
            reordered_peer[pkey] = item
            if isinstance(item, _Send) and not first_send_seen:
                first_send_seen = True
                reordered_peer[target_pkey] = t
                inserted = True
        if not inserted:
            reordered_peer[target_pkey] = t
        peer.transfers = reordered_peer

        first_send_seen = False
        reordered_all: dict[TransferKey, _Transfer] = {}
        inserted = False
        for tkey, item in self._transfers.items():
            if tkey == key:
                continue
            reordered_all[tkey] = item
            if isinstance(item, _Send) and item.key.device_id == key.device_id and not first_send_seen:
                first_send_seen = True
                reordered_all[key] = t
                inserted = True
        if not inserted:
            reordered_all[key] = t
        self._transfers = reordered_all
        return self._finish()

    def _apply_pause(self, peer: _Peer, t: _Transfer) -> None:
        t.paused = True
        if t.conn is not None:
            self._close_conn(t.conn)
        if t.stream_mode:
            t.stream_seq = 0
            t.stream_retry_msg = None
            if isinstance(t, _Send):
                t.stream_files_sent.clear()
            self._emit(CloseDataStreams(peer.device_id, t.key.transfer_id))
        if isinstance(t, _Send):
            t.retry_at = None
            t.retry_msg = None
            return
        t.resume_at = None
        t.open_wait_at = None
        t.want_resume = False
        t.last_resume = None
        if t.stream_mode:
            _stream.stream_suspend_flush(self, peer, t)
        elif t.unbatched:
            self._push_batch(peer, t)

    def _apply_resume(self, peer: _Peer, t: _Transfer, now: float, *, notify_peer: bool) -> None:
        t.paused = False
        if notify_peer and peer.control is not None:
            self._send(peer, TransferResume(t.key.transfer_id))
        if isinstance(t, _Recv):
            if t.stream_mode:
                if t.phase is _Phase.RUNNING and peer.control is not None and t.created:
                    _stream.stream_resync_recv(self, peer, t, now)
                return
            if (
                t.phase is _Phase.RUNNING
                and peer.control is not None
                and t.created
                and not t.delta_pending
                and not t.rereading
                and not t.finalizing
            ):
                self._request_resume(peer, t, now)
            return
        if not notify_peer and peer.control is not None:
            self._resume_send_now(peer, t)

    def _on_pause(self, peer: _Peer, msg: TransferPause) -> None:
        t = self._find_any(peer, msg.transfer_id)
        if t is None or t.paused:
            return
        if isinstance(t, _Recv) and t.phase is not _Phase.RUNNING:
            return
        self._apply_pause(peer, t)

    def _on_resume_transfer(self, peer: _Peer, msg: TransferResume, now: float) -> None:
        t = self._find_any(peer, msg.transfer_id)
        if t is None:
            return
        if not t.paused:
            # Nếu `TransferPause` trước đó đến lúc bên nhận chưa vào `_Phase.RUNNING` (nên bị bỏ
            # qua), bên gửi có thể đã bỏ qua `Resume` khi đang tạm dừng; đồng bộ lại ngay để
            # tránh treo cả hai phía.
            if isinstance(t, _Recv) and t.phase is _Phase.RUNNING and peer.control is not None and t.created:
                self._apply_resume(peer, t, now, notify_peer=False)
            return
        self._apply_resume(peer, t, now, notify_peer=False)

    def cancel(self, key: TransferKey, now: float) -> list[TransferAction]:
        """Người dùng hủy lượt `key` (ở trạng thái nào cũng được)."""
        if not isinstance(key, TransferKey):
            raise TypeError("key phải là TransferKey")
        validate_device_id(key.device_id)
        if not isinstance(key.direction, Direction):
            raise ValueError("direction phải là Direction")
        validate_transfer_id(key.transfer_id)
        now = self._check_now(now)
        self._accept_now(now)
        t = self._transfers.get(key)
        if t is None:
            return []
        peer = self._peers[key.device_id]
        if isinstance(t, _Recv) and t.phase is not _Phase.RUNNING:
            self._reject(peer, t, Reject(key.transfer_id, RejectReason.USER), now)
        else:
            self._fail(t, CancelReason.USER, None, now)
        return self._finish()

    def tick(self, now: float) -> list[TransferAction]:
        """Xử lý mọi hạn ≤ `now`, theo `device_id` tăng dần rồi theo thứ tự tạo."""
        import teleport.core.transfer as _transfer

        now = self._check_now(now)
        self._accept_now(now)
        for device_id in sorted(self._peers):
            peer = self._peers[device_id]
            for conn in list(peer.pending):
                if conn.deadline <= now:
                    self._close_conn(conn)
            for t in list(peer.transfers.values()):
                if t.paused:
                    continue
                if isinstance(t, _Send):
                    if t.retry_at is not None and t.retry_at <= now:
                        t.retry_at = None
                        if t.stream_mode and t.stream_retry_msg is not None:
                            smsg = t.stream_retry_msg
                            t.stream_retry_msg = None
                            if peer.control is not None and peer.control[1] and t.stream_seq == smsg.seq:
                                self._emit(OpenDataStream(device_id, peer.control[0], smsg))
                        else:
                            msg = t.retry_msg
                            t.retry_msg = None
                            if (
                                msg is not None
                                and peer.control is not None
                                and peer.control[1]
                                and t.conn is None
                                and self._latest_is(t, msg.file_index, msg.resume_seq)
                            ):
                                self._emit(OpenData(device_id, peer.control[0], msg))
                    continue
                if t.open_wait_at is not None and t.open_wait_at <= now:
                    # Máy này là server mà không có `data_open` khớp `resume` vừa gửi: hẹn `resume`
                    # mới theo lịch §6.2 (như `outgoing_data_failed`), không tăng `open_failures`.
                    t.open_wait_at = None
                    t.idle_rounds += 1
                    t.resume_at = now + _retry_delay(t.idle_rounds)
                if t.resume_at is not None and t.resume_at <= now:
                    t.resume_at = None
                    if t.stream_mode and t.stream_retry_msg is not None:
                        smsg = t.stream_retry_msg
                        t.stream_retry_msg = None
                        if (
                            t.phase is _Phase.RUNNING
                            and peer.control is not None
                            and peer.control[1]
                            and t.stream_seq == smsg.seq
                        ):
                            self._emit(OpenDataStream(device_id, peer.control[0], smsg))
                    elif t.phase is _Phase.RUNNING:
                        self._request_resume(peer, t, now)
            if (
                peer.control is None
                and peer.offline_since is not None
                and peer.transfers
                and now >= peer.offline_since + _transfer.RECONNECT_GRACE
            ):
                for t in list(peer.transfers.values()):
                    if not t.paused:
                        self._expire(t, now)
            peer.memory.prune(now)
        return self._finish()

    def _check_now(self, now: object) -> float:
        if isinstance(now, bool) or not isinstance(now, int | float):
            raise TypeError("now phải là số giây (đồng hồ monotonic)")
        value = _finite_float(now)
        if value is None:
            raise ValueError("now phải là số hữu hạn")
        if self._last_now is not None and value < self._last_now:
            raise ValueError("now không được giảm")
        return value

    def _check_new_data_id(self, data_id: int) -> None:
        if data_id in self._conns:
            raise ValueError(f"data_id {data_id} đang được theo dõi")

    def _check_peer_id(self, device_id: object) -> str:
        """`device_id` của dữ liệu khôi phục: hợp lệ và không phải máy này (sai → ValueError)."""
        device_id = validate_device_id(device_id)
        if device_id == self._own_id:
            raise ValueError("dữ liệu khôi phục không được nhắc tới chính máy này")
        return device_id

    def _accept_now(self, now: float) -> None:
        """Mọi kiểm tra đã qua: ghi mốc `now`, bắt đầu gom hành động của lời gọi này."""
        self._last_now = now
        self._actions = []
        self._reports = []
        self._tombstones_changed = False

    def _emit(self, action: TransferAction) -> None:
        self._actions.append(action)

    def _report(self, event: TransferEvent) -> None:
        self._reports.append(Report(event))

    def _send(self, peer: _Peer, msg: TransferMessage) -> None:
        assert peer.control is not None
        self._emit(SendMessage(peer.device_id, peer.control[0], msg))

    def _order(self) -> int:
        order = self._next_order
        self._next_order += 1
        return order

    def _remember(self, peer: _Peer, direction: Direction, transfer_id: str, memo: _Memo) -> None:
        """Ghi vào bảng nhớ; tập bia mộ đổi thì lời gọi này kết thúc bằng `TombstonesChanged`."""
        if peer.memory.put(direction, transfer_id, memo):
            self._tombstones_changed = True

    def _finish(self) -> list[TransferAction]:
        """Kết thúc lời gọi: hành động, rồi `Report`, rồi `StatusChanged` (G5)."""
        statuses: list[TransferAction] = []
        seen_send: set[str] = set()
        for t in self._transfers.values():
            older = False
            if isinstance(t, _Send):
                older = t.key.device_id in seen_send
                seen_send.add(t.key.device_id)
            status = self._status(t, older)
            if status is not t.reported:
                t.reported = status
                statuses.append(Report(StatusChanged(t.key, status)))
        if self._tombstones_changed:
            self._tombstones_changed = False
            self._actions.append(TombstonesChanged())
        result = [*self._actions, *self._reports, *statuses]
        self._actions = []
        self._reports = []
        return result

    def _peer(self, device_id: str) -> _Peer:
        """Trạng thái của thiết bị `device_id`, tạo mới nếu chưa có."""
        peer = self._peers.get(device_id)
        if peer is None:
            peer = self._peers[device_id] = _Peer(device_id)
        return peer

    def _current_peer(self, device_id: str, control_id: int) -> _Peer | None:
        """Thiết bị nếu `control_id` là kết nối điều khiển hiện tại của nó; không thì None."""
        if device_id == self._own_id:
            return None
        peer = self._peers.get(device_id)
        if peer is None or peer.control is None or peer.control[0] != control_id:
            return None
        return peer

    def _lookup(
        self, device_id: str, direction: Direction, transfer_id: str
    ) -> tuple[_Peer, _Transfer] | None:
        if device_id == self._own_id:
            return None
        peer = self._peers.get(device_id)
        if peer is None:
            return None
        t = peer.transfers.get((direction, transfer_id))
        return None if t is None else (peer, t)

    def _running_recv(self, device_id: str, transfer_id: str) -> tuple[_Peer, _Recv] | None:
        found = self._lookup(device_id, Direction.RECEIVE, transfer_id)
        if found is None:
            return None
        peer, t = found
        if not isinstance(t, _Recv) or t.phase is not _Phase.RUNNING:
            return None
        return peer, t

    @staticmethod
    def _find_any(peer: _Peer, transfer_id: str) -> _Transfer | None:
        """Lượt chưa kết thúc mang `transfer_id`, chiều nào cũng được (`cancel`, `data_open`)."""
        t = peer.transfers.get((Direction.SEND, transfer_id))
        return t if t is not None else peer.transfers.get((Direction.RECEIVE, transfer_id))

    def _receiving_conn(self, device_id: str, data_id: int) -> _DataConn | None:
        conn = self._conns.get(data_id)
        if conn is None or conn.device_id != device_id or conn.kind is not _ConnKind.RECEIVING:
            return None
        return conn

    @staticmethod
    def _latest_is(t: _Send, file_index: int, seq: int) -> bool:
        latest = t.latest
        return latest is not None and latest.file_index == file_index and latest.seq == seq

    @staticmethod
    def _recv_matches(t: _Recv, msg: DataOpen) -> bool:
        """`data_open` khớp `resume` gần nhất (không đủ bit) mà máy này đã gửi trên kết nối hiện tại."""
        return (
            t.phase is _Phase.RUNNING
            and not t.paused
            and t.created  # chưa `temp_created` thì chưa có `resume` nào: `data_open` → `CloseData`
            and msg.file_index == t.file_index
            and t.last_resume == (msg.file_index, msg.resume_seq, False)
        )

    def _outgoing_target(self, peer: _Peer | None, control_id: int, msg: DataOpen) -> _Transfer | None:
        """Lượt mà kết quả `OpenData` thuộc về, nếu nó vẫn khớp `resume` mới nhất; không thì None."""
        if peer is None or peer.control != (control_id, True):
            return None
        t = self._find_any(peer, msg.transfer_id)
        if isinstance(t, _Send):
            latest = t.latest
            if (
                not t.paused
                and self._latest_is(t, msg.file_index, msg.resume_seq)
                and latest is not None
                and not latest.full
            ):
                return t
            return None
        if isinstance(t, _Recv) and self._recv_matches(t, msg):
            return t
        return None

    def _has_older_send(self, t: _Transfer) -> bool:
        if not isinstance(t, _Send):
            return False
        for other in self._peers[t.key.device_id].transfers.values():
            if other is t:
                return False
            if isinstance(other, _Send):
                return True
        return False

    def _status(self, t: _Transfer, older_send: bool) -> TransferStatus:
        import teleport.core.transfer as _transfer

        peer = self._peers[t.key.device_id]
        failing = (
            peer.control is not None
            and peer.control[1]
            and peer.open_failures >= _transfer.DATA_FAIL_REPORT_AFTER
        )
        if isinstance(t, _Send):
            if t.paused:
                return TransferStatus.PAUSED
            if peer.control is None:
                return TransferStatus.RECONNECTING
            if t.accepted:
                return TransferStatus.RECONNECTING if failing else TransferStatus.TRANSFERRING
            return TransferStatus.QUEUED if older_send else TransferStatus.WAITING
        if t.phase is _Phase.QUEUED:
            return TransferStatus.QUEUED
        if t.phase is not _Phase.RUNNING:
            return TransferStatus.WAITING
        if t.paused:
            return TransferStatus.PAUSED
        if peer.control is None:
            return TransferStatus.RECONNECTING
        if t.stream_mode:
            if _stream.stream_is_verifying(t):
                return TransferStatus.VERIFYING
            return TransferStatus.RECONNECTING if failing else TransferStatus.TRANSFERRING
        if t.rereading or t.finalizing:
            return TransferStatus.VERIFYING
        return TransferStatus.RECONNECTING if failing else TransferStatus.TRANSFERRING

    def _info(self, t: _Transfer, status: TransferStatus) -> TransferInfo:
        unsynced = 0
        if isinstance(t, _Send):
            file_index = t.verified_count
            in_flight_indices = t.states.keys() | t.swarm_bytes.keys()
            in_flight_done = sum(
                max(
                    t.states[idx].sent_bytes if idx in t.states else 0,
                    t.swarm_bytes.get(idx, 0),
                )
                for idx in in_flight_indices
                if not t.verified[idx]
            )
            done = t.verified_bytes + in_flight_done
        elif t.stream_mode:
            file_index = t.file_index
            have_b, pend_b = _stream.stream_recv_bytes(t)
            done = t.verified_bytes + have_b
            unsynced = pend_b
        else:
            file_index = t.file_index
            done = t.verified_bytes + t.have_bytes
            unsynced = t.pending_bytes
        swarm = t.offer.swarm
        return TransferInfo(
            t.key,
            status,
            t.offer.files,
            t.names,
            file_index,
            done,
            t.total_size,
            unsynced,
            t.delta_reused_bytes,
            None if swarm is None else swarm.group_id,
            0 if swarm is None else len(swarm.peers),
        )

    def _default_file_index(self, t: _Transfer) -> int | None:
        n = len(t.offer.files)
        if isinstance(t, _Recv):
            return t.file_index if t.phase is _Phase.RUNNING and t.file_index < n else None
        if not t.served:
            return None
        index = t.verified.find(0)
        return None if index < 0 else index

    def _add_transfer(self, peer: _Peer, t: _Transfer) -> None:
        peer.transfers[(t.key.direction, t.key.transfer_id)] = t
        self._transfers[t.key] = t

    def _end(
        self,
        t: _Transfer,
        outcome: Outcome,
        *,
        reason: str | None = None,
        by_peer: bool = False,
        detail: FailureDetail | None = None,
        file_index: int | _Default | None = _Default.INDEX,
        reject: Reject | None = None,
        advance: bool = True,
    ) -> None:
        """Gỡ lượt: đóng kết nối dữ liệu, bỏ lịch, `RemoveTemp` nếu sở hữu, `TransferEnded`.

        `SUSPENDED` thay `RemoveTemp` bằng `SyncPart` (khối chưa vào lô) rồi `SuspendTemp`.
        """
        peer = self._peers[t.key.device_id]
        index: int | None
        if isinstance(file_index, _Default):
            index = self._default_file_index(t)
        elif file_index is not None and 0 <= file_index < len(t.offer.files):
            index = file_index
        else:
            index = None
        status = t.reported if t.reported is not None else self._status(t, self._has_older_send(t))
        info = self._info(t, status)
        if t.conn is not None:
            self._close_conn(t.conn)
        if t.stream_mode:
            t.stream_seq = 0
            t.stream_retry_msg = None
            if isinstance(t, _Send):
                t.stream_files_sent.clear()
            self._emit(CloseDataStreams(peer.device_id, t.key.transfer_id))
        for conn in [c for c in peer.pending if c.key == t.key]:
            self._close_conn(conn)
        if isinstance(t, _Send):
            t.retry_at = None
            t.retry_msg = None
        else:
            t.resume_at = None
            t.open_wait_at = None
            if t.owns_temp:
                t.owns_temp = False
                if outcome is Outcome.SUSPENDED:
                    if t.stream_mode:
                        _stream.stream_suspend_flush(self, peer, t)
                    elif t.unbatched:
                        self._push_batch(peer, t)  # `MARK` của các khối đã ghi bền trước khi dừng
                    self._emit(SuspendTemp(peer.device_id, t.key.transfer_id))
                else:
                    keep = outcome is Outcome.DONE
                    self._emit(RemoveTemp(peer.device_id, t.key.transfer_id, keep_record=keep))
            if t in peer.offers:
                peer.offers.remove(t)
            if peer.running is t:
                peer.running = None
        del peer.transfers[(t.key.direction, t.key.transfer_id)]
        del self._transfers[t.key]
        self._report(
            TransferEnded(
                t.key,
                outcome,
                reason,
                by_peer,
                detail,
                index,
                reject,
                info,
                t.delta_reused_bytes,
            )
        )
        if not peer.transfers:
            peer.offline_since = None
        if isinstance(t, _Recv) and advance:
            self._advance_queue(peer)

    def _tombstone(self, peer: _Peer, t: _Transfer, reason: str, unsent: bool, now: float) -> None:
        memo = _Tombstone(reason, unsent, now, self._order())
        self._remember(peer, t.key.direction, t.key.transfer_id, memo)

    def _fail(
        self,
        t: _Transfer,
        reason: str,
        detail: FailureDetail | None,
        now: float,
        *,
        file_index: int | _Default | None = _Default.INDEX,
    ) -> None:
        """Máy này phát hiện lỗi hay người dùng hủy: `cancel` (nếu có kết nối), bia mộ, kết thúc."""
        peer = self._peers[t.key.device_id]
        unsent = peer.control is None
        if not unsent:
            self._send(peer, Cancel(t.key.transfer_id, reason))
        self._tombstone(peer, t, reason, unsent, now)
        self._end(t, Outcome.CANCELLED, reason=reason, detail=detail, file_index=file_index)

    def _peer_cancel(self, t: _Transfer, reason: str, now: float) -> None:
        """Máy kia hủy: không gửi gì, bia mộ mang lý do của nó."""
        self._tombstone(self._peers[t.key.device_id], t, reason, False, now)
        self._end(t, Outcome.CANCELLED, reason=reason, by_peer=True)

    def _expire(self, t: _Transfer, now: float) -> None:
        """Hết hạn chờ nối lại (protocol §6.2): bia mộ `expired`, gửi `cancel` ở lần `control_up` sau."""
        self._tombstone(self._peers[t.key.device_id], t, CancelReason.EXPIRED, True, now)
        self._end(t, Outcome.CANCELLED, reason=CancelReason.EXPIRED, advance=False)

    def _reject(self, peer: _Peer, t: _Recv, rej: Reject, now: float) -> None:
        """Máy này từ chối `offer` đang chờ: gửi (nếu có kết nối), nhớ, kết thúc REJECTED."""
        if peer.control is not None:
            self._send(peer, rej)
        self._remember(peer, Direction.RECEIVE, t.key.transfer_id, _RejectMemo(rej, now, self._order()))
        self._end(t, Outcome.REJECTED, reason=rej.reason, file_index=rej.file_index, reject=rej)

    # ---- Gắn từ _restore ----
    export_tombstones = _restore.export_tombstones
    restore = _restore.restore
    suspend_receiving = _restore.suspend_receiving
    suspend_sends = _restore.suspend_sends
    _check_restored_receive = _restore._check_restored_receive
    _check_restored_send = _restore._check_restored_send
    _offline_since = staticmethod(_restore._offline_since)
    # ---- Gắn từ _data ----
    incoming_data = _data.incoming_data
    outgoing_data = _data.outgoing_data
    outgoing_data_failed = _data.outgoing_data_failed
    data_closed = _data.data_closed
    block_read = _data.block_read
    block_received = _data.block_received
    block_bad = _data.block_bad
    _register = _data._register
    _forget_conn = _data._forget_conn
    _close_conn = _data._close_conn
    _drop_data = _data._drop_data
    _attach_serving = _data._attach_serving
    _attach_receiving = _data._attach_receiving
    _incoming_send = _data._incoming_send
    # ---- Gắn từ _sender ----
    send = _sender.send
    send_delta_probe = _sender.send_delta_probe
    delta_checked = _sender.delta_checked
    swarm_send_progress = _sender.swarm_send_progress
    swarm_send_complete = _sender.swarm_send_complete
    source_checked = _sender.source_checked
    source_failed = _sender.source_failed
    _on_accept = _sender._on_accept
    _on_reject = _sender._on_reject
    _on_cancel = _sender._on_cancel
    _on_verified = _sender._on_verified
    _mark_verified = _sender._mark_verified
    _on_resume = _sender._on_resume
    _resume_send_now = _sender._resume_send_now
    # ---- Gắn từ _receiver ----
    space_checked = _receiver.space_checked
    recheck_space = _receiver.recheck_space
    decide = _receiver.decide
    temp_created = _receiver.temp_created
    delta_done = _receiver.delta_done
    synced = _receiver.synced
    reread_done = _receiver.reread_done
    swarm_block_flushed = _receiver.swarm_block_flushed
    swarm_fallback_to_direct = _receiver.swarm_fallback_to_direct
    finalized = _receiver.finalized
    storage_failed = _receiver.storage_failed
    _on_offer = _receiver._on_offer
    _check_space = _receiver._check_space
    _emit_check_space = _receiver._emit_check_space
    _accept_offer = _receiver._accept_offer
    _advance_queue = _receiver._advance_queue
    _fail_done = _receiver._fail_done
    _on_complete = _receiver._on_complete
    _on_delta_probe = _receiver._on_delta_probe
    _on_delta_match = _receiver._on_delta_match
    _start_file = _receiver._start_file
    _request_resume = _receiver._request_resume
    _send_resume = _receiver._send_resume
    _push_batch = _receiver._push_batch
    _bad_block = _receiver._bad_block
    _maybe_reread = _receiver._maybe_reread
    # ---- Gắn từ _stream (`stream-v1` / `multi-stream-v1`) ----
    stream_block_read = _stream.stream_block_read
    stream_block_received = _stream.stream_block_received
    stream_block_bad = _stream.stream_block_bad
    stream_recover_recv = _stream.stream_recover_recv
    stream_send_disconnected = _stream.stream_send_disconnected
    outgoing_stream_opened = _stream.outgoing_stream_opened
    outgoing_stream_failed = _stream.outgoing_stream_failed
