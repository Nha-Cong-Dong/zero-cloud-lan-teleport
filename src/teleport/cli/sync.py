"""Nhóm lệnh CLI quản lý đồng bộ thư mục 2 chiều liên tục (`teleport sync ...`)."""

from __future__ import annotations

import argparse
import asyncio
import json
import secrets
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

from teleport.app.ipc import IpcClientError, IpcProtocolError, try_connect_ipc
from teleport.app.node import ConfigDirError, DeviceNotFound, find_trusted
from teleport.app.settings import Settings
from teleport.cli.messages import _config
from teleport.core.sync import MAX_SYNC_PAIRS, SyncPairRule


def _load_offline_settings(config_dir: Path) -> Settings:
    return Settings.load(config_dir)


def cmd_sync_list(args: argparse.Namespace) -> int:
    try:
        config_dir = _config(args)
    except ConfigDirError as e:
        print(f"Lỗi: {e}", file=sys.stderr, flush=True)
        return 1

    async def _run() -> int:
        client = await try_connect_ipc(config_dir)
        if client is not None:
            try:
                res = await client.sync_list()
                pairs = res.get("sync_pairs") or []
            finally:
                await client.close()
        else:
            pairs = [p.to_dict() for p in _load_offline_settings(config_dir).sync_pairs]

        if getattr(args, "json", False):
            print(json.dumps({"sync_pairs": pairs}, ensure_ascii=False), flush=True)
            return 0
        if not pairs:
            print("Chưa có cặp đồng bộ thư mục 2 chiều nào.", flush=True)
            return 0
        for p in pairs:
            state = "bật" if p.get("enabled", True) else "tắt"
            dels = "có xóa" if p.get("sync_deletes") else "không xóa"
            print(
                f"- {p['id']} | {p['name']} | {p['local_dir']} ↔ {str(p['peer_device_id'])[:8]} "
                f"[{state}, {dels}]",
                flush=True,
            )
        return 0

    return asyncio.run(_run())


def cmd_sync_add(args: argparse.Namespace) -> int:
    try:
        config_dir = _config(args)
        peer = find_trusted(config_dir, args.to)
    except (ConfigDirError, DeviceNotFound) as e:
        if isinstance(e, DeviceNotFound):
            print(f"Lỗi: không tìm thấy thiết bị tin cậy {args.to!r}.", file=sys.stderr, flush=True)
        else:
            print(f"Lỗi: {e}", file=sys.stderr, flush=True)
        return 1

    local_dir = str(Path(args.dir).expanduser().resolve())
    rule_id = (getattr(args, "id", None) or "").strip() or f"sync-{secrets.token_hex(4)}"
    excludes = tuple(args.exclude or ())
    try:
        pair = SyncPairRule(
            id=rule_id,
            name=args.name,
            local_dir=local_dir,
            peer_device_id=peer.device_id,
            sync_deletes=bool(getattr(args, "sync_deletes", False)),
            exclude_patterns=excludes,
            enabled=True,
        )
    except ValueError as e:
        print(f"Lỗi tham số cặp đồng bộ: {e}", file=sys.stderr, flush=True)
        return 2

    async def _run() -> int:
        client = await try_connect_ipc(config_dir)
        if client is not None:
            try:
                res = await client.sync_add(pair.to_dict())
            finally:
                await client.close()
            if res.get("error"):
                print(
                    f"Lỗi thêm cặp đồng bộ: {res.get('detail') or res.get('error')}",
                    file=sys.stderr,
                    flush=True,
                )
                return 1
            added = res.get("added", pair.to_dict())
        else:
            settings = _load_offline_settings(config_dir)
            if len(settings.sync_pairs) >= MAX_SYNC_PAIRS:
                print(f"Lỗi: đã đạt giới hạn {MAX_SYNC_PAIRS} cặp đồng bộ.", file=sys.stderr, flush=True)
                return 1
            replace(settings, sync_pairs=(*settings.sync_pairs, pair)).save(config_dir)
            added = pair.to_dict()

        if getattr(args, "json", False):
            print(json.dumps({"added": added}, ensure_ascii=False), flush=True)
        else:
            print(f"Đã thêm cặp đồng bộ {added['id']} ({added['name']}): {added['local_dir']}", flush=True)
        return 0

    return asyncio.run(_run())


def cmd_sync_remove(args: argparse.Namespace) -> int:
    try:
        config_dir = _config(args)
    except ConfigDirError as e:
        print(f"Lỗi: {e}", file=sys.stderr, flush=True)
        return 1

    async def _run() -> int:
        client = await try_connect_ipc(config_dir)
        if client is not None:
            try:
                res = await client.sync_remove(args.rule_id)
            finally:
                await client.close()
            if res.get("error"):
                print(f"Lỗi xóa cặp đồng bộ: {res.get('error')}", file=sys.stderr, flush=True)
                return 1
            removed = res["removed"]
        else:
            settings = _load_offline_settings(config_dir)
            cur = settings.sync_pairs
            matches = [s for s in cur if s.id == args.rule_id] or [
                s for s in cur if s.id.startswith(args.rule_id)
            ]
            if not matches:
                print(f"Không tìm thấy cặp đồng bộ {args.rule_id!r}.", file=sys.stderr, flush=True)
                return 1
            if len(matches) > 1:
                print(
                    f"Mã {args.rule_id!r} khớp nhiều cặp đồng bộ, hãy nhập rõ hơn.",
                    file=sys.stderr,
                    flush=True,
                )
                return 1
            removed_rule = matches[0]
            replace(settings, sync_pairs=tuple(s for s in cur if s is not removed_rule)).save(config_dir)
            removed = removed_rule.to_dict()

        if getattr(args, "json", False):
            print(json.dumps({"removed": removed}, ensure_ascii=False), flush=True)
        else:
            print(f"Đã xóa cặp đồng bộ {removed['id']}.", flush=True)
        return 0

    return asyncio.run(_run())


def cmd_sync_now(args: argparse.Namespace) -> int:
    try:
        config_dir = _config(args)
    except ConfigDirError as e:
        print(f"Lỗi: {e}", file=sys.stderr, flush=True)
        return 1

    async def _run() -> int:
        client = await try_connect_ipc(config_dir)
        if client is None:
            print("Không tìm thấy ZCL Teleport đang chạy nền để đồng bộ ngay.", file=sys.stderr, flush=True)
            return 1
        try:
            res = await client.sync_trigger(getattr(args, "rule_id", "") or "")
        except TimeoutError:
            print("Quá thời gian chờ dịch vụ nền hoàn tất đồng bộ.", file=sys.stderr, flush=True)
            return 1
        except (IpcClientError, IpcProtocolError) as e:
            print(f"Lỗi IPC: {e}", file=sys.stderr, flush=True)
            return 1
        finally:
            await client.close()

        results: list[dict[str, Any]] = res.get("results") or []
        if getattr(args, "json", False):
            print(json.dumps({"results": results}, ensure_ascii=False), flush=True)
            return 0
        if not results:
            print("Không có cặp đồng bộ nào đang bật.", flush=True)
            return 0
        for item in results:
            if item.get("error"):
                print(f"- {item['rule_id']}: lỗi ({item['error']})", flush=True)
            else:
                print(
                    f"- {item['rule_id']}: đẩy {item['pushed']}, kéo {item['pulled']}, "
                    f"xung đột {item['conflicts']}, xóa {item['deleted_local']}/{item['deleted_remote']}",
                    flush=True,
                )
        return 0

    return asyncio.run(_run())
