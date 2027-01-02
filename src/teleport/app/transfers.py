"""Quản lý lượt truyền file của một node: chạy `core.transfer.TransferEngine` trên kết nối thật.

`TransferManager` (chỉ `Node` tạo, lấy qua `node.transfers`) thực thi hành động của **một**
`TransferEngine` cho cả node theo hợp đồng ở docstring `core/transfer.py`; mọi chính sách (kiểm
`data_open`, `seq`, lịch thử lại, nhịp `fsync`, luật khối sai, bia mộ, chờ nối lại) nằm ở engine.
Ở đây chỉ có I/O:

- **Gọi engine** (`_call`): đọc `now = loop.time()` ngay lúc gọi (kể cả lời gọi bị hoãn, kết quả
  giao sau, `call_soon` của tự nhận), rồi thực hiện danh sách hành động đồng bộ, đúng thứ tự, không
  `await` xen giữa. **Không gọi engine lồng nhau:** lời gọi phát sinh trong lúc đang thực hiện (kể
  cả từ callback `on_transfer_event`) xếp vào hàng `_deferred`, chạy sau khi danh sách hiện tại
  xong. Engine ném lỗi thì chỉ ghi log; một hành động ném lỗi thì ghi log rồi vẫn chạy các hành
  động sau.
- **Kết nối điều khiển:** `Node` báo `control_up` / `control_lost` theo `LinkUp`, `LinkSwitched`,
  `LinkDown`, và giao message truyền file (`on_message`). `SendMessage` đi qua hàng gửi FIFO của
  kết nối hiện tại (`_Outbox`), có trần `CONTROL_SEND_QUEUE_MAX` message: tràn thì cắt kết nối đó
  (máy kia gửi liên tục mà không đọc), thành mất kết nối điều khiển và chờ nối lại như thường.
- **Kết nối dữ liệu:** `OpenData` mở bằng `open_data` (một địa chỉ, một lần thử); phía server,
  `serve_data` báo `incoming_data` trước `await` đầu tiên rồi giữ handler tới khi kết nối xong.
  Mỗi `SendBlocks` / `ReceiveBlocks` là một task; task kết thúc thì cắt kết nối (trừ lần đóng gọn
  khi bên gửi đã ghi hết khối). Bên nhận ngừng đọc khung khi đã có `WRITE_QUEUE_BLOCKS` khối chờ
  ghi (protocol §4.3; cận gửi lại của mvp N4).
- **Đĩa:** mọi thao tác chạm hệ file (`app.storage`, `app.sources`) đi qua `DiskExecutor` bằng
  `submit` (không `run`, để không mất handle khi bị hủy); mỗi lượt nhận có một hàng FIFO đĩa
  (`_DiskLane`) với luật `RemoveTemp` của hợp đồng (mục 5). Việc quá hạn vẫn chạy trong thread:
  kết quả tới muộn được dọn sau `DiskJob.settled()` (thư mục tạm tạo muộn bị xóa, file nguồn mở
  muộn bị đóng). Băm payload nhận dùng `asyncio.to_thread` (chỉ tốn CPU). Khi node đóng, task
  đĩa không bao giờ bị hủy (kể cả `abort_now`): chúng chờ việc đang chạy rồi chạy bước dọn; thư
  mục nhận đóng khi mọi việc dùng nó đã `settled()`, nếu cần thì ở **đuôi đĩa** chạy nền sau khi
  `close()` / `abort_now()` trả về (`_shutdown_disk`).
- **Giữ địa chỉ:** thiết bị còn lượt chưa kết thúc được `hold` ở `core.links` (nối lại theo lịch
  kể cả khi mDNS báo máy đi, protocol §6.1, §6.2).
- **Giới hạn tốc độ:** một `TokenBucket` chung cho mọi lượt gửi, áp theo từng đoạn 64 KiB
  (`core.ratelimit`); khi có giới hạn, tối đa `MAX_LIMITED_SENDS` lượt gửi chạy cùng lúc để mỗi
  lần chờ một đoạn ngắn hơn hạn chờ đọc của bên nhận. Cùng móc đó đếm `payload_sent` của từng
  lượt gửi (`TransferFinished`).
- **Khôi phục** (`restore`, `Node.start` gọi đúng một lần trước khi mở cổng): đọc
  `tombstones.json` (`app.tombstones`, hạn `DISK_OP_TIMEOUT`) và quét thư mục nhận
  (`scan_temps`, hạn `DISK_SYNC_TIMEOUT`); mỗi máy gửi chỉ giữ lượt RUNNING có hoạt động cuối
  gần nhất (bằng nhau: `transfer_id` lớn hơn), lượt RUNNING còn lại bị xóa (`discard_temp`,
  chạy nền sau các lần mở lại, chỉ khi `engine.restore` đã nạp bia mộ `expired` của chúng;
  `cleanup_temps` bỏ qua chúng tới khi xóa xong, vì dọn tạm đang giữ một thư mục thì
  `discard_temp` bỏ qua thư mục đó và không thử lại) kèm bia mộ `expired` chưa gửi; lượt DONE
  thành `RestoredDone`.
  Mở lại song song (`open_for_resume`), mỗi lượt có `stop` và hạn riêng, cả bước có hạn tổng;
  lượt quá hạn hay lỗi bị bỏ, để nguyên trên đĩa. Rồi trong **một khối đồng bộ**: dựng hàng đĩa
  cho lượt mở được (trước khi thực thi hành động), `engine.restore` (lời gọi engine đầu tiên, kể
  cả khi không có thư mục nhận), `TransferResumed` cho lượt còn trong hạn nối lại, thực thi hành
  động.
- **Tạm dừng** (`begin_close`): `engine.suspend_receiving` → `SuspendTemp`: hàng đĩa bỏ
  `Finalize` / `Reread` chưa bắt đầu, chạy nốt các thao tác đứng trước khác (để `MARK` bền), rồi
  chỉ đóng handle (`close_temp`); không `cancel` trên dây. `Finalize` đang chạy thì chạy tới cùng
  (giới hạn đã biết, `_close_lane`). `RemoveTemp(keep_record=True)` của lượt DONE giữ `transfer.json`.
- **Bia mộ:** `TombstonesChanged` chỉ đánh dấu và hẹn (`call_soon`, hay `call_later` cho đủ
  `TOMBSTONE_MIN_INTERVAL` từ lần ghi trước); lúc chạy mới chụp `export_tombstones` rồi ghi
  `tombstones.json` qua executor (mã hóa trong thread). Tối đa một lần ghi tại một thời điểm, và
  lần sau chỉ bắt đầu khi việc trước đã `settled` (tên `.tmp` cố định), kể cả khi quá hạn.
  `close()` xả ảnh chụp cuối tối đa `TOMBSTONE_FLUSH_TIMEOUT`; `abort_now()` không xả.
- **Lịch sử** (mvp F5, `app/history.py`): mỗi `TransferEnded` trừ `SUSPENDED` thành một mục
  (`_record_history`, trước `_forget_transfer` và trước `_emit`); nạp song song với bia mộ trong
  `restore`, xả song song với bia mộ trong `close()` cùng hạn `TOMBSTONE_FLUSH_TIMEOUT`.
- **Dọn tạm** (`cleanup_temps`, `Node` hẹn giờ mỗi `CLEANUP_INTERVAL`): `skip` là lượt nhận engine
  còn giữ và hàng đĩa còn sống, chụp đồng bộ ngay trước khi giao việc; ngưỡng theo
  `set_temp_retention` (cài đặt), chưa đặt thì `storage.TEMP_RETENTION`.
- **Nhận hay không** (`engine.receiving`): có thư mục nhận, không `pause_receiving`, chưa đóng; chỉ
  gán thuộc tính, không gọi engine. Hỏi trước khi nhận theo thiết bị (`ask_before_receive`, đọc lúc
  `AskUser`); `auto_accept` (`--yes`) tự nhận mọi thiết bị.
- **Đổi thư mục nhận** (`replace_receive_dir`, chỉ khi `receive_dir_busy()` sai): thư mục cũ
  thôi dùng và đóng khi không còn ai dùng (`_close_retired`). Mọi việc đĩa chụp thư mục nhận đồng
  bộ lúc giao việc (hàng đĩa giữ `lane.rd`; dọn tạm, kiểm chỗ trống, `discard_temp`, đóng handle
  của khôi phục nhận `rd` tường minh), đăng ký là người dùng của nó (`_DirUse`), không đọc lại
  `_receive_dir` sau `await`. `offer` chưa nhận không làm bận: sau khi đổi, `engine.recheck_space`
  kiểm lại chúng trên thư mục mới, và `space_checked` mang `check_id` của `CheckSpace` để kết quả
  kiểm trên thư mục cũ bị bỏ.

`preview_sources(paths)` kiểm trước các file sẽ gửi mà không cần node (cùng lỗi như `send`), để
CLI báo lỗi file trước khi lấy `node.lock` hay đụng mạng.

Sự kiện cho giao diện / CLI: một callback `on_transfer_event` (`TransferUpdate`), gọi đồng bộ trên
loop theo thứ tự engine báo; vẫn phát trong lúc `close()`, hết phát khi `close()` trả về. Kết quả
cuối của mỗi lượt là `TransferResult` (mã, không có câu chữ: câu chữ ở `cli.py` / `ui`).

Log (mvp N9): không bao giờ ghi tên hay đường dẫn file; chỉ `transfer_id[:8]`, `file_index`,
`device_id[:8]`, loại lỗi và `errno` (`OSError` có thể mang đường dẫn trong `str(e)`, nên không
ghi `str(e)` hay traceback của nó).

Seam cho test (biến cấp module, đọc lúc dùng): các hằng dưới đây, `open_data`, `uuid4`,
`_wall_time` (giờ tường: tuổi khi khôi phục, mốc `at` của bia mộ, `cleanup`); module `sources`
được gọi qua thuộc tính (`sources.prepare_sources`, `sources.SourceReader`,
`sources.check_source`), `tombstones.load` / `tombstones.save` cũng vậy, như `history.load` /
`history.save` / `history._read_limited` (gọi trong `app/history.py`); `storage.TEMP_RETENTION`,
`diskio.DISK_THREADS`, `core.transfer.RECONNECT_GRACE` đọc lúc dùng.
"""

from __future__ import annotations

import asyncio
import contextlib
import datetime
import functools
import logging
import math
import os
import shutil
import tempfile
import threading
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any
from uuid import uuid4 as uuid4

from teleport.app import delta as delta
from teleport.app import outbox as outbox
from teleport.app import sources as sources
from teleport.app import (
    transfers_data as _data,
)
from teleport.app import (
    transfers_disk as _disk,
)
from teleport.app import (
    transfers_events as _events,
)
from teleport.app import (
    transfers_restore as _restore,
)
from teleport.app import (
    transfers_stores as _stores,
)
from teleport.app import (
    transfers_stream as _stream,
)
from teleport.app import (
    transfers_swarm as _swarm,
)
from teleport.app.diskio import DiskExecutor as DiskExecutor
from teleport.app.diskio import DiskJob as DiskJob
from teleport.app.history import HistoryStore as HistoryStore
from teleport.app.sources import SourceError as SourceError
from teleport.app.sources import SourceErrorKind as SourceErrorKind
from teleport.app.sources import SourceFile as SourceFile
from teleport.app.storage import ReceiveDir as ReceiveDir
from teleport.app.swarm import SWARM_CACHE_MAX_BLOCKS as SWARM_CACHE_MAX_BLOCKS
from teleport.app.swarm import OriginGroupState as OriginGroupState
from teleport.app.swarm import PipeKey as PipeKey
from teleport.app.swarm import SwarmBlockCache as SwarmBlockCache
from teleport.app.swarm import SwarmPipeState as SwarmPipeState
from teleport.app.transfers_types import (
    _DISK_OPS as _DISK_OPS,
)
from teleport.app.transfers_types import (
    _ERROR_RESULTS as _ERROR_RESULTS,
)
from teleport.app.transfers_types import (
    _REJECT_RESULTS as _REJECT_RESULTS,
)
from teleport.app.transfers_types import (
    _SWARM_MESSAGE_TYPES as _SWARM_MESSAGE_TYPES,
)
from teleport.app.transfers_types import (
    _TAIL_IDLE_POLL as _TAIL_IDLE_POLL,
)
from teleport.app.transfers_types import (
    _TASK_NAME as _TASK_NAME,
)
from teleport.app.transfers_types import (
    _TRANSFER_MESSAGE_TYPES as _TRANSFER_MESSAGE_TYPES,
)
from teleport.app.transfers_types import (
    CANCEL_FLUSH_TIMEOUT as CANCEL_FLUSH_TIMEOUT,
)
from teleport.app.transfers_types import (
    CLEANUP_INTERVAL as CLEANUP_INTERVAL,
)
from teleport.app.transfers_types import (
    CLOSE_DISK_WAIT as CLOSE_DISK_WAIT,
)
from teleport.app.transfers_types import (
    CONTROL_SEND_QUEUE_MAX as CONTROL_SEND_QUEUE_MAX,
)
from teleport.app.transfers_types import (
    DELTA_INDEX_MIN_INTERVAL as DELTA_INDEX_MIN_INTERVAL,
)
from teleport.app.transfers_types import (
    DELTA_PROBE_TIMEOUT as DELTA_PROBE_TIMEOUT,
)
from teleport.app.transfers_types import (
    DISK_OP_TIMEOUT as DISK_OP_TIMEOUT,
)
from teleport.app.transfers_types import (
    DISK_SYNC_TIMEOUT as DISK_SYNC_TIMEOUT,
)
from teleport.app.transfers_types import (
    MAX_LIMITED_SENDS as MAX_LIMITED_SENDS,
)
from teleport.app.transfers_types import (
    MIN_RATE_LIMIT as MIN_RATE_LIMIT,
)
from teleport.app.transfers_types import (
    PROGRESS_INTERVAL as PROGRESS_INTERVAL,
)
from teleport.app.transfers_types import (
    REREAD_BLOCK_TIMEOUT as REREAD_BLOCK_TIMEOUT,
)
from teleport.app.transfers_types import (
    SPEED_WINDOW as SPEED_WINDOW,
)
from teleport.app.transfers_types import (
    SWARM_MIN_BYTES as SWARM_MIN_BYTES,
)
from teleport.app.transfers_types import (
    TOMBSTONE_FLUSH_TIMEOUT as TOMBSTONE_FLUSH_TIMEOUT,
)
from teleport.app.transfers_types import (
    TOMBSTONE_MIN_INTERVAL as TOMBSTONE_MIN_INTERVAL,
)
from teleport.app.transfers_types import (
    WRITE_QUEUE_BLOCKS as WRITE_QUEUE_BLOCKS,
)
from teleport.app.transfers_types import (
    FileDone as FileDone,
)
from teleport.app.transfers_types import (
    OfferReceived as OfferReceived,
)
from teleport.app.transfers_types import (
    ReceiveDirBusy as ReceiveDirBusy,
)
from teleport.app.transfers_types import (
    TransferFinished as TransferFinished,
)
from teleport.app.transfers_types import (
    TransferProgress as TransferProgress,
)
from teleport.app.transfers_types import (
    TransferResult as TransferResult,
)
from teleport.app.transfers_types import (
    TransferResumed as TransferResumed,
)
from teleport.app.transfers_types import (
    TransferStatusChanged as TransferStatusChanged,
)
from teleport.app.transfers_types import (
    TransferUpdate as TransferUpdate,
)
from teleport.app.transfers_types import (
    _Control as _Control,
)
from teleport.app.transfers_types import (
    _create_and_save_receipt as _create_and_save_receipt,
)
from teleport.app.transfers_types import (
    _DataSlot as _DataSlot,
)
from teleport.app.transfers_types import (
    _Deferred as _Deferred,
)
from teleport.app.transfers_types import (
    _deliver_routed_and_prune as _deliver_routed_and_prune,
)
from teleport.app.transfers_types import (
    _DeltaAborted as _DeltaAborted,
)
from teleport.app.transfers_types import (
    _detached_tasks as _detached_tasks,
)
from teleport.app.transfers_types import (
    _DirUse as _DirUse,
)
from teleport.app.transfers_types import (
    _DiskLane as _DiskLane,
)
from teleport.app.transfers_types import (
    _encode_and_save as _encode_and_save,
)
from teleport.app.transfers_types import (
    _error_label as _error_label,
)
from teleport.app.transfers_types import (
    _find_basis_with_size as _find_basis_with_size,
)
from teleport.app.transfers_types import (
    _job_result as _job_result,
)
from teleport.app.transfers_types import (
    _JobDropped as _JobDropped,
)
from teleport.app.transfers_types import (
    _keep_detached as _keep_detached,
)
from teleport.app.transfers_types import (
    _LaneAction as _LaneAction,
)
from teleport.app.transfers_types import (
    _late_result as _late_result,
)
from teleport.app.transfers_types import (
    _load_delta_index_store as _load_delta_index_store,
)
from teleport.app.transfers_types import (
    _Outbox as _Outbox,
)
from teleport.app.transfers_types import (
    _positive_seconds as _positive_seconds,
)
from teleport.app.transfers_types import (
    _ProgressState as _ProgressState,
)
from teleport.app.transfers_types import (
    _ReadJobs as _ReadJobs,
)
from teleport.app.transfers_types import (
    _recency as _recency,
)
from teleport.app.transfers_types import (
    _reread_compare as _reread_compare,
)
from teleport.app.transfers_types import (
    _result_of as _result_of,
)
from teleport.app.transfers_types import (
    _save_delta_index_store as _save_delta_index_store,
)
from teleport.app.transfers_types import (
    _save_outbox_records as _save_outbox_records,
)
from teleport.app.transfers_types import (
    _sha256 as _sha256,
)
from teleport.app.transfers_types import (
    _swarm_origin_end_reason as _swarm_origin_end_reason,
)
from teleport.app.transfers_types import (
    _swarm_recv_end_reason as _swarm_recv_end_reason,
)
from teleport.app.transfers_types import (
    _verify_outbox_entry as _verify_outbox_entry,
)
from teleport.app.transfers_types import (
    _wall_time as _wall_time,
)
from teleport.app.transfers_types import (
    make_transfer_subfolder_name as make_transfer_subfolder_name,
)
from teleport.app.transfers_types import (
    preview_sources as preview_sources,
)
from teleport.core import ratelimit as ratelimit
from teleport.core.blocks import BLOCK_SIZE as BLOCK_SIZE
from teleport.core.history import HistoryEntry as HistoryEntry
from teleport.core.messages import CAP_MULTI_STREAM_V1 as CAP_MULTI_STREAM_V1
from teleport.core.messages import CAP_PAUSE_V1 as CAP_PAUSE_V1
from teleport.core.messages import CAP_STREAM_V1 as CAP_STREAM_V1
from teleport.core.messages import CAP_SWARM_V1 as CAP_SWARM_V1
from teleport.core.messages import Cancel as Cancel
from teleport.core.messages import Complete as Complete
from teleport.core.messages import DataOpen as DataOpen
from teleport.core.messages import DataStreamOpen as DataStreamOpen
from teleport.core.messages import DeltaProbe as DeltaProbe
from teleport.core.messages import FileEntry as FileEntry
from teleport.core.messages import Hello as Hello
from teleport.core.messages import MessageError as MessageError
from teleport.core.messages import Offer as Offer
from teleport.core.messages import OfferChunk as OfferChunk
from teleport.core.messages import QuickDataOpen as QuickDataOpen
from teleport.core.messages import SwarmDataOpen as SwarmDataOpen
from teleport.core.messages import SwarmOffer as SwarmOffer
from teleport.core.messages import split_offer_for_wire as split_offer_for_wire
from teleport.core.messages import validate_device_id as validate_device_id
from teleport.core.outbox import OutboxRecord as OutboxRecord
from teleport.core.ratelimit import TokenBucket as TokenBucket
from teleport.core.routing import RoutingRule as RoutingRule
from teleport.core.swarm import SwarmAction as SwarmAction
from teleport.core.swarm import SwarmCoordinator as SwarmCoordinator
from teleport.core.transfer import AskUser as AskUser
from teleport.core.transfer import CheckDelta as CheckDelta
from teleport.core.transfer import CheckSource as CheckSource
from teleport.core.transfer import CheckSpace as CheckSpace
from teleport.core.transfer import ClearBlocks as ClearBlocks
from teleport.core.transfer import CloseData as CloseData
from teleport.core.transfer import CloseDataStreams as CloseDataStreams
from teleport.core.transfer import CreateTemp as CreateTemp
from teleport.core.transfer import DataUnreachable as DataUnreachable
from teleport.core.transfer import DeltaMatched as DeltaMatched
from teleport.core.transfer import Direction as Direction
from teleport.core.transfer import Finalize as Finalize
from teleport.core.transfer import OpenData as OpenData
from teleport.core.transfer import OpenDataStream as OpenDataStream
from teleport.core.transfer import OpenPart as OpenPart
from teleport.core.transfer import PrepareDelta as PrepareDelta
from teleport.core.transfer import ReceiveBlocks as ReceiveBlocks
from teleport.core.transfer import RemoveTemp as RemoveTemp
from teleport.core.transfer import Report as Report
from teleport.core.transfer import Reread as Reread
from teleport.core.transfer import SendBlocks as SendBlocks
from teleport.core.transfer import SendMessage as SendMessage
from teleport.core.transfer import StreamRecvReady as StreamRecvReady
from teleport.core.transfer import StreamSendFile as StreamSendFile
from teleport.core.transfer import SuspendTemp as SuspendTemp
from teleport.core.transfer import SyncPart as SyncPart
from teleport.core.transfer import TombstonesChanged as TombstonesChanged
from teleport.core.transfer import TransferAction as TransferAction
from teleport.core.transfer import TransferEngine as TransferEngine
from teleport.core.transfer import TransferIdInUse as TransferIdInUse
from teleport.core.transfer import TransferInfo as TransferInfo
from teleport.core.transfer import TransferKey as TransferKey
from teleport.core.transfer import TransferStatus as TransferStatus
from teleport.core.transfer import WriteBlock as WriteBlock
from teleport.net.connection import Connection as Connection
from teleport.net.connection import open_data as open_data
from teleport.net.connection import open_quick_data as open_quick_data
from teleport.trust.identity import Identity as Identity
from teleport.trust.store import TrustStore as TrustStore

__all__ = [
    "MIN_RATE_LIMIT",
    "DataUnreachable",
    "Direction",
    "FileDone",
    "FileEntry",
    "OfferReceived",
    "ReceiveDirBusy",
    "SourceError",
    "SourceErrorKind",
    "SourceFile",
    "TransferFinished",
    "TransferInfo",
    "TransferKey",
    "TransferManager",
    "TransferProgress",
    "TransferResult",
    "TransferResumed",
    "TransferStatus",
    "TransferStatusChanged",
    "TransferUpdate",
    "make_transfer_subfolder_name",
    "preview_sources",
]

log = logging.getLogger("teleport.app.transfers")


class TransferManager:
    """Lượt truyền file của một node. Chỉ `Node` tạo; xem docstring module."""

    def __init__(
        self,
        *,
        identity: Identity,
        hello: Hello,
        store: TrustStore,
        executor: DiskExecutor,
        receive_dir: ReceiveDir | None,
        config_dir: Path,
        auto_accept: bool,
        rate_limit: int | None,
        on_event: Callable[[TransferUpdate], None] | None,
        new_id: Callable[[], int],
        set_hold: Callable[[str, bool], None],
        ask_before_receive: Callable[[str], bool] | None = None,
        create_subfolder: bool = True,
        suspend_sends: bool = False,
        delta_enabled: bool = True,
        routing_rules: Sequence[RoutingRule] = (),
        device_receive_dirs: Mapping[str, str] | None = None,
        swarm_enabled: bool = True,
    ) -> None:
        """Gọi trong event loop. `new_id` cấp `data_id`; `set_hold(device_id, held)` → `LinkTracker.hold`.

        `config_dir`: thư mục cấu hình của node, nơi đọc/ghi `tombstones.json`, `outbox.json`.
        `ask_before_receive(device_id)`: chính sách hỏi theo thiết bị, đọc đúng lúc có `offer` cần
        hỏi; chỉ khi trả đúng `False` thì tự nhận (raise → vẫn hỏi). None: luôn hỏi (trừ `auto_accept`).
        """
        import teleport.app.transfers as _transfers

        if type(suspend_sends) is not bool:
            raise TypeError("suspend_sends phải là bool")
        if type(delta_enabled) is not bool:
            raise TypeError("delta_enabled phải là bool")
        if type(swarm_enabled) is not bool:
            raise TypeError("swarm_enabled phải là bool")
        self._identity = identity
        self._hello = hello
        self._store = store
        self._executor = executor
        self._receive_dir = receive_dir
        self._config_dir = Path(config_dir)
        self._on_event = on_event
        self._extra_listeners: list[Callable[[TransferUpdate], None]] = []
        self._new_id = new_id
        self._set_hold = set_hold
        self._ask_before_receive = ask_before_receive
        self._create_subfolder = bool(create_subfolder)
        self._suspend_sends = suspend_sends
        self._delta_enabled = delta_enabled
        self._routing_rules: tuple[RoutingRule, ...] = tuple(routing_rules)
        self._device_receive_dirs: dict[str, str] = dict(device_receive_dirs or {})
        self._loop = asyncio.get_running_loop()
        self._engine = TransferEngine(
            identity.device_id,
            receiving=receive_dir is not None,
            delta_enabled=delta_enabled,
            swarm_enabled=swarm_enabled,
        )
        self._paused = False  # `pause_receiving`: chỉ trong phiên, không lưu
        self._retention: float | None = None  # `set_temp_retention`; None: `storage.TEMP_RETENTION`
        self._dir_uses: dict[ReceiveDir, _DirUse] = {}  # thư mục nhận → ai đang dùng (`_DirUse`)
        self._auto_accept = False
        self.auto_accept = auto_accept
        self._rate_limit: int | None = None
        self._bucket: TokenBucket | None = None
        self.rate_limit = rate_limit
        self._send_slots = asyncio.Semaphore(_transfers.MAX_LIMITED_SENDS)

        self._dispatching = False
        self._deferred: deque[_Deferred] = deque()
        self._controls: dict[str, _Control] = {}
        self._quick_targets: dict[str, tuple[str, str]] = {}
        self._quick_peer_names: dict[str, str] = {}
        self._data: dict[int, _DataSlot] = {}
        self._lanes: dict[tuple[str, str], _DiskLane] = {}
        self._live_lanes: set[_DiskLane] = set()  # hàng đĩa có task chưa xong (kể cả đang dọn)
        self._sources: dict[tuple[str, str], list[SourceFile]] = {}
        self._temp_bundles: dict[tuple[str, str], Path] = {}
        self._payload_sent: dict[tuple[str, str], int] = {}  # lượt gửi → byte payload đã giao
        self._final_paths: dict[tuple[str, str, int], Path] = {}
        self._payloads: dict[tuple[str, str, int, int], bytes | bytearray] = {}
        self._swarm = SwarmCoordinator(identity.device_id)
        self._swarm_dispatching = False
        self._swarm_deferred: deque[
            tuple[Callable[..., list[SwarmAction]], tuple[Any, ...], dict[str, Any]]
        ] = deque()
        self._peer_caps: dict[str, frozenset[str]] = {}
        self._swarm_cache = SwarmBlockCache(SWARM_CACHE_MAX_BLOCKS)
        self._origin_groups: dict[str, OriginGroupState] = {}
        self._origin_transfer_to_group: dict[tuple[str, str], str] = {}
        self._recv_groups: dict[tuple[str, str], tuple[str, str]] = {}
        self._swarm_pipes: dict[PipeKey, SwarmPipeState] = {}
        self._stream_sends: dict[tuple[str, str], _stream._StreamSendSession] = {}
        self._stream_recvs: dict[tuple[str, str], _stream._StreamRecvSession] = {}
        self._unpaired: set[TransferKey] = set()
        self._held: set[str] = set()
        self._hold_dirty = False
        self._tasks: set[asyncio.Task[Any]] = set()  # mạng, kiểm chỗ trống / nguồn: hủy khi đóng
        self._disk_tasks: set[asyncio.Task[Any]] = set()  # hàng đĩa, dọn file nguồn: chờ có hạn khi đóng
        self._timer_wake = asyncio.Event()
        self._timer_deadline: float | None = None
        self._timer_task: asyncio.Task[None] | None = None
        self._progress_wake = asyncio.Event()
        self._progress_task: asyncio.Task[None] | None = None
        self._samples: dict[TransferKey, deque[tuple[float, int]]] = {}
        self._progress_states: dict[TransferKey, _ProgressState] = {}
        self._closing = False  # begin_close() đã chạy: lời gọi công khai không làm gì
        self._closed = False  # close() xong: không phát sự kiện nữa
        # Khôi phục (`restore`): đã gọi chưa; `stop` của các lần mở lại (abort_now đặt).
        self._restore_called = False
        self._restore_stops: set[threading.Event] = set()
        # Ghi `tombstones.json` (mục “Bia mộ” ở docstring module).
        self._tomb_dirty = False  # bảng bia mộ đổi từ ảnh chụp cuối
        self._tomb_scheduled = False  # đã hẹn `_snapshot_tombstones`
        self._tomb_handle: asyncio.Handle | None = None  # `call_soon` / `call_later` đang hẹn
        self._tomb_task: asyncio.Task[None] | None = None  # lần ghi đang chạy (tới khi việc `settled`)
        self._tomb_job: DiskJob[None] | None = None  # việc đĩa của lần ghi gần nhất
        self._tomb_last_write: float | None = None  # `loop.time()` lúc lần ghi trước xong
        self._tomb_stopped = False  # đang xả lúc đóng hay đã hủy: không hẹn ghi nữa
        # Ghi `outbox.json` (mục hàng đợi gửi bền).
        self._outbox_records: dict[tuple[str, str], OutboxRecord] = {}
        self._outbox_pending_roots: dict[tuple[str, str], dict[int, str]] = {}
        self._outbox_dirty = False
        self._outbox_scheduled = False
        self._outbox_handle: asyncio.Handle | None = None
        self._outbox_task: asyncio.Task[None] | None = None
        self._outbox_job: DiskJob[None] | None = None
        self._outbox_last_write: float | None = None
        self._outbox_stopped = False
        self._file_roots: dict[tuple[Direction, str, str, int], str] = {}
        self._next_delta_seq = 1
        self._last_delta_probe: tuple[str, str, int, int] | None = None
        self._delta_index = delta.DeltaIndexStore()
        self._delta_index_dirty = False
        self._delta_index_scheduled = False
        self._delta_index_handle: asyncio.Handle | None = None
        self._delta_index_task: asyncio.Task[None] | None = None
        self._delta_index_job: DiskJob[None] | None = None
        self._delta_index_last_write: float | None = None
        self._delta_index_stopped = False
        self._receipt_tasks: set[asyncio.Task[None]] = set()
        self._receipt_jobs: set[DiskJob[Path]] = set()
        self._cleanup_job: DiskJob[int] | None = None  # lần dọn tạm gần nhất
        self._discarding: set[str] = set()  # `transfer_id` có `_discard_temp` chưa xong
        self._history = HistoryStore(executor=executor, config_dir=self._config_dir)
        # Đuôi đĩa (`_shutdown_disk`): executor đã dừng; task đóng thư mục nhận khi thread đĩa xong.
        self._disk_shut = False
        self._disk_tail: asyncio.Task[None] | None = None

    def start(self) -> None:
        """Bật bộ hẹn giờ của engine và task tiến độ."""
        if self._timer_task is None:
            self._timer_task = asyncio.create_task(self._timer(), name=f"{_TASK_NAME}.transfer-timer")
            self._progress_task = asyncio.create_task(
                self._progress(), name=f"{_TASK_NAME}.transfer-progress"
            )

    @property
    def receiving(self) -> bool:
        """Máy này có nhận `offer` mới không: có thư mục nhận, không tạm dừng nhận và node chưa đóng.

        Khi không nhận, `offer` mới nhận `reject{not_receiving}`; lượt đã có (kể cả `offer` gửi lại
        khi nối lại, lượt xếp hàng hay chờ hỏi) vẫn đi tiếp.
        """
        return self._engine.receiving

    @property
    def receiving_paused(self) -> bool:
        """Người dùng đang tạm dừng nhận (`pause_receiving`)."""
        return self._paused

    def pause_receiving(self, paused: bool) -> None:
        """Tạm dừng (True) hay nhận lại (False) `offer` mới; chỉ trong phiên này, không lưu.

        Chỉ đổi `engine.receiving` (không gọi engine), nên gọi được cả trong lúc đang thực hiện hành
        động của engine. Không phải bool → TypeError.
        """
        if type(paused) is not bool:
            raise TypeError("paused phải là bool")
        self._paused = paused
        self._apply_receiving()

    def _apply_receiving(self) -> None:
        self._engine.receiving = self._receive_dir is not None and not self._paused and not self._closing

    def busy_devices(self) -> frozenset[str]:
        """`device_id` của các thiết bị còn ít nhất một lượt chưa kết thúc, cả gửi lẫn nhận."""
        return frozenset(info.key.device_id for info in self._engine.transfers())

    def receive_dir_busy(self) -> bool:
        """Còn điều gì giữ thư mục nhận hiện tại, nên chưa đổi được (`replace_receive_dir`).

        True khi còn lượt nhận đã chấp nhận (`engine.has_accepted_receives`, kể cả lượt khôi phục),
        hàng đĩa còn sống, hay lượt thừa của khôi phục đang được xóa (`_discarding`). `offer` chưa
        nhận (đang xếp hàng, kiểm chỗ trống hay hỏi người dùng) không làm bận: đổi thư mục thì
        chúng được kiểm lại trên thư mục mới (`replace_receive_dir`).
        """
        return self._engine.has_accepted_receives() or bool(self._live_lanes) or bool(self._discarding)

    def replace_receive_dir(self, rd: ReceiveDir) -> None:
        """Dùng `rd` làm thư mục nhận từ giờ (đồng bộ); thư mục cũ đóng khi không còn ai dùng.

        Bận (`receive_dir_busy`) → `ReceiveDirBusy`; node đang đóng → RuntimeError; không đổi gì.
        Trước đó không có thư mục nhận thì từ giờ nhận `offer` (theo luật tạm dừng). Không khôi
        phục lượt dở có sẵn trong `rd` (chỉ `restore` lúc khởi động làm việc đó). `offer` đang kiểm
        chỗ trống hay đang hỏi người dùng được kiểm lại trên `rd` (`engine.recheck_space`, chỉ khi
        thư mục thật sự đổi và engine còn lượt nhận; đang thực hiện hành động thì lên đầu hàng
        hoãn: kết quả kiểm trên thư mục cũ bị bỏ, hộp hỏi không mở lại).
        """
        if not isinstance(rd, ReceiveDir):
            raise TypeError("rd phải là ReceiveDir")
        if self._closing:
            raise RuntimeError("node đang đóng")
        if self.receive_dir_busy():
            raise ReceiveDirBusy()
        old, self._receive_dir = self._receive_dir, rd
        self._apply_receiving()
        if old is not rd and any(
            info.key.direction is Direction.RECEIVE for info in self._engine.transfers()
        ):
            # `CheckSpace` mới chụp `rd` lúc giao việc. Không có lượt nhận thì không gọi engine
            # (`restore` phải là lời gọi đầu tiên của engine). Đang thực hiện hành động thì xếp
            # lên **đầu** hàng hoãn: một `decide(True)` hoãn từ trước phải gặp cờ kiểm lại, không
            # được chấp nhận lượt trên thư mục mới khi chưa kiểm chỗ trống ở đó.
            if self._dispatching:
                self._deferred.appendleft((self._engine.recheck_space, (), {}))
            else:
                self._call(self._engine.recheck_space)
        if old is not None and old is not rd:
            self._retire_receive_dir(old)

    def set_temp_retention(self, seconds: float | None) -> None:
        """Ngưỡng `TEMP_RETENTION` của `cleanup_temps` từ lần dọn sau; None: đọc `storage.TEMP_RETENTION`
        lúc dùng. Không phải số → TypeError; không hữu hạn hay ≤ 0 → ValueError."""
        if seconds is not None:
            seconds = _positive_seconds("seconds", seconds)
        self._retention = seconds

    async def cleanup_settled(self) -> None:
        """Chờ lần dọn tạm gần nhất (`cleanup_temps`) thật sự xong trong thread (nếu có)."""
        job = self._cleanup_job
        if job is not None:
            await job.settled()

    def set_hello(self, hello: Hello) -> None:
        """`hello` cho các kết nối dữ liệu mở từ giờ (máy này đổi tên). Sai → ValueError."""
        if not isinstance(hello, Hello) or hello.device_id != self._identity.device_id:
            raise ValueError("hello phải là Hello của danh tính này")
        self._hello = hello

    @property
    def receive_dir(self) -> Path | None:
        """Thư mục nhận (đường dẫn tuyệt đối); None nếu node không nhận file."""
        return None if self._receive_dir is None else self._receive_dir.root

    @property
    def auto_accept(self) -> bool:
        """Tự nhận mọi `offer` (`receive --yes`); đổi lúc chạy áp cho `offer` hỏi sau đó."""
        return self._auto_accept

    @auto_accept.setter
    def auto_accept(self, value: bool) -> None:
        if type(value) is not bool:
            raise ValueError("auto_accept phải là bool")
        self._auto_accept = value

    @property
    def create_subfolder(self) -> bool:
        """Tự động tạo thư mục con [tên máy] (ngày-tháng) cho mỗi lần nhận file."""
        return self._create_subfolder

    @create_subfolder.setter
    def create_subfolder(self, value: bool) -> None:
        if type(value) is not bool:
            raise ValueError("create_subfolder phải là bool")
        self._create_subfolder = value

    @property
    def delta_enabled(self) -> bool:
        """Bật/tắt chế độ dò và tái sử dụng khối bản nền (Smart Delta)."""
        return self._delta_enabled

    @delta_enabled.setter
    def delta_enabled(self, value: bool) -> None:
        if type(value) is not bool:
            raise ValueError("delta_enabled phải là bool")
        self._delta_enabled = value
        self._engine.delta_enabled = value

    @property
    def swarm_enabled(self) -> bool:
        """Bật/tắt chế độ Chuyền tay nội bộ (LAN Swarm) cho lượt nhiều máy."""
        return self._engine.swarm_enabled

    @swarm_enabled.setter
    def swarm_enabled(self, value: bool) -> None:
        if type(value) is not bool:
            raise TypeError("swarm_enabled phải là bool")
        self._engine.swarm_enabled = value

    @property
    def routing_rules(self) -> tuple[RoutingRule, ...]:
        """Danh sách quy tắc phân loại thư mục nhận tự động."""
        return self._routing_rules

    @routing_rules.setter
    def routing_rules(self, value: Sequence[RoutingRule]) -> None:
        items = tuple(value)
        if not all(isinstance(r, RoutingRule) for r in items):
            raise TypeError("routing_rules phải gồm các RoutingRule")
        self._routing_rules = items

    @property
    def device_receive_dirs(self) -> dict[str, str]:
        """Thư mục nhận riêng theo `device_id` (lưu đè mặc định khi không khớp `routing_rules`)."""
        return dict(self._device_receive_dirs)

    @device_receive_dirs.setter
    def device_receive_dirs(self, value: Mapping[str, str]) -> None:
        self._device_receive_dirs = {str(k): str(v) for k, v in value.items() if v}

    @property
    def rate_limit(self) -> int | None:
        """Giới hạn tốc độ gửi chung (byte/giây); None: không giới hạn. Sai → ValueError."""
        return self._rate_limit

    @rate_limit.setter
    def rate_limit(self, value: int | None) -> None:
        import teleport.app.transfers as _transfers

        if value is not None and (type(value) is not int or value < _transfers.MIN_RATE_LIMIT):
            raise ValueError(
                f"rate_limit phải là None hoặc số nguyên ≥ {_transfers.MIN_RATE_LIMIT} (byte/giây)"
            )
        self._rate_limit = value
        self._bucket = None if value is None else TokenBucket(value, ratelimit.recommended_burst(value))

    def add_event_listener(self, callback: Callable[[TransferUpdate], None]) -> None:
        """Đăng ký thêm listener nhận `TransferUpdate` (dùng bởi IPC nhiều phiên song song)."""
        if callback not in self._extra_listeners:
            self._extra_listeners.append(callback)

    def remove_event_listener(self, callback: Callable[[TransferUpdate], None]) -> None:
        """Gỡ listener đã đăng ký bằng `add_event_listener`."""
        with contextlib.suppress(ValueError):
            self._extra_listeners.remove(callback)

    @staticmethod
    def _prepare_zip_bundle(
        paths: Sequence[str | os.PathLike[str]],
        *,
        exclude_project_junk: bool = False,
    ) -> tuple[Path, list[SourceFile]]:
        items = list(paths)
        first_name = Path(os.fspath(items[0])).name if len(items) == 1 else "teleport_bundle"
        safe_stem = "".join(ch if ch.isalnum() or ch in ("-", "_", ".") else "_" for ch in first_name).strip(
            "."
        )
        zip_name = f"{safe_stem or 'teleport_bundle'}.zip"
        bundle_dir = Path(tempfile.mkdtemp(prefix="zcl-bundle-"))
        try:
            zip_path = sources.archive_sources_to_zip(
                items,
                bundle_dir / zip_name,
                exclude_project_junk=exclude_project_junk,
            )
            prepared = sources.prepare_sources([zip_path], allow_dirs=False)
        except BaseException:
            shutil.rmtree(bundle_dir, ignore_errors=True)
            raise
        return bundle_dir, prepared

    async def send(
        self,
        device_id: str,
        paths: Sequence[str | os.PathLike[str]],
        *,
        allow_dirs: bool = False,
        base_dir: Path | None = None,
        use_delta: bool | None = None,
        exclude_project_junk: bool = False,
        zip_bundle: bool = False,
    ) -> TransferKey:
        """Gửi các file (hoặc thư mục) `paths` tới thiết bị tin cậy `device_id`; trả khóa của lượt.

        Ném lỗi trước khi gửi gì: node chưa chạy hay đang đóng → RuntimeError; không tin cậy →
        KeyError; `device_id` sai hay là máy này, 0 hoặc quá `MAX_OFFER_FILES` file, một file chọn
        hai lần → ValueError; `paths` không phải dãy đường dẫn → TypeError; file không gửi được →
        `SourceError`. Sự kiện của lượt có thể tới trước khi hàm trả về.
        """
        import teleport.app.transfers as _transfers

        self._check_send_target(device_id)
        bundle_dir: Path | None = None
        if zip_bundle:
            bundle_job = self._executor.submit(
                functools.partial(
                    self._prepare_zip_bundle,
                    paths,
                    exclude_project_junk=exclude_project_junk,
                )
            )
            try:
                bundle_dir, files = await _job_result(bundle_job, None)
            except _JobDropped:
                raise RuntimeError("node đang đóng") from None
            except asyncio.CancelledError:
                bundle_job.cancel()
                raise
        else:
            if base_dir is not None:
                job = self._executor.submit(
                    functools.partial(
                        sources.prepare_sources,
                        paths,
                        allow_dirs,
                        base_dir=base_dir,
                        exclude_project_junk=exclude_project_junk,
                    )
                )
            elif exclude_project_junk:
                job = self._executor.submit(
                    functools.partial(
                        sources.prepare_sources,
                        paths,
                        allow_dirs,
                        exclude_project_junk=True,
                    )
                )
            elif allow_dirs:
                job = self._executor.submit(sources.prepare_sources, paths, allow_dirs)
            else:
                job = self._executor.submit(sources.prepare_sources, paths)
            try:
                files = await _job_result(job, None)
            except _JobDropped:
                raise RuntimeError("node đang đóng") from None
            except asyncio.CancelledError:
                job.cancel()
                raise
        # Kiểm lại sau await, cùng khối đồng bộ với `engine.send` (node có thể đang đóng, máy kia
        # có thể vừa bị hủy ghép đôi).
        try:
            self._check_send_target(device_id)
            if self._dispatching:
                raise RuntimeError("send() không được gọi trong lúc đang thực hiện hành động của engine")
        except BaseException:
            if bundle_dir is not None:
                with contextlib.suppress(RuntimeError):
                    self._executor.submit(functools.partial(shutil.rmtree, bundle_dir, ignore_errors=True))
            raise
        entries = [f.entry for f in files]
        delta_flag = self._delta_enabled if use_delta is None else bool(use_delta)
        while True:
            transfer_id = _transfers.uuid4().hex
            try:
                actions = self._engine.send(
                    device_id, transfer_id, entries, self._loop.time(), delta=delta_flag
                )
            except TransferIdInUse:
                continue
            break
        key = TransferKey(device_id, Direction.SEND, transfer_id)
        self._sources[(device_id, transfer_id)] = files
        if bundle_dir is not None:
            self._temp_bundles[(device_id, transfer_id)] = bundle_dir
        if self._suspend_sends:
            record = OutboxRecord(
                device_id=device_id,
                offer=Offer(transfer_id, BLOCK_SIZE, tuple(entries), delta=delta_flag),
                paths=tuple(str(f.path) for f in files),
                created_at=datetime.datetime.fromtimestamp(math.floor(_transfers._wall_time()), datetime.UTC),
            )
            self._outbox_records[(device_id, transfer_id)] = record
            self._outbox_dirty = True
            self._schedule_outbox_save(immediate=True)
        self._dispatch_now(actions)
        self._drain_deferred()
        return key

    async def send_group(
        self,
        device_ids: Sequence[str],
        paths: Sequence[str | os.PathLike[str]],
        *,
        allow_dirs: bool = False,
        use_swarm: bool = True,
        base_dir: Path | None = None,
        use_delta: bool | None = None,
        exclude_project_junk: bool = False,
        zip_bundle: bool = False,
    ) -> list[TransferKey]:
        """Gửi `paths` tới nhiều thiết bị `device_ids`, tự bật Chuyền tay nội bộ khi đủ điều kiện."""
        import teleport.app.transfers as _transfers

        if type(use_swarm) is not bool:
            raise TypeError("use_swarm phải là bool")
        if isinstance(device_ids, str | bytes):
            raise TypeError("device_ids phải là dãy mã thiết bị")
        targets = list(device_ids)
        if not targets:
            raise ValueError("cần ít nhất một thiết bị nhận")
        if len(set(targets)) != len(targets):
            raise ValueError("danh sách thiết bị nhận bị trùng")
        for did in targets:
            self._check_send_target(did)
        bundle_dir: Path | None = None
        if zip_bundle:
            bundle_job = self._executor.submit(
                functools.partial(
                    self._prepare_zip_bundle,
                    paths,
                    exclude_project_junk=exclude_project_junk,
                )
            )
            try:
                bundle_dir, files = await _job_result(bundle_job, None)
            except _JobDropped:
                raise RuntimeError("node đang đóng") from None
            except asyncio.CancelledError:
                bundle_job.cancel()
                raise
        else:
            if base_dir is not None:
                job = self._executor.submit(
                    functools.partial(
                        sources.prepare_sources,
                        paths,
                        allow_dirs,
                        base_dir=base_dir,
                        exclude_project_junk=exclude_project_junk,
                    )
                )
            elif exclude_project_junk:
                job = self._executor.submit(
                    functools.partial(
                        sources.prepare_sources,
                        paths,
                        allow_dirs,
                        exclude_project_junk=True,
                    )
                )
            elif allow_dirs:
                job = self._executor.submit(sources.prepare_sources, paths, allow_dirs)
            else:
                job = self._executor.submit(sources.prepare_sources, paths)
            try:
                files = await _job_result(job, None)
            except _JobDropped:
                raise RuntimeError("node đang đóng") from None
            except asyncio.CancelledError:
                job.cancel()
                raise
        try:
            for did in targets:
                self._check_send_target(did)
            if self._dispatching or self._swarm_dispatching:
                raise RuntimeError("send_group() không được gọi trong lúc đang thực hiện hành động")
        except BaseException:
            if bundle_dir is not None:
                with contextlib.suppress(RuntimeError):
                    self._executor.submit(functools.partial(shutil.rmtree, bundle_dir, ignore_errors=True))
            raise
        entries = [f.entry for f in files]
        use_delta = self._delta_enabled if use_delta is None else bool(use_delta)
        total_bytes = sum(f.entry.size for f in files)
        swarm_peers = [did for did in targets if CAP_SWARM_V1 in self._peer_caps.get(did, ())]
        swarm_active = (
            use_swarm
            and self._engine.swarm_enabled
            and len(swarm_peers) >= 2
            and total_bytes >= _transfers.SWARM_MIN_BYTES
        )
        group_id: str | None = None
        swarm_offer: SwarmOffer | None = None
        swarm_peer_set: set[str] = set()
        if swarm_active:
            group_id = _transfers.uuid4().hex
            while group_id in self._origin_groups:
                group_id = _transfers.uuid4().hex
            swarm_offer = SwarmOffer(group_id, tuple(swarm_peers))
            swarm_peer_set = set(swarm_peers)
        now = self._loop.time()
        all_actions: list[TransferAction] = []
        keys: list[TransferKey] = []
        origin_targets: list[tuple[str, str]] = []
        peer_transfers: dict[str, str] = {}
        for did in targets:
            did_swarm = swarm_offer if did in swarm_peer_set else None
            while True:
                transfer_id = _transfers.uuid4().hex
                try:
                    actions = self._engine.send(
                        did,
                        transfer_id,
                        entries,
                        now,
                        delta=use_delta,
                        swarm=did_swarm,
                    )
                except TransferIdInUse:
                    continue
                break
            all_actions.extend(actions)
            key = TransferKey(did, Direction.SEND, transfer_id)
            keys.append(key)
            self._sources[(did, transfer_id)] = files
            if bundle_dir is not None:
                self._temp_bundles[(did, transfer_id)] = bundle_dir
            if self._suspend_sends:
                record = OutboxRecord(
                    device_id=did,
                    offer=Offer(transfer_id, BLOCK_SIZE, tuple(entries), delta=use_delta, swarm=did_swarm),
                    paths=tuple(str(f.path) for f in files),
                    created_at=datetime.datetime.fromtimestamp(
                        math.floor(_transfers._wall_time()), datetime.UTC
                    ),
                )
                self._outbox_records[(did, transfer_id)] = record
                self._outbox_dirty = True
                self._schedule_outbox_save(immediate=True)
            if did_swarm is not None and group_id is not None:
                origin_targets.append((did, transfer_id))
                peer_transfers[did] = transfer_id
                self._origin_transfer_to_group[(did, transfer_id)] = group_id
        swarm_actions: list[SwarmAction] = []
        if swarm_active and group_id is not None:
            self._origin_groups[group_id] = OriginGroupState(
                group_id=group_id,
                files=files,
                peer_transfers=peer_transfers,
            )
            swarm_actions = self._swarm.start_origin(group_id, entries, origin_targets, now)
        self._dispatch_now(all_actions)
        if swarm_actions:
            self._swarm_dispatch_now(swarm_actions)
        self._drain_deferred()
        return keys

    def decide(
        self,
        key: TransferKey,
        accept: bool,
        *,
        file_indices: Sequence[int] | None = None,
    ) -> None:
        """Trả lời `OfferReceived`. Sai kiểu → TypeError; lượt không biết hay sai pha → bỏ qua."""
        if not isinstance(key, TransferKey):
            raise TypeError("key phải là TransferKey")
        if type(accept) is not bool:
            raise TypeError("accept phải là bool")
        if self._closing or key.direction is not Direction.RECEIVE or self._engine.info(key) is None:
            return
        if file_indices is not None:
            self._call(
                self._engine.decide,
                key.device_id,
                key.transfer_id,
                accept,
                file_indices=tuple(file_indices),
            )
        else:
            self._call(self._engine.decide, key.device_id, key.transfer_id, accept)

    def cancel(self, key: TransferKey) -> None:
        """Hủy lượt `key` (ở trạng thái nào cũng được). Sai kiểu → TypeError; không biết → bỏ qua."""
        if not isinstance(key, TransferKey):
            raise TypeError("key phải là TransferKey")
        if self._closing or self._engine.info(key) is None:
            return
        self._call(self._engine.cancel, key)

    def pause_transfer(self, key: TransferKey) -> bool:
        """Tạm dừng thủ công một lượt đang truyền (`pause-v1`, hoặc tạm dừng cục bộ với peer cũ)."""
        if not isinstance(key, TransferKey):
            raise TypeError("key phải là TransferKey")
        if self._closing or self._engine.info(key) is None:
            return False
        notify_peer = CAP_PAUSE_V1 in self._peer_caps.get(key.device_id, ())
        self._call(self._engine.pause_transfer, key, notify_peer=notify_peer)
        return True

    def resume_transfer(self, key: TransferKey) -> bool:
        """Tiếp tục một lượt đang tạm dừng."""
        if not isinstance(key, TransferKey):
            raise TypeError("key phải là TransferKey")
        if self._closing or self._engine.info(key) is None:
            return False
        notify_peer = CAP_PAUSE_V1 in self._peer_caps.get(key.device_id, ())
        self._call(self._engine.resume_transfer, key, notify_peer=notify_peer)
        return True

    def prioritize_queued(self, key: TransferKey) -> bool:
        """Đẩy một lượt gửi đang xếp hàng lên đầu hàng chờ sau lượt đang chạy."""
        if not isinstance(key, TransferKey):
            raise TypeError("key phải là TransferKey")
        if self._closing or self._engine.info(key) is None:
            return False
        self._call(self._engine.prioritize_queued, key)
        return True

    def cancel_all(self) -> None:
        """Hủy mọi lượt chưa kết thúc."""
        if not self._closing:
            self._cancel_every()

    async def cancel_transfer(
        self, key: TransferKey, *, wait_disk: bool = True, timeout: float = DISK_OP_TIMEOUT
    ) -> bool:
        """Hủy lượt `key` và tùy chọn chờ hàng đĩa của lượt nhận kết thúc.

        Trả `False` nếu không thấy lượt (hoặc đang đóng), `True` nếu đã phát lệnh hủy.
        Nếu chờ đĩa quá `timeout`, ghi log WARNING và vẫn trả `True` vì lượt đã hủy trong engine.
        """
        if not isinstance(key, TransferKey):
            raise TypeError("key phải là TransferKey")
        if self._closing or self._engine.info(key) is None:
            return False
        lane: _DiskLane | None = None
        if key.direction is Direction.RECEIVE:
            pair = (key.device_id, key.transfer_id)
            lane = self._lanes.get(pair)
            if lane is None:
                lane = next(
                    (item for item in self._live_lanes if (item.device_id, item.transfer_id) == pair),
                    None,
                )
        self.cancel(key)
        if wait_disk and lane is not None:
            try:
                await asyncio.wait_for(lane.done.wait(), timeout=timeout)
            except TimeoutError:
                log.warning(
                    "hủy lượt %s (%s) chờ dọn đĩa quá %g s",
                    key.transfer_id[:8],
                    key.device_id[:8],
                    timeout,
                )
        return True

    def get(self, key: TransferKey) -> TransferInfo | None:
        """Bản chụp lượt `key`; None nếu không biết hoặc đã kết thúc."""
        return self._engine.info(key)

    def transfers(self) -> tuple[TransferInfo, ...]:
        """Mọi lượt chưa kết thúc, theo thứ tự tạo."""
        return self._engine.transfers()

    def has_active_for(self, device_id: str) -> bool:
        """Thiết bị có lượt truyền file đang chạy (không tạm dừng) cần keepalive nhạy hơn."""
        return any(
            t.key.device_id == device_id
            and t.status in (TransferStatus.TRANSFERRING, TransferStatus.VERIFYING)
            for t in self._engine.transfers()
        )

    def promised_bytes(self) -> int:
        """Tổng số byte đã hứa nhận của các lượt nhận đang chờ hoặc đang chạy."""
        return self._engine.promised_bytes()

    def history(self, device_id: str | None = None) -> tuple[HistoryEntry, ...]:
        """Lịch sử các lượt đã kết thúc (mvp F5), mới nhất trước; gọi được ở mọi lúc.

        `device_id` khác None: chỉ các lượt với máy đó (kể cả máy đã hủy ghép đôi); sai dạng →
        MessageError.
        """
        if device_id is not None:
            device_id = validate_device_id(device_id)
        return self._history.entries(device_id)

    def clear_history(self, device_id: str | None = None) -> None:
        """Xóa lịch sử (đồng bộ). None: toàn bộ, rỗng ngay trong bộ nhớ, ghi `history.json` rỗng
        (không xóa file). Một máy: bỏ mục của máy đó; file không đọc được lúc nạp thì chỉ xóa
        trong bộ nhớ, không ghi đè (`HistoryStore.clear`). `device_id` sai dạng → MessageError.

        Sau `close` chỉ xóa trong bộ nhớ (WARNING).
        """
        if device_id is not None:
            device_id = validate_device_id(device_id)
        self._history.clear(device_id)

    def delete_history_entry(
        self,
        device_id: str,
        direction: Direction | str,
        transfer_id: str,
    ) -> bool:
        """Xóa một lượt truyền đã kết thúc khỏi lịch sử cục bộ (không xóa file trên đĩa)."""
        device_id = validate_device_id(device_id)
        return self._history.remove_entry(direction, device_id, transfer_id)

    def delete_history_item(
        self,
        device_id: str,
        direction: Direction | str,
        transfer_id: str,
        *,
        path: str | None = None,
        index: int | None = None,
    ) -> bool:
        """Xóa một ảnh/file bên trong lượt truyền khỏi lịch sử cục bộ (không xóa file trên đĩa)."""
        device_id = validate_device_id(device_id)
        return self._history.remove_entry_item(direction, device_id, transfer_id, path=path, index=index)

    def control_up(self, device_id: str, control_id: int, conn: Connection, *, client: bool) -> None:
        """Kết nối điều khiển hiện tại của thiết bị là `conn` (`LinkUp` hoặc `LinkSwitched`)."""
        old = self._controls.pop(device_id, None)
        if old is not None:
            old.outbox.close()
            for (dev, _tid), lane in list(self._lanes.items()):
                if dev == device_id:
                    self._cancel_delta_waiters(lane)
        self._peer_caps[device_id] = (
            frozenset() if self.is_quick_peer(device_id) else frozenset(conn.peer.hello.capabilities)
        )
        outbox = _Outbox(device_id, conn)
        self._tasks.add(outbox.task)
        outbox.task.add_done_callback(self._tasks.discard)
        self._controls[device_id] = _Control(control_id, conn, outbox)
        self._call(
            self._engine.control_up,
            device_id,
            control_id,
            client,
            peer_caps=self._peer_caps[device_id],
        )
        self._swarm_call(self._swarm.control_up, device_id, client=client)

    def control_lost(self, device_id: str, control_id: int) -> None:
        """Kết nối điều khiển `control_id` đã mất (`LinkDown`)."""
        ctl = self._controls.get(device_id)
        lost_active = ctl is not None and ctl.control_id == control_id
        if lost_active and ctl is not None:
            del self._controls[device_id]
            ctl.outbox.close()
        for (dev, _tid), lane in list(self._lanes.items()):
            if dev == device_id:
                self._cancel_delta_waiters(lane)
        self._call(self._engine.control_lost, device_id, control_id)
        if lost_active:
            _stream._close_all_streams(self, device_id)
            for pkey in [k for k in self._swarm_pipes if k[0] == device_id]:
                self._close_swarm_pipe(pkey, abort=True)
            self._swarm_call(self._swarm.control_lost, device_id)

    def on_message(self, device_id: str, control_id: int, msg: object) -> None:
        """Message tới trên kết nối điều khiển `control_id`; loại không thuộc phạm vi bị bỏ qua."""
        if isinstance(msg, _TRANSFER_MESSAGE_TYPES):
            if isinstance(msg, Cancel):
                ctl = self._controls.get(device_id)
                if ctl is not None and ctl.control_id == control_id:
                    ctl.offer_assembler.discard(msg.transfer_id)
            if isinstance(msg, OfferChunk) or (isinstance(msg, Offer) and msg.manifest_chunks is not None):
                ctl = self._controls.get(device_id)
                if ctl is None or ctl.control_id != control_id:
                    return
                try:
                    assembled = ctl.offer_assembler.feed(msg, now=self._loop.time())
                except MessageError as e:
                    log.warning("offer chia mảnh từ %s không hợp lệ: %s", device_id, e)
                    return
                if assembled is None:
                    return
                msg = assembled
            self._call(self._engine.message, device_id, control_id, msg)
            if (
                isinstance(msg, Offer)
                and msg.swarm is not None
                and self._engine.swarm_enabled
                and not self._closing
            ):
                ctl = self._controls.get(device_id)
                if ctl is not None and ctl.control_id == control_id:
                    self._maybe_register_swarm_offer(device_id, msg)
        elif isinstance(msg, _SWARM_MESSAGE_TYPES):
            ctl = self._controls.get(device_id)
            if ctl is not None and ctl.control_id == control_id:
                self._swarm_call(self._swarm.on_message, device_id, msg)

    def forget_device(self, device_id: str) -> None:
        """Hủy ghép đôi (đồng bộ, trong `Node.unpair`): hủy mọi lượt của thiết bị, kết quả `UNPAIRED`."""
        self._peer_caps.pop(device_id, None)
        for info in self._engine.transfers():
            if info.key.device_id == device_id:
                # Thêm trước lời gọi: `TransferEnded` được báo ngay trong lời gọi đó.
                self._unpaired.add(info.key)
                if not self._call(self._engine.cancel, info.key):
                    self._unpaired.discard(info.key)
        _stream._close_all_streams(self, device_id)
        for pkey in [k for k in self._swarm_pipes if k[0] == device_id]:
            self._close_swarm_pipe(pkey, abort=True)
        self._swarm_call(self._swarm.forget_device, device_id)

    def is_quick_peer(self, device_id: str) -> bool:
        """`device_id` đang chạy trong phiên nhận/gửi tạm thời (không nằm trong `trusted.json`)."""
        return device_id in self._quick_peer_names or device_id in self._quick_targets

    def register_quick_peer_name(self, peer_id: str, name: str) -> None:
        self._quick_peer_names[peer_id] = name

    def register_quick_target(self, peer_id: str, server_fingerprint: str, session_token: str) -> None:
        self._quick_targets[peer_id] = (server_fingerprint, session_token)

    def unregister_quick_peer(self, peer_id: str) -> None:
        self._quick_targets.pop(peer_id, None)
        self._quick_peer_names.pop(peer_id, None)

    async def serve_quick_data(self, conn: Connection, peer_id: str, opening: QuickDataOpen) -> None:
        """Kết nối dữ liệu tạm thời vào (đã xác thực `session_token`): giao cho engine."""
        if self._closing:
            conn.abort()
            return
        data_open = DataOpen(
            transfer_id=opening.transfer_id,
            file_index=opening.file_index,
            resume_seq=opening.resume_seq,
        )
        slot = _DataSlot(self._new_id(), peer_id, conn)
        self._data[slot.data_id] = slot
        if not self._call(self._engine.incoming_data, peer_id, slot.data_id, data_open):
            self._finish_slot(slot, abort=True)
            return
        try:
            await slot.done.wait()
        finally:
            if not slot.closed and slot.task is None:
                self._finish_slot(slot, abort=True)
                if not slot.engine_closed:
                    self._call(self._engine.data_closed, peer_id, slot.data_id, False)

    async def serve_data(self, conn: Connection) -> None:
        """Kết nối dữ liệu vào (đã qua kiểm tin cậy): báo engine trước `await` đầu, giữ tới khi xong."""
        opening = conn.opening
        if isinstance(opening, SwarmDataOpen):
            await self._serve_swarm_data(conn, opening)
            return
        if isinstance(opening, DataStreamOpen):
            await _stream._serve_stream_data(self, conn, opening)
            return
        if self._closing or conn.peer.cert is None or not isinstance(opening, DataOpen):
            conn.abort()
            return
        device_id = conn.peer.cert.device_id
        slot = _DataSlot(self._new_id(), device_id, conn)
        self._data[slot.data_id] = slot
        if not self._call(self._engine.incoming_data, device_id, slot.data_id, opening):
            self._finish_slot(slot, abort=True)
            return
        try:
            await slot.done.wait()
        finally:
            if not slot.closed and slot.task is None:
                # Bị hủy (cổng đóng) khi engine còn giữ kết nối chờ `resume`: báo engine quên nó.
                self._finish_slot(slot, abort=True)
                if not slot.engine_closed:
                    self._call(self._engine.data_closed, device_id, slot.data_id, False)

    def begin_close(self) -> None:
        """Bước đầu của `Node.close` (đồng bộ): tạm dừng lượt đang nhận, hủy các lượt còn lại.

        `engine.suspend_receiving` trước: mỗi lượt nhận đang chạy cắt kết nối dữ liệu, đẩy lô khối
        đã ghi (`SyncPart`) rồi `SuspendTemp` (thư mục tạm giữ nguyên cho lần `restore` sau, không
        gửi `cancel`), và kết thúc với `TransferFinished(SUSPENDED)` ngay trong lời gọi này. Sau đó
        ngừng nhận `offer`, từ chối `send` mới, hủy lượt gửi (`cancel{user}`) và `offer` đang chờ
        hỏi hay xếp hàng (`reject{user}`).
        """
        if self._closing:
            return
        self._closing = True
        self._call(self._engine.suspend_receiving)
        if self._suspend_sends:
            self._call(self._engine.suspend_sends)
        self._apply_receiving()  # `_closing`: không nhận nữa
        self._cancel_every()
        _stream._close_all_streams(self)
        self._close_all_swarm()

    def control_idle(self, device_id: str, control_id: int) -> asyncio.Event | None:
        """Sự kiện “hàng gửi điều khiển trống” của kết nối `control_id` với thiết bị (đặt khi hàng
        rỗng và không có message đang gửi, hay hàng đã đóng); None nếu đó không phải kết nối điều
        khiển hiện tại. `ClipboardSync` chờ nó trước mỗi mảnh clip để nhường message truyền file."""
        ctl = self._controls.get(device_id)
        if ctl is None or ctl.control_id != control_id:
            return None
        return ctl.outbox.idle

    async def flush_control(self, timeout: float) -> None:
        """Chờ tối đa `timeout` giây cho mọi hàng gửi điều khiển trống (đẩy hết các `cancel`)."""
        outboxes = [c.outbox for c in self._controls.values() if not c.outbox.closed]
        if not outboxes:
            return
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(timeout):
                for ob in outboxes:
                    await ob.idle.wait()

    async def close(self) -> None:
        """Hủy task mạng, chờ các hàng đĩa xong tối đa `CLOSE_DISK_WAIT`, xả bia mộ, đóng thư mục nhận.

        Thứ tự: `begin_close()` (nếu chưa); hủy task mạng; chờ các hàng đĩa dọn xong (`RemoveTemp`)
        hay chạy nốt thao tác của lượt tạm dừng (`SuspendTemp`) tối đa `CLOSE_DISK_WAIT`; xả
        `tombstones.json` (`_flush_tombstones`) và `history.json` song song, cùng hạn
        `TOMBSTONE_FLUSH_TIMEOUT`; rồi
        `_shutdown_disk()`: `DiskExecutor.shutdown()` và đóng thư mục nhận (ngay, hay ở đuôi đĩa).

        Hết `CLOSE_DISK_WAIT` mà hàng đĩa chưa xong (WARNING): **không hủy** task của chúng (hủy
        giữa `await` một việc đĩa thì không bao giờ tới bước dọn, handle rò tới khi tiến trình
        thoát); mọi hàng bỏ thao tác chưa bắt đầu (`_close_lane(abandon=True)`) **trước** khi xả bia
        mộ và lịch sử, để không việc mới nào chiếm thread của lần ghi `tombstones.json` /
        `history.json`. Việc đang chạy trong
        thread xong thì hàng chỉ đóng handle (`close_temp`, không xóa) rồi đuôi đĩa đóng thư mục
        nhận; `close()` không chờ phần này (`close_time_limit()` không đổi). Đuôi chỉ có tác dụng
        khi event loop còn chạy: CLI thoát ngay sau `close()`, thread đĩa (daemon) chết theo; loop
        kết thúc trước đuôi thì đuôi bị hủy và handle rò tới hết tiến trình.
        Gọi lại được. Bị hủy giữa chừng → bên gọi dùng `abort_now()`.
        """
        import teleport.app.transfers as _transfers

        if self._closed:
            return
        self.begin_close()
        for ctl in self._controls.values():
            ctl.outbox.close()
        tasks = [t for t in (self._timer_task, self._progress_task, *self._tasks) if t is not None]
        while tasks:
            for task in tasks:
                task.cancel()
            await asyncio.wait(tasks)
            # Task bị hủy có thể còn báo engine lúc kết thúc và sinh task mới: hủy nốt.
            tasks = [t for t in self._tasks if not t.done()]
        for lane in list(self._lanes.values()):
            self._close_lane(lane)
        disk = set(self._disk_tasks)
        if disk:
            _, pending = await asyncio.wait(disk, timeout=_transfers.CLOSE_DISK_WAIT)
            if pending:
                log.warning("còn %d việc dọn đĩa chưa xong khi đóng", len(pending))
                self._abandon_lanes()  # trước khi xả bia mộ và lịch sử: không việc mới nào chiếm thread
        await asyncio.gather(
            self._flush_tombstones(),
            self._flush_outbox(),
            self._flush_delta_index(),
            self._flush_receipts(),
            self._history.flush(_transfers.TOMBSTONE_FLUSH_TIMEOUT),
        )
        self._shutdown_disk()
        self._closed = True

    def abort_now(self) -> None:
        """`Node.close` (hay `Node.start`) bị hủy: hủy task mạng, hẹn giờ, tiến độ và lần ghi bia mộ,
        không chờ đĩa, không xả bia mộ và lịch sử; dừng mọi lần mở lại của `restore`.

        **Không hủy task đĩa** (`_disk_tasks`: hàng đĩa, đóng file nguồn, đóng handle mở lại tới
        muộn): mọi hàng bỏ thao tác chưa bắt đầu (`_close_lane(abandon=True)`), rồi
        `_shutdown_disk()` bỏ việc còn xếp hàng ở executor, nên các task này chỉ còn chờ việc đang
        chạy trong thread rồi chạy bước dọn (đóng handle trên loop vì `submit` đã bị từ chối); thư
        mục nhận đóng ngay hay ở đuôi đĩa. Đồng bộ.
        """
        self._closing = True
        self._closed = True
        self._stop_tombstones()
        self._stop_outbox()
        self._stop_delta_index()
        self._history.stop()
        for job in list(self._receipt_jobs):
            job.cancel()
        for stop in self._restore_stops:
            stop.set()
        for ctl in self._controls.values():
            ctl.outbox.close()
        tasks = (
            self._timer_task,
            self._progress_task,
            self._tomb_task,
            self._outbox_task,
            self._delta_index_task,
            *self._receipt_tasks,
            *self._tasks,
        )
        for task in tasks:
            if task is not None:
                task.cancel()
        for slot in list(self._data.values()):
            self._finish_slot(slot, abort=True)
        _stream._close_all_streams(self)
        self._close_all_swarm()
        self._abandon_lanes()
        self._shutdown_disk()

    def _abandon_lanes(self) -> None:
        """Mọi hàng đĩa còn sống (kể cả đang dọn hay tạm dừng): `_close_lane(abandon=True)`."""
        for lane in {*self._lanes.values(), *self._live_lanes}:
            self._close_lane(lane, abandon=True)

    def _live_disk_tasks(self) -> list[asyncio.Task[Any]]:
        return [t for t in self._disk_tasks if not t.done()]

    def _shutdown_disk(self) -> None:
        """`DiskExecutor.shutdown()` rồi đóng thư mục nhận: ngay, hay ở đuôi đĩa (gọi lại được).

        `shutdown()` trước: việc chưa chạy bị bỏ, không thread nào nhận việc mới. Không còn task
        đĩa sống và `busy == 0` → `ReceiveDir.close()` ngay. An toàn dù task đĩa sinh sau đó (ví dụ
        `_close_reader` trong `finally` của task gửi vừa hủy): chúng không dùng thư mục nhận, và
        `submit` của chúng bị từ chối. Còn task đĩa sống hay thread bận → một task đuôi duy nhất
        (`_disk_tail`, `_close_receive_dir_when_idle`) đóng thư mục nhận khi mọi việc dùng nó đã
        `settled()`. Không có hạn: đóng fd dưới tay một thread còn treo là không an toàn. Task đuôi
        và task đĩa từ đây được giữ ở `_detached_tasks` (`Node` có thể bỏ `TransferManager`).
        """
        self._executor.shutdown()
        self._disk_shut = True
        for task in self._live_disk_tasks():
            _keep_detached(task)
        rd = self._receive_dir
        if rd is None or rd.closed or self._disk_tail is not None:
            return
        busy = self._executor.busy
        if busy == 0 and not self._live_disk_tasks():
            rd.close()
            return
        if busy:
            log.warning("còn %d thao tác đĩa đang chạy: đóng thư mục nhận sau khi thread đĩa xong", busy)
        self._disk_tail = self._loop.create_task(
            self._close_receive_dir_when_idle(rd), name=f"{_TASK_NAME}.transfer-disk-tail"
        )
        _keep_detached(self._disk_tail)

    async def _close_receive_dir_when_idle(self, rd: ReceiveDir) -> None:
        """Đuôi đĩa: chờ mọi task đĩa xong (chụp lại `_disk_tasks` mỗi vòng: task mới có thể sinh
        trong lúc chờ) và mọi thread đĩa rảnh, rồi đóng thư mục nhận.

        Lần kiểm cuối và `rd.close()` nằm trong một khối đồng bộ (không `await` xen giữa).
        """
        try:
            while True:
                live = self._live_disk_tasks()
                if live:
                    await asyncio.wait(live)
                    continue
                if self._executor.busy == 0:
                    if not rd.closed:
                        rd.close()
                    return
                await self._executor.wait_idle(_TAIL_IDLE_POLL)
        except Exception:
            log.exception("đóng thư mục nhận sau khi thread đĩa xong lỗi")

    def _call(self, method: Callable[..., list[TransferAction]], *args: Any, **kwargs: Any) -> bool:
        """Gọi engine với `now` đọc lúc gọi rồi thực hiện hành động; đang thực hiện thì hoãn.

        Trả False khi engine ném lỗi (đã ghi log); lời gọi bị hoãn trả True.
        """
        if self._dispatching:
            self._deferred.append((method, args, kwargs))
            return True
        ok = self._run(method, args, kwargs)
        self._drain_deferred()
        return ok

    def _drain_deferred(self) -> None:
        while (not self._dispatching and not self._swarm_dispatching) and (
            self._deferred or self._swarm_deferred
        ):
            if self._deferred:
                method, args, kwargs = self._deferred.popleft()
                self._run(method, args, kwargs)
            elif self._swarm_deferred:
                sw_method, args, kwargs = self._swarm_deferred.popleft()
                self._swarm_run(sw_method, args, kwargs)

    def _run(
        self, method: Callable[..., list[TransferAction]], args: tuple[Any, ...], kwargs: dict[str, Any]
    ) -> bool:
        try:
            actions = method(*args, self._loop.time(), **kwargs)
        except Exception:
            log.exception("TransferEngine.%s ném lỗi", getattr(method, "__name__", "?"))
            return False
        self._dispatch_now(actions)
        return True

    def _dispatch_now(self, actions: list[TransferAction]) -> None:
        """Thực hiện danh sách hành động đồng bộ, rồi cập nhật `hold` và bộ hẹn giờ."""
        self._dispatching = True
        try:
            for action in actions:
                try:
                    self._execute(action)
                except Exception:
                    log.exception("thực hiện %s lỗi", type(action).__name__)
        finally:
            self._dispatching = False
        self._update_holds()
        self._wake_timer()

    def _execute(self, action: TransferAction) -> None:
        if isinstance(action, SendMessage):
            ctl = self._controls.get(action.device_id)
            if ctl is not None and ctl.control_id == action.control_id:
                if isinstance(action.message, Offer):
                    ctl.outbox.put_batch(split_offer_for_wire(action.message))
                else:
                    ctl.outbox.put(action.message)
                if isinstance(action.message, DeltaProbe):
                    self._last_delta_probe = (
                        action.device_id,
                        action.message.transfer_id,
                        action.message.file_index,
                        action.message.seq,
                    )
            if isinstance(action.message, Complete):
                pair = (action.device_id, action.message.transfer_id)
                self._file_roots[(Direction.SEND, *pair, action.message.file_index)] = (
                    action.message.merkle_root
                )
                if pair in self._outbox_records:
                    pending = self._outbox_pending_roots.setdefault(pair, {})
                    if pending.get(action.message.file_index) != action.message.merkle_root:
                        pending[action.message.file_index] = action.message.merkle_root
                        self._outbox_dirty = True
                        self._schedule_outbox_save()
        elif isinstance(action, WriteBlock):
            self._enqueue_write(action)
        elif isinstance(action, SyncPart | ClearBlocks | OpenPart | PrepareDelta | Reread | Finalize):
            self._enqueue_disk(action)
        elif isinstance(action, DeltaMatched):
            lane = self._lanes.get((action.device_id, action.transfer_id))
            if lane is not None:
                fut = lane.delta_waiters.pop((action.file_index, action.seq), None)
                if fut is not None and not fut.done():
                    fut.set_result(action.matched)
        elif isinstance(action, Report):
            self._report(action.event)
        elif isinstance(action, CloseData):
            slot = self._data.get(action.data_id)
            if slot is not None:
                slot.engine_closed = True
                self._finish_slot(slot, abort=True)
        elif isinstance(action, SendBlocks | ReceiveBlocks):
            self._start_data_task(action)
        elif isinstance(action, OpenData):
            self._open_data(action)
        elif isinstance(action, OpenDataStream):
            _stream._handle_open_data_stream(self, action)
        elif isinstance(action, StreamSendFile):
            _stream._handle_stream_send_file(self, action)
        elif isinstance(action, StreamRecvReady):
            _stream._handle_stream_recv_ready(self, action)
        elif isinstance(action, CloseDataStreams):
            _stream._handle_close_data_streams(self, action)
        elif isinstance(action, CreateTemp):
            self._create_lane(action)  # `transfer.json` ghi từ `action.offer` trong `_lane_op`
        elif isinstance(action, RemoveTemp):
            lane = self._lanes.get((action.device_id, action.transfer_id))
            if lane is not None:
                lane.keep_record = action.keep_record  # đặt trước `_close_lane` (lượt DONE giữ bản ghi)
                self._close_lane(lane)
        elif isinstance(action, SuspendTemp):
            lane = self._lanes.get((action.device_id, action.transfer_id))
            if lane is not None:
                lane.suspended = True  # đặt trước `_close_lane`: thao tác ghi đứng trước vẫn chạy
                self._close_lane(lane)
        elif isinstance(action, TombstonesChanged):
            # Không chụp ở đây (đang thực hiện danh sách hành động): hẹn `_snapshot_tombstones`.
            self._tomb_dirty = True
            self._schedule_tombstone_snapshot()
        elif isinstance(action, CheckSpace):
            rd = self._receive_dir  # chụp lúc giao việc
            self._spawn(self._check_space(action, rd), f"transfer-check {action.transfer_id[:8]}", rd=rd)
        elif isinstance(action, CheckSource):
            self._spawn(self._check_source(action), f"transfer-check {action.transfer_id[:8]}")
        elif isinstance(action, CheckDelta):
            self._spawn(self._check_delta(action), f"transfer-delta {action.transfer_id[:8]}")
        elif isinstance(action, AskUser):
            self._ask_user(action)

    def _cancel_every(self) -> None:
        for info in self._engine.transfers():
            self._call(self._engine.cancel, info.key)

    def _check_send_target(self, device_id: str) -> None:
        if self._closing:
            raise RuntimeError("node đang đóng")
        validate_device_id(device_id)
        if device_id == self._identity.device_id:
            raise ValueError("không gửi file cho chính máy này")
        if device_id in self._quick_targets:
            return
        if self._store.get(device_id) is None:
            raise KeyError(device_id)

    def _spawn(
        self, coro: Any, name: str, *, disk: bool = False, rd: ReceiveDir | None = None
    ) -> asyncio.Task[Any]:
        """Tạo task (mạng hay đĩa). `rd`: task dùng thư mục nhận này; đăng ký ngay (đồng bộ) là một
        người dùng của nó tới khi task xong (`_retire_receive_dir` chờ)."""
        task = asyncio.create_task(coro, name=f"{_TASK_NAME}.{name}")
        tasks = self._disk_tasks if disk else self._tasks
        tasks.add(task)
        task.add_done_callback(tasks.discard)
        if rd is not None:
            use = self._dir_use(rd)
            use.users += 1
            use.idle.clear()
            task.add_done_callback(functools.partial(self._release_dir, rd))
        if disk and self._disk_shut:
            _keep_detached(task)  # sau `_shutdown_disk`: `Node` có thể đã bỏ `TransferManager`
        return task

    # ---- Gắn từ _events ----
    _dir_use = _events._dir_use
    _release_dir = _events._release_dir
    _track_job = _events._track_job
    _retire_receive_dir = _events._retire_receive_dir
    _close_retired = _events._close_retired
    _update_holds = _events._update_holds
    _wake_timer = _events._wake_timer
    _next_wakeup_time = _events._next_wakeup_time
    _timer = _events._timer
    _emit = _events._emit
    _report = _events._report
    _record_history = _events._record_history
    _forget_transfer = _events._forget_transfer
    _ask_user = _events._ask_user
    _asks = _events._asks
    _auto_decide = _events._auto_decide
    _progress = _events._progress
    _progress_tick = _events._progress_tick
    # ---- Gắn từ _data ----
    _finish_slot = _data._finish_slot
    _open_data = _data._open_data
    _open_data_task = _data._open_data_task
    _start_data_task = _data._start_data_task
    _before_chunk = _data._before_chunk
    _count_chunk = _data._count_chunk
    _acquire_send_slot = _data._acquire_send_slot
    _send_blocks = _data._send_blocks
    _send_file = _data._send_file
    _close_reader = _data._close_reader
    _wait_write_room = _data._wait_write_room
    _receive_blocks = _data._receive_blocks
    _check_space = _data._check_space
    _check_source = _data._check_source
    _check_delta = _data._check_delta
    # ---- Gắn từ _disk ----
    _create_lane = _disk._create_lane
    _lane_for = _disk._lane_for
    _enqueue_write = _disk._enqueue_write
    _enqueue_disk = _disk._enqueue_disk
    _cancel_delta_waiters = staticmethod(_disk._cancel_delta_waiters)
    _notify_lane = staticmethod(_disk._notify_lane)
    _drop_ops = staticmethod(_disk._drop_ops)
    _drop_suspended_ops = staticmethod(_disk._drop_suspended_ops)
    _close_lane = _disk._close_lane
    _fail_lane = _disk._fail_lane
    _run_lane = _disk._run_lane
    _lane_job = _disk._lane_job
    _lane_op = _disk._lane_op
    _part = staticmethod(_disk._part)
    _prepare_delta_op = _disk._prepare_delta_op
    _cleanup_lane = _disk._cleanup_lane
    _close_temp = _disk._close_temp
    # ---- Gắn từ _restore ----
    restore = _restore.restore
    cleanup_temps = _restore.cleanup_temps
    _trusted_ids = _restore._trusted_ids
    _load_config_store = _restore._load_config_store
    _restore_load_tombstones = _restore._restore_load_tombstones
    _restore_load_outbox = _restore._restore_load_outbox
    _restore_load_delta_index = _restore._restore_load_delta_index
    _restore_verify_outbox = _restore._restore_verify_outbox
    _restore_scan = _restore._restore_scan
    _restore_open = _restore._restore_open
    _close_late_handle = _restore._close_late_handle
    _restore_apply = _restore._restore_apply
    _restore_engine = _restore._restore_engine
    _discard_temp = _restore._discard_temp
    _discard_temp_job = _restore._discard_temp_job
    # ---- Gắn từ _stores ----
    _schedule_tombstone_snapshot = _stores._schedule_tombstone_snapshot
    _snapshot_tombstones = _stores._snapshot_tombstones
    _write_tombstones = _stores._write_tombstones
    _stop_tombstones = _stores._stop_tombstones
    _flush_tombstones = _stores._flush_tombstones
    _schedule_outbox_save = _stores._schedule_outbox_save
    _snapshot_outbox = _stores._snapshot_outbox
    _write_outbox = _stores._write_outbox
    _stop_outbox = _stores._stop_outbox
    _flush_outbox = _stores._flush_outbox
    _schedule_delta_index_save = _stores._schedule_delta_index_save
    _snapshot_delta_index = _stores._snapshot_delta_index
    _write_delta_index = _stores._write_delta_index
    _stop_delta_index = _stores._stop_delta_index
    _flush_delta_index = _stores._flush_delta_index
    _record_receipt = _stores._record_receipt
    _write_receipt = _stores._write_receipt
    _flush_receipts = _stores._flush_receipts
    # ---- Gắn từ _swarm ----
    _maybe_register_swarm_offer = _swarm._maybe_register_swarm_offer
    _register_swarm_offer = _swarm._register_swarm_offer
    _send_swarm_ctrl = _swarm._send_swarm_ctrl
    _swarm_call = _swarm._swarm_call
    _swarm_run = _swarm._swarm_run
    _swarm_dispatch_now = _swarm._swarm_dispatch_now
    _swarm_execute = _swarm._swarm_execute
    _close_swarm_pipe = _swarm._close_swarm_pipe
    _open_swarm_data = _swarm._open_swarm_data
    _open_swarm_data_task = _swarm._open_swarm_data_task
    _serve_swarm_data = _swarm._serve_swarm_data
    _wait_write_room_swarm = _swarm._wait_write_room_swarm
    _swarm_read_loop = _swarm._swarm_read_loop
    _swarm_write_loop = _swarm._swarm_write_loop
    _run_origin_prefetch = _swarm._run_origin_prefetch
    _fetch_swarm_block_from_disk = _swarm._fetch_swarm_block_from_disk
    _run_swarm_read = _swarm._run_swarm_read
    _close_origin_group = _swarm._close_origin_group
    _close_origin_readers = _swarm._close_origin_readers
    _close_all_swarm = _swarm._close_all_swarm
