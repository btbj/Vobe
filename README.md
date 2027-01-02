# VOBE

**English** | [简体中文](README.zh-CN.md)

[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/btbj/Vobe?display_name=tag)](https://github.com/btbj/Vobe/releases)
[![CI](https://github.com/btbj/Vobe/actions/workflows/build.yml/badge.svg)](https://github.com/btbj/Vobe/actions/workflows/build.yml)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](requirements.txt)

<!-- RELEASE_INFO:START -->
**Current version:** [v1.4.5](https://github.com/btbj/Vobe/releases/tag/v1.4.5) · 2027-01-02
<!-- RELEASE_INFO:END -->

> **Turn your phone into a wireless microphone, touchpad, and shortcut pad for your PC.** Scan a QR code and start; audio stays on your local network, and VOBE does no speech recognition—it hands keystrokes to the input method already installed on your PC.

The desktop side is a Python app (a Tkinter dashboard plus an HTTP / HTTPS / WebSocket service built on aiohttp), and the phone side is a browser-based remote with no app to install. **Windows 10/11 is the primary platform**, packaged and verified on real hardware; the macOS / Linux backends and CI artifacts are ready but still awaiting real-device regression.

[Features](#features) · [Interface preview](#interface-preview) · [Download & installation](#download--installation) · [Quick start](#quick-start) · [Cross-platform & drivers](#cross-platform--drivers) · [Configuration](#configuration) · [Development & build](#development--build) · [Troubleshooting](#troubleshooting)

<p align="center">
  <img src="docs/images/dashboard-en.png" alt="VOBE desktop dashboard" width="760">
</p>
<p align="center"><sub>Desktop dashboard (dark theme, English UI): Input · Phone, Routing · Audio path, Local channel · Settings, plus the independent Diagnostic log / Link self-check drawers at the bottom</sub></p>

---

## Why VOBE

For voice coding or describing requirements to an AI, a common desktop setup is "external microphone + cloud dictation app + extra keyboard". VOBE takes a different angle: reuse the phone in your pocket and the input method already on your PC.

```text
Phone browser MediaRecorder → WSS (LAN) → real-time decode on PC → virtual sound card → IME types text
                            └─ same connection also sends touchpad / wheel / shortcut commands
```

- **No new hardware, no subscription**: your phone is the microphone, touchpad, and scroll wheel, and speech recognition costs nothing.
- **Nothing to install on the phone**: open it in the system browser by scanning a QR code—Android, iOS, and HarmonyOS all work.
- **Privacy under your control**: no accounts, and audio never passes through a third-party server.
- **Voice and keyboard/mouse in one**: talk, click, scroll, switch windows, and trigger the voice input hotkey from the same web page.
- **Deliberately scoped**: LAN-only by design; explicitly no cloud relay, remote control over the internet, multi-user permissions, or browser PTP-enhanced input.

---

## Features

### Voice input

- The phone browser captures WebM/Opus chunks with `MediaRecorder` and uploads them as binary WebSocket frames; the PC decodes incrementally with PyAV and writes them to the virtual sound card playback endpoint (`CABLE Input` by default on Windows).
- The dashboard's "Local channel · Settings → Voice input hotkey" lets you hot-change the interaction mode (Hold to talk / Tap to toggle) and key combination. The dialog no longer asks for an IME type (WeChat / Doubao / Custom); only these two settings remain, and saving applies immediately. On press, the phone sends `ime_voice_start` then `audio_start`; on release it waits for the last chunk to be sent and played back, then sends `audio_end` and `ime_voice_end` to release the hotkey.
- **Single-owner voice session**: every recording gets a `recording_id` and an owner connection; other windows disconnecting never interrupts recording, while an unexpected owner disconnect releases any held voice input hotkey and cleans up audio resources.
- **Tail audio and backpressure**: the phone reads and sends chunks sequentially, waiting when `WebSocket.bufferedAmount` is high; pending-send backlog or wait timeouts are clearly shown in the UI instead of silently dropping chunks.
- **Realtime output reliability**: the input buffer is bounded by both a latency limit `audio.buffer_max_seconds` (default 2.0 s) and a byte limit `audio.buffer_max_bytes` (default 1 MiB); overflow, decode failures, or device write failures end the session immediately and broadcast `rt_output_error`, instead of truncating the compressed WebM stream.
- **Debug recording is off by default**: audio is written to `recordings/` only after you manually click "Save recordings" in the dashboard; the "Clear files" button below asks for confirmation and then removes local audio files.

### Wireless keyboard and mouse

- Relative touchpad movement with inertia, tap for left click, two-finger tap for right click; sensitivity is adjustable from 0.2 to 3.0 and persisted.
- The vertical scroll bar on the right has inertia and supports fine-grained scroll amounts instead of forcing multiples of 120.
- Six default shortcuts (Copy / Paste / Enter / Backspace / Switch window / Esc), customizable in `web.shortcuts`, supporting key combinations plus F1–F12, arrow keys, and symbol keys.
- Platform capabilities are abstracted: Windows uses `SendInput`, macOS uses Quartz, and Linux uses X11 XTest.

### Desktop dashboard

- The native Tkinter UI supports dark / light themes, switchable from the top bar and persisted; flat Lucide icons keep the desktop and phone visuals consistent, and the QR code adapts to the left card with its own quiet zone.
- **Chinese / English UI**: the desktop top bar's `中` / `EN` button switches the language instantly and persists it to `config.json`; the Language row in the phone settings drawer can switch it too and writes the choice back to the desktop. Refresh, reconnect, desktop-side switching, and switching while recording all follow without interrupting audio or rebuilding the connection; if a catalog request fails, the UI falls back to built-in Chinese copy.
- The "Routing · Audio path" card includes a sound-card bridge card that shows only the current OS's bridge status: official download links and commands when missing, and an uninstall entry when ready.
- "Diagnostic log" and "Link self-check" are split into two independent drawers that expand downward from their title bars without changing the upper panel size; Link self-check shows 17 cross-platform pitfall-status pills and only observes—it never blocks the main flow.
- System tray and single-instance lock: a second launch wakes the existing main window; the top bar can hide the window to the tray, while the window close button always exits the app.

### Security and LAN

- A self-signed HTTPS certificate is generated automatically and bound to TLS, providing the secure context browsers require for recording.
- A random 6-digit pair code is generated on first launch and persisted, and can be rotated from the dashboard with one click; by default it rotates immediately after pairing and closes old authenticated sessions, invalidating the old code and QR code so only one end-to-end voice user exists at a time.
- The WebSocket handshake checks a trusted `Host` and same-origin `Origin`; forged or cross-site origins receive `403`, and `security.allowed_origins` can allow additional origins exactly.
- Pairing authentication rate limiting: unauthenticated connections time out after 8 seconds (`4008`); a single connection is closed after 5 consecutive failures (`4003`); 20 failures from the same IP within 60 seconds trigger a 60-second ban, during which the handshake returns `429`.
- Status APIs are split into three layers: `/api/status` is a minimal public view, `/api/local/status` is localhost-only for the desktop dashboard, and `/api/debug` is localhost-only for deep diagnostics; the pair code and local paths never appear in public APIs.

---

## Interface preview

**Desktop · light theme: switch day / night from the top bar with one click, persisted across launches.** *(Screenshot shows the Chinese UI; layout and behavior match the English UI.)*

![Desktop dashboard - light theme](docs/images/dashboard-light.png)

**Enlarged window: the QR code adapts to the left card, and modules are drawn on integer pixels.**

![Desktop dashboard - enlarged window](docs/images/dashboard-qr-adaptive.png)

**Diagnostic log and Link self-check: two independent drawers expand downward at the bottom without changing the upper panel size.**

![Diagnostic log and Link self-check](docs/images/dashboard-diagnostics.png)

**Phone web remote: dark / light themes, with flat icons and the top-bar theme button syncing with the mode; you can switch to day mode manually even when the system is in dark mode.**

<p align="center">
  <img src="docs/images/mobile.png" alt="Phone web remote - dark theme" width="330">
  &nbsp;&nbsp;
  <img src="docs/images/mobile-light.png" alt="Phone web remote - light theme" width="330">
</p>
<p align="center"><sub>Left: dark theme ｜ Right: light theme</sub></p>

**English UI: the desktop top bar `EN` and the phone settings drawer `English` switch instantly, with layout, typography, and status semantics matching Chinese.**

<p align="center">
  <img src="docs/images/dashboard-en.png" alt="Desktop dashboard - English UI" width="760">
</p>
<p align="center">
  <img src="docs/images/mobile-en.png" alt="Phone web remote - English UI" width="250">
</p>

---

## Download & installation

Get the latest version from [GitHub Releases](https://github.com/btbj/Vobe/releases):

| Platform | Artifact | How to use |
| --- | --- | --- |
| Windows 10/11 x64 | `VOBE-windows-x64.zip` | Unzip and double-click `VOBE.exe`; single-file Portable build. On first SmartScreen prompt choose "More info → Run anyway" |
| macOS Apple Silicon | `VOBE-macos-arm64.zip` | Unzip to get `VOBE.app`; right-click to open on first launch, and grant access in "System Settings → Privacy & Security → Accessibility" |
| macOS Intel | `VOBE-macos-x64.zip` | Same as above |
| Linux x64 | `VOBE-linux-x64.tar.gz` | Unzip and run `./VOBE/VOBE`; requires an X11 session and `libx11-6 libxtst6` |

- Release packages do not bundle `config.json`; Windows / Linux create `config.json`, `certs/`, `logs/`, and `recordings/` next to the executable, while the macOS data directory is `~/Library/Application Support/VOBE/`.
- macOS / Linux artifacts are built by CI, but keyboard/mouse injection, default microphone switching, and realtime output have not yet completed real-device regression; if you hit issues, please attach the dashboard self-check and diagnostic log.
- If you prefer not to download a package, you can run directly from source—see [Development & build](#development--build).

---

## Quick start

### 1. Install a virtual audio bridge

| Platform | Bridge component | Installation |
| --- | --- | --- |
| Windows | VB-Cable | Download and install [VB-Cable](https://vb-audio.com/Cable/); the sound-card bridge card under "Routing · Audio path" should show ready |
| macOS | BlackHole 2ch | Install [BlackHole 2ch](https://existential.audio/blackhole/); default microphone switching also needs `brew install switchaudio-osx` |
| Linux | PulseAudio null-sink | Create `vobe_sink`; see the command in [Cross-platform & drivers](#cross-platform--drivers) |

> Without the driver, the touchpad, scroll wheel, and shortcuts still work; only voice cannot reach the virtual sound card and input method. The dashboard's sound-card bridge card provides the download link or command guide for each OS.

### 2. Launch and scan

1. Double-click `VOBE.exe` (or run from source with `python -m src.dashboard`); the dashboard's left side shows a QR code, access URL, and 6-digit pair code.
2. Connect your phone and PC to the **same Wi-Fi**, then scan the QR code with the phone's system browser or Chrome; the first visit to the self-signed certificate page warns that the connection is not private—choose "Advanced → Proceed".
3. The status dot at the top of the page turns green once connected. After successful pairing the dashboard rotates the pair code and refreshes the QR code, invalidating the old code immediately; to reuse the same phone, scan the newest QR code or enter the dashboard's current 6-digit code in the phone settings to reconnect.
4. Clicking "New code" on the dashboard generates a new code immediately; already-connected devices stay online, while new connections must use the new code.

### 3. Configure voice input

1. In the desktop dashboard's "Local channel · Settings → Voice input hotkey", set the interaction mode and key combination; saving applies immediately.
2. Your input method must capture audio from the virtual sound card's recording endpoint: manually set the system default microphone to `CABLE Output` (macOS: `BlackHole 2ch`, Linux: `vobe_sink.monitor`), or set `audio.auto_switch_input` to `true` in `config.json` so VOBE switches automatically on pairing and restores on disconnect or exit.
3. Hold "Hold to talk" on the phone (in toggle mode, tap to start / stop). While speaking the level bar moves and shows the number of chunks sent; on release the button briefly shows "Finishing…" while the last chunk is sent and the PC finishes playing the tail audio, then the voice input hotkey is released.

### 4. Dashboard overview

| Area | Purpose |
| --- | --- |
| Input · Phone | Adaptive QR code, access URL (copy / open), 6-digit pair code (one-click rotate), current adapter IP, and uplink level |
| Routing · Audio path | Connection status, latest input commands, both destinations (**Output** and **IME mic**), plus the current OS sound-card bridge status and uninstall entry |
| Local channel · Settings | Mouse sensitivity, voice input hotkey, local audio save toggle and clear files, automatic default microphone switch |
| Diagnostic log / Link self-check | Two independent drawers at the bottom, expanding downward from their title bars; self-check has 17 cross-platform status pills with hover details |
| Top bar & tray | Service status, platform, version, day / night theme switch, Chinese / English switch (`中` / `EN`), "Hide window"; tray menu text changes with visibility state |

---

## Cross-platform & drivers

| Platform | Input injection | Default microphone switch | Audio bridge | Current status |
| --- | --- | --- | --- | --- |
| Windows 10/11 | `SendInput` (ctypes) | COM `IPolicyConfig` | VB-Cable | **Primary platform**, packaged and verified on real hardware |
| macOS | Quartz `CGEventPost` | `SwitchAudioSource` | BlackHole 2ch | Backend ready, unit tests passing, awaiting real-device regression |
| Linux | X11 XTest | `pactl` | PulseAudio null-sink `vobe_sink` | Backend ready, unit tests passing, awaiting real-device regression |

**Create a virtual microphone on Linux:**

```bash
pactl load-module module-null-sink sink_name=vobe_sink \
  sink_properties=device.description=VOBE-Mic
pactl set-default-source vobe_sink.monitor
```

**Platform notes:**

- macOS requires Accessibility authorization; restart VOBE after granting it. Because the app is ad-hoc signed, right-click to open on first launch. The system tray is not enabled on macOS for now, so the top-bar "Hide window" minimizes to the taskbar.
- Native Wayland on Linux does not support X11 XTest injection—switch to an X11 session; the dashboard explicitly warns under Wayland.
- When the platform-specific audio device keyword is empty or omitted, the current platform default is used: Windows `CABLE Input` / `CABLE Output`, macOS `BlackHole 2ch`, Linux `vobe_sink`; only a non-empty explicit value overrides it.

---

## Configuration

VOBE uses "platform defaults + user overrides":

- **Running from source**: `config.json` in the project root (gitignored, not committed); `config.example.json` shows common fields.
- **Packaged app**: `config.json` next to the executable on Windows / Linux; `~/Library/Application Support/VOBE/config.json` on macOS.
- **Overrides only**: `save_config()` saves only fields that differ from platform defaults; omitted fields fall back to platform defaults at startup. On first launch a random 6-digit pair code is generated and persisted automatically.

| Field | Default | Description |
| --- | --- | --- |
| `host` / `port` | `0.0.0.0` / `8080` | Shared port for HTTP, HTTPS, and WebSocket |
| `theme` | `auto` | UI theme: `auto` follows system preference, `dark` / `light` are manual persisted choices; both desktop and phone support day/night switching |
| `locale` | `auto` | UI language: `zh-CN` (Simplified Chinese) / `en-US` (English) / `auto` follows the system UI language; under `auto` only Chinese (`zh*`) prefers Chinese, all other languages fall back to English, and explicit selections always win; the phone always follows the desktop and does not persist its own choice |
| `security.https_enabled` | `true` | Enable self-signed HTTPS; browser microphone access requires a secure context |
| `security.cert_host` | `vobe.local` | Subject / SAN hostname of the self-signed certificate |
| `security.allowed_origins` | `[]` | Additional exactly allowed Origin entries; same-origin only by default |
| `security.rotate_pair_code_after_pairing` | `true` | Rotate the pair code after successful pairing and close old sessions |
| `audio.rt_output_enabled` | `true` | Write PyAV-decoded audio to the virtual sound card in realtime |
| `audio.save_enabled` / `save_path` | `false` / `recordings` | Debug recording off by default; can be enabled manually in the dashboard |
| `audio.buffer_max_seconds` | `2.0` | Maximum realtime output buffer latency (seconds) |
| `audio.buffer_max_bytes` | `1048576` | Memory cap for the realtime output input buffer (bytes) |
| `audio.rt_drain_timeout_seconds` | `5.0` | Upper bound for drain wait, actually computed dynamically from backlog |
| `audio.auto_switch_input` | `false` | Switch the default microphone to the virtual recording endpoint on pairing and restore on disconnect |
| `audio.output_device_keyword` / `input_device_keyword` | Platform default | Device keywords for realtime output / default microphone switching |
| `ime.voice_trigger` / `voice_mode` / `voice_hotkey` | `off` / `hold` / `""` | Voice input hotkey: `voice_trigger` is a compatibility marker only (the UI no longer picks an IME type; saving writes `custom` / `off`), plus interaction mode and key combination |
| `mouse.sensitivity` / `wheel_ratio` / `inertia` | `1.0` / `1.5` / `true` | Mouse sensitivity, wheel ratio, and inertia |
| `web.shortcuts` | 6 platform defaults | Phone shortcut key table; Ctrl on Windows/Linux, Cmd on macOS |
| `discovery.enabled` | `false` | Optional UDP LAN discovery |

**Status APIs:**

- `GET /api/status`: minimal public fields for the phone UI and health checks; `connected` counts authenticated connections only.
- `GET /api/local/status`: localhost-only; adds dashboard-local fields such as pair code, audio destinations, driver status, and certificate / TLS state.
- `GET /api/debug`: localhost-only; includes deep diagnostics such as config paths, certificate troubleshooting, connection lists, and startup records.

---

## How VOBE differs

In 2026, Vibe Coding popularized a wave of voice input devices and tools. VOBE is not positioned as "stronger dictation" but as a "zero-new-hardware LAN voice + remote entry point":

| Approach | Strengths | Cost or boundaries |
| --- | --- | --- |
| Dedicated voice hardware (voice keypads, co-branded wireless mics, desktop voice control pads, etc.) | Good pickup and blind-operation feel, often with AI polish or agent approval keys | Extra hardware cost; most rely on companion software or the cloud; usually cannot control the mouse |
| Cloud dictation apps (Wispr Flow, Aqua Voice, Superwhisper, etc.) | Mature transcription and context polishing, rich ecosystem | Subscription or one-time cost; most upload to the cloud; no touchpad or keyboard/mouse control |
| Phone-as-mic apps (WO Mic, MicYou, AudioRelay, etc.) | Reuse your phone with mature implementations | Most require a phone app; mainly carry audio, lacking integrated keyboard/mouse and voice input hotkey integration |
| Software KVM (Deskflow, KDE Connect, etc.) | Mature cross-device keyboard and mouse sharing | Does not solve routing phone audio into the PC's input method |

**VOBE's advantages**

1. **Reuse existing devices**: no voice keyboard to buy, no dictation subscription to pay; users who already have an IME such as WeChat or Doubao pay zero recognition cost.
2. **Nothing to install on the phone**: scan a QR code in the browser—even a temporary device can join.
3. **LAN-only loop**: audio goes from the phone to the PC's virtual sound card inside the same Wi-Fi, never through the cloud, with no account system.
4. **Voice and keyboard/mouse together**: touchpad, scroll wheel, shortcuts, and voice input hotkey integration all live in one web page.
5. **Easy delivery and troubleshooting**: a single Portable Windows exe; the dashboard includes driver detection, uninstall guidance, three-platform link self-check, and collapsible diagnostic logs.

**Boundaries and who it is not for**

- It does not do speech recognition, noise reduction, AI polishing, or screen-context awareness; output quality depends on the PC's input method and virtual sound card setup.
- First use requires installing a virtual sound card driver; macOS requires Accessibility authorization, and Linux does not support native Wayland injection.
- The phone and PC must be on the same LAN with the page kept on screen in the foreground; locking the screen or backgrounding the page may interrupt recording.
- The audio path is longer than a wired microphone, so Wi-Fi jitter can add latency or drop frames; pickup and blind-operation feel do not match dedicated hardware.
- This is a personal project: the Windows exe is not code-signed, macOS is ad-hoc signed; macOS / Linux still await real-device regression, and there is no commercial support or compliance certification.

<details>
<summary>Public references for comparable products</summary>

- 36Kr: [From 6 million creators to the AI desk: Mammoth co-branded WorkBuddy](https://36kr.com/p/3968554513150472)
- Economic Observer: [Exploring voice-powered office work (AhaKey-X1)](http://www.eeo.com.cn/2026/0529/895471.shtml)
- 36Kr: [Voice input ring OASIS goes viral as Vibe Coding sparks a wave of AI hardware](https://36kr.com/p/3880964231707525)
- The Gadgeteer: [SecondBrain VoicePad replaces typing with five keys and your voice](https://the-gadgeteer.com/2026/11/24/secondbrain-voicepad/)
- SpeechBee: [Wispr Flow vs Aqua Voice (2026)](https://speechbee.app/compare/wispr-flow-vs-aqua-voice)
- [Deskflow website](https://deskflow.org/)

</details>

---

## System architecture

```text
┌───────────────────────────── Desktop (Python) ─────────────────────────────┐
│  Tkinter dashboard (src/dashboard.py)                                      │
│    │ /api/local/status, /api/debug, live config updates                    │
│    ▼                                                                       │
│  aiohttp server (src/server.py): HTTP + HTTPS + WebSocket on one port      │
│    ├─ auth pairing / Origin and Host checks / failure rate limiting        │
│    ├─ command routing → core/platform → system input / voice hotkey        │
│    └─ audio frames → core/rt_output.py (PyAV streaming decode → sounddevice)│
│                      └→ virtual sound card playback → IME types text       │
│  core/driver_check.py: VB-Cable / BlackHole / PulseAudio detection         │
└────────────────────────────────────────────────────────────────────────────┘
                    ▲ HTTPS / WSS (self-signed certificate, LAN)
┌──────────────────────────── Phone (browser) ──────────────────────────────┐
│  static/index.html + style.css + app.js                                    │
│  QR auth → touchpad / scroll bar / shortcuts / MediaRecorder hold to talk  │
└────────────────────────────────────────────────────────────────────────────┘
```

---

## Project structure

```text
vobe/
├── README.md                  # English primary README (GitHub default)
├── README.zh-CN.md            # Simplified Chinese README
├── app.py                     # PyInstaller entry point
├── release.ps1                # Three-platform release script (voice command "三端发版")
├── build_exe.bat              # Local Windows build script
├── selftest.py                # Headless end-to-end self-check
├── config.example.json        # Example config fields
├── VOBE.spec                  # Shared PyInstaller spec for three platforms
├── docs/images/               # README screenshots
├── design/                    # Design system, prototypes, logo, and i18n plan/acceptance/closeout docs (Chinese)
├── src/
│   ├── version.py             # Single source of truth for version (APP_VERSION)
│   ├── dashboard.py           # Tkinter dashboard (QR/monitor/config/log/self-check/tray)
│   ├── server.py              # aiohttp service, TLS, command routing, audio uplink
│   ├── auth.py / config.py    # Pairing auth and layered configuration
│   ├── icons.py               # Lucide icon parsing and rasterization
│   ├── single_instance.py     # Single-instance lock
│   └── core/
│       ├── audio_bridge.py    # Audio chunk receiving and recording
│       ├── rt_output.py       # Incremental decode and realtime output state machine
│       ├── driver_check.py    # Three-platform driver detection and uninstall guidance
│       ├── discovery.py       # Optional UDP discovery
│       └── platform/          # Windows / macOS / Linux platform abstractions
├── static/                    # Phone page and interactions
├── assets/                    # App icons and Lucide source files
├── tests/                     # 17 test modules (199 unit tests)
└── .github/workflows/         # build.yml CI gate / release.yml three-platform release
```

---

## Development & build

Requires Python 3.10+ (an interpreter with full Tcl/Tk is recommended).

```powershell
# Run from source on Windows (PowerShell)
python -m pip install -r requirements.txt
python -m src.dashboard        # Dashboard + HTTP/WS service
# Or headless service only: python -m src.main
```

```bash
# macOS / Linux
python3 -m pip install -r requirements.txt
python3 -m src.dashboard
```

On Windows you can also double-click `启动VOBE.bat`; if `python -m pip install` flashes and closes or picks the wrong interpreter, run `python install_deps.py`, or set the `VOBE_PYTHON` environment variable to the interpreter you want.

### Testing

```powershell
python tools/check_i18n.py                      # i18n gate: catalog parity / English residue / fallback blocks / Chinese logic in src
python selftest.py                              # Local headless self-check
python -m unittest discover -s tests -q         # Full unit tests (including M0–M4 i18n tests)
```

- `tools/check_i18n.py` runs in the `test` job of both CI and the release workflow: it verifies the Chinese/English catalog key sets, placeholders, and plural rules; English catalogs may not contain Chinese/full-width punctuation except language self-names; static pages and scripts may not contain Chinese outside their `I18N-FALLBACK` blocks; business strings in `src/` may not hard-code Chinese (only built-in fallback and justified legacy allowlist entries are allowed), and logic coupled to Chinese text fails immediately.
- `selftest.py` starts a local service and verifies the three-layer status APIs, language catalog APIs (`zh-CN` / `en-US` and 404 for unknown locales), cross-site Origin rejection, wrong/correct pair codes, config queries, voice hotkey label writes, and audio recording.
- Unit tests cover platform and config layering, driver detection, realtime output regression and reliability, WebSocket security rate limiting, multi-connection audio ownership, status API splitting, pair code rotation, tray/single instance, audio recording, the README release info blocks, and i18n infrastructure, server log/message codeification, desktop font/compact layout, phone H5 catalog and language sync, English review, and gate scripts.
- Unit tests collect and run on Windows / macOS / Linux: platform-specific backends are imported lazily inside the relevant cases and skipped by `sys.platform` (the Windows permission backend runs on Windows only); assertions involving localized copy explicitly pin the locale and prefer structured `message_code`; the design system and prototype docs live in `design/` inside the repo, so CI Checkout can read them and run the M4 doc sync checks. CI's test job also runs every test file as a standalone module after full discovery, preventing order dependence or global locale leakage from hiding failures.

### Local build

```powershell
python -m pip install -r requirements.txt pyinstaller
python -m PyInstaller VOBE.spec --noconfirm --clean
```

You can also double-click `build_exe.bat` (which pins the local interpreter with full Tcl/Tk and dependencies). The output is `dist/VOBE.exe`; before building, close any running or tray-resident `VOBE.exe` or the build will fail due to file locks.

### Three-platform release (CI/CD)

- Telling the assistant "三端发版" runs `release.ps1` (Option A): by default the patch number is bumped and a stable release is published, or you can pass a version, mark a pre-release, or only run checks.
- After pushing the version commit and tag, the script immediately returns the GitHub Actions and Release links without waiting for the build in the conversation; add `-Watch` if you want terminal polling.
- `.github/workflows/release.yml` runs `prepare → test → build → release → summary`, producing Windows x64, Linux x64, macOS arm64, and macOS x64 artifacts in one run and publishing them to [GitHub Releases](https://github.com/btbj/Vobe/releases).
- Release package attachments are published only on GitHub Releases and are not mirrored to Gitee (so large attachment uploads do not slow down releases); code and tags are still synced to the Gitee mirror.
- Both CI and the release workflow use Action versions running on the Node.js 24 runtime to avoid Node.js 20 deprecation warnings.
- On release, `tools/update_readme_release.py` updates the current version, release date, and Release link at the top of both `README.md` and `README.zh-CN.md`; the version commit includes `src/version.py` and both README files, and the GitHub release workflow's write-back step performs the same update.
- The single source of truth for the version is `APP_VERSION` in `src/version.py`, rewritten by `tools/set_version.py <x.y.z>`.

---

## Troubleshooting

**The page won't open after scanning, or says the connection is not private?**  
Make sure the phone and PC are on the same subnet and allow port `8080` through Windows Firewall; HTTPS is required for browser microphone access, so accept the self-signed cert warning with "Advanced → Proceed". Prefer the phone's system browser or Chrome; the WeChat in-app browser may show a blank page, and HarmonyOS browser TLS handshake behavior with self-signed certs may differ.

**The dashboard says the driver is not ready / the input method types nothing?**  
Install the matching component in the sound-card bridge card under "Routing · Audio path" on the dashboard, then check the two destinations above it on the same card: **Output** should be `CABLE Input` (or `BlackHole 2ch` / `vobe_sink`), and **IME mic** should be `CABLE Output` (or the matching recording endpoint). `audio.auto_switch_input` defaults to off; set it to `true` if needed or switch the system default input device manually.

**My phone is paired—why did the old QR code stop working?**  
`security.rotate_pair_code_after_pairing` is on by default: after successful pairing the server immediately rotates the pair code and closes the old authenticated session to prevent multiple people from using the voice path at once. Scan the dashboard's new QR code again, or click "New code" and enter the new code to reconnect.

**Recording stops / a voice session never ends?**  
Locking the phone screen or switching to the background may interrupt recording; keep the page on screen in the foreground. On an unexpected disconnect the server still releases the voice hotkey and cleans up audio resources, and state is reconciled both ways via WebSocket and `/api/status`, so "Recording" cannot get stuck. If realtime output errors, Link self-check shows `state`, `error_code`, and buffer level.

**Will audio be saved locally?**  
No by default—`audio.save_enabled` is `false`. For debugging only, click "Save recordings" in the dashboard to write audio to `recordings/`; turn it off when done, and use "Clear files" if needed.

**Windows says unknown publisher / macOS cannot verify the developer?**  
The Windows exe is not code-signed; choose "More info → Run anyway". macOS is ad-hoc signed—right-click `VOBE.app` and choose "Open", then grant Accessibility authorization.

**Keyboard and mouse do nothing on Linux?**  
Confirm you are in an X11 session (native Wayland does not support XTest injection) and install `libx11-6 libxtst6`. Voice also needs a PulseAudio `vobe_sink` null-sink.

---

## Known limitations & roadmap

- macOS / Linux backends, unit tests, and CI artifacts are ready, but real-device regression has not been completed.
- The Windows exe is not code-signed; macOS is only ad-hoc signed, without Developer ID notarization.
- Self-signed HTTPS certificates have compatibility differences across phone browsers / WebViews.
- The system tray is not enabled on macOS for now; the phone page must stay on screen in the foreground, and locking the screen or backgrounding may interrupt recording.
- Simulated input is not supported on the lock screen, UAC prompts, system security dialogs, or login screens.
- Explicitly out of scope: cloud relay, remote control over the internet, accounts and multi-user permissions, and browser PTP-enhanced input.
- Possible future work: Windows code signing, macOS notarization, macOS/Linux real-device regression, audio noise reduction/gain, and more voice input hotkey combinations and interaction refinements.

---

## License & acknowledgements

- This project is licensed under the **MIT License**, see [`LICENSE`](LICENSE), Copyright (c) 2027 btbj.
- Icons come from [Lucide](https://lucide.dev/) (ISC License); main dependencies include aiohttp, qrcode, Pillow, cryptography, PyAV, sounddevice, numpy, pystray, python-xlib, pyobjc, and PyInstaller, each under its original license.
- The README information architecture draws on high-star open-source projects maintained by individual developers: [Uptime Kuma](https://github.com/louislam/uptime-kuma), [Sniffnet](https://github.com/GyulyVGC/sniffnet), [Lazygit](https://github.com/jesseduffield/lazygit), and [Yazi](https://github.com/sxyazi/yazi)—lead with a one-line conclusion and interface screenshots, then platform downloads and quick start, leaving configuration, troubleshooting, and development details for later sections.
- Desktop screenshots come from VOBE actually running on Windows 11; phone screenshots come from the real page rendered at a 390×844 mobile viewport.
