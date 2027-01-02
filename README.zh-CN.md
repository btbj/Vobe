# VOBE

[English](README.md) | **简体中文**

[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/btbj/Vobe?display_name=tag)](https://github.com/btbj/Vobe/releases)
[![CI](https://github.com/btbj/Vobe/actions/workflows/build.yml/badge.svg)](https://github.com/btbj/Vobe/actions/workflows/build.yml)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](requirements.txt)

<!-- RELEASE_INFO:START -->
**当前版本：** [v1.4.5](https://github.com/btbj/Vobe/releases/tag/v1.4.5) · 2027-01-02
<!-- RELEASE_INFO:END -->

> **把手机变成电脑的无线麦克风、触控板和快捷键面板。** 扫码即用，音频只在局域网内流转；VOBE 不做语音识别，出字交给你电脑上已经装好的输入法。

电脑端是一个 Python 程序（Tkinter 看板 + aiohttp HTTP / HTTPS / WebSocket 服务），手机端是浏览器里的网页遥控器，无需安装 App。**Windows 10/11 是主力平台**，已打包并完成实机验证；macOS / Linux 后端代码与 CI 产物已就绪，尚待真机回归。

[功能亮点](#功能亮点) · [界面预览](#界面预览) · [下载与安装](#下载与安装) · [快速开始](#快速开始) · [跨平台与驱动](#跨平台与驱动) · [配置](#配置) · [开发与构建](#开发与构建) · [故障排查](#故障排查)

<p align="center">
  <img src="docs/images/dashboard.png" alt="VOBE 电脑端看板" width="760">
</p>
<p align="center"><sub>电脑端看板（深色主题）：输入源 · 手机、路由 · 音频链路、本机通道 · 配置，以及底部独立的诊断日志 / 链路自检抽屉</sub></p>

---

## 为什么是 VOBE

用语音写代码、对着 AI 描述需求时，桌面端常见的组合是「外接麦克风 + 云端听写软件 + 额外键盘」。VOBE 换了一个思路：复用你手边的手机和电脑上已有的输入法。

```text
手机浏览器 MediaRecorder → WSS（局域网）→ 电脑实时解码 → 虚拟声卡 → 输入法出字
                         └─ 同一连接同时下发触控板 / 滚轮 / 快捷键指令
```

- **零新增硬件、零订阅**：手机就是麦克风、触控板和滚轮，语音识别成本为 0。
- **手机端零安装**：系统浏览器扫码即用，安卓 / iOS / 鸿蒙都能打开。
- **隐私可控**：没有账号体系，音频不经过第三方服务器。
- **语音 + 键鼠一体**：同一个网页里完成说话、点击、滚动、切窗口和语音输入热键联动。
- **范围克制**：只做局域网直连，明确不做云端中继、异地控制、多用户权限和浏览器 PTP 增强输入。

---

## 功能亮点

### 语音输入

- 手机浏览器 `MediaRecorder` 采集 WebM/Opus 分片，经 WebSocket 二进制帧上传；电脑端用 PyAV 增量解码并写入虚拟声卡播放端（Windows 默认 `CABLE Input`）。
- 看板「本机通道 · 配置 → 语音输入热键」可热改交互模式（按住说话 / 单击切换）与组合键；弹窗不再选择输入法类型（微信 / 豆包 / 自定义），仅保留这两项，保存即生效。手机按下时依次发送 `ime_voice_start`、`audio_start`，松开后等最后一片发送并播放完，再发送 `audio_end`、`ime_voice_end` 释放热键。
- **单持有者语音会话**：每次录音分配 `recording_id` 并记录所属连接，其他窗口断开不会打断录音；持有者意外断线会兜底释放按住的语音输入热键并清理音频资源。
- **末段与背压**：手机端串行读取并发送分片，`WebSocket.bufferedAmount` 过高时等待回落；待发送积压或等待超时会在界面明确提示，不静默丢片。
- **实时输出可靠性**：输入缓冲同时受延迟上限 `audio.buffer_max_seconds`（默认 2.0 秒）和字节上限 `audio.buffer_max_bytes`（默认 1 MiB）保护；溢出、解码失败或写入设备失败会立即结束本次会话并广播 `rt_output_error`，不再截断 WebM 压缩流。
- **调试落盘默认关闭**：只有看板手动点击「开启落盘」才写入 `recordings/`；下方「清空落盘」按钮可二次确认后清理音频文件。

### 无线键鼠

- 触控板相对移动与惯性、单击左键、双指轻点右键，灵敏度 0.2–3.0 可调并持久化。
- 右侧纵向滚轮条带惯性，支持细粒度滚轮量，不强制 120 的整数倍。
- 6 个默认快捷键（复制 / 粘贴 / 回车 / 退格 / 切换窗口 / Esc），可在 `web.shortcuts` 自定义，支持组合键与 F1–F12 / 方向键 / 符号键。
- 平台能力抽象隔离：Windows 用 `SendInput`，macOS 用 Quartz，Linux 用 X11 XTest。

### 电脑端看板

- Tkinter 原生界面支持深色 / 浅色主题，顶栏可互切并持久化；扁平化 Lucide 图标在电脑端和手机端保持同一视觉，二维码随左侧卡片自适应并自带静区。
- **中文 / 英文双语界面**：电脑端顶栏 `中` / `EN` 按钮即时切换并持久化到 `config.json`；手机端设置抽屉「语言」行可切换并写回电脑端，刷新、重连、电脑端切换以及录音中切换都会跟随且不中断音频、不重建连接；字典请求失败时自动回退中文兜底。
- 「路由 · 音频链路」内置声卡桥接卡片，只展示当前系统的桥接组件状态；未安装时给出官方下载地址与命令，已就绪时提供卸载入口。
- 「诊断日志」与「链路自检」拆成两个独立抽屉，点击标题栏向下展开且不改变上部面板尺寸；链路自检用 17 项三平台易错状态胶囊展示，只观测不阻断主流程。
- 系统托盘与单实例锁：第二次启动只唤起已有主界面；顶部按钮可隐藏到托盘，窗口关闭按钮固定为退出程序。

### 安全与局域网

- 自签 HTTPS 证书自动生成并绑定 TLS，为浏览器录音提供安全上下文。
- 6 位随机配对码首次启动生成并持久化，看板可一键更换；默认配对成功后立即轮换并关闭旧的已鉴权会话，旧码、旧二维码失效，同一时间只有一位端到端语音使用者。
- WebSocket 握手校验可信 `Host` 同源 `Origin`，伪造或跨站来源返回 `403`；`security.allowed_origins` 可精确放行额外来源。
- 配对鉴权限流：未鉴权连接 8 秒超时（`4008`）；单连接连续失败 5 次关闭（`4003`）；同 IP 60 秒内失败 20 次封禁 60 秒，期间握手返回 `429`。
- 状态接口分三层：`/api/status` 公开精简、`/api/local/status` 仅本机看板、`/api/debug` 仅本机深度排障；配对码与本机路径不会出现在公开接口中。

---

## 界面预览

**电脑端 · 浅色主题：顶栏一键切换日 / 夜并持久化。**

![电脑端看板-浅色主题](docs/images/dashboard-light.png)

**放大窗口：二维码随左侧卡片自适应，模块按整数像素绘制。**

![电脑端看板-放大窗口](docs/images/dashboard-qr-adaptive.png)

**诊断日志与链路自检：底部两个独立抽屉向下展开，不改变上部面板尺寸。**

![诊断日志与链路自检](docs/images/dashboard-diagnostics.png)

**手机端网页遥控器：深色 / 浅色双主题，扁平化图标与顶栏主题按钮随模式同步切换；系统处于夜间模式时也可手动切到日间。**

<p align="center">
  <img src="docs/images/mobile.png" alt="手机端网页遥控器-深色主题" width="330">
  &nbsp;&nbsp;
  <img src="docs/images/mobile-light.png" alt="手机端网页遥控器-浅色主题" width="330">
</p>
<p align="center"><sub>左：深色主题 ｜ 右：浅色主题</sub></p>

**英文界面：电脑端顶栏 `EN` 与手机端设置抽屉 `English` 即时切换，布局、字号与状态语义和中文保持一致。**

<p align="center">
  <img src="docs/images/dashboard-en.png" alt="电脑端看板-英文界面" width="760">
</p>
<p align="center">
  <img src="docs/images/mobile-en.png" alt="手机端网页遥控器-英文界面" width="250">
</p>

---

## 下载与安装

到 [GitHub Releases](https://github.com/btbj/Vobe/releases) 下载最新版本：

| 平台 | 产物 | 使用方式 |
| --- | --- | --- |
| Windows 10/11 x64 | `VOBE-windows-x64.zip` | 解压后双击 `VOBE.exe`，免安装单文件；首次 SmartScreen 选「更多信息 → 仍要运行」 |
| macOS Apple Silicon | `VOBE-macos-arm64.zip` | 解压得到 `VOBE.app`，首次右键打开；需在「系统设置 → 隐私与安全性 → 辅助功能」授权 |
| macOS Intel | `VOBE-macos-x64.zip` | 同上 |
| Linux x64 | `VOBE-linux-x64.tar.gz` | 解压后运行 `./VOBE/VOBE`，需要 X11 会话与 `libx11-6 libxtst6` |

- 发行包不内置 `config.json`；Windows / Linux 在可执行文件所在目录生成 `config.json`、`certs/`、`logs/` 与 `recordings/`，macOS 数据目录为 `~/Library/Application Support/VOBE/`。
- macOS / Linux 产物由 CI 构建，但键鼠注入、默认麦克风切换与实时输出尚未完成真机回归；遇到问题请附上看板自检与诊断日志反馈。
- 不想下载安装包，也可以直接从源码运行，见[开发与构建](#开发与构建)。

---

## 快速开始

### 1. 安装虚拟声卡桥接

| 平台 | 桥接组件 | 安装 |
| --- | --- | --- |
| Windows | VB-Cable | 下载并安装 [VB-Cable](https://vb-audio.com/Cable/)，看板「路由 · 音频链路」中的声卡桥接卡片应显示已就绪 |
| macOS | BlackHole 2ch | 安装 [BlackHole 2ch](https://existential.audio/blackhole/)；默认麦克风切换还需 `brew install switchaudio-osx` |
| Linux | PulseAudio null-sink | 创建 `vobe_sink`，命令见[跨平台与驱动](#跨平台与驱动) |

> 未安装驱动也能正常当触控板、滚轮和快捷键使用，只是语音无法进入虚拟声卡与输入法。看板声卡桥接卡片会给出对应系统的下载或命令引导。

### 2. 启动并扫码

1. 双击 `VOBE.exe`（或源码运行 `python -m src.dashboard`），看板左侧出现二维码、访问地址和 6 位配对码。
2. 手机与电脑连接**同一个 Wi-Fi**，用手机系统浏览器或 Chrome 扫描二维码；首次打开自签证书页面会提示不安全，选择「高级 → 继续访问」。
3. 页面顶部状态点变绿表示已连接。配对成功后看板会自动轮换配对码并刷新二维码，旧二维码随即失效；再次使用同一部手机时扫描最新二维码即可，或在手机端设置里输入看板当前显示的 6 位码重连。
4. 看板点击「更换配对码」可立即生成新码，已连接设备保持在线，新连接必须使用新码。

### 3. 配置语音输入

1. 电脑看板「本机通道 · 配置 → 语音输入热键」中设置交互模式和组合键，保存后热生效。
2. 输入法需要从虚拟声卡录音端采音：手动把系统默认麦克风设为 `CABLE Output`（macOS 为 `BlackHole 2ch`，Linux 为 `vobe_sink.monitor`），或在 `config.json` 中把 `audio.auto_switch_input` 改为 `true` 让 VOBE 在配对时自动切换、断开或退出时恢复。
3. 手机按住「按住说话」（toggle 模式为单击开始/结束）。说话时电平条跳动并显示已传分片数；松开后按钮短暂显示「正在收尾…」，表示正在发送最后一片并等待电脑播放完尾音，随后释放语音输入热键。

### 4. 看板速览

| 区域 | 作用 |
| --- | --- |
| 输入源 · 手机 | 自适应二维码、访问地址（复制/打开）、6 位配对码（一键更换）、当前网卡 IP 与上行电平 |
| 路由 · 音频链路 | 连接状态、最近键鼠指令、**输出设备**与**输入法麦克风**两条去向，以及当前系统声卡桥接状态与卸载入口 |
| 本机通道 · 配置 | 鼠标灵敏度、语音输入热键、音频本地落盘开关与清空落盘、默认麦克风自动切换 |
| 诊断日志 / 链路自检 | 底部两个独立抽屉，点击标题栏向下展开；自检 17 项三平台状态胶囊，悬停可看详情 |
| 顶栏与托盘 | 服务状态、平台、版本号、日 / 夜主题切换、中 / 英语言切换（`中` / `EN`）、「隐藏主界面」；托盘菜单根据显隐状态切换文案 |

---

## 跨平台与驱动

| 平台 | 键鼠注入 | 默认麦克风切换 | 声卡桥接 | 当前状态 |
| --- | --- | --- | --- | --- |
| Windows 10/11 | `SendInput`（ctypes） | COM `IPolicyConfig` | VB-Cable | **主力平台**，已打包并实机验证 |
| macOS | Quartz `CGEventPost` | `SwitchAudioSource` | BlackHole 2ch | 后端就绪，单测通过，待真机回归 |
| Linux | X11 XTest | `pactl` | PulseAudio null-sink `vobe_sink` | 后端就绪，单测通过，待真机回归 |

**Linux 创建虚拟麦克风：**

```bash
pactl load-module module-null-sink sink_name=vobe_sink \
  sink_properties=device.description=VOBE-Mic
pactl set-default-source vobe_sink.monitor
```

**平台注意事项：**

- macOS 需要辅助功能授权，授权后重启 VOBE；ad-hoc 签名首次启动需右键打开。macOS 下暂不启用系统托盘，顶部「隐藏主界面」会最小化到任务栏。
- Linux 原生 Wayland 不支持 X11 XTest 注入，请切换到 X11 会话；Wayland 下看板会明确提示。
- 平台专用音频设备关键字留空或省略时自动取当前平台默认值：Windows `CABLE Input` / `CABLE Output`、macOS `BlackHole 2ch`、Linux `vobe_sink`；只有显式填写非空值才会覆盖。

---

## 配置

VOBE 采用「平台默认配置 + 用户覆盖」：

- **源码运行**：工程根目录 `config.json`（已忽略，不提交）；`config.example.json` 提供常用字段示例。
- **打包运行**：Windows / Linux 为可执行文件同目录 `config.json`；macOS 为 `~/Library/Application Support/VOBE/config.json`。
- **只写覆盖项**：`save_config()` 只保存与平台默认值不同的字段；未写出的字段在启动时自动回退平台默认值。首次启动会自动生成并持久化 6 位随机配对码。

| 字段 | 默认值 | 说明 |
| --- | --- | --- |
| `host` / `port` | `0.0.0.0` / `8080` | HTTP、HTTPS 与 WebSocket 共用端口 |
| `theme` | `auto` | 界面主题：`auto` 跟随系统偏好，`dark` / `light` 为手动选择并持久化；双端均支持日/夜切换 |
| `locale` | `auto` | 界面语言：`zh-CN`（简体中文）/ `en-US`（英文）/ `auto` 跟随系统 UI 语言；`auto` 下仅系统语言为中文（`zh*`）时优先中文，其余语言回退英文，显式选择始终优先；手机端语言始终跟随电脑端，不单独持久化 |
| `security.https_enabled` | `true` | 启用自签 HTTPS；浏览器麦克风依赖安全上下文 |
| `security.cert_host` | `vobe.local` | 自签证书的 subject / SAN 主机名 |
| `security.allowed_origins` | `[]` | 额外精确放行的 Origin 列表；默认只允许同源 |
| `security.rotate_pair_code_after_pairing` | `true` | 配对成功后轮换配对码并关闭旧会话 |
| `audio.rt_output_enabled` | `true` | PyAV 解码后写入虚拟声卡实时输出 |
| `audio.save_enabled` / `save_path` | `false` / `recordings` | 调试落盘默认关闭；可在看板手动开启 |
| `audio.buffer_max_seconds` | `2.0` | 实时输出最大缓冲延迟（秒） |
| `audio.buffer_max_bytes` | `1048576` | 实时输出输入缓冲内存上限（字节） |
| `audio.rt_drain_timeout_seconds` | `5.0` | 收尾等待上限，实际按积压动态计算 |
| `audio.auto_switch_input` | `false` | 配对时切换默认麦克风到虚拟录音端，断开恢复 |
| `audio.output_device_keyword` / `input_device_keyword` | 平台默认 | 实时输出 / 默认麦克风切换的设备关键字 |
| `ime.voice_trigger` / `voice_mode` / `voice_hotkey` | `off` / `hold` / `""` | 语音输入热键：`voice_trigger` 仅作兼容标记（界面不再选择输入法类型，保存时写 `custom` / `off`）、交互模式与组合键 |
| `mouse.sensitivity` / `wheel_ratio` / `inertia` | `1.0` / `1.5` / `true` | 鼠标灵敏度、滚轮比例与惯性 |
| `web.shortcuts` | 6 个平台默认按键 | 手机端快捷按键表；Windows/Linux 用 Ctrl，macOS 用 Cmd |
| `discovery.enabled` | `false` | 可选 UDP 局域网发现 |

**状态接口：**

- `GET /api/status`：公开精简字段，供手机端与健康检查使用；`connected` 只统计已鉴权连接。
- `GET /api/local/status`：仅 localhost 可访问，增加配对码、音频去向、驱动状态、证书与 TLS 状态等本机看板字段。
- `GET /api/debug`：仅 localhost 可访问，包含配置路径、证书排障、连接列表与启动记录等深度诊断信息。

---

## 与同类方案的区别

2026 年 Vibe Coding 带火了一批语音输入设备与工具。VOBE 的定位不是「更强的听写」，而是「零新增硬件的局域网语音 + 遥控入口」：

| 方案 | 强项 | 代价或边界 |
| --- | --- | --- |
| 专用语音硬件（语音小键盘、无线麦联名款、桌面语音控制板等） | 拾音和盲操体验好，常配 AI 润色或 Agent 审批键 | 额外硬件成本；多数依赖配套软件或云端；通常不能控制鼠标 |
| 云端听写软件（Wispr Flow、Aqua Voice、Superwhisper 等） | 转写与上下文润色成熟，生态完善 | 订阅或买断费用；多数上传云端；不含触控板和键鼠控制 |
| 手机当麦软件（WO Mic、MicYou、AudioRelay 等） | 复用手机、方案成熟 | 多数需装手机 App，主要用于传音频，缺少一体化键鼠与语音输入热键联动 |
| 软件 KVM（Deskflow、KDE Connect 等） | 跨设备键盘鼠标共享成熟 | 不解决手机音频送入电脑输入法的问题 |

**VOBE 的优势**

1. **复用现有设备**：不买语音键盘、不付听写订阅；已有微信 / 豆包等输入法的用户识别成本为 0。
2. **手机端零安装**：浏览器扫码即用，临时设备也能接入。
3. **局域网闭环**：音频只在同一 Wi-Fi 内从手机送到电脑虚拟声卡，不经过云端，没有账号体系。
4. **语音与键鼠一体**：触控板、滚轮、快捷键、语音输入热键联动在同一个网页里完成。
5. **交付和排障友好**：Windows 单个便携 exe；看板内置驱动检测、卸载引导、三平台链路自检与可折叠诊断日志。

**边界与不适合谁**

- 自身不做语音识别、降噪、AI 润色或屏幕上下文，出字质量取决于电脑输入法与虚拟声卡配置。
- 首次使用需要安装虚拟声卡驱动；macOS 需要辅助功能授权，Linux 不支持原生 Wayland 注入。
- 手机需与电脑在同一局域网并保持页面亮屏在前台；锁屏或切后台可能中断录音。
- 音频链路比有线麦克风长，Wi-Fi 抖动会带来延迟或丢帧；不具备专用硬件的收音与盲操体验。
- 个人项目，Windows exe 未代码签名、macOS 为 ad-hoc 签名；macOS / Linux 尚待真机回归，也没有商业支持和合规认证。

<details>
<summary>同类产品公开资料</summary>

- 36 氪：[从 600 万创作者到 AI 办公桌：猛玛联名 WorkBuddy](https://36kr.com/p/3968554513150472)
- 经济观察网：[探路语音办公（AhaKey-X1）](http://www.eeo.com.cn/2026/0529/895471.shtml)
- 36 氪：[语音输入戒指 OASIS 走红，Vibe Coding 带火了一波 AI 硬件](https://36kr.com/p/3880964231707525)
- The Gadgeteer：[SecondBrain VoicePad replaces typing with five keys and your voice](https://the-gadgeteer.com/2026/11/24/secondbrain-voicepad/)
- SpeechBee：[Wispr Flow vs Aqua Voice (2026)](https://speechbee.app/compare/wispr-flow-vs-aqua-voice)
- [Deskflow 官网](https://deskflow.org/)

</details>

---

## 系统架构

```text
┌────────────────────────── 电脑端（Python） ──────────────────────────┐
│  Tkinter 看板（src/dashboard.py）                                    │
│    │ /api/local/status、/api/debug、配置热改                          │
│    ▼                                                                  │
│  aiohttp 服务（src/server.py）：HTTP + HTTPS + WebSocket 同端口        │
│    ├─ auth 配对鉴权 / Origin 与 Host 校验 / 失败限流                   │
│    ├─ 指令路由 → core/platform → 系统键鼠 / 语音输入热键               │
│    └─ 音频帧 → core/rt_output.py（PyAV 流式解码 → sounddevice）         │
│                      └→ 虚拟声卡播放端 → 输入法出字                     │
│  core/driver_check.py：VB-Cable / BlackHole / PulseAudio 检测与引导    │
└──────────────────────────────────────────────────────────────────────┘
                    ▲ HTTPS / WSS（自签证书，局域网）
┌────────────────────────── 手机端（浏览器） ──────────────────────────┐
│  static/index.html + style.css + app.js                              │
│  扫码鉴权 → 触控板 / 滚轮条 / 快捷键 / MediaRecorder 按住说话          │
└──────────────────────────────────────────────────────────────────────┘
```

---

## 项目结构

```text
vobe/
├── README.md                  # 英文主版本（GitHub 默认展示）
├── README.zh-CN.md            # 简体中文版本
├── app.py                     # PyInstaller 打包入口
├── release.ps1                # 三端发版脚本（语音口令「三端发版」）
├── build_exe.bat              # Windows 本地打包脚本
├── selftest.py                # 无头闭环自检
├── config.example.json        # 配置字段示例
├── VOBE.spec                  # 三平台共用的 PyInstaller 配置
├── docs/images/               # README 界面截图
├── design/                    # 设计系统、双端原型、Logo 与多语言计划/验收/结案文档
├── src/
│   ├── version.py             # 版本号单一来源（APP_VERSION）
│   ├── dashboard.py           # Tkinter 看板（扫码/监控/配置/日志/自检/托盘）
│   ├── server.py              # aiohttp 服务、TLS、指令路由与音频上行
│   ├── auth.py / config.py    # 配对鉴权、分层配置
│   ├── icons.py               # Lucide 图标解析与栅格化
│   ├── single_instance.py     # 单实例锁
│   └── core/
│       ├── audio_bridge.py    # 音频分片接收与落盘
│       ├── rt_output.py       # 增量解码与实时输出状态机
│       ├── driver_check.py    # 三平台驱动检测与卸载引导
│       ├── discovery.py       # 可选 UDP 发现
│       └── platform/          # Windows / macOS / Linux 平台抽象
├── static/                    # 手机端页面与交互
├── assets/                    # 应用图标与 Lucide 源文件
├── tests/                     # 17 个测试模块（199 项单测）
└── .github/workflows/         # build.yml 门禁 / release.yml 三端发版
```

---

## 开发与构建

需要 Python 3.10+（推荐带完整 Tcl/Tk 的解释器）。

```powershell
# Windows 源码启动（PowerShell）
python -m pip install -r requirements.txt
python -m src.dashboard        # 看板 + HTTP/WS 服务
# 或仅启动无界面服务：python -m src.main
```

```bash
# macOS / Linux
python3 -m pip install -r requirements.txt
python3 -m src.dashboard
```

Windows 也可以直接双击 `启动VOBE.bat`；若 `python -m pip install` 一闪而过或找错解释器，运行 `python install_deps.py`，或用环境变量 `VOBE_PYTHON` 指定解释器。

### 测试

```powershell
python tools/check_i18n.py                      # 多语言门禁：字典对齐 / 英文残留 / 兜底块 / 源码中文逻辑
python selftest.py                              # 本地无头自检
python -m unittest discover -s tests -q         # 全量单测（含 M0–M4 多语言测试）
```

- `tools/check_i18n.py` 在 CI 与发版工作流的 `test` job 中执行：校验中英字典键集合、占位符与复数规则，英文目录除语言自称外不得出现中文/全角标点，静态页面与脚本的 `I18N-FALLBACK` 块外不得残留中文，`src/` 业务字符串禁止硬编码中文（仅允许内置兜底与带原因的旧兼容白名单），逻辑耦合中文直接失败。
- `selftest.py` 会启动本地服务，验证三层状态接口、语言字典接口（`zh-CN` / `en-US` 与未知语言 404）、跨站 Origin 拒绝、错误/正确配对码、配置查询、语音热键标签写入与音频落盘。
- 单测覆盖平台与配置分层、驱动检测、实时输出回归与可靠性、WebSocket 安全限流、多连接录音归属、状态接口拆分、配对码轮换、托盘/单例、音频落盘、README 发版信息块，以及多语言基础设施、服务端日志/消息代码化、桌面端字体/紧凑布局、手机端 H5 字典与语言同步、英文审校与门禁脚本。
- 单测可在 Windows / macOS / Linux 收集执行：平台专属后端在对应用例内延迟导入并按 `sys.platform` 跳过（Windows 权限后端仅 Windows 执行）；涉及本地化文案的断言显式固定 locale 并优先校验结构化 `message_code`；设计系统与原型文档随仓库放在 `design/`，CI Checkout 可直接读取并运行 M4 文档同步检查。CI 的 test job 在完整 discover 后还会逐个测试文件独立运行，避免顺序依赖或全局 locale 污染掩盖问题。

### 本地打包

```powershell
python -m pip install -r requirements.txt pyinstaller
python -m PyInstaller VOBE.spec --noconfirm --clean
```

也可以双击 `build_exe.bat`（固定使用本机带完整 Tcl/Tk 与依赖的解释器）。产物位于 `dist/VOBE.exe`；打包前请先关闭正在运行或驻留托盘的 `VOBE.exe`，否则会因文件占用失败。

### 三端发版（CI/CD）

- 对助手说「三端发版」由 `release.ps1` 执行方案 A：默认补丁号 +1 正式发布，也可指定版本、预发版或只做检查。
- 推送版本提交与 tag 后脚本立即返回 GitHub Actions 与 Release 链接，默认不在对话里等待构建；需要终端等待时加 `-Watch`。
- `.github/workflows/release.yml` 依次执行 `prepare → test → build → release → summary`，一次产出 Windows x64、Linux x64、macOS arm64、macOS x64 四个产物，并发布到 [GitHub Releases](https://github.com/btbj/Vobe/releases)。
- 安装包附件只发布在 GitHub Release，不同步到码云（避免附件上传拖慢发版）；代码与 tag 仍同步到码云镜像。
- CI 与发版工作流均使用 Node.js 24 运行时的 Actions 版本，避免 Node.js 20 弃用警告。
- 发版时由 `tools/update_readme_release.py` 同步更新 `README.md` 与 `README.zh-CN.md` 顶部的当前版本、发布日期与 Release 链接，版本提交会同时包含 `src/version.py` 与两个 README；GitHub 发版流水线的回写步骤也会执行同样更新。
- 版本号单一来源为 `src/version.py` 的 `APP_VERSION`，由 `tools/set_version.py <x.y.z>` 改写。

---

## 故障排查

**扫码后页面打不开或提示连接不安全？**  
确认手机与电脑在同一网段，并允许 Windows 防火墙放行 `8080` 端口；HTTPS 是浏览器麦克风的前提，自签证书警告需选择「高级 → 继续访问」。优先使用手机系统浏览器或 Chrome，微信内置浏览器可能白屏，鸿蒙浏览器对自签证书的握手兼容性也可能不同。

**看板显示驱动未就绪 / 输入法不出字？**  
先在看板「路由 · 音频链路」的声卡桥接卡片安装对应组件，再检查同一张卡片上方的两条去向：**输出设备**应是 `CABLE Input`（或 `BlackHole 2ch` / `vobe_sink`），**输入法麦克风**应是 `CABLE Output`（或对应录音端）。`audio.auto_switch_input` 默认关闭，按需设为 `true` 或手动切换系统默认输入设备。

**手机已配对，旧二维码为什么失效了？**  
默认开启 `security.rotate_pair_code_after_pairing`：配对成功后服务端立即轮换配对码并关闭旧的已鉴权会话，防止多人同时占用语音链路。重新扫描看板上的新二维码，或点击「更换配对码」后输入新码重连。

**录音中断 / 语音会话没有结束？**  
手机锁屏或切到后台可能中断录音；保持页面亮屏在前台。异常断线时服务端会兜底释放语音热键并清理音频资源，状态通过 WebSocket 与 `/api/status` 双向校准，不会残留“录音中”。如果实时输出报错，链路自检会展示 `state`、`error_code` 与缓冲水位。

**音频会保存到本地吗？**  
默认不会，`audio.save_enabled` 为 `false`。仅在调试时点击看板「开启落盘」，音频写入 `recordings/`；排查完点击关闭，必要时用「清空落盘」清理。

**Windows 提示未知发布者 / macOS 无法验证开发者？**  
Windows exe 未做代码签名，选「更多信息 → 仍要运行」；macOS 为 ad-hoc 签名，右键 `VOBE.app` 选择「打开」，并在辅助功能里授权。

**Linux 键鼠没有反应？**  
确认当前是 X11 会话（原生 Wayland 不支持 XTest 注入），并安装 `libx11-6 libxtst6`。语音还需要 PulseAudio 的 `vobe_sink` null-sink。

---

## 已知限制与路线图

- macOS / Linux 后端、单测和 CI 产物已就绪，但尚未完成真机回归。
- Windows exe 未代码签名；macOS 仅 ad-hoc 签名，未做 Developer ID 公证。
- 自签 HTTPS 证书在不同手机浏览器 / WebView 上存在兼容性差异。
- macOS 暂不启用系统托盘；手机网页需保持前台亮屏；锁屏或切后台可能中断录音。
- 不支持锁屏、UAC、系统安全弹窗或登录界面内的模拟输入。
- 明确不做云端中继、异地控制、账号与多用户权限、浏览器 PTP 增强输入。
- 后续可选：Windows 代码签名、macOS 公证、macOS/Linux 真机回归、音频降噪/增益、更多语音输入热键组合适配与交互优化。

---

## 开源许可与致谢

- 本项目采用 **MIT License**，详见 [`LICENSE`](LICENSE)，Copyright (c) 2027 btbj。
- 图标来自 [Lucide](https://lucide.dev/)（ISC License）；主要依赖包括 aiohttp、qrcode、Pillow、cryptography、PyAV、sounddevice、numpy、pystray、python-xlib、pyobjc 与 PyInstaller，各自遵循原始许可。
- README 的信息架构参考了几位个人开发者维护的高星开源项目：[Uptime Kuma](https://github.com/louislam/uptime-kuma)、[Sniffnet](https://github.com/GyulyVGC/sniffnet)、[Lazygit](https://github.com/jesseduffield/lazygit)、[Yazi](https://github.com/sxyazi/yazi)——先给一句话结论和界面截图，再给按平台下载与快速开始，把配置、排障和开发细节留到后面的章节。
- 电脑端截图来自本项目 Windows 11 实际运行画面；手机端截图来自实际页面在 390×844 移动视口下的渲染结果。
