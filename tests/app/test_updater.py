"""Kiểm thử tự động bộ kiểm tra và nâng cấp phiên bản mới (`teleport.app.updater`)."""

from __future__ import annotations

from pathlib import Path

from teleport.app import updater


def test_parse_version_and_comparison():
    assert updater.parse_version_tuple("v1.2.3") == (1, 2, 3)
    assert updater.parse_version_tuple("0.1.0-alpha") == (0, 1, 0)
    assert updater.is_newer_version("v1.1.0", "1.0.0") is True
    assert updater.is_newer_version("v1.0.0", "1.0.0") is False
    assert updater.is_newer_version("v1.0.0", "1.0.0-alpha") is True
    assert updater.is_newer_version("v0.9.0", "1.0.0") is False


def test_check_for_update_selects_windows_installer():
    fake_releases = [
        {
            "tag_name": "v2.0.0",
            "html_url": "https://github.com/Nha-Cong-Dong/zero-cloud-lan-teleport/releases/tag/v2.0.0",
            "body": "Bản cập nhật tốc độ cao",
            "assets": [
                {
                    "name": "teleport-cli-windows-x64.exe",
                    "size": 5_000_000,
                    "browser_download_url": "https://example.com/cli.exe",
                },
                {
                    "name": "teleport-setup-latest-x64.exe",
                    "size": 12_500_000,
                    "browser_download_url": "https://example.com/teleport-setup-latest-x64.exe",
                },
            ],
        }
    ]

    info = updater.check_for_update(
        current_version="1.0.0",
        fetcher=lambda url, timeout: fake_releases,
    )
    assert info is not None
    assert info.version == "v2.0.0"
    assert info.is_newer is True
    assert info.asset_name == "teleport-setup-latest-x64.exe"
    assert info.asset_size == 12_500_000
    assert info.download_url == "https://example.com/teleport-setup-latest-x64.exe"


def test_check_for_update_returns_none_when_offline():
    def _offline_fetcher(url: str, timeout: float):
        raise OSError("Network unreachable")

    info = updater.check_for_update(current_version="1.0.0", fetcher=_offline_fetcher)
    assert info is None


def test_download_and_apply_update_installer(tmp_path: Path):
    info = updater.UpdateInfo(
        version="v2.1.0",
        current_version="1.0.0",
        is_newer=True,
        release_url="https://example.com/releases/v2.1.0",
        download_url="https://example.com/teleport-setup-latest-x64.exe",
        asset_name="teleport-setup-latest-x64.exe",
        asset_size=1024,
    )

    progress_calls: list[tuple[int, int]] = []

    def _fake_downloader(url: str, dest: Path, cb, timeout: float) -> Path:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"MZ-fake-installer-binary")
        if cb:
            cb(24, 24)
        return dest

    installer_path = updater.download_update_installer(
        info,
        dest_dir=tmp_path,
        progress_cb=lambda done, total: progress_calls.append((done, total)),
        downloader=_fake_downloader,
    )
    assert installer_path.exists()
    assert progress_calls == [(24, 24)]

    launched_cmds: list[list[str]] = []

    def _fake_launcher(cmd: list[str]) -> bool:
        launched_cmds.append(cmd)
        return True

    ok = updater.apply_update_installer(
        installer_path,
        expected_sha256=updater.compute_file_sha256(installer_path),
        silent=True,
        launcher=_fake_launcher,
    )
    assert ok is True
    assert len(launched_cmds) == 1
    assert launched_cmds[0][0] == str(installer_path)
    assert "/VERYSILENT" in launched_cmds[0]
    assert "/RESTARTAPPLICATIONS" in launched_cmds[0]


def test_apply_update_installer_sha256_verification(tmp_path: Path):
    import hashlib

    dummy_installer = tmp_path / "setup.exe"
    payload = b"valid-installer-data"
    dummy_installer.write_bytes(payload)
    correct_hash = hashlib.sha256(payload).hexdigest()

    launched: list[list[str]] = []

    # Khớp hash -> Cho phép khởi chạy
    ok = updater.apply_update_installer(
        dummy_installer,
        expected_sha256=correct_hash,
        launcher=lambda cmd: launched.append(cmd) or True,
    )
    assert ok is True
    assert len(launched) == 1

    # Sai hash -> Từ chối khởi chạy
    rejected = updater.apply_update_installer(
        dummy_installer,
        expected_sha256="0" * 64,
        launcher=lambda cmd: launched.append(cmd) or True,
    )
    assert rejected is False
    assert len(launched) == 1

    # Thiếu hash (None) -> Mặc định từ chối khởi chạy để đảm bảo an toàn
    missing_hash = updater.apply_update_installer(
        dummy_installer,
        expected_sha256=None,
        launcher=lambda cmd: launched.append(cmd) or True,
    )
    assert missing_hash is False
    assert len(launched) == 1


def test_check_for_update_filters_prerelease_and_reads_sha256sums():
    expected_digest = "a" * 64
    fake_releases = [
        {
            "tag_name": "v2.5.0-beta.1",
            "draft": False,
            "prerelease": True,
            "html_url": "https://example.com/beta",
            "body": "Bản thử nghiệm",
            "assets": [{"name": "teleport-setup-2.5.0-beta.1.exe", "size": 100, "browser_download_url": "u"}],
        },
        {
            "tag_name": "v2.4.0",
            "draft": False,
            "prerelease": False,
            "html_url": "https://example.com/v2.4.0",
            "body": "Ghi chú phát hành chính thức",
            "assets": [
                {
                    "name": "teleport-setup-2.4.0-x64.exe",
                    "size": 15_000_000,
                    "browser_download_url": "https://example.com/setup.exe",
                },
                {
                    "name": "SHA256SUMS.txt",
                    "size": 200,
                    "browser_download_url": "https://example.com/SHA256SUMS.txt",
                },
            ],
        },
    ]

    sums_content = f"{expected_digest}  teleport-setup-2.4.0-x64.exe\n"
    info = updater.check_for_update(
        current_version="1.11.0",
        fetcher=lambda url, timeout: fake_releases,
        text_fetcher=lambda url, timeout: sums_content,
        platform="win32",
    )
    assert info is not None
    assert info.version == "v2.4.0"
    assert info.expected_sha256 == expected_digest
    assert info.release_notes == "Ghi chú phát hành chính thức"


def test_download_update_installer_supports_cancel(tmp_path: Path):
    import threading

    import pytest

    info = updater.UpdateInfo(
        version="v2.1.0",
        current_version="1.0.0",
        is_newer=True,
        release_url="https://example.com/releases/v2.1.0",
        download_url="https://example.com/setup.exe",
        asset_name="setup.exe",
        asset_size=1024,
    )
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(updater.UpdateDownloadCancelled):
        updater.download_update_installer(
            info,
            dest_dir=tmp_path,
            downloader=lambda url, dest, cb, timeout: dest,
            cancel_event=cancel,
        )
