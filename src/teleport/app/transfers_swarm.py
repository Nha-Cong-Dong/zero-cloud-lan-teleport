"""Điều phối Chuyền tay nội bộ (LAN Swarm) trên `TransferManager`."""

from __future__ import annotations

import asyncio
import contextlib
import functools
import logging
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from teleport.app import storage
from teleport.app import swarm as swarm_helper
from teleport.app.diskio import DiskJob
from teleport.app.sources import SourceChanged
from teleport.app.swarm import SWARM_CACHE_MAX_BLOCKS, OriginGroupState, PipeKey, SwarmPipeState, SwarmReadReq
from teleport.app.transfers_types import (
    _DiskLane,
    _error_label,
    _job_result,
    _JobDropped,
    _sha256,
)
from teleport.core.blocks import BlockError, SwarmBlockHeader, block_count
from teleport.core.merkle import MerkleStream
from teleport.core.messages import Offer, SwarmDataOpen, SwarmPullReject
from teleport.core.swarm import (
    CloseSwarmData,
    FlushSwarmBlock,
    OpenSwarmData,
    OriginPeerProgress,
    PrefetchOrigin,
    SendOriginComplete,
    SendSwarmControl,
    ServeSwarmBlock,
    SwarmAction,
    SwarmControlMessage,
    SwarmFallbackDirect,
    SwarmOriginFileComplete,
)
from teleport.core.transfer import Direction, TransferKey
from teleport.net.connection import Connection, ConnectionLostError

if TYPE_CHECKING:
    from teleport.app.transfers import TransferManager

log = logging.getLogger("teleport.app.transfers")


def _maybe_register_swarm_offer(self: TransferManager, device_id: str, msg: Offer) -> None:
    key = TransferKey(device_id, Direction.RECEIVE, msg.transfer_id)
    if self._engine.info(key) is not None and msg.swarm is not None:
        self._register_swarm_offer(device_id, msg)


def _register_swarm_offer(self: TransferManager, device_id: str, offer: Offer) -> None:
    assert offer.swarm is not None
    self._recv_groups[(device_id, offer.transfer_id)] = (device_id, offer.swarm.group_id)
    self._swarm_call(
        self._swarm.register_receiver,
        device_id,
        offer.swarm.group_id,
        offer.transfer_id,
        offer.files,
        offer.swarm.peers,
        tuple(self._trusted_ids()),
    )


def _send_swarm_ctrl(self: TransferManager, device_id: str, msg: SwarmControlMessage) -> None:
    ctl = self._controls.get(device_id)
    if ctl is not None:
        ctl.outbox.put(msg)


def _swarm_call(
    self: TransferManager, method: Callable[..., list[SwarmAction]], *args: Any, **kwargs: Any
) -> bool:
    """Gọi `SwarmCoordinator` với `now` đọc lúc gọi; đang thực hiện thì hoãn."""
    if self._swarm_dispatching:
        self._swarm_deferred.append((method, args, kwargs))
        return True
    ok = self._swarm_run(method, args, kwargs)
    self._drain_deferred()
    return ok


def _swarm_run(
    self: TransferManager,
    method: Callable[..., list[SwarmAction]],
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
) -> bool:
    try:
        actions = method(*args, now=self._loop.time(), **kwargs)
    except Exception:
        log.exception("SwarmCoordinator.%s ném lỗi", getattr(method, "__name__", "?"))
        return False
    self._swarm_dispatch_now(actions)
    return True


def _swarm_dispatch_now(self: TransferManager, actions: list[SwarmAction]) -> None:
    self._swarm_dispatching = True
    try:
        for action in actions:
            try:
                self._swarm_execute(action)
            except Exception:
                log.exception("thực hiện %s lỗi", type(action).__name__)
    finally:
        self._swarm_dispatching = False
    self._wake_timer()


def _swarm_execute(self: TransferManager, action: SwarmAction) -> None:
    if isinstance(action, SendSwarmControl):
        self._send_swarm_ctrl(action.device_id, action.message)
    elif isinstance(action, OpenSwarmData):
        self._open_swarm_data(action)
    elif isinstance(action, CloseSwarmData):
        pkey = (action.device_id, action.origin_id, action.group_id, action.puller_id)
        self._close_swarm_pipe(pkey, abort=False)
    elif isinstance(action, PrefetchOrigin):
        self._spawn(
            self._run_origin_prefetch(action),
            f"swarm-prefetch {action.group_id[:8]}",
        )
    elif isinstance(action, ServeSwarmBlock):
        pkey = (action.device_id, action.origin_id, action.group_id, action.puller_id)
        pipe = self._swarm_pipes.get(pkey)
        if pipe is None:
            pipe = SwarmPipeState(key=pkey, is_writer=True)
            self._swarm_pipes[pkey] = pipe
        pipe.send_queue.append(action)
        pipe.send_wake.set()
    elif isinstance(action, FlushSwarmBlock):
        ckey = (action.origin_id, action.group_id, action.file_index, action.block_index)
        data = self._swarm_cache.pop_staged(ckey)
        if data is None:
            data = self._swarm_cache.get(ckey)
        if data is None:
            return
        payload_key = (action.origin_id, action.transfer_id, action.file_index, action.block_index)
        self._payloads[payload_key] = data
        try:
            self._call(
                self._engine.swarm_block_flushed,
                action.origin_id,
                action.transfer_id,
                action.file_index,
                action.block_index,
                action.digest,
            )
        finally:
            self._payloads.pop(payload_key, None)
    elif isinstance(action, SendOriginComplete):
        self._call(
            self._engine.swarm_send_complete,
            action.device_id,
            action.transfer_id,
            action.file_index,
            action.root,
        )
    elif isinstance(action, OriginPeerProgress):
        self._call(
            self._engine.swarm_send_progress,
            action.device_id,
            action.transfer_id,
            action.file_index,
            action.sent_bytes,
        )
    elif isinstance(action, SwarmFallbackDirect):
        self._swarm_cache.clear_staged_group(action.origin_id, action.group_id)
        self._recv_groups.pop((action.origin_id, action.transfer_id), None)
        lane = self._lanes.get((action.origin_id, action.transfer_id))
        if lane is not None:
            lane.swarm_join_pending = None
        self._call(self._engine.swarm_fallback_to_direct, action.origin_id, action.transfer_id)
    elif isinstance(action, SwarmOriginFileComplete):
        pass


def _close_swarm_pipe(self: TransferManager, pkey: PipeKey, *, abort: bool) -> None:
    pipe = self._swarm_pipes.pop(pkey, None)
    if pipe is None:
        return
    pipe.closed = True
    pipe.send_wake.set()
    if pipe.conn is not None and (abort or not pipe.is_writer or self._closing):
        pipe.conn.abort()


def _open_swarm_data(self: TransferManager, a: OpenSwarmData) -> None:
    pkey: PipeKey = (a.device_id, a.origin_id, a.group_id, a.puller_id)
    ctl = self._controls.get(a.device_id)
    device = self._store.get(a.device_id)
    if self._closing or ctl is None or device is None:
        self._swarm_call(self._swarm.data_closed, a.device_id, a.origin_id, a.group_id, a.puller_id)
        return
    old = self._swarm_pipes.get(pkey)
    if old is not None and old.is_writer and a.puller_id == a.device_id and old.conn is None:
        pipe = old
        pipe.connecting = True
    else:
        if old is not None:
            self._close_swarm_pipe(pkey, abort=True)
        pipe = SwarmPipeState(
            key=pkey,
            is_writer=(a.puller_id == a.device_id),
            connecting=True,
        )
        self._swarm_pipes[pkey] = pipe
    peer = ctl.conn.peer
    opening = SwarmDataOpen(a.origin_id, a.group_id, a.puller_id, a.seq)
    self._spawn(
        self._open_swarm_data_task(pipe, opening, peer.address, peer.port, device.cert_pem),
        f"swarm-open {a.group_id[:8]}",
    )


async def _open_swarm_data_task(
    self: TransferManager,
    pipe: SwarmPipeState,
    opening: SwarmDataOpen,
    address: str,
    port: int,
    cert_pem: str,
) -> None:
    import teleport.app.transfers as _transfers

    peer_id, origin_id, group_id, puller_id = pipe.key
    try:
        conn = await _transfers.open_data(address, port, self._identity, self._hello, cert_pem, opening)
    except Exception as e:
        log.debug("không mở được kết nối chuyền tay tới %s: %s", peer_id[:8], type(e).__name__)
        if self._swarm_pipes.get(pipe.key) is pipe:
            self._swarm_pipes.pop(pipe.key, None)
            pipe.closed = True
            if not self._closing:
                self._swarm_call(self._swarm.data_closed, peer_id, origin_id, group_id, puller_id)
        return
    pipe.connecting = False
    if self._closing or pipe.closed or self._swarm_pipes.get(pipe.key) is not pipe:
        conn.abort()
        return
    pipe.conn = conn
    self._swarm.data_opened(peer_id, origin_id, group_id, puller_id, opening.seq, self._loop.time())
    if pipe.is_writer:
        pipe.task = self._spawn(
            self._swarm_write_loop(pipe.key, pipe, conn),
            f"swarm-send {group_id[:8]}",
        )
    else:
        pipe.task = self._spawn(
            self._swarm_read_loop(pipe.key, pipe, conn),
            f"swarm-recv {group_id[:8]}",
        )


async def _serve_swarm_data(self: TransferManager, conn: Connection, opening: SwarmDataOpen) -> None:
    if self._closing or conn.peer.cert is None:
        conn.abort()
        return
    device_id = conn.peer.cert.device_id
    origin_id, group_id, puller_id = opening.origin_id, opening.group_id, opening.puller_id
    own_id = self._identity.device_id
    if puller_id == own_id:
        is_writer = False
        allowed = self._swarm.peer_allows_receive(origin_id, group_id, device_id)
    elif puller_id == device_id:
        is_writer = True
        allowed = self._swarm.peer_allows_serve(origin_id, group_id, device_id)
    else:
        conn.abort()
        return
    if not allowed:
        conn.abort()
        return
    pkey: PipeKey = (device_id, origin_id, group_id, puller_id)
    old = self._swarm_pipes.get(pkey)
    if is_writer and old is not None and not old.closed and old.conn is None and not old.connecting:
        pipe = old
        pipe.conn = conn
    else:
        if old is not None:
            self._close_swarm_pipe(pkey, abort=True)
        pipe = SwarmPipeState(key=pkey, is_writer=is_writer, conn=conn)
        self._swarm_pipes[pkey] = pipe
    self._swarm.data_opened(device_id, origin_id, group_id, puller_id, opening.seq, self._loop.time())
    if is_writer:
        await self._swarm_write_loop(pkey, pipe, conn)
    else:
        await self._swarm_read_loop(pkey, pipe, conn)


async def _wait_write_room_swarm(self: TransferManager, pair: tuple[str, str], pipe: SwarmPipeState) -> None:
    import teleport.app.transfers as _transfers

    while not pipe.closed and not self._closing:
        lane = self._lanes.get(pair)
        if lane is None or lane.failed or lane.closing or lane.pending_writes < _transfers.WRITE_QUEUE_BLOCKS:
            return
        wake = asyncio.Event()
        lane.waiters.add(wake)
        try:
            await wake.wait()
        finally:
            lane.waiters.discard(wake)


async def _swarm_read_loop(
    self: TransferManager, pkey: PipeKey, pipe: SwarmPipeState, conn: Connection
) -> None:
    peer_id, origin_id, group_id, puller_id = pkey
    bad_block: tuple[int, int] | None = None
    pending_hash: tuple[SwarmBlockHeader, bytearray, bytes | None, asyncio.Task[bytes]] | None = None
    read_task: asyncio.Task[tuple[SwarmBlockHeader, bytearray] | None] | None = None
    try:

        def _commit_hashed(
            header: SwarmBlockHeader,
            payload: bytearray,
            expected: bytes | None,
            digest: bytes,
        ) -> bool:
            nonlocal bad_block
            if digest != header.sha256 or (expected is not None and digest != expected):
                bad_block = (header.file_index, header.index)
                return False
            if expected is None:
                active = self._swarm.receiver_active_file(origin_id, group_id)
                if active == header.file_index:
                    # Khối đến trễ sau khi đã flush vẫn giữ đúng hash header -> bỏ qua thay vì
                    # báo `block_bad` phá hỏng phiên Swarm.
                    if self._swarm.receiver_has_block(origin_id, group_id, header.file_index, header.index):
                        return True
                    bad_block = (header.file_index, header.index)
                    return False
                return True
            data = bytes(payload)
            ckey = (origin_id, group_id, header.file_index, header.index)
            self._swarm_cache.set_max_blocks(SWARM_CACHE_MAX_BLOCKS)
            self._swarm_cache.stage_and_cache(ckey, data)
            self._swarm_call(
                self._swarm.block_received,
                peer_id,
                origin_id,
                group_id,
                header.file_index,
                header.index,
                digest,
            )
            if not self._swarm.has_staged_block(origin_id, group_id, header.file_index, header.index):
                self._swarm_cache.unstage(ckey)
            return True

        while not pipe.closed and not conn.closed and not self._closing:
            if pending_hash is None:
                if read_task is None:
                    file_sizes = self._swarm.receiver_file_sizes(origin_id, group_id)
                    transfer_id = self._swarm.receiver_transfer_id(origin_id, group_id)
                    if file_sizes is None or transfer_id is None:
                        break
                    await self._wait_write_room_swarm((origin_id, transfer_id), pipe)
                    if pipe.closed or conn.closed or self._closing:
                        break
                    read_task = asyncio.create_task(conn.read_swarm_block(file_sizes=file_sizes))
                try:
                    frame = await read_task
                except BlockError:
                    bad_block = (0, 0)
                    break
                finally:
                    read_task = None
                if frame is None:
                    break
                header, payload = frame
                expected = self._swarm.expected_digest(origin_id, group_id, header.file_index, header.index)
                hash_task = asyncio.create_task(asyncio.to_thread(_sha256, payload))
                pending_hash = (header, payload, expected, hash_task)
                del frame, payload
                continue

            if read_task is None:
                file_sizes = self._swarm.receiver_file_sizes(origin_id, group_id)
                transfer_id = self._swarm.receiver_transfer_id(origin_id, group_id)
                if file_sizes is not None and transfer_id is not None:
                    lane = self._lanes.get((origin_id, transfer_id))
                    if lane is None or lane.pending_writes < 12:
                        read_task = asyncio.create_task(conn.read_swarm_block(file_sizes=file_sizes))

            hash_task = pending_hash[3]
            if read_task is None:
                prev_hdr, prev_payload, prev_exp, _ = pending_hash
                pending_hash = None
                prev_digest = await hash_task
                if pipe.closed or self._closing:
                    del prev_payload
                    break
                ok = _commit_hashed(prev_hdr, prev_payload, prev_exp, prev_digest)
                del prev_payload
                if not ok:
                    break
                continue

            done_set, _ = await asyncio.wait({read_task, hash_task}, return_when=asyncio.FIRST_COMPLETED)
            if hash_task in done_set:
                prev_hdr, prev_payload, prev_exp, _ = pending_hash
                pending_hash = None
                prev_digest = await hash_task
                if pipe.closed or self._closing:
                    del prev_payload
                    break
                ok = _commit_hashed(prev_hdr, prev_payload, prev_exp, prev_digest)
                del prev_payload
                if not ok:
                    break
                if pipe.closed or conn.closed or self._closing:
                    break
            if read_task in done_set:
                try:
                    frame = await read_task
                except BlockError:
                    read_task = None
                    if pending_hash is not None:
                        prev_hdr, prev_payload, prev_exp, prev_task = pending_hash
                        pending_hash = None
                        prev_digest = await prev_task
                        if not pipe.closed and not self._closing:
                            _commit_hashed(prev_hdr, prev_payload, prev_exp, prev_digest)
                        del prev_payload
                    bad_block = (0, 0)
                    break
                finally:
                    read_task = None
                if pending_hash is not None:
                    prev_hdr, prev_payload, prev_exp, prev_task = pending_hash
                    pending_hash = None
                    prev_digest = await prev_task
                    if pipe.closed or self._closing:
                        del prev_payload
                        break
                    ok = _commit_hashed(prev_hdr, prev_payload, prev_exp, prev_digest)
                    del prev_payload
                    if not ok:
                        break
                if frame is None:
                    break
                header, payload = frame
                expected = self._swarm.expected_digest(origin_id, group_id, header.file_index, header.index)
                hash_task = asyncio.create_task(asyncio.to_thread(_sha256, payload))
                pending_hash = (header, payload, expected, hash_task)
                del frame, payload
    except ConnectionLostError:
        pass
    except Exception:
        log.exception("lỗi khi đọc khối chuyền tay từ %s", peer_id[:8])
    finally:
        if read_task is not None:
            if not read_task.done():
                read_task.cancel()
            with contextlib.suppress(BaseException):
                await read_task
        if pending_hash is not None:
            if not pending_hash[3].done():
                pending_hash[3].cancel()
            with contextlib.suppress(BaseException):
                await pending_hash[3]
        conn.abort()
        if self._swarm_pipes.get(pkey) is pipe:
            del self._swarm_pipes[pkey]
        pipe.closed = True
        if not self._closing:
            if bad_block is not None:
                self._swarm_call(
                    self._swarm.block_bad,
                    peer_id,
                    origin_id,
                    group_id,
                    bad_block[0],
                    bad_block[1],
                )
            self._swarm_call(self._swarm.data_closed, peer_id, origin_id, group_id, puller_id)


async def _swarm_write_loop(
    self: TransferManager, pkey: PipeKey, pipe: SwarmPipeState, conn: Connection
) -> None:
    peer_id, origin_id, group_id, puller_id = pkey
    graceful = False
    try:
        while not self._closing and not conn.closed:
            if not pipe.send_queue:
                if pipe.closed:
                    graceful = True
                    break
                pipe.send_wake.clear()
                if not pipe.send_queue and not pipe.closed:
                    await pipe.send_wake.wait()
                continue
            if pipe.closed:
                break
            req = pipe.send_queue.popleft()
            digest = self._swarm.expected_digest(req.origin_id, req.group_id, req.file_index, req.block_index)
            if digest is None:
                continue
            self._swarm_cache.set_max_blocks(SWARM_CACHE_MAX_BLOCKS)
            data = self._swarm_cache.get((req.origin_id, req.group_id, req.file_index, req.block_index))
            if data is None:
                data = await self._fetch_swarm_block_from_disk(
                    req.origin_id, req.group_id, req.file_index, req.block_index, digest
                )
            if pipe.closed or conn.closed or self._closing:
                break
            if data is None:
                self._send_swarm_ctrl(
                    peer_id,
                    SwarmPullReject(
                        req.origin_id,
                        req.group_id,
                        req.file_index,
                        req.seq,
                        (req.block_index,),
                        "unavailable",
                    ),
                )
                continue
            before_chunk: Callable[[int], Any] = self._before_chunk
            if req.origin_id == self._identity.device_id:
                og = self._origin_groups.get(req.group_id)
                tid = None if og is None else og.peer_transfers.get(peer_id)
                if tid is not None:
                    before_chunk = functools.partial(self._count_chunk, (peer_id, tid))
            await conn.write_swarm_block(
                req.file_index,
                req.block_index,
                digest,
                data,
                before_chunk=before_chunk,
            )
        if graceful and not conn.closed:
            await conn.close()
    except ConnectionLostError:
        pass
    except Exception:
        log.exception("lỗi khi gửi khối chuyền tay tới %s", peer_id[:8])
    finally:
        if not graceful or not conn.closed:
            conn.abort()
        if self._swarm_pipes.get(pkey) is pipe:
            del self._swarm_pipes[pkey]
        pipe.closed = True
        if not self._closing:
            self._swarm_call(self._swarm.data_closed, peer_id, origin_id, group_id, puller_id)


async def _run_origin_prefetch(self: TransferManager, a: PrefetchOrigin) -> None:
    import teleport.app.transfers as _transfers

    og = self._origin_groups.get(a.group_id)
    if og is None or og.closed or self._closing or not 0 <= a.file_index < len(og.files):
        return
    sf = og.files[a.file_index]
    job: DiskJob[list[tuple[int, bytes, bytes]]] | None = None
    try:
        async with og.io_lock:
            if og.closed or self._closing:
                return
            try:
                job = self._executor.submit(
                    swarm_helper.prefetch_origin_blocks,
                    og.readers,
                    sf,
                    a.file_index,
                    a.start_block,
                    a.count,
                )
            except RuntimeError:
                return
            try:
                blocks = await _job_result(job, _transfers.DISK_OP_TIMEOUT)
            except asyncio.CancelledError:
                job.cancel()
                await asyncio.shield(job.settled())
                raise
            except BaseException:
                job.cancel()
                await asyncio.shield(job.settled())
                raise
    except asyncio.CancelledError:
        raise
    except SourceChanged:
        peer_items = list(og.peer_transfers.items())
        self._close_origin_group(a.group_id)
        self._swarm_call(self._swarm.close_origin, a.group_id, "source_changed")
        for pid, tid in peer_items:
            self._call(self._engine.source_failed, pid, tid, a.file_index, True)
        return
    except _JobDropped:
        return
    except Exception as e:
        log.warning(
            "đọc trước nhóm %s file %d lỗi: %s",
            a.group_id[:8],
            a.file_index,
            _error_label(e),
        )
        peer_items = list(og.peer_transfers.items())
        self._close_origin_group(a.group_id)
        self._swarm_call(self._swarm.close_origin, a.group_id, "error")
        for pid, tid in peer_items:
            self._call(self._engine.source_failed, pid, tid, a.file_index, False)
        return
    if og.closed or self._closing:
        return
    stream = og.streams.setdefault(a.file_index, MerkleStream())
    if stream.count != a.start_block:
        return
    self._swarm_cache.set_max_blocks(SWARM_CACHE_MAX_BLOCKS)
    own_id = self._identity.device_id
    digest_chunks: list[bytes] = []
    for idx, data, digest in blocks:
        stream.feed(digest)
        digest_chunks.append(digest)
        self._swarm_cache.put_lru((own_id, a.group_id, a.file_index, idx), data)
    total_blocks = block_count(sf.entry.size)
    root = stream.root() if stream.count == total_blocks else None
    self._swarm_call(
        self._swarm.origin_prefetched,
        a.group_id,
        a.file_index,
        a.start_block,
        b"".join(digest_chunks),
        root,
    )


async def _fetch_swarm_block_from_disk(
    self: TransferManager,
    origin_id: str,
    group_id: str,
    file_index: int,
    block_index: int,
    expected_digest: bytes,
) -> bytes | None:
    import teleport.app.transfers as _transfers

    if origin_id == self._identity.device_id:
        og = self._origin_groups.get(group_id)
        if og is None or og.closed or self._closing or not 0 <= file_index < len(og.files):
            return None
        sf = og.files[file_index]
        job: DiskJob[tuple[bytes, bytes]] | None = None
        try:
            async with og.io_lock:
                if og.closed or self._closing:
                    return None
                job = self._executor.submit(
                    swarm_helper.read_origin_block,
                    og.readers,
                    sf,
                    file_index,
                    block_index,
                )
                try:
                    data, digest = await _job_result(job, _transfers.DISK_OP_TIMEOUT)
                except asyncio.CancelledError:
                    job.cancel()
                    await asyncio.shield(job.settled())
                    raise
                except BaseException:
                    job.cancel()
                    await asyncio.shield(job.settled())
                    raise
        except asyncio.CancelledError:
            raise
        except SourceChanged:
            peer_items = list(og.peer_transfers.items())
            self._close_origin_group(group_id)
            self._swarm_call(self._swarm.close_origin, group_id, "source_changed")
            for pid, tid in peer_items:
                self._call(self._engine.source_failed, pid, tid, file_index, True)
            return None
        except Exception as e:
            log.debug(
                "đọc khối swarm từ nguồn %s file %d khối %d lỗi: %s",
                group_id[:8],
                file_index,
                block_index,
                _error_label(e),
            )
            return None
        if digest != expected_digest:
            peer_items = list(og.peer_transfers.items())
            self._close_origin_group(group_id)
            self._swarm_call(self._swarm.close_origin, group_id, "source_changed")
            for pid, tid in peer_items:
                self._call(self._engine.source_failed, pid, tid, file_index, True)
            return None
        self._swarm_cache.set_max_blocks(SWARM_CACHE_MAX_BLOCKS)
        self._swarm_cache.put_lru((origin_id, group_id, file_index, block_index), data)
        return data

    transfer_id = self._swarm.receiver_transfer_id(origin_id, group_id)
    if transfer_id is None:
        return None
    lane = self._lanes.get((origin_id, transfer_id))
    if lane is not None and not lane.failed and not lane.closing and file_index in lane.parts:
        fut: asyncio.Future[bytes | None] = self._loop.create_future()
        lane.read_ops.append(SwarmReadReq(file_index, block_index, fut))
        lane.wake.set()
        part_data = await fut
        if part_data is not None:
            digest = await asyncio.to_thread(_sha256, part_data)
            if digest == expected_digest:
                self._swarm_cache.set_max_blocks(SWARM_CACHE_MAX_BLOCKS)
                self._swarm_cache.put_lru((origin_id, group_id, file_index, block_index), part_data)
                return part_data
    final_path = self._final_paths.get((origin_id, transfer_id, file_index))
    file_sizes = self._swarm.receiver_file_sizes(origin_id, group_id)
    if final_path is None or file_sizes is None or not 0 <= file_index < len(file_sizes):
        return None
    try:
        fjob = self._executor.submit(
            storage.read_verified_file_block,
            final_path,
            block_index,
            file_sizes[file_index],
            expected_digest,
        )
        verified = await _job_result(fjob, _transfers.DISK_OP_TIMEOUT)
    except Exception as e:
        log.debug(
            "đọc khối swarm từ tệp đích %s file %d khối %d lỗi: %s",
            group_id[:8],
            file_index,
            block_index,
            _error_label(e),
        )
        return None
    if verified is not None:
        self._swarm_cache.set_max_blocks(SWARM_CACHE_MAX_BLOCKS)
        self._swarm_cache.put_lru((origin_id, group_id, file_index, block_index), verified)
    return verified


async def _run_swarm_read(self: TransferManager, lane: _DiskLane, req: SwarmReadReq) -> None:
    import teleport.app.transfers as _transfers

    if req.fut.done():
        return
    if lane.closing or lane.failed:
        req.fut.set_result(None)
        return
    part = lane.parts.get(req.file_index)
    if part is None or part.closed:
        req.fut.set_result(None)
        return
    try:
        job = self._executor.submit(part.read_block, req.block_index)
        lane.jobs.add(job)
        try:
            data = await _job_result(job, _transfers.DISK_OP_TIMEOUT)
        finally:
            if job.done:
                lane.jobs.discard(job)
        if not req.fut.done():
            req.fut.set_result(data)
    except asyncio.CancelledError:
        if not req.fut.done():
            req.fut.set_result(None)
        raise
    except Exception:
        if not req.fut.done():
            req.fut.set_result(None)


def _close_origin_group(self: TransferManager, group_id: str) -> None:
    og = self._origin_groups.pop(group_id, None)
    if og is None or og.closed:
        return
    og.closed = True
    for k in [key for key, gid in self._origin_transfer_to_group.items() if gid == group_id]:
        del self._origin_transfer_to_group[k]
    self._swarm_cache.clear_group(self._identity.device_id, group_id)
    self._spawn(self._close_origin_readers(og), f"swarm-src-close {group_id[:8]}", disk=True)


async def _close_origin_readers(self: TransferManager, og: OriginGroupState) -> None:
    async with og.io_lock:
        readers = list(og.readers.values())
        og.readers.clear()
    if not readers:
        return
    try:
        job = self._executor.submit(swarm_helper.close_origin_readers, readers)
    except RuntimeError:
        swarm_helper.close_origin_readers(readers)
        return
    await job.settled()
    if not job.started:
        swarm_helper.close_origin_readers(readers)


def _close_all_swarm(self: TransferManager) -> None:
    for pkey in list(self._swarm_pipes):
        self._close_swarm_pipe(pkey, abort=True)
    for gid in list(self._origin_groups):
        self._close_origin_group(gid)
        self._swarm_call(self._swarm.close_origin, gid, "user")
    for origin_id, gid in list(self._recv_groups.values()):
        self._swarm_call(self._swarm.close_receiver, origin_id, gid, "suspended", notify=True)
    self._recv_groups.clear()
    self._swarm_cache.clear()
