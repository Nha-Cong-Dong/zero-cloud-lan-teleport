"""Unit và integration test cho `teleport.app.direct_mode` và `teleport.net._direct_wifi_win`."""

from __future__ import annotations

import pytest

from teleport.app.direct_mode import (
    DirectClientConnected,
    DirectHostStarted,
    DirectModeController,
    DirectModeEvent,
    DirectStopped,
)
from teleport.core.direct_link import DirectEndpoint, DirectLinkPhase, encode_direct_uri
from teleport.net._direct_wifi_win import build_wpa2_profile_xml
from teleport.net.direct_wifi import DirectWifiError
from tests.support import wait_until


class _FakeDirectWifiBackend:
    def __init__(self, *, connect_ok: bool = True) -> None:
        self.supports_host = True
        self.supports_client = True
        self.connect_ok = connect_ok
        self.host_started_calls = 0
        self.host_stopped_calls = 0
        self.client_connected_endpoints: list[DirectEndpoint] = []
        self.client_disconnected_calls = 0

    async def start_host(
        self,
        *,
        port: int = 47474,
        device_id_prefix: str = "",
        cert_fingerprint_prefix: str = "",
    ) -> DirectEndpoint:
        self.host_started_calls += 1
        return DirectEndpoint(
            ssid="DIRECT-ZCL-TEST",
            passphrase="test-pass-1234",
            ipv4="192.168.137.1",
            port=port,
            device_id_prefix=device_id_prefix,
            cert_fingerprint_prefix=cert_fingerprint_prefix,
        )

    async def stop_host(self) -> None:
        self.host_stopped_calls += 1

    async def connect_client(self, endpoint: DirectEndpoint) -> bool:
        self.client_connected_endpoints.append(endpoint)
        return self.connect_ok

    async def disconnect_client(self) -> None:
        self.client_disconnected_calls += 1


@pytest.mark.asyncio
async def test_direct_mode_host_qr_and_auto_timeout() -> None:
    backend = _FakeDirectWifiBackend()
    events: list[DirectModeEvent] = []
    controller = DirectModeController(backend=backend, on_event=events.append)

    ep = await controller.start_host(
        port=47474,
        device_id_prefix="aabbccdd",
        cert_fingerprint_prefix="0123456789abcdef",
        idle_timeout=0.05,
    )
    assert controller.phase is DirectLinkPhase.HOSTING
    assert isinstance(events[-1], DirectHostStarted)
    svg = controller.render_qr_svg(ep)
    assert svg.startswith("<svg")

    await wait_until(
        lambda: controller.phase is DirectLinkPhase.IDLE, timeout=2.0, what="direct mode auto timeout"
    )
    assert backend.host_stopped_calls == 1
    assert any(isinstance(e, DirectStopped) and e.reason == "timeout" for e in events)


@pytest.mark.asyncio
async def test_direct_mode_client_connect_and_stop() -> None:
    backend = _FakeDirectWifiBackend(connect_ok=True)
    events: list[DirectModeEvent] = []
    targets: list[DirectEndpoint] = []

    async def _on_target(ep: DirectEndpoint) -> None:
        targets.append(ep)

    controller = DirectModeController(backend=backend, on_event=events.append, on_peer_target=_on_target)
    ep = DirectEndpoint(ssid="DIRECT-ZCL-99", passphrase="passphrase-99", ipv4="192.168.43.1", port=47474)
    uri = encode_direct_uri(ep)

    connected = await controller.connect_via_uri(uri)
    assert connected == ep
    assert targets == [ep]
    assert isinstance(events[-1], DirectClientConnected)

    controller.on_peer_connected()
    assert controller.phase is DirectLinkPhase.ACTIVE

    await controller.stop("user")
    assert controller.phase is DirectLinkPhase.IDLE
    assert backend.client_disconnected_calls == 1


@pytest.mark.asyncio
async def test_direct_mode_client_connect_failure_cleans_up() -> None:
    backend = _FakeDirectWifiBackend(connect_ok=False)
    controller = DirectModeController(backend=backend)
    ep = DirectEndpoint(ssid="DIRECT-ZCL-99", passphrase="passphrase-99", ipv4="192.168.43.1", port=47474)

    with pytest.raises(DirectWifiError):
        await controller.connect_endpoint(ep)
    assert controller.phase is DirectLinkPhase.IDLE
    assert backend.client_disconnected_calls == 1


def test_windows_wpa2_profile_xml_escapes_special_chars() -> None:
    xml = build_wpa2_profile_xml('ZCL&<Test>"1', "a&b<c>d'1234")
    assert 'ZCL&amp;&lt;Test&gt;"1' in xml
    assert "a&amp;b&lt;c&gt;d'1234" in xml
    assert "<authentication>WPA2PSK</authentication>" in xml
