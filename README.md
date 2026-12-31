<div align="center">

<p><b>English</b> · <a href="docs/product/README.vi.md">Tiếng Việt</a></p>

<img src="docs/assets/logo.png" alt="ZCL Teleport logo" width="160">

# ZCL Teleport

**Send large files, chat directly, and share via browser across computers and phones on the same local network.**<br>
**Windows · macOS · Linux · Android · Browser Guest Mode (PWA) · No middleman · No accounts · Resumes automatically.**

[![CI](https://github.com/Nha-Cong-Dong/zero-cloud-lan-teleport/actions/workflows/ci.yml/badge.svg)](https://github.com/Nha-Cong-Dong/zero-cloud-lan-teleport/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/Nha-Cong-Dong/zero-cloud-lan-teleport?include_prereleases)](https://github.com/Nha-Cong-Dong/zero-cloud-lan-teleport/releases)
[![Microsoft Store](https://img.shields.io/badge/Microsoft%20Store-9P97Z0HJFV1W-0078D4?logo=microsoft&logoColor=white)](https://apps.microsoft.com/detail/9P97Z0HJFV1W)
![Platforms](https://img.shields.io/badge/platforms-Windows%20%7C%20macOS%20%7C%20Linux%20%7C%20Android-555)
[![License](https://img.shields.io/badge/license-GPL--3.0-blue)](LICENSE)
![Python](https://img.shields.io/badge/python-3.12%2B-3776AB?logo=python&logoColor=white)
[![Sponsor](https://img.shields.io/badge/sponsor-tungkernel-EA4AAA?logo=githubsponsors&logoColor=white)](https://github.com/sponsors/tungkernel)

**[Website](https://nha-cong-dong.github.io/zero-cloud-lan-teleport/)** · **[Download](https://github.com/Nha-Cong-Dong/zero-cloud-lan-teleport/releases)** · **[Microsoft Store](https://apps.microsoft.com/detail/9P97Z0HJFV1W)** · **[Documentation](docs/README.md)** · **[Sponsor](https://github.com/sponsors/tungkernel)**

</div>

> **About:** ZCL Teleport moves very large files and shared clipboard content between computers on the same local network. Data goes straight from one machine to the other, encrypted, without passing through any outside server and without collecting any user information. If the connection drops halfway, the app picks up where it stopped as soon as the link is back.

> [!NOTE]
> **Desktop `v1.18.1` and Android `v2.6.1` (`android-v2.6.1`) are ready** with signed/checksummed packages for Windows, macOS, Linux and Android. See what changed in [CHANGELOG.md](docs/community/CHANGELOG.md). Roadmap and progress: [ke_hoach.md](docs/product/ke_hoach.md) and [ke_hoach_android.md](docs/product/ke_hoach_android.md). Measured speeds: [benchmark.md](docs/technical/benchmark.md). Most internal project documents are written in Vietnamese.

---

## Table of Contents

- [Why Teleport](#why-teleport)
- [Features](#features)
- [Quick Start](#quick-start)
- [Using the App](#using-the-app)
- [Command Line](#command-line)
- [How It Works](#how-it-works)
- [Safety and Privacy](#safety-and-privacy)
- [FAQ](#faq)
- [Roadmap](#roadmap)
- [Support the Project](#support-the-project)
- [For Developers](#for-developers)
- [Contributing, Security, License](#contributing-security-license)

---

## Why Teleport

When two computers sit next to each other on the same network, moving a file of tens of gigabytes is surprisingly annoying:

| Usual approach | Drawback |
|---|---|
| **Messaging apps** | Size limits, recompressed files, a login is required |
| **Cloud storage** | Doubles the time (upload, then download) and depends on your internet speed |
| **USB drives** | You need a drive and have to plug it back and forth |
| **Built-in folder sharing** | Tricky to set up, and a dropped connection means copying again from the start |

**Teleport sends files directly from one machine to the other** over your local network:
- **Simple:** no account to create, no addresses to configure.
- **Direct and private:** data stays inside your network and is encrypted.
- **Light on memory:** files of any size are read and written piece by piece.
- **Safe against dropouts:** if the network goes away, only the missing part is sent once it returns.

### Built for heavy transfers, all in one place

Beyond basic file sending, Teleport combines four capabilities in the same app:

| Capability | What it does |
|---|---|
| **Two-way power-loss resume** | Both sender and receiver keep transfer state on disk. Even if either machine loses power or reboots mid-transfer, sending continues with only the missing blocks once both are back. |
| **Smart delta transfer** | When the receiver already has an older or similar copy of a large file, Teleport only transmits the changed blocks instead of resending the entire file. |
| **Auto-push watch folders & receive routing** | Drop files into a watched folder to send them automatically to a chosen device, and sort incoming files into target folders by file type or sender. |
| **Built-in CLI** | Scriptable `teleport` commands that talk directly to the running background app instead of fighting over ports or locks. |

Design principles: [y_tuong.md](docs/product/y_tuong.md).

---

## Features

Acceptance criteria for every feature: [mvp.md](docs/product/mvp.md).

| Feature | Details | Status |
|---|---|:---:|
| **Automatic device discovery** | Open the app and see other machines running Teleport nearby. If the network blocks discovery, enter the machine's address by hand. | Done |
| **One-time pairing** | On first contact both machines show the same 6-digit code to confirm. After that they recognize each other. | Done |
| **Very large files & floating drop bubble** | Drag and drop one or many files, or pin a compact always-on-top floating bubble to any paired device for one-step drag-and-drop sending. The receiver is always asked first, and speed and progress are shown. | Done |
| **Folders and multiple devices** | Send whole folder trees with their structure intact, to several devices at once. | Done |
| **Direct chat, in-app document preview & media gallery** | Send encrypted text messages with persistent chat history (`chat_history.json`), offline queuing, frameless multi-photo & video thumbnail grids with an **All photos** album view, monochrome file-type badges (`W`, `X`, `P`, `PDF`, `</>`) with built-in offline preview for `.docx`, `.xlsx`/`.csv`, `.pptx`, text and source code, unified batch file list dialog, local per-message and per-photo/file deletion on Desktop and Android, warm charcoal dark theme, 4-column month-grouped shared media gallery, and a unified staging tray (`Ctrl+V`). | Done |
| **Web LAN Hub & Browser Guest mode (QR / PIN / PWA)** | Shared Web UI across Desktop and Android with live adapter/IP switching, QR zoom, 4 access modes (including one-way Drop box), one-shot sessions, `+10 min` extension, per-browser isolated chats with centered time separators, borderless photo/video grids, in-browser document & PDF preview, folder tree browsing & single-file downloads, Range audio/video preview, 6-digit PIN + `HttpOnly` cookie auth, browser-to-browser pairing, RAM relay, and **Auto-accept files** toggle. | Done |
| **Auto-sorting and automatic push** | Received files are sorted into folders by file type or by sender with exclusion patterns and a live rule tester. New files dropped into a watched folder are sent automatically with persisted state, editable rules, quick-pick templates, and a pause-all switch. | Done |
| **Manual pause & automatic resume** | Pause and resume active transfers manually (`pause-v1`), bump queued items, or let transfers continue automatically from where they stopped after a network drop or reboot. | Done |
| **Integrity checks & signed receipts** | Every small piece and the whole file are verified against the original before completion, with ECDSA P-256 signed receipts you can inspect and re-verify offline. | Done |
| **Clipboard sync & RAM history** | Copy text or an image on one machine and paste it on another when enabled (off by default for privacy), plus an in-RAM clipboard history dialog (`Ctrl+Shift+V`) cleared on exit. | Done |
| **Runs in the background** | Minimizes to the system tray with shortcuts for guest mode and the receive folder, shows progress on the taskbar icon, and can start with the computer. | Done |
| **Customization** | Rename the device, choose the save folder, toggle options right on a device card, hide from unknown devices, light or dark theme. | Done |
| **Two languages** | Vietnamese and English. | Done |
| **Command line** | Commands for quick use and automation. | Done |
| **Cross-platform packages** | Installers and packages for Windows (Microsoft Store, Winget, `.exe`, portable `.zip`), macOS (Homebrew Tap, `.dmg`), Linux (`Flatpak`, `AppImage`), Android (`APK`, F-Droid / Obtainium), and iOS (`Web Guest`, AltStore / SideStore unsigned `.ipa`). | Done |

### Dark theme (default)

<table>
<tr>
<td width="50%"><img src="docs/assets/en-device-discovery.png" alt="Device discovery radar in dark theme showing paired and nearby machines running ZCL Teleport on the local network"></td>
<td width="50%"><img src="docs/assets/en-receive-prompt.png" alt="Direct chat, frameless photo grid, active file transfer progress, and incoming file confirmation prompt in dark theme"></td>
</tr>
<tr>
<td align="center"><b>Finding devices on the network</b></td>
<td align="center"><b>Direct chat, file transfer &amp; incoming confirmation</b></td>
</tr>
<tr>
<td width="50%"><img src="docs/assets/en-web-guest.png" alt="Three-column Share via browser workspace in dark theme with QR code, 6-digit PIN, two-way browser chat, and upload approval"></td>
<td width="50%"><img src="docs/assets/en-transfer-settings.png" alt="File transfer settings in dark theme showing smart delta transfer, smart receive routing, and auto-push watch folders"></td>
</tr>
<tr>
<td align="center"><b>Share via browser (QR code &amp; 6-digit PIN)</b></td>
<td align="center"><b>Smart delta, auto-sorting and watch folders</b></td>
</tr>
</table>

### Light theme

<table>
<tr>
<td width="50%"><img src="docs/assets/en-device-discovery-light.png" alt="Device discovery radar in light theme showing paired and nearby machines running ZCL Teleport on the local network"></td>
<td width="50%"><img src="docs/assets/en-receive-prompt-light.png" alt="Direct chat, frameless photo grid, active file transfer progress, and incoming file confirmation prompt in light theme"></td>
</tr>
<tr>
<td align="center"><b>Finding devices on the network (Light)</b></td>
<td align="center"><b>Direct chat, file transfer &amp; incoming confirmation (Light)</b></td>
</tr>
<tr>
<td width="50%"><img src="docs/assets/en-web-guest-light.png" alt="Three-column Share via browser workspace in light theme with QR code, 6-digit PIN, two-way browser chat, and upload approval"></td>
<td width="50%"><img src="docs/assets/en-transfer-settings-light.png" alt="File transfer settings in light theme showing smart delta transfer, smart receive routing, and auto-push watch folders"></td>
</tr>
<tr>
<td align="center"><b>Share via browser (Light)</b></td>
<td align="center"><b>Smart delta, auto-sorting and watch folders (Light)</b></td>
</tr>
</table>

---

## Quick Start

You need **two computers on the same local network (Windows, macOS or Linux — mix freely)**, each running Teleport. Download the package for your system from the [Releases](https://github.com/Nha-Cong-Dong/zero-cloud-lan-teleport/releases) page.

> [!NOTE]
> **Platform testing status:** Windows 10/11 is the primary platform tested on real hardware. The macOS (`.dmg`) and Linux (`AppImage`) packages are built and tested automatically in CI, not yet verified on physical Macs or Linux desktops — bug reports from macOS and Linux users are very welcome.

### Windows (10 / 11, x64)
- **[Microsoft Store](https://apps.microsoft.com/detail/9P97Z0HJFV1W):** paid build signed by Microsoft with automatic updates and no SmartScreen warning (all features are identical to the free GitHub Releases builds; purchasing supports development).
- **Winget:** `winget install NhaCongDong.ZCLTeleport` (manifest templates in [`packaging/winget/`](packaging/winget/README.md)).
- `teleport-setup-<version>-x64.exe`: standard installer from GitHub Releases (recommended free option).
- `teleport-gui-<version>-windows-x64.zip`: portable build, no installation.
- `teleport-cli-<version>-windows-x64.zip`: command-line build.

On first launch of the unsigned GitHub Releases builds, Windows SmartScreen may warn that the app is unsigned (choose **More info → Run anyway**), and Windows Firewall may ask for permission — allow access on **Private networks**.

### macOS (12+)
- **Homebrew Tap:** `brew install --cask --no-quarantine nha-cong-dong/tap/zcl-teleport` (setup guide in [`packaging/homebrew/`](packaging/homebrew/README.md)).
- `Teleport-<version>-macOS.dmg`: built on GitHub Actions (`macos-latest`).

Open the `.dmg` and drag `Teleport.app` into **Applications**. Because the app is not notarized yet, macOS Gatekeeper may block the first launch: open **System Settings → Privacy & Security → Open Anyway** (or run `xattr -dr com.apple.quarantine /Applications/Teleport.app`). When prompted, allow **Local Network** access so Teleport can find nearby devices.

### Linux (Ubuntu 22.04+ / x86_64)
- **Flatpak:** `Teleport-<version>-x86_64.flatpak` (manifest & Flathub submission guide in [`packaging/flatpak/`](packaging/flatpak/README.md)).
- `Teleport-<version>-x86_64.AppImage`: standalone AppImage.

```bash
chmod +x Teleport-*-x86_64.AppImage
./Teleport-*-x86_64.AppImage
```

AppImages require FUSE (`libfuse2`, or `libfuse2t64` on Ubuntu 24.04). If FUSE is not installed, run `./Teleport-*-x86_64.AppImage --appimage-extract-and-run`. If your firewall (`ufw`, `firewalld`) blocks local traffic, allow local network connections and mDNS (UDP 5353).

### Android (10+ / API 29+)
- **GitHub Releases APK:** download `zcl-teleport-android-<version>.apk` from tags `android-v*`.
- **Obtainium / F-Droid / IzzyOnDroid:** auto-updating config (`packaging/fdroid/obtainium.json`) and F-Droid recipe (`packaging/fdroid/io.github.tungkernel.teleport.yml`) in [`packaging/fdroid/`](packaging/fdroid/HUONG_DAN_NOP_FDROID.md).

### iOS (16.0+)
- **Safari / Web Guest (no install required):** scan the QR code from Desktop or Android to send/receive files directly in Safari with screen wake-lock support.
- **Native app (AltStore / SideStore):** add the source URL `https://nha-cong-dong.github.io/zero-cloud-lan-teleport/altstore-source.json` in AltStore or SideStore for one-tap install and updates of the unsigned `.ipa` (includes iOS Share Extension).

---

## Using the App

1. **First launch:** the app shows the name of your computer. Click **Get started**.
2. **Find devices:** click the search icon or **Pair a new device**. Machines running the app appear automatically.
3. **Pair (first time only):** click the device. Both screens show the same 6-digit code. If they match, confirm on both machines.
4. **Send files or chat:** drag files onto a device in the left list (or onto its pinned **floating drop bubble** when minimized), use the attach/folder buttons (`Ctrl + O` / `Cmd + O` on macOS), paste copied files or screenshots (`Ctrl + V`), or type a multi-line message (`Shift + Enter` for a new line, `Enter` to send).
5. **Receive:** the receiver sees the sender's name, the file name and its size, then accepts or declines. Files are saved to a `Teleport` folder inside your Downloads folder by default.
6. **Share with phones or browsers:** open **Guest mode** to let browsers join via QR code or the short address (`:7777`) and 6-digit PIN, pair with each other, and exchange files or text without installing the desktop app. Toggle **Auto-accept files** off on the right panel whenever you want to approve incoming browser uploads one by one.
7. **Track progress:** speed and estimated time are shown. If the network breaks, the transfer waits and resumes on its own.
8. **Closing:** closing the window minimizes the app to the tray (and reveals the floating bubble if enabled) so it can keep receiving. To quit completely, right-click the tray icon and choose **Quit**.

---

## Command Line

The `teleport` command works on Windows, macOS and Linux. On Windows you can download the standalone `teleport-cli-*-windows-x64.zip` from [Releases](https://github.com/Nha-Cong-Dong/zero-cloud-lan-teleport/releases); on macOS and Linux, install from source with Python 3.12+ (see [For Developers](#for-developers)) and run `teleport` (or `python -m teleport`).

```bash
# Machine B: wait for pairing
teleport listen

# Machine A: list devices and pair
teleport list
teleport pair Office-PC

# Machine B: ready to receive
teleport receive

# Machine A: send a file to machine B (or comma-separated group for swarm relay)
teleport send report.zip --to Office-PC
teleport send archive.zip --to PC-1,PC-2,PC-3
```

Full help: `teleport --help`. Command behavior is specified in [mvp.md](docs/product/mvp.md).

---

## How It Works

```
   Machine A                                              Machine B
┌──────────┐  1. Discover each other on the local network ┌──────────┐
│ Teleport │ ◄─────────────────────────────────────────► │ Teleport │
│          │  2. Pair once by confirming a 6-digit code   │          │
│          │  3. Direct, encrypted connection             │          │
│   File   ┼──► 4. Data split into pieces, written to disk┼──► Disk  │
│          │  5. After a drop, missing pieces are resent  │          │
└──────────┘                                              └──────────┘
                    Direct between the two computers
```

1. **Discovery:** computers announce themselves on the local network.
2. **Pairing:** both sides compare a 6-digit code to establish trust and remember each other's identity.
3. **Encrypted link:** everything sent between the two machines is encrypted end to end.
4. **Chunking:** large files are split into 1 MiB pieces and sent in order, so memory use stays low.
5. **Integrity:** the receiver verifies each piece and writes it straight to disk. Only when everything is complete does the file get its final name.

Plain-language walkthrough: [hieu_du_an.md](docs/product/hieu_du_an.md). Technical specification: [protocol.md](docs/technical/protocol.md).

---

## Safety and Privacy

| Situation | How Teleport protects you |
|---|---|
| **Someone on the network watches traffic** | Data is encrypted directly between the two machines and cannot be read by others. |
| **A stranger's device pretends to be a trusted one** | The 6-digit code shown on both screens must match before any data is sent. |
| **Unwanted incoming files** | You are always asked before a download starts. |
| **Risk of overwriting system files** | File names are sanitized, files are saved only to the chosen folder, and existing files are never overwritten. |
| **Passwords in the clipboard** | Clipboard sync is off by default and skips content flagged as sensitive by password managers. |
| **Personal data collection** | No relay server, no telemetry. Nothing leaves your local network. |

Security policy: [SECURITY.md](docs/community/SECURITY.md).

---

## FAQ

<details>
<summary><b>Does it need an internet connection?</b></summary>

No. The computers only need to be on the same local network (same cable network or same Wi-Fi hotspot). Transfers run at local network speed even if the internet cable is unplugged.
</details>

<details>
<summary><b>The two computers are on the same network but cannot see each other.</b></summary>

Some public Wi-Fi networks stop devices from talking to each other. Check that the firewall allows the app on private networks (or allow Local Network access on macOS), or type the other machine's address directly into the search box.
</details>

<details>
<summary><b>How large can a file be?</b></summary>

Tens to hundreds of gigabytes work reliably, because data is read and written piece by piece and never held in memory all at once.
</details>

<details>
<summary><b>What if the network drops or a computer shuts down mid-transfer?</b></summary>

Pieces already received are stored safely. When both machines open the app again and the link is back, the transfer continues with the missing part only.
</details>

<details>
<summary><b>Do both computers need the app open?</b></summary>

Yes. Sender and receiver both need to be running Teleport to find each other and connect. For phones, use Guest mode via QR code — no phone app is needed.
</details>

<details>
<summary><b>Do I have to sponsor to get all features?</b></summary>

No. Every feature is free for everyone, and the app never shows donation prompts. See [Support the Project](#support-the-project).
</details>

---

## Roadmap

Detailed progress per phase lives in [ke_hoach.md](docs/product/ke_hoach.md).

- **Phase 1:** direct connection foundation, device discovery and secure pairing (done).
- **Phase 2 (`v0.1.0-alpha`):** large file transfer between paired Windows machines (released).
- **Phase 3:** automatic resume after long disconnections (done).
- **Phase 4:** graphical interface, tray behavior, Vietnamese and English (done).
- **Phase 5:** safe clipboard sync (done).
- **Stable release (`v1.0.0`):** standard installer, user documentation and cross-platform packaging scripts (done).
- **Expansion `v1.1.0` – `v1.2.0`:** folder trees, sending to several devices at once, hiding the device name on public networks, and phone guest mode via QR code (done).
- **Upgrade `v1.3.0`:** seamless link between the command line and the background app, per-transfer subfolder grouping, direct `.zip` download and folder drag-and-drop in the QR guest page, temporary lockout against code guessing, and lower memory use for integrity checks (done).
- **Upgrade `v1.4.0`:** pick folders and send to several devices right from the interface, fully hidden mode, managing and cancelling unfinished receives, and a manual update check in Settings (done).
- **`v1.5.0` – `v1.7.0`:** two-way resume that survives power loss, signed receipts verified by both sides, smart transfer of only the changed parts, auto-sorting of received files, automatic push from watched folders, Web QR 2.0 (separate page, live photo preview, two-way text chat), and quick actions on the tray, device cards and taskbar (done).
- **Upgrade `v1.8.0 – v1.8.1`:** interface refresh with motion, a first-minute welcome for new users, a live radar for discovery, a device info side panel, optional sound effects, auto-dismissing notices, `F11` fullscreen, faster network rediscovery and automated package manifest generation (done).
- **Upgrade `v1.8.5`:** Web LAN Hub & installable PWA with 6-digit PIN access, browser-to-browser pairing and direct memory relay, per-browser isolated chats with an **Auto-accept files** approval toggle, direct peer text messaging, auto-expanding multi-line chat composer with clipboard media paste on Web and desktop, always-on-top device floating drop bubble, and cleaner mouse focus & rounded context menus (done).
- **Upgrade `v1.9.0`:** Deterministic `protocol = 1` golden test vectors (`tests/vectors/protocol_v1/`), native autostart for Linux (XDG `.desktop` / AppImage) and macOS (`LaunchAgents` `.plist`), macOS/Wayland background clipboard handling, duplicate peer cleanup hint after re-pairing, and standardized `N2` / `N11` measurement scripts (done).
- **Upgrade `v1.10.0`:** Parallel uploads and grouped file cards in Web Guest, per-device receive folders on desktop and Web Guest, full-screen zoom/pan image viewer, streamlined Settings, and mobile-friendly chat refinements (done).
- **Upgrade `v1.11.0`:** Cross-platform UX decluttering and visual parity across Web, desktop and Android: automated Web design-token/icon sync (`/theme.css`, Bricolage Grotesque, 26 Fluent SVGs, live SSE theme/accent updates), consolidated 4-section Settings, cleaner main screen and chat composer without raw IPs/crypto clutter, and unified everyday wording (done).
- **Upgrade `v1.12.0`:** Full feature and UX polish across Desktop, Web LAN Hub and CLI: 3× faster many-small-files NTFS receive path, manual transfer pause/resume (`pause-v1`), persistent chat history with offline queue, unified attachment staging tray & `Ctrl+V` clipboard paste, RAM-only clipboard history (`Ctrl+Shift+V`), signed receipt viewer, routing/watch exclusion rules & full CLI IPC commands, Web LAN Hub adapter switching / session extension / folder tree / media preview / gallery, and compact decluttered chat bubbles with footer copy buttons (done).
- **Upgrade `v1.13.0`:** High-speed Wi-Fi transport upgrade (`stream-v1` persistent multi-file streams & `multi-stream-v1` parallel TCP streams for large files, backward-compatible with `protocol = 1`), 256 KiB zero-copy I/O and Web Guest HTTP/1.1 Keep-Alive, anti-stall Wi-Fi keepalive with wired Ethernet priority, integrated static landing site (`site/` + GitHub Pages), extended `protocol_v1` vectors, and automated cross-surface version parity checks (done).
- **Upgrade `v1.14.0`:** Warm charcoal dark theme (`graphite` default) with synchronized floating side actions, `2×2` photo grids without raw filename clutter, 4-column month-grouped shared media gallery, Desktop Pairing QR, single-message deletion across Desktop & Android, selective file receive, adaptive `zstd-v1` compression, 1-to-1 folder sync, wave-2 transfer performance upgrades (`101.7 files/s` batched small-file NTFS finalize), early `pause-v1` resync fix, and initial iOS app (`ios/`) (done).
- **Upgrade `v1.15.0`:** Full Web Guest / Web LAN Hub UI, UX, and security synchronization across Desktop, Web, and Android: single shared Web UI source (`tools/web_design_sync.py`), `HttpOnly` cookie auth & security headers, rate-limited session extension, floating bottom chat toast notifications, top-aligned chat timeline with centered time separators & hover-only external copy buttons, modern auto-hide scrollbars, unclipped 2-row right-panel actions on `WebGuestPage`, and Web Hub pairing toast auto-dismiss fix (done).
- **Android (`v2.0.0` – `v2.5.0`):** Kotlin + Jetpack Compose app in [`android/`](android/) built directly on `protocol = 1`. `v2.5.0` brings full-screen **Share via browser** (`WebGuestScreen`) synced with Desktop's shared Web UI, modular `WebGuestServer` (`:net`: 6-digit PIN + `HttpOnly` cookies, SSE, Range/206 media preview, streaming ZIP, folder tree browsing, resumable chunked uploads, 4 access modes including Drop box, one-shot sessions, Wi-Fi QR, and Android Share Sheet to browser) on top of `v2.4.x`'s warm charcoal UI, frameless photo grids, and 17× smoother chat scrolling (released as `android-v2.5.0`; see [ke_hoach_android.md](docs/product/ke_hoach_android.md)).

---

## Support the Project

ZCL Teleport is free and open source, built and maintained by one person. If it saves you time, you can support its development by purchasing it on the [Microsoft Store](https://apps.microsoft.com/detail/9P97Z0HJFV1W) (signed by Microsoft with automatic updates) or sponsoring through [GitHub Sponsors](https://github.com/sponsors/tungkernel).

Supporting financially is optional. Every feature remains free on GitHub Releases, nothing is locked behind payment, and the app never asks for money. Details on what funds are used for and how they are reported: [SPONSORS.md](docs/community/SPONSORS.md).

Not able to sponsor? A star on the repository, a bug report or a mention to a friend helps just as much.

---

## For Developers

Requires **Python 3.12+**.

```bash
git clone https://github.com/Nha-Cong-Dong/zero-cloud-lan-teleport.git
cd zero-cloud-lan-teleport
python3 -m venv .venv

# macOS / Linux:
source .venv/bin/activate
# Windows (PowerShell):
# .\.venv\Scripts\Activate.ps1

pip install -e ".[dev,gui]"
pytest                                # run the automated tests
teleport-gui                          # start the graphical app
teleport --help                       # command line help
```

The code is layered as `core <- trust <- net <- app <- ui / cli`. Lower layers never depend on higher ones, so they can be tested thoroughly without a real network.

| Reference | Contents |
|---|---|
| [docs/README.md](docs/README.md) | Map of all documentation |
| [CONTRIBUTING.md](docs/community/CONTRIBUTING.md) | Contribution rules, quality checks and releasing |
| [architecture.md](docs/technical/architecture.md) | Layered architecture, process model and data on disk |
| [protocol.md](docs/technical/protocol.md) | Wire format specification |

---

## Contributing, Security, License

- **Contributing:** see [CONTRIBUTING.md](docs/community/CONTRIBUTING.md).
- **Security and release integrity:** report security issues and read the public build process and privacy policy in [SECURITY.md](docs/community/SECURITY.md).
- **Verifying downloads:** The [Microsoft Store](https://apps.microsoft.com/detail/9P97Z0HJFV1W) build is signed by Microsoft. Standalone Windows builds on GitHub Releases remain unsigned, and every release ships a `SHA256SUMS.txt` generated by GitHub Actions so you can check file integrity.
- **Sponsoring:** [SPONSORS.md](docs/community/SPONSORS.md).
- **License:** free and open source under [GPL-3.0-or-later](LICENSE).
- **Author:** Copyright (C) 2026 Nguyễn Hoàng Tùng ([@tungkernel](https://github.com/tungkernel)).
