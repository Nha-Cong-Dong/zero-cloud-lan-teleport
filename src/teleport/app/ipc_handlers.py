"""Các hàm xử lý lệnh IPC theo miền cho `IpcServer`.

Tách khỏi `ipc.py` để bảng điều phối lệnh gọn, dễ kiểm thử và tránh một hàm
`_dispatch_command` phình to hàng trăm dòng.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import re
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from teleport import __version__

if TYPE_CHECKING:
    from teleport.app.ipc import IpcServer

_TRANSFER_QUERY_RE = re.compile(r"^[0-9a-f]{4,32}$")

CommandHandler = Callable[
    ["IpcServer", dict[str, Any], asyncio.StreamWriter],
    Awaitable[None],
]


async def _resolve_paired_device(
    server: IpcServer,
    target: str,
    writer: asyncio.StreamWriter,
    *,
    include_known: bool = False,
) -> str | None:
    """Phân giải `target` thành `device_id` trong danh sách thiết bị đã ghép đôi.

    Trả về `None` nếu đã ghi phản hồi lỗi về `writer`.
    """
    from teleport.app.devices import AmbiguousDevice, DeviceNotFound, resolve_device

    paired_views = [d for d in server._node.devices() if getattr(d, "paired", False)]
    resolved_id = target.strip()
    if paired_views and not any(d.device_id == resolved_id for d in paired_views):
        try:
            return resolve_device(resolved_id, paired_views).device_id
        except DeviceNotFound:
            payload: dict[str, Any] = {"error": "device_not_found", "target": target}
            if include_known:
                payload["known"] = [{"device_id": d.device_id, "name": d.name} for d in paired_views]
            await server._write_json(writer, payload)
            return None
        except AmbiguousDevice as e:
            cands = [{"device_id": c.device_id, "name": c.name} for c in e.candidates]
            await server._write_json(
                writer,
                {"error": "ambiguous_device", "target": target, "candidates": cands},
            )
            return None
    return resolved_id


async def _resolve_single_transfer(
    server: IpcServer,
    target: Any,
    writer: asyncio.StreamWriter,
    *,
    all_transfers: list[Any] | None = None,
) -> Any | None:
    """Tìm đúng 1 lượt truyền khớp tiền tố `transfer_id`; ghi lỗi nếu không hợp lệ."""
    if not isinstance(target, str):
        await server._write_json(writer, {"error": "invalid_target"})
        return None
    query = target.strip().lower()
    if not _TRANSFER_QUERY_RE.fullmatch(query):
        await server._write_json(writer, {"error": "invalid_target"})
        return None
    pool = all_transfers if all_transfers is not None else list(server._node.transfers.transfers())
    matches = [t for t in pool if t.key.transfer_id.lower().startswith(query)]
    if not matches:
        await server._write_json(writer, {"error": "transfer_not_found", "target": target})
        return None
    if len(matches) > 1:
        await server._write_json(
            writer,
            {
                "error": "ambiguous_transfer",
                "target": target,
                "matches": [m.key.transfer_id for m in matches],
            },
        )
        return None
    return matches[0]


async def _match_by_id_prefix(
    server: IpcServer,
    query: str,
    items: tuple[Any, ...],
    writer: asyncio.StreamWriter,
) -> Any | None:
    """Tìm đúng 1 mục theo `id` chính xác hoặc tiền tố; ghi lỗi nếu thiếu/mơ hồ."""
    matches = [item for item in items if item.id == query] or [
        item for item in items if item.id.startswith(query)
    ]
    if not matches:
        await server._write_json(writer, {"error": "not_found"})
        return None
    if len(matches) > 1:
        await server._write_json(writer, {"error": "ambiguous"})
        return None
    return matches[0]


# ---- Phiên, thiết bị & trạng thái daemon ------------------------------------


async def _cmd_ping(server: IpcServer, _cmd_obj: dict[str, Any], writer: asyncio.StreamWriter) -> None:
    await server._write_json(
        writer,
        {
            "status": "ok",
            "device_id": server._node.identity.device_id,
            "name": server._node.name,
            "version": __version__,
            "pid": os.getpid(),
        },
    )


async def _cmd_list(server: IpcServer, _cmd_obj: dict[str, Any], writer: asyncio.StreamWriter) -> None:
    self_port = server._node.port if isinstance(server._node.port, int) else 0
    self_data = {
        "device_id": str(server._node.identity.device_id),
        "name": str(server._node.name),
        "port": self_port,
    }
    devices_data = [
        {
            "device_id": str(d.device_id),
            "name": str(d.name),
            "os": d.os,
            "paired": bool(getattr(d, "paired", False) or getattr(d, "trusted", False)),
            "online": bool(getattr(d, "online", False)),
            "addresses": list(getattr(d, "addresses", ())),
            "port": getattr(d, "port", None),
        }
        for d in server._node.devices()
    ]
    await server._write_json(writer, {"status": "ok", "self": self_data, "devices": devices_data})


async def _cmd_unpair(server: IpcServer, cmd_obj: dict[str, Any], writer: asyncio.StreamWriter) -> None:
    target = cmd_obj.get("target")
    if not isinstance(target, str) or not target.strip():
        await server._write_json(writer, {"error": "missing_target"})
        return
    resolved_id = await _resolve_paired_device(server, target, writer, include_known=True)
    if resolved_id is None:
        return
    try:
        removed = await server._node.unpair(resolved_id)
        await server._write_json(
            writer,
            {"status": "ok", "device_id": removed.device_id, "name": removed.name},
        )
    except KeyError:
        await server._write_json(writer, {"error": "device_not_found", "target": target})
    except Exception as e:
        await server._write_json(writer, {"error": "unpair_failed", "detail": str(e)})


async def _cmd_daemon_status(
    server: IpcServer,
    _cmd_obj: dict[str, Any],
    writer: asyncio.StreamWriter,
) -> None:
    from teleport.net.discovery import local_ipv4_addresses

    try:
        addrs = list(await asyncio.to_thread(local_ipv4_addresses))
    except Exception:
        addrs = []
    connected = sorted(server._node.connected_devices())
    trusted = server._node.store.devices()
    sync_pairs = getattr(server._node.settings, "sync_pairs", ())
    await server._write_json(
        writer,
        {
            "status": "ok",
            "version": __version__,
            "device_id": server._node.identity.device_id,
            "name": server._node.name,
            "port": server._node.port,
            "addresses": addrs,
            "connected_peers": connected,
            "trusted_count": len(trusted),
            "allow_relay": bool(getattr(server._node, "_allow_relay", False)),
            "pairing_accepting": bool(server._node.pairing.accepting),
            "pending_pairings": len(server._pending_pairings),
            "watch_portals_count": len(server._node.settings.watch_portals),
            "sync_pairs_count": len(sync_pairs),
        },
    )


# ---- Truyền tệp -------------------------------------------------------------


async def _cmd_send(server: IpcServer, cmd_obj: dict[str, Any], writer: asyncio.StreamWriter) -> None:
    paths = [Path(p) for p in cmd_obj.get("paths", [])]
    target_ids = cmd_obj.get("targets", [])
    rate_limit = cmd_obj.get("rate_limit")
    use_swarm = bool(cmd_obj.get("use_swarm", True))
    raw_delta = cmd_obj.get("use_delta")
    use_delta = None if raw_delta is None else bool(raw_delta)
    raw_address = cmd_obj.get("address")
    address: tuple[str, int] | None = None
    if (
        isinstance(raw_address, list)
        and len(raw_address) == 2
        and isinstance(raw_address[0], str)
        and type(raw_address[1]) is int
    ):
        address = (raw_address[0], raw_address[1])

    if not paths or not target_ids:
        await server._write_json(writer, {"error": "invalid_send_args"})
        return

    await server._handle_send_request(
        paths,
        target_ids,
        rate_limit,
        use_swarm,
        writer,
        use_delta=use_delta,
        address=address,
    )


async def _cmd_list_transfers(
    server: IpcServer,
    _cmd_obj: dict[str, Any],
    writer: asyncio.StreamWriter,
) -> None:
    from teleport.app.transfers import Direction

    rd = server._node.transfers.receive_dir
    devices_by_id = {d.device_id: d.name for d in server._node.devices()}
    items = []
    for info in server._node.transfers.transfers():
        key = info.key
        item_promised = (
            max(0, info.total_bytes - info.done_bytes - info.unsynced_bytes)
            if key.direction is Direction.RECEIVE
            else 0
        )
        items.append(
            {
                "direction": key.direction.value,
                "device_id": key.device_id,
                "device_name": devices_by_id.get(key.device_id, key.device_id[:8]),
                "transfer_id": key.transfer_id,
                "state": info.status.value,
                "files_total": len(info.files),
                "files_done": info.file_index,
                "bytes_done": info.done_bytes,
                "total_bytes": info.total_bytes,
                "promised_bytes": item_promised,
            }
        )
    await server._write_json(
        writer,
        {
            "status": "ok",
            "promised_bytes": server._node.transfers.promised_bytes(),
            "receive_dir": str(rd) if rd is not None else "",
            "transfers": items,
        },
    )


async def _cmd_cancel_transfer(
    server: IpcServer,
    cmd_obj: dict[str, Any],
    writer: asyncio.StreamWriter,
) -> None:
    raw_cancel_all = cmd_obj.get("cancel_all", False)
    if type(raw_cancel_all) is not bool:
        await server._write_json(
            writer,
            {"error": "invalid_target", "message": "cancel_all phải là kiểu bool."},
        )
        return
    cancel_all = raw_cancel_all
    target = cmd_obj.get("target")
    if cancel_all and target is not None:
        await server._write_json(
            writer,
            {
                "error": "invalid_target",
                "message": "Không được truyền đồng thời cancel_all và target.",
            },
        )
        return

    all_transfers = list(server._node.transfers.transfers())
    if cancel_all:
        targets = all_transfers
    else:
        matched = await _resolve_single_transfer(server, target, writer, all_transfers=all_transfers)
        if matched is None:
            return
        targets = [matched]

    devices_by_id = {d.device_id: d.name for d in server._node.devices()}
    results = await asyncio.gather(
        *(server._node.transfers.cancel_transfer(info.key, wait_disk=True) for info in targets)
    )
    cancelled = [
        {
            "direction": info.key.direction.value,
            "device_id": info.key.device_id,
            "device_name": devices_by_id.get(info.key.device_id, info.key.device_id[:8]),
            "transfer_id": info.key.transfer_id,
        }
        for info, ok in zip(targets, results, strict=True)
        if ok
    ]
    await server._write_json(writer, {"status": "ok", "cancelled": cancelled})


async def _cmd_pause_or_resume_transfer(
    server: IpcServer,
    cmd_obj: dict[str, Any],
    writer: asyncio.StreamWriter,
) -> None:
    info = await _resolve_single_transfer(server, cmd_obj.get("target"), writer)
    if info is None:
        return
    is_pause = cmd_obj.get("command") == "pause_transfer"
    ok = (
        server._node.transfers.pause_transfer(info.key)
        if is_pause
        else server._node.transfers.resume_transfer(info.key)
    )
    await server._write_json(
        writer,
        {
            "status": "ok",
            "changed": bool(ok),
            "transfer_id": info.key.transfer_id,
            "device_id": info.key.device_id,
            "direction": info.key.direction.value,
        },
    )


# ---- Chat, lịch sử & clipboard ----------------------------------------------


async def _cmd_chat_send(server: IpcServer, cmd_obj: dict[str, Any], writer: asyncio.StreamWriter) -> None:
    target = cmd_obj.get("target")
    text = cmd_obj.get("text")
    if not isinstance(target, str) or not target.strip() or not isinstance(text, str) or not text.strip():
        await server._write_json(writer, {"error": "invalid_args"})
        return
    resolved_id = await _resolve_paired_device(server, target, writer)
    if resolved_id is None:
        return
    try:
        msg_id = await server._node.send_chat_text(resolved_id, text, queue_if_offline=True)
        delivery = (
            "queued"
            if any(
                e.msg_id == msg_id and e.status == "queued" for e in server._node.chat_history(resolved_id)
            )
            else "sent"
        )
        await server._write_json(
            writer,
            {"status": "ok", "device_id": resolved_id, "msg_id": msg_id, "delivery": delivery},
        )
    except Exception as e:
        await server._write_json(writer, {"error": "chat_send_failed", "detail": str(e)})


async def _cmd_history_list(
    server: IpcServer,
    cmd_obj: dict[str, Any],
    writer: asyncio.StreamWriter,
) -> None:
    limit = cmd_obj.get("limit", 50)
    max_items = limit if isinstance(limit, int) and limit > 0 else 50
    entries = server._node.transfers.history()[:max_items]
    hist_items: list[dict[str, Any]] = [
        {
            "transfer_id": e.transfer_id,
            "device_id": e.device_id,
            "device_name": e.device_name,
            "direction": e.direction,
            "result": e.result,
            "total_bytes": e.total_bytes,
            "file_count": e.file_count,
            "files": list(e.names),
            "finished_at": e.finished_at.isoformat(),
        }
        for e in entries
    ]
    await server._write_json(writer, {"status": "ok", "entries": hist_items})


async def _cmd_history_clear(
    server: IpcServer,
    _cmd_obj: dict[str, Any],
    writer: asyncio.StreamWriter,
) -> None:
    try:
        server._node.transfers.clear_history()
        with contextlib.suppress(Exception):
            server._node.clear_chat_history()
        await server._write_json(writer, {"status": "ok"})
    except Exception as e:
        await server._write_json(writer, {"error": "history_clear_failed", "detail": str(e)})


async def _cmd_clipboard_push(
    server: IpcServer,
    cmd_obj: dict[str, Any],
    writer: asyncio.StreamWriter,
) -> None:
    target = cmd_obj.get("target")
    if not isinstance(target, str) or not target.strip():
        await server._write_json(writer, {"error": "missing_target"})
        return
    clip = getattr(server._node, "clipboard", None)
    if clip is None:
        await server._write_json(writer, {"error": "clipboard_unavailable"})
        return
    resolved_id = await _resolve_paired_device(server, target, writer)
    if resolved_id is None:
        return
    try:
        res = await clip.push_now(resolved_id)
        await server._write_json(
            writer,
            {"status": "ok", "device_id": resolved_id, "result": res.value},
        )
    except Exception as e:
        await server._write_json(writer, {"error": "clipboard_push_failed", "detail": str(e)})


# ---- Định tuyến, thư mục theo dõi & đồng bộ ---------------------------------


async def _cmd_routing_list(
    server: IpcServer,
    _cmd_obj: dict[str, Any],
    writer: asyncio.StreamWriter,
) -> None:
    from teleport.core.routing import routing_rule_to_dict

    items = [routing_rule_to_dict(r) for r in server._node.settings.routing_rules]
    await server._write_json(writer, {"status": "ok", "routing_rules": items})


async def _cmd_routing_add(
    server: IpcServer,
    cmd_obj: dict[str, Any],
    writer: asyncio.StreamWriter,
) -> None:
    from teleport.core.routing import MAX_ROUTING_RULES, routing_rule_from_dict, routing_rule_to_dict

    try:
        rule = routing_rule_from_dict(cmd_obj.get("rule"))
        cur = server._node.settings.routing_rules
        if len(cur) >= MAX_ROUTING_RULES:
            await server._write_json(writer, {"error": "limit_reached"})
        else:
            server._node.set_routing_rules((*cur, rule))
            await server._write_json(writer, {"status": "ok", "added": routing_rule_to_dict(rule)})
    except Exception as e:
        await server._write_json(writer, {"error": "invalid_rule", "detail": str(e)})


async def _cmd_routing_remove(
    server: IpcServer,
    cmd_obj: dict[str, Any],
    writer: asyncio.StreamWriter,
) -> None:
    from teleport.core.routing import routing_rule_to_dict

    r_query = str(cmd_obj.get("rule_id", "")).strip()
    if not r_query:
        await server._write_json(writer, {"error": "invalid_rule_id"})
        return
    cur = server._node.settings.routing_rules
    removed = await _match_by_id_prefix(server, r_query, cur, writer)
    if removed is None:
        return
    server._node.set_routing_rules(tuple(r for r in cur if r is not removed))
    await server._write_json(writer, {"status": "ok", "removed": routing_rule_to_dict(removed)})


async def _cmd_watch_list(
    server: IpcServer,
    _cmd_obj: dict[str, Any],
    writer: asyncio.StreamWriter,
) -> None:
    from teleport.core.watch import watch_portal_to_dict

    items = [watch_portal_to_dict(w) for w in server._node.settings.watch_portals]
    await server._write_json(
        writer,
        {
            "status": "ok",
            "watch_portals": items,
            "paused": bool(server._node.watch_portals_paused),
        },
    )


async def _cmd_watch_add(
    server: IpcServer,
    cmd_obj: dict[str, Any],
    writer: asyncio.StreamWriter,
) -> None:
    from teleport.core.watch import MAX_WATCH_PORTALS, watch_portal_from_dict, watch_portal_to_dict

    try:
        portal = watch_portal_from_dict(cmd_obj.get("portal"))
        cur = server._node.settings.watch_portals
        if len(cur) >= MAX_WATCH_PORTALS:
            await server._write_json(writer, {"error": "limit_reached"})
        else:
            server._node.set_watch_portals((*cur, portal))
            await server._write_json(writer, {"status": "ok", "added": watch_portal_to_dict(portal)})
    except Exception as e:
        await server._write_json(writer, {"error": "invalid_portal", "detail": str(e)})


async def _cmd_watch_remove(
    server: IpcServer,
    cmd_obj: dict[str, Any],
    writer: asyncio.StreamWriter,
) -> None:
    from teleport.core.watch import watch_portal_to_dict

    w_query = str(cmd_obj.get("portal_id", "")).strip()
    if not w_query:
        await server._write_json(writer, {"error": "invalid_portal_id"})
        return
    cur = server._node.settings.watch_portals
    removed = await _match_by_id_prefix(server, w_query, cur, writer)
    if removed is None:
        return
    server._node.set_watch_portals(tuple(w for w in cur if w is not removed))
    await server._write_json(writer, {"status": "ok", "removed": watch_portal_to_dict(removed)})


async def _cmd_sync_list(
    server: IpcServer,
    _cmd_obj: dict[str, Any],
    writer: asyncio.StreamWriter,
) -> None:
    pairs = server._node.settings.sync_pairs
    await server._write_json(writer, {"status": "ok", "sync_pairs": [p.to_dict() for p in pairs]})


async def _cmd_sync_add(
    server: IpcServer,
    cmd_obj: dict[str, Any],
    writer: asyncio.StreamWriter,
) -> None:
    from teleport.core.sync import MAX_SYNC_PAIRS, SyncPairRule

    raw_pair = cmd_obj.get("pair")
    if not isinstance(raw_pair, dict):
        await server._write_json(writer, {"error": "invalid_pair"})
        return
    try:
        pair = SyncPairRule.from_dict(raw_pair)
        cur = server._node.settings.sync_pairs
        if len(cur) >= MAX_SYNC_PAIRS:
            await server._write_json(writer, {"error": "limit_reached"})
        else:
            server._node.set_sync_pairs((*cur, pair))
            await server._write_json(writer, {"status": "ok", "added": pair.to_dict()})
    except Exception as e:
        await server._write_json(writer, {"error": "invalid_pair", "detail": str(e)})


async def _cmd_sync_remove(
    server: IpcServer,
    cmd_obj: dict[str, Any],
    writer: asyncio.StreamWriter,
) -> None:
    s_query = str(cmd_obj.get("rule_id", "")).strip()
    if not s_query:
        await server._write_json(writer, {"error": "invalid_rule_id"})
        return
    cur = server._node.settings.sync_pairs
    removed = await _match_by_id_prefix(server, s_query, cur, writer)
    if removed is None:
        return
    server._node.set_sync_pairs(tuple(s for s in cur if s is not removed))
    await server._write_json(writer, {"status": "ok", "removed": removed.to_dict()})


def _sync_summary_dict(summary: Any) -> dict[str, Any]:
    return {
        "rule_id": summary.rule_id,
        "pushed": summary.pushed,
        "pulled": summary.pulled,
        "conflicts": summary.conflicts,
        "deleted_local": summary.deleted_local,
        "deleted_remote": summary.deleted_remote,
        "error": summary.error,
    }


async def _cmd_sync_trigger(
    server: IpcServer,
    cmd_obj: dict[str, Any],
    writer: asyncio.StreamWriter,
) -> None:
    rid = str(cmd_obj.get("rule_id", "")).strip()
    if rid:
        summary = await server._node.trigger_sync(rid)
        await server._write_json(writer, {"status": "ok", "results": [_sync_summary_dict(summary)]})
        return
    sync_results: list[dict[str, Any]] = []
    for p in server._node.settings.sync_pairs:
        if p.enabled:
            summary = await server._node.trigger_sync(p.id)
            sync_results.append(_sync_summary_dict(summary))
    await server._write_json(writer, {"status": "ok", "results": sync_results})


# ---- Ghép đôi ---------------------------------------------------------------


async def _cmd_pairing_open(
    server: IpcServer,
    cmd_obj: dict[str, Any],
    writer: asyncio.StreamWriter,
) -> None:
    from teleport.net.discovery import local_ipv4_addresses

    raw_timeout = cmd_obj.get("timeout", 120)
    if isinstance(raw_timeout, bool) or not isinstance(raw_timeout, int | float):
        await server._write_json(writer, {"error": "invalid_timeout"})
        return
    timeout_s = max(10.0, min(float(raw_timeout), 300.0))
    try:
        server._node.pairing.accepting = True
    except Exception as e:
        await server._write_json(writer, {"error": "pairing_unavailable", "detail": str(e)})
        return
    server._cancel_pairing_timer()
    loop = asyncio.get_running_loop()
    server._pairing_timer = loop.call_later(timeout_s, server._close_pairing_window)
    try:
        addrs = list(await asyncio.to_thread(local_ipv4_addresses))
    except Exception:
        addrs = []
    await server._write_json(
        writer,
        {
            "status": "ok",
            "timeout": timeout_s,
            "port": server._node.port,
            "device_id": server._node.identity.device_id,
            "name": server._node.name,
            "addresses": addrs,
        },
    )


async def _cmd_pairing_close(
    server: IpcServer,
    _cmd_obj: dict[str, Any],
    writer: asyncio.StreamWriter,
) -> None:
    server._cancel_pairing_timer()
    with contextlib.suppress(Exception):
        server._node.pairing.accepting = False
    await server._write_json(writer, {"status": "ok"})


async def _cmd_pairing_pending(
    server: IpcServer,
    _cmd_obj: dict[str, Any],
    writer: asyncio.StreamWriter,
) -> None:
    await server._write_json(
        writer,
        {
            "status": "ok",
            "accepting": bool(server._node.pairing.accepting),
            "sessions": list(server._pending_pairings.values()),
        },
    )


async def _cmd_pairing_decide(
    server: IpcServer,
    cmd_obj: dict[str, Any],
    writer: asyncio.StreamWriter,
) -> None:
    raw_sid = cmd_obj.get("session_id")
    accept = cmd_obj.get("accept")
    if type(raw_sid) is not int or type(accept) is not bool:
        await server._write_json(writer, {"error": "invalid_params"})
        return
    ok = server._node.pairing.decide(raw_sid, accept)
    server._pending_pairings.pop(raw_sid, None)
    if ok:
        await server._write_json(writer, {"status": "ok", "session_id": raw_sid, "accepted": accept})
    else:
        await server._write_json(writer, {"error": "session_not_found"})


COMMAND_HANDLERS: dict[str, CommandHandler] = {
    "ping": _cmd_ping,
    "list": _cmd_list,
    "unpair": _cmd_unpair,
    "send": _cmd_send,
    "list_transfers": _cmd_list_transfers,
    "cancel_transfer": _cmd_cancel_transfer,
    "pause_transfer": _cmd_pause_or_resume_transfer,
    "resume_transfer": _cmd_pause_or_resume_transfer,
    "chat_send": _cmd_chat_send,
    "history_list": _cmd_history_list,
    "history_clear": _cmd_history_clear,
    "clipboard_push": _cmd_clipboard_push,
    "routing_list": _cmd_routing_list,
    "routing_add": _cmd_routing_add,
    "routing_remove": _cmd_routing_remove,
    "watch_list": _cmd_watch_list,
    "watch_add": _cmd_watch_add,
    "watch_remove": _cmd_watch_remove,
    "daemon_status": _cmd_daemon_status,
    "pairing_open": _cmd_pairing_open,
    "pairing_close": _cmd_pairing_close,
    "pairing_pending": _cmd_pairing_pending,
    "pairing_decide": _cmd_pairing_decide,
    "sync_list": _cmd_sync_list,
    "sync_add": _cmd_sync_add,
    "sync_remove": _cmd_sync_remove,
    "sync_trigger": _cmd_sync_trigger,
}
