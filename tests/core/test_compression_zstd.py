"""Kiểm thử nén luồng thích ứng theo khối (`zstd-v1`)."""

from __future__ import annotations

import asyncio
import hashlib
import os
from pathlib import Path

import pytest

from teleport.app.node import DeviceConnected, Node, NodeEvent
from teleport.app.settings import Settings
from teleport.app.transfers import TransferFinished, TransferResult, TransferUpdate
from teleport.core.blocks import (
    STREAM_BLOCK_TYPE,
    STREAM_ZSTD_BLOCK_TYPE,
    BlockError,
    check_stream_block,
    pack_stream_header,
    parse_stream_header,
)
from teleport.core.compression import (
    ZSTD_AVAILABLE,
    AdaptiveCompressor,
    compress_block,
    decompress_block,
    should_try_compress,
)
from teleport.core.messages import CAP_ZSTD_V1
from teleport.trust.identity import load_or_create_identity, peer_cert_from_pem
from teleport.trust.store import TrustStore


def test_stream_header_zstd_flag_roundtrip_and_check() -> None:
    """Khung `0x04` và `0x05` phân biệt bằng cờ `compressed`; khối nén phải ngắn hơn khối gốc."""
    digest = hashlib.sha256(b"x" * 8192).digest()
    raw_hdr = pack_stream_header(1, 0, 8192, digest, compressed=False)
    assert raw_hdr[0] == STREAM_BLOCK_TYPE
    parsed_raw = parse_stream_header(raw_hdr)
    assert parsed_raw.compressed is False
    check_stream_block(parsed_raw, [100, 8192])

    z_hdr = pack_stream_header(1, 0, 512, digest, compressed=True)
    assert z_hdr[0] == STREAM_ZSTD_BLOCK_TYPE
    parsed_z = parse_stream_header(z_hdr)
    assert parsed_z.compressed is True
    check_stream_block(parsed_z, [100, 8192])

    # Khối nén có length >= expected phải bị từ chối
    bad_z = parse_stream_header(pack_stream_header(1, 0, 8192, digest, compressed=True))
    with pytest.raises(BlockError):
        check_stream_block(bad_z, [100, 8192])


@pytest.mark.skipif(not ZSTD_AVAILABLE, reason="Cần Python >= 3.14 có compression.zstd")
def test_adaptive_compressor_skips_incompressible_and_probes_first_block() -> None:
    """Bỏ qua định dạng đã nén; với tệp ngẫu nhiên chỉ probe khối đầu rồi tắt nén cho phần sau."""
    assert not should_try_compress("video.mp4", 10 * 1024 * 1024)
    assert not should_try_compress("photo.jpg", 2 * 1024 * 1024)
    assert not should_try_compress("tiny.txt", 512)
    assert should_try_compress("logs.json", 1024 * 1024)

    text_block = (b"ZCL Teleport adaptive zstd stream compression test line.\n" * 4000)[: 256 * 1024]
    random_block = os.urandom(64 * 1024)

    comp = compress_block(text_block)
    assert comp is not None and len(comp) < len(text_block) // 5
    assert decompress_block(comp, len(text_block)) == text_block

    # Sai kích thước kỳ vọng (hoặc cắt bớt) phải bị chặn
    with pytest.raises(BlockError):
        decompress_block(comp, len(text_block) - 1)
    with pytest.raises(BlockError):
        decompress_block(b"not-a-zstd-frame", 4096)

    ac = AdaptiveCompressor([("logs.txt", 1024 * 1024), ("noise.dat", 1024 * 1024)])
    assert ac.try_compress(0, text_block) is not None
    # Khối 0 của noise.dat nén không hiệu quả -> tắt nén cho cả file 1
    assert ac.try_compress(1, random_block) is None
    assert ac.try_compress(1, text_block) is None


@pytest.mark.skipif(not ZSTD_AVAILABLE, reason="Cần Python >= 3.14 có compression.zstd")
@pytest.mark.asyncio
async def test_zstd_v1_end_to_end_transfer_between_two_nodes(tmp_path: Path) -> None:
    """Hai Node thật thương lượng `zstd-v1` và truyền thành công cả tệp văn bản nén mạnh lẫn tệp nhị phân."""
    dir_a = tmp_path / "a"
    dir_b = tmp_path / "b"
    recv_b = tmp_path / "recv_b"
    src_dir = tmp_path / "src"
    for d in (dir_a, dir_b, recv_b, src_dir):
        d.mkdir()

    id_a = load_or_create_identity(dir_a)
    id_b = load_or_create_identity(dir_b)
    TrustStore.load(dir_a).add(peer_cert_from_pem(id_b.cert_pem()), "NodeB")
    TrustStore.load(dir_b).add(peer_cert_from_pem(id_a.cert_pem()), "NodeA")
    Settings(create_subfolder=False).save(dir_b)

    f_text = src_dir / "huge_log.txt"
    f_bin = src_dir / "random.bin"
    f_text.write_bytes(b"2026-12-26 INFO teleport.sync block=ok status=200\n" * 50_000)
    f_bin.write_bytes(os.urandom(300_000))

    connected = asyncio.Event()
    done_a: asyncio.Future[TransferFinished] = asyncio.get_running_loop().create_future()
    done_b: asyncio.Future[TransferFinished] = asyncio.get_running_loop().create_future()

    def on_node_a(ev: NodeEvent) -> None:
        if isinstance(ev, DeviceConnected) and ev.device.device_id == id_b.device_id:
            connected.set()

    def on_a(ev: TransferUpdate) -> None:
        if isinstance(ev, TransferFinished) and not done_a.done():
            done_a.set_result(ev)

    def on_b(ev: TransferUpdate) -> None:
        if isinstance(ev, TransferFinished) and not done_b.done():
            done_b.set_result(ev)

    node_a = Node(dir_a, name="NodeA", port=0, mdns=None, on_event=on_node_a, on_transfer_event=on_a)
    node_b = Node(
        dir_b,
        name="NodeB",
        port=0,
        mdns=None,
        receive_dir=recv_b,
        auto_accept=True,
        on_transfer_event=on_b,
    )

    async with node_a, node_b:
        assert CAP_ZSTD_V1 in node_a._hello.capabilities
        node_b.connect_hint(id_a.device_id, ("127.0.0.1",), node_a.port)
        await asyncio.wait_for(connected.wait(), timeout=10.0)

        await node_a.transfers.send(id_b.device_id, [f_text, f_bin])
        res_a, res_b = await asyncio.wait_for(asyncio.gather(done_a, done_b), timeout=15.0)
        assert res_a.result is TransferResult.DONE
        assert res_b.result is TransferResult.DONE
        assert (recv_b / "huge_log.txt").read_bytes() == f_text.read_bytes()
        assert (recv_b / "random.bin").read_bytes() == f_bin.read_bytes()
