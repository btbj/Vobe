# VOBE

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

> **用手机当电脑的无线麦克风和无线键鼠**：电脑端一个 Python 程序同时起 HTTP + WebSocket 服务，手机扫码打开网页即可在电脑上「按住说话 + 触控板 + 滚轮 + 快捷键」，语音识别交给电脑上已有的输入法完成。

支持 **Windows 10/11**（主力，已打包单文件 exe，v1.4.0），macOS / Linux 后端代码已就绪（待真机验证）。不装手机 App、不依赖云端、数据只在局域网内流转。

![VOBE 电脑看板](docs/images/dashboard.png)

<p align="center"><sub>电脑端看板（Tkinter 原生绘制，深色极简 UI，Lucide 图标）</sub></p>

---

## 目录

- [1. 它解决什么问题](#1-它解决什么问题)
- [2. 界面预览](#2-界面预览)
- [3. 功能特性](#3-功能特性)
- [4. 与 Vibe Coding 语音输入设备的对比](#4-与-vibe-coding-语音输入设备的对比)
- [5. 系统架构](#5-系统架构)
- [6. 目录结构](#6-目录结构)
- [7. 快速开始](#7-快速开始)
- [8. 操作指引](#8-操作指引)
- [9. 配置说明](#9-配置说明)
- [10. 跨平台运行与驱动](#10-跨平台运行与驱动)
- [11. 打包为 exe](#11-打包为-exe)
- [12. 测试与自检](#12-测试与自检)
- [13. 三端发版（CI/CD）](#13-三端发版cicd)
- [14. 已知限制与路线图](#14-已知限制与路线图)
- [15. 开源许可与致谢](#15-开源许可与致谢)
- [16. 参考资料](#16-参考资料)

---

## 1. 它解决什么问题

「Vibe Coding」让开发者越来越多地用**说话**代替打字：对着 AI 描述需求，让 AI 写代码。但落到桌面环境，常见的痛点是：

- 电脑麦克风离得远、收音差；单独买一支「语音键盘 / 语音控制器」要额外花钱；
- 云端语音转写软件（Wispr Flow、Aqua Voice 等）按月订阅，音频要上传到第三方；
- 有些临时场景（开会、演示、沙发上远程操作电脑）既想用手机当麦克风，又想在电脑上点几下、滚一下、切个窗口。

**VOBE 的做法**：把手机变成电脑的「无线麦克风 + 无线触控板/滚轮/快捷键」。

1. 电脑上双击 `VOBE.exe`，打开原生看板，自动生成访问二维码；
2. 手机和电脑连同一个 Wi‑Fi，扫码即可打开网页遥控器（无需安装 App）；
3. 手机按住「按住说话」，浏览器采集麦克风音频流，通过 WebSocket 实时传到电脑，经虚拟声卡（Windows: VB-Cable）输出，电脑上的输入法「听」到后直接出字；
4. 同一个网页里还能滑触控板、拖滚轮条、点快捷键，远程操控电脑鼠标与键盘。

**VOBE 不做语音识别**——识别由你电脑上已经装好的输入法（微信输入法、豆包输入法等）完成，所以没有按字计费、也不上传音频到 VOBE 的服务器。

---

## 2. 界面预览

**电脑端看板（默认窗口）**：左侧扫码入口（二维码随窗口自适应）、访问地址、6 位配对码（支持一键更换）；右侧实时链路监控（含输出设备与输入法麦克风去向）、本地驱动状态、快捷配置。

![电脑端看板](docs/images/dashboard.png)

**电脑端看板（放大窗口）**：二维码自动放大到约 300 px，模块按整数像素绘制，远距离扫码更轻松。

![电脑端看板-放大窗口](docs/images/dashboard-qr-adaptive.png)

**诊断日志与链路自检**：底部诊断日志可折叠/展开；展开后是覆盖 17 项易错状态的「链路自检」胶囊栏（按 Win / macOS / Linux 标记适用范围，悬停可看详情），用于三平台排障。

![诊断日志与链路自检](docs/images/dashboard-diagnostics.png)

**手机端网页遥控器**（Chrome / 系统浏览器，深色配色，图标在暗色模式下保持浅色描边）：

<p align="center"><img src="docs/images/mobile.png" alt="手机端网页遥控器" width="360"></p>

---

## 3. 功能特性

### 无线麦克风（语音上行）

- 手机浏览器 `MediaRecorder` 采集 **WebM/Opus** 分片，经 WebSocket 二进制帧流式上传；
- 电脑端 **实时解码 → 写入虚拟声卡播放端**（PyAV 解码 + sounddevice，Windows 默认 `CABLE Input`），输入法即可直接取音出字；
- 配对成功自动把系统默认麦克风切到虚拟麦克风录音端（`CABLE Output`），断开或退出自动恢复（`audio.auto_switch_input`）；
- 音频本地落盘默认关闭，仅调试时可在看板「快捷配置」点击「开启落盘」手动开启（热生效并写回配置）；下方「清空落盘」按钮可在确认后清空 `recordings/` 中的音频文件（保留正在写入的当前文件，不影响其他类型文件与目录）；手机端有实时电平条与分片/字节统计；
- **单持有者语音会话**：服务端为每次录音分配 `recording_id` 并记录所属连接，只有持有者能结束录音；其他窗口断开不会打断正在录音的手机，持有者意外断线时才会释放按住的输入法热键并停止录音/实时输出；新扫码配对会接管并关闭旧的已鉴权会话，旧连接的延迟清理不会影响新录音；音频上行状态通过 WebSocket 广播与 `/api/status` 双向校准，手机端与看板都不会残留“录音中”；
- **末段音频收尾**：手机端按会话串行读取并发送 `MediaRecorder` 分片（上一片 `arrayBuffer()` 与 `ws.send()` 完成后才处理下一片），等最后一次 `dataavailable` 随 `onstop` 到达且发送链清空后，才依次发送 `audio_end` 与 `ime_voice_end`；服务端收到结束标记或持有者异常断线时，先等待实时输出把缓冲尾音解码播放完，再释放按住的输入法语音热键。收尾等待时间不再固定 1.5s，而是按当前缓冲积压动态计算 `max(1.5s, 积压秒数 + 1.0s)` 并受 `audio.rt_drain_timeout_seconds` 上限约束，`audio_ended` 会携带 `output_result`（`finished` / `timeout` / `error` / `idle`）；
- **实时输出缓冲可靠性**：输入缓冲按“缓冲延迟 `audio.buffer_max_seconds` + 字节硬上限 `audio.buffer_max_bytes`”双重保护，超限时不再截断 WebM 压缩流，而是将本次会话置为错误态并广播 `rt_output_error`，服务端立即结束录音、释放热键并通知手机端；解码失败或写入设备失败同样立即进入错误态并上报，旧会话的迟到回调通过 `session_id` 隔离；实时输出的 `start` / `stop` / `finish` 在线程池中串行执行，不阻塞 asyncio 事件循环；
- **手机端发送背压**：音频分片串行发送前检查 `WebSocket.bufferedAmount`，超过阈值时等待回落；待发送分片超过积压上限或发送等待超时会明确结束本次收音并提示用户，不会静默丢弃分片；收尾等待整条发送链也有超时兜底，避免界面长期停在「正在收尾…」。

### 无线键鼠

- 触控板相对移动（灵敏度滑块 0.2–3.0，写回 `config.json` 持久化）、单击左键、双指轻点右键；
- 右侧纵向滚轮条（带惯性势能，滚轮灵敏度 0.5–4.0），支持细粒度滚轮量，不强制 120 整数倍；
- 快捷按键网格（复制 / 粘贴 / 回车 / 退格 / 切换窗口 / Esc，可在 `config.json` 的 `web.shortcuts` 自定义）；
- 单键与组合键（`ctrl+c`、`alt+tab` 等）通过平台抽象层注入系统输入流。

### 语音输入法热键联动

- 电脑看板「快捷配置 → 语音输入法热键」可点击弹窗热改：触发类型（不启用 / 微信输入法 / 豆包输入法 / 自定义）、交互模式（按住说话 / 单击切换）、组合键（可按键采集）；
- 手机按住/单击「按住说话」时同步下发 `ime_voice_start` → `audio_start` … 分片按序发送完毕 → `audio_end` → `ime_voice_end`，电脑端自动按住/松开输入法语音热键；松开后按钮短暂显示「正在收尾…」，确保最后一片发完并播放完才释放热键；断线或异常退出有兜底释放，避免按键卡住。

### 电脑端看板（Tkinter 原生）

- 深色极简 UI，全部图标来自 **Lucide** 开源图标库（ISC），PC 端用 Pillow 栅格化、手机端用同文档内联 SVG sprite，跨平台显示统一；
- 二维码随左侧卡片剩余空间自适应（整数像素模块、自带 2 模块静区）；
- 「本地驱动 · 声卡桥接」卡片：只检测当前系统的声卡桥接组件（Windows VB-Cable / macOS BlackHole 2ch / Linux PulseAudio null-sink），显示已就绪 / 部分匹配 / 未安装 / 平台不支持；未安装时提供官方下载页与命令复制，已就绪时提供卸载入口；
- 可折叠诊断日志 + 「链路自检」状态栏，为三平台调试提供 17 项易错状态一览；
- 系统托盘（顶部「隐藏主界面」收起窗口、服务不中断；托盘右键菜单按当前显隐状态动态显示「隐藏主界面 / 显示主界面」；窗口关闭按钮固定为退出程序）、单实例锁（第二次启动只唤起首屏）、窗口/任务栏/exe 图标统一。

### 安全与网络

- 仅局域网直连，**不做云端中继、不做异地控制**；
- 6 位随机配对码鉴权（首次启动生成并持久化，支持看板一键更换），鉴权通过前拒绝一切指令与音频；扫码二维码携带一次性 `?code=<6位码>`，成功配对后服务端立即轮换配对码并关闭旧的已鉴权会话，旧码与旧二维码随即失效（`security.rotate_pair_code_after_pairing`，默认开启）；公开的 `/api/status` 不返回 `pair_code`，配对码与本机诊断信息只在本机可访问的 `/api/local/status` 返回，远程手机页面无法读取当前配对码；`/api/debug` 仅限本机访问；
- 自动生成自签 HTTPS 证书并绑定 TLS（浏览器麦克风需要安全上下文），状态接口与自检可查 TLS 状态；
- WebSocket 握手来源校验：请求 `Host` 必须属于可信主机（`localhost`、`127.0.0.1`、`::1`、`security.cert_host`、本机局域网 IP、本机主机名，以及 `security.allowed_origins` 中的主机），防止 DNS 重绑定；浏览器携带的 `Origin` 必须与当前服务同源，或精确命中 `security.allowed_origins`；`Origin: null`、伪造/跨站来源直接返回 `403`。不携带 `Origin` 的脚本/自检客户端允许握手，但仍必须通过配对码鉴权；
- 配对鉴权防爆破：未鉴权连接超过 8 秒未完成配对自动关闭（关闭码 `4008`）；同一连接连续失败 5 次关闭连接（关闭码 `4003`）；同一 IP 在 60 秒窗口内累计失败 20 次后封禁 60 秒，期间 WebSocket 握手返回 `429`；认证成功后清空该连接与来源的失败计数；
- 可选 UDP 局域网发现（默认关闭）。

---

## 4. 与 Vibe Coding 语音输入设备的对比

2026 年 Vibe Coding 带火了一批「对着电脑说话」的输入硬件和软件：有去掉字母键的语音小键盘（如 AhaKey‑X1，4 个按键 + 拨杆 + 麦克风接口，269 元起）、与 AI 助手联动的无线麦克风（猛玛 LARK A2 × 腾讯 WorkBuddy 联名款，单击唤醒 / 长按删除 / 双击发送）、桌面语音控制板（Genspark SecondBrain VoicePad，5 键双麦，零售 169 美元）、内置双麦与音箱的机械键盘（Angry Miao CYBERBOARD AI），甚至语音输入戒指（OASIS Ring、PILO）；软件侧则有 Wispr Flow（约 $15/月，云端转写）、Aqua Voice（约 $10–12/月，云端）、Superwhisper（$8.49/月或 $249.99 买断，可本地 Whisper）等成熟听写产品；此外还有把手机当虚拟麦克风的 WO Mic、AudioRelay、MicYou（含扫码 Web 模式），以及共享键鼠的 Deskflow、KDE Connect 等。

VOBE 与它们的关系和差异如下（信息来自 2026 年公开报道与产品页，价格与功能可能变动，仅作客观对照）：

| 维度 | VOBE | 专用语音硬件（AhaKey‑X1 / VoicePad / LARK A2 等） | 云端听写软件（Wispr Flow / Aqua Voice 等） | 手机当麦软件（WO Mic / MicYou 等） | 软件 KVM（Deskflow 等） |
| --- | --- | --- | --- | --- | --- |
| 额外硬件成本 | **无**，复用手机与现有电脑/输入法 | 约 ¥269 起 / $119–169 | 约 $10–15/月订阅，或买断 | 免费或低价订阅 | 免费 |
| 手机端安装 | **不需要**，浏览器扫码即用 | 需买设备、配对 | 需装 App（支持 Mac/Windows/手机） | 通常需装手机 App（MicYou 有 Web 模式） | 需装客户端（多为电脑间） |
| 语音识别 | 不做识别，交给本机输入法（微信/豆包等） | 依赖配套软件/服务 | **自带云端大模型转写**，带上下文与润色 | 只传音频，识别交给电脑软件 | 无 |
| 音频去向 / 隐私 | 只在局域网内，不上传云端 | 多为云端联动 | 云端为主（Superwhisper 等可本地） | 局域网/USB | 局域网（TLS） |
| 在线依赖 | 局域网内完全离线可用（识别看输入法） | 多数需联网 | 基本需联网 | 局域网/USB，离线可用 | 离线可用 |
| 键鼠远程控制 | **有**（触控板、滚轮、快捷键、组合键） | 部分有确认键/拨杆，不控鼠标 | 无 | 无 | 有（多电脑间共享键鼠） |
| 语音输入法热键联动 | **有**（按住/单击、多种输入法热键热改） | 硬件按键触发 | 软件自带热键 | 无 | 无 |
| 高级拾音与 AI 能力 | 无降噪/AI 润色/屏幕上下文 | 专业麦克风收音、AI 润色、Agent 审批 | 强（上下文纠错、格式化、Command Mode 等） | 部分有降噪、EQ、耳返 | 无 |
| 成熟度与生态 | 自研开源小工具，v1.4.0 | 商业产品，有品牌与售后 | 商业成熟产品，SOC 2 等认证 | 较成熟 | 成熟开源项目 |
| 跨平台 | Windows 已打包；macOS/Linux 代码就绪待真机验证 | 多为 Win/Mac | Win/Mac/手机 | Win/Mac/Linux | Win/Mac/Linux/Wayland |

### 4.1 VOBE 的优势

1. **零新增硬件、零订阅**：手机就是麦克风、触控板和滚轮，不买专门语音键盘也不付月费；对已有输入法的用户，「语音识别」这块成本为零。
2. **手机端零安装**：浏览器扫码即用，不挑鸿蒙/Android/iOS，访客或临时设备也能用。
3. **隐私可控、局域网离线**：音频只在同一 Wi‑Fi 内从手机传到电脑的虚拟声卡，不经过任何云端；没有 VOBE 账号体系，也没有按字数计费。
4. **语音 + 键鼠一体化**：市面语音硬件大多只解决「说」，VOBE 同时解决「说」和「点/滚/切窗口」；配合语音输入法热键联动，按住手机就能触发电脑上的输入法语音模式。
5. **轻量单文件交付**：Windows 是约 71 MB 的单文件 `VOBE.exe`，免安装；看板自带驱动检测、下载/卸载引导与三平台链路自检，排障成本低。
6. **工程可维护性**：平台能力抽象隔离（Windows SendInput+COM / macOS Quartz+SwitchAudioSource / Linux XTest+pactl），已有单元测试、无头自检、CI 三端发版口令「三端发版」。

### 4.2 VOBE 的劣势与边界

1. **自身不做语音识别**：出字效果取决于电脑上的输入法质量、热键是否兼容以及虚拟声卡是否被输入法正确采集；没有 Wispr Flow / Aqua Voice 那种上下文纠错、自动排版、Command Mode 等 AI 增强。
2. **首次配置有门槛**：需要安装虚拟声卡桥接驱动（Windows VB‑Cable / macOS BlackHole / Linux null‑sink），部分场景还需手动授权辅助功能（macOS）或切换 X11 会话（Linux）；对不想折腾驱动的普通用户不如插上就用的专用硬件省心。
3. **依赖同一局域网与手机前台**：手机和电脑要在同一网段；自签 HTTPS 证书在鸿蒙浏览器 / 微信内置浏览器上存在兼容性差异；手机网页需要保持亮屏在前台，锁屏或切后台可能中断录音，也做不到专用硬件那种单键盲操。
4. **音频链路环节多、实时性受环境影响**：浏览器编码 → WebSocket → 解码 → 虚拟声卡 → 输入法，链路比有线麦克风长；Wi‑Fi 抖动会带来延迟或丢帧，也没有专业硬件麦克风的收音与降噪能力。
5. **缺少 AI Agent 交互硬件能力**：不具备 VoicePad、CYBERBOARD AI、语音戒指等产品的 Agent 审批键、屏幕状态、专属 AI 快捷键等功能。
6. **成熟度与信任度有差距**：这是个人/小团队项目，没有商业产品的品牌、客服、企业合规认证；macOS / Linux 后端仅通过单元测试与 mock 验证，尚未真机回归；Windows exe 未做代码签名，首次运行会有 SmartScreen 提示。
7. **范围克制**：明确不做云端中继、异地控制、账号与多用户权限，也不支持锁屏、UAC、系统安全弹窗内的模拟输入。

**适合谁**：Windows 为主、已经用着输入法语音（微信/豆包）的开发者或办公用户；想低成本把手机变成电脑无线麦克风 + 遥控器；对数据不出局域网有要求；愿意按引导装一个虚拟声卡驱动的人。

**不适合谁**：希望开箱即用、不装任何驱动；需要离线本地大模型转写与 AI 润色；需要 Agent 审批/屏幕状态等专用硬件功能；企业采购要求商业支持与合规认证。

---

## 5. 系统架构

```text
┌──────────────────────────── 电脑端（Python） ────────────────────────────┐
│  VOBE.exe / python -m src.dashboard                                      │
│                                                                          │
│  ┌───────────────┐   status 轮询 / 配置热改 / 二维码   ┌───────────────┐  │
│  │ Tkinter 看板   │ ◀──────────────────────────────▶ │  aiohttp 服务  │  │
│  │ 扫码/监控/配置  │                                  │  HTTP + WS 同端口│  │
│  │ 诊断日志/自检   │                                  └───────┬───────┘  │
│  └───────────────┘                                          │          │
│                                                              ▼          │
│  平台抽象层 core/platform/   ◀── 指令路由 ──  auth 配对鉴权 / config 合并  │
│   Windows: SendInput + COM     macOS: Quartz + SwitchAudioSource         │
│   Linux: X11 XTest + pactl                                               │
│                                                                          │
│  音频链：WS 二进制帧 → AudioRecorder 落盘 / rt_output(PyAV→sounddevice) ─▶ CABLE Input │
│  驱动检测：core/driver_check.py（VB-Cable / BlackHole / PulseAudio）       │
└──────────────────────────────────────────────────────────────────────────┘
                               ▲ HTTPS / WSS（自签证书，局域网）
                               │
┌──────────────────────────── 手机端（浏览器） ────────────────────────────┐
│  static/index.html + style.css + app.js                                  │
│  扫码打开 → 配对码鉴权 → 触控板 / 滚轮条 / 快捷键 / 按住说话（MediaRecorder）│
│  设置抽屉：灵敏度、滚轮灵敏度、默认麦克风、虚拟声卡输出、权限、重连         │
└──────────────────────────────────────────────────────────────────────────┘
```

---

## 6. 目录结构

```text
vobe/
├── app.py                     # PyInstaller 打包入口（启动看板）
├── release.ps1                # 三端发版一键脚本（语音口令「三端发版」执行入口）
├── build_exe.bat              # Windows 本地打包脚本
├── 启动VOBE.bat                # Windows 源码快捷启动脚本
├── install_deps.py            # 依赖安装辅助
├── selftest.py                # 本地闭环自检（鉴权/状态/指令/音频落盘）
├── config.example.json        # 配置示例模板（平台专用设备留空，运行时按平台自动选择）
├── config.json                # 运行时本地配置（已忽略，不随仓库/安装包分发）
├── requirements.txt
├── VOBE.spec                  # PyInstaller 配置（三平台共用）
├── docs/images/               # README 界面截图
├── src/
│   ├── version.py             # 版本号单一来源（APP_VERSION）
│   ├── main.py                # 命令行启动入口（仅服务）
│   ├── dashboard.py           # Tkinter 原生看板（扫码/监控/配置/日志/自检/托盘）
│   ├── server.py              # aiohttp HTTP + WebSocket 服务、TLS、指令路由
│   ├── auth.py                # 配对鉴权
│   ├── config.py              # 配置加载、默认值合并、运行期写回
│   ├── icons.py / icons_data.py # Lucide 图标解析与 Pillow 栅格化
│   ├── single_instance.py     # 单实例锁（Windows 互斥体 / POSIX flock）
│   ├── core/
│   │   ├── audio_bridge.py    # 音频分片接收与落盘
│   │   ├── rt_output.py       # WebM/Opus 增量解码 → 虚拟声卡实时输出
│   │   ├── driver_check.py    # 声卡桥接驱动检测、状态与卸载引导
│   │   ├── discovery.py       # 可选 UDP 局域网发现
│   │   └── platform/          # base / factory / windows / windows_audio / macos / linux / unsupported
├── static/
│   ├── index.html             # 手机端页面（内联 Lucide SVG sprite）
│   ├── style.css / app.js     # 手机端样式与交互
│   └── logo.svg               # 手机端 favicon（与桌面图标同一视觉）
├── assets/                    # logo.png / logo.ico / lucide 原始 SVG 与 LICENSE
├── tools/                     # fetch_lucide.py / export_icons_svg.py / make_icon.py / set_version.py
├── tests/                     # 8 个测试模块（共 60 项）
├── .github/workflows/         # build.yml（CI 门禁）/ release.yml（三端发布）
├── recordings/                # 上传音频保存目录
└── logs/
```

---

## 7. 快速开始

### 7.1 直接运行 Windows 版（推荐）

1. 到 [GitHub Releases](https://github.com/btbj/Vobe/releases) 下载最新 `VOBE-windows-x64.zip` 并解压（或使用仓库 `dist/VOBE.exe`）；
2. 双击 `VOBE.exe`（首次 SmartScreen 选「更多信息 → 仍要运行」）；
3. 看板弹出后，按第 8 节「操作指引」扫码使用。

> 便携运行：Windows / Linux 会在 exe 所在目录生成 `logs/`、`recordings/`、`certs/` 与本地 `config.json`（只记录用户覆盖过的字段），整个目录可拷贝迁移；macOS 打包应用的运行时数据位于 `~/Library/Application Support/VOBE/`。发行包不再内置 `config.json`，首次启动自动按当前平台生成。

### 7.2 源码启动（Windows）

双击 `启动VOBE.bat`：自动检查 Python 与依赖，必要时安装，然后启动看板并打开本机页面。

或手动在 PowerShell 中执行：

```powershell
cd C:\Dev\Vobe\vobe
python -m pip install -r requirements.txt
python -m src.dashboard        # 启动看板（含 HTTP/WS 服务）
# 或仅启动无界面服务：python -m src.main
```

如果 `python -m pip install` 一闪而过或找错解释器，先运行 `python install_deps.py`，或通过环境变量 `VOBE_PYTHON` 指定带完整 Tcl/Tk 的 Python。

### 7.3 源码启动（macOS / Linux）

```bash
cd vobe
python3 -m pip install -r requirements.txt
python3 -m src.dashboard
```

macOS 需在「系统设置 → 隐私与安全性 → 辅助功能」授权终端或 VOBE.app；Linux 目前使用 X11 XTest（原生 Wayland 会话需改用 X11）。驱动与平台细节见第 10 节。

---

## 8. 操作指引

### 8.1 连接：扫码 → 配对

1. 手机与电脑连接**同一个 Wi‑Fi**；
2. 打开电脑看板，用手机相机/浏览器扫描左侧二维码（二维码内容为 `https://<电脑局域网IP>:8080/?code=<当前6位配对码>`）；
3. 首次打开自签证书页面时，浏览器会提示「连接不安全」，选择「高级 → 继续访问」即可（HTTPS 是浏览器允许网页使用麦克风的前提）；
4. 网页顶部状态点变绿即表示 WebSocket 已连接；配对码首次启动随机生成并显示在看板，手机页会自动带入；配对成功后电脑端会立即轮换新的 6 位码并刷新看板二维码，手机地址栏中的一次性 `code` 也会自动移除，旧码与旧二维码失效；
5. 如需再次连接同一部手机，重新扫描看板上的最新二维码即可；也可以在看板点击「更换配对码」后，在右上角「设置齿轮 → 配对码」中输入看板当前显示的 6 位码并重连（新码即时生效，已连接设备保持，新连接需使用新码）。新扫码配对成功后，旧的已鉴权连接会被自动关闭，保证同一时间只有一位端到端语音使用者。

> 手机端 Chrome 暗色模式下图标显示为浅色描边，是刻意适配的 `color-scheme: dark`，不会变成黑色。

### 8.2 触控板与滚轮

- **触控板**：单指滑动移动鼠标（带惯性）；轻点左键；双指轻点右键；
- **右侧滚轮条**：上下拖动，松手带惯性衰减；「设置 → 滚轮灵敏度」可调；
- **灵敏度**：设置抽屉中拖动「鼠标灵敏度」滑块（0.2–3.0），松手即写回 `config.json` 并热生效。

### 8.3 快捷键

页面下方快捷键网格默认：复制 `ctrl+c`、粘贴 `ctrl+v`、回车 `enter`、退格 `backspace`、切换窗口 `alt+tab`、Esc `escape`。需要自定义时编辑 `config.json`：

```json
"web": {
  "shortcuts": [
    { "label": "复制", "code": "ctrl+c" },
    { "label": "粘贴", "code": "ctrl+v" }
  ]
}
```

支持 `ctrl / alt / shift / win(cmd) / right+` 修饰与方向键、F1–F12、符号键等。

### 8.4 语音输入（核心玩法）

**推荐配置（Windows）**：

1. 安装虚拟声卡 [VB‑Cable](https://vb-audio.com/Cable/)（看板「本地驱动」卡片会显示是否已就绪，未安装时有「前往下载」按钮）；
2. 电脑看板「快捷配置 → 语音输入法热键」点击卡片，选择输入法类型（微信输入法 / 豆包输入法 / 自定义）、交互模式（按住说话 / 单击切换）与组合键并保存（热生效）；
3. 把电脑默认麦克风设为虚拟声卡的录音端（`CABLE Output`）。开启 `audio.auto_switch_input: true` 后，手机配对成功会自动切换，断开/退出自动恢复；
4. 手机上点**「按住说话」**（toggle 模式为单击开始/结束）：手机麦克风 → 网页 WebM/Opus 分片 → WebSocket → 电脑虚拟声卡 → 输入法出字；
5. 说话时页面电平条会实时跳动，下方显示「已传 N 分片」与语音热键标签；松开后浏览器会先完成最后一片分片发送并等待电脑端尾音播放完，再释放语音热键，因此按钮会短暂显示「正在收尾…」，这属于正常现象。

> 如果只想把手机录音存到电脑而不走实时声卡，可把 `audio.rt_output_enabled` 设为 `false`，并在看板点击「音频本地落盘 → 开启落盘」；音频会写入 `recordings/` 并在看板「实时链路监控」中查看分片数。调试结束后建议点击「关闭落盘」。

### 8.5 看板怎么读

| 区域 | 作用 |
| --- | --- |
| 扫码连接入口 | 自适应二维码、访问地址（复制/打开）、6 位配对码（支持一键更换）、当前网卡 IP |
| 实时链路监控 | 手机端连接状态、音频上行状态（格式/分片数）、最近键鼠指令，以及底部两条音频去向：**输出设备**（声音送往哪个播放端）与**输入法麦克风**（输入法当前采音的系统默认输入设备） |
| 本地驱动 · 声卡桥接 | 当前系统声卡桥接组件状态；未安装可跳转下载/复制命令；已就绪可一键卸载 |
| 快捷配置 | 鼠标灵敏度、语音输入法热键（可点击热改）、音频本地落盘调试开关（默认关闭，可点击手动开启/关闭）及「清空落盘」按钮（二次确认后清理音频文件）、默认麦克风切换状态 |
| 诊断日志 | 底部可折叠抽屉；展开后是 17 项「链路自检」胶囊（悬停看详情，只观测不阻断主流程） |
| 顶栏 | 服务状态点、平台标识、版本号（读取 `src/version.py`）、「隐藏主界面」按钮（有托盘时收起到托盘，无托盘环境最小化到任务栏，服务保持运行） |

### 8.6 手机设置抽屉

右上角齿轮进入：平台、配对码、鼠标灵敏度、滚轮灵敏度、已连接设备数、默认麦克风状态、虚拟声卡输出状态、音频格式、麦克风权限检测、「断开并重连」。

---

## 9. 配置说明

VOBE 采用「平台默认配置 + 用户覆盖」的分层配置，仓库与发行包都不再携带 Windows 专用的 `config.json`：

- **源码运行**：配置文件为工程根目录的 `config.json`（已加入 `.gitignore`，不会误提交）；`config.example.json` 是完整字段模板。
- **打包运行**：Windows / Linux 为可执行文件所在目录的 `config.json`；macOS 为 `~/Library/Application Support/VOBE/config.json`（避免写入只读的 `.app` 包内部）。
- **只写用户明确改过的字段**：`save_config()` 只持久化相对当前平台默认值有差异的字段（如 `pair_code`、用户自定义热键/灵敏度），不会把平台默认值固化进文件；未写出的字段在启动时自动回退当前平台默认值。
- **平台专用设备自动选择**：`audio.output_device_keyword` / `audio.input_device_keyword` 留空或省略时，Windows 默认 `CABLE Input` / `CABLE Output`，macOS 默认 `BlackHole 2ch` / `BlackHole 2ch`，Linux 默认 `vobe_sink` / `vobe_sink`；只有用户显式填写非空关键字才会覆盖平台默认。

| 字段 | 默认 | 说明 |
| --- | --- | --- |
| `host` / `port` | `0.0.0.0` / `8080` | Web 与 WebSocket 监听地址（同一端口，HTTPS 复用） |
| `pair_code` | 首次启动随机生成 | 6 位数字配对码，自动生成并持久化；可在看板点击“更换配对码”热更新 |
| `security.https_enabled` | `true` | 启用自签 HTTPS（浏览器麦克风必需） |
| `security.cert_host` | `vobe.local` | 自签证书的 subject / SAN 主机名 |
| `security.allowed_origins` | `[]` | 额外放行的精确 Origin 字符串列表（如 `https://app.example.com`），用于反向代理或自定义域名；默认仅允许与当前服务同源 |
| `security.rotate_pair_code_after_pairing` | `true` | 成功配对后自动轮换 6 位配对码并关闭旧的已鉴权会话，旧码/旧二维码立即失效 |
| `audio.format` / `sample_rate` / `channels` | `webm_opus` / `16000` / `1` | 音频上传格式 |
| `audio.save_enabled` / `save_path` | `false` / `recordings` | 调试落盘默认关闭，仅在看板点击“开启落盘”后生效并写回配置；目录为保存路径 |
| `audio.output_device_keyword` | 平台默认（见上） | 实时输出目标（虚拟声卡播放端关键字）；留空自动取平台默认 |
| `audio.input_device_keyword` | 平台默认（见上） | 自动切换默认麦克风的关键字（录音端）；留空自动取平台默认 |
| `audio.auto_switch_input` | `false`（默认） | 配对后自动把系统默认麦克风切到虚拟录音端，断开/退出恢复；可在看板开启并持久化 |
| `audio.rt_output_enabled` | `true` | 解码后写虚拟声卡实时输出 |
| `audio.buffer_max_seconds` | `2.0` | 实时输出允许的最大缓冲延迟（秒）：最早未消费分片超过该时长即判定溢出并结束当前会话，不截断压缩流 |
| `audio.buffer_max_bytes` | `1048576` | 实时输出输入缓冲内存硬上限（字节），触发时同样失败退出而非删除旧字节 |
| `audio.rt_drain_timeout_seconds` | `5.0` | 实时输出收尾最大等待上限（秒）；实际等待按积压动态计算并受该值约束 |
| `mouse.sensitivity` / `wheel_ratio` / `inertia` | `1.0` / `1.5` / `true` | 鼠标灵敏度、滚轮比例与惯性 |
| `ime.voice_trigger` | `off` | `off` / `wechat` / `doubao` / `custom` |
| `ime.voice_mode` | `hold` | `hold` 按住说话 / `toggle` 单击切换 |
| `ime.voice_hotkey` | `""` | 自定义语音热键组合键 |
| `web.shortcuts` | 6 个平台默认按键 | 手机端快捷按键表（Windows/Linux 为 Ctrl，macOS 为 Cmd） |
| `discovery.enabled` | `false` | 可选 UDP 局域网发现 |
| `dashboard.log_collapsed` | `true` | 看板启动时诊断日志抽屉是否折叠 |
| `dashboard.selfcheck_collapsed` | `true` | 看板启动时链路自检抽屉是否折叠 |
| `log_level` | `INFO` | 日志级别 |

状态接口分为三层：

- `GET /api/status`（公开精简）：供手机页面与基础健康检查使用，返回 `version` / `platform` / `platform_display` / `title` / `connected`（仅统计已完成配对鉴权的连接，未鉴权连接不计入） / `session_uptime` / `audio_uplink` / `default_input`（仅 `enabled`、`switched`）/ `mouse`（仅 `sensitivity`、`wheel_ratio`、`inertia`）/ `shortcuts` / `ime`（仅 `voice_trigger`、`voice_mode`、`voice_hotkey`）以及白名单化的 `audio` 运行字段（`format` / `sample_rate` / `channels` / `save_enabled` / `rt_output_enabled` / `stats` / `rt_output` / `level`）。其中 `audio.rt_output` 包含 `state`、`error_code`、`queued_bytes`、`queued_ms`、`rejected_bytes`、`last_finish_result`、`session_id` 等实时输出诊断字段。不包含 `pair_code`、本机路径、连接明细和诊断信息。
- `GET /api/local/status`（仅本机看板）：在公开字段基础上增加 `pair_code`、`platform_permission`、`host`、`port`、`audio_routing`（`output_keyword` / `output_device` / `output_running` / `output_enabled` / `output_error` / `input_keyword` / `current_input` / `input_switched` / `auto_switch_input`）、`audio_driver`、`discovery`、`last_instruction` / `last_instruction_time`、`lan_ip`、`https_enabled`、`has_cert`、`tls_bound`、`cert_error`、`startup_error`，并在 `audio` 中附加设备关键字与完整的 `default_input` 状态。非 localhost 请求返回 403。其中 `audio_routing.current_input` 是系统当前默认录音端（输入法实际采音来源），`output_device` 是实时输出实际解析到的设备名，两者与看板「实时链路监控」底部的两列音频去向一一对应。
- `GET /api/debug`（仅本机）：深度排查用，包含 `config_path`、`base_dir`、`cert_dir`、`cert_pair`、`cert_debug`、`clients`、`startup_log`、`startup_error`、`entry_marks`、`server_id`、`pid`、`module`、`frozen`、`meipass`、`module_file` 等；非 localhost 请求返回 403。

---

## 10. 跨平台运行与驱动

| 平台 | 键鼠注入 | 默认麦克风切换 | 声卡桥接驱动 | 状态 |
| --- | --- | --- | --- | --- |
| Windows 10/11 | `SendInput`（ctypes） | COM `IPolicyConfig` | VB‑Cable | **主力平台**，已打包 exe 并实机验证 |
| macOS | Quartz `CGEventPost` | `SwitchAudioSource`（`brew install switchaudio-osx`） | BlackHole 2ch | 后端代码就绪，单测通过，待真机验证 |
| Linux | X11 XTest（XWayland 下可用，原生 Wayland 不支持注入会明确提示） | `pactl` | PulseAudio null‑sink `vobe_sink` | 后端代码就绪，单测通过，待真机验证 |

- **macOS**：安装 [BlackHole](https://existential.audio/blackhole/)（2ch），默认设备关键字 `BlackHole 2ch`；辅助功能授权后重启程序；`tools/make_icon.py` 逻辑生成的 `assets/logo.png` 用于窗口图标，打包时由 CI 用 `sips + iconutil` 生成 `logo.icns`。
- **Linux**：`sudo apt install libx11-6 libxtst6`；创建虚拟麦克风：

  ```bash
  pactl load-module module-null-sink sink_name=vobe_sink sink_properties=device.description=VOBE-Mic
  pactl set-default-source vobe_sink.monitor
  ```

  看板「本地驱动」卡片会显示该 sink 状态，并可复制创建/卸载命令。
- 未安装桥接驱动时，VOBE 仍可正常当触控板/滚轮/快捷键使用；语音实时输出不可用，如需保留录音可在看板手动开启「调试落盘」。

---

## 11. 打包为 exe

### 前置条件

必须使用带完整 Tcl/Tk 的 Python 3.10+（`py -c "import tkinter; tkinter.Tk()"` 能弹窗）。若默认 `python` 指向沙箱/精简解释器，缺 `init.tcl` 时 PyInstaller 会把 tkinter 排除，产物双击无界面。

### 打包命令（Windows）

```powershell
cd C:\Dev\Vobe\vobe
python -m pip install -r requirements.txt pyinstaller
python -m PyInstaller VOBE.spec --noconfirm --clean
```

也可双击 `build_exe.bat`（固定使用本机带完整 Tcl/Tk 与全部依赖的 Python 解释器）。产物在 `dist/VOBE.exe`。

- `VOBE.spec` 为三平台共用：Windows 出单文件 exe（内嵌 `static/`、`assets/`，图标 `assets/logo.ico`）；macOS 出 `VOBE.app`（onedir Bundle）；Linux 出 onedir 目录 `dist/VOBE/`。`config.json` 不再内嵌进安装包，运行时按当前平台默认值生成并只记录用户覆盖。
- 打包前请先关闭正在运行或驻留托盘的 `VOBE.exe`，否则覆盖失败。

---

## 12. 测试与自检

```powershell
python selftest.py                                        # 本地闭环自检
python -m unittest discover -s tests -q                   # 全部单测（60 项）
python -m unittest tests.test_platform tests.test_driver_check -v
```

- `selftest.py`：启动本地服务并模拟客户端，验证状态接口、二维码 PNG、错误配对码拒绝、正确配对通过、配置查询、语音热键标签写入、音频分片落盘；
- `tests/test_platform.py`：平台工厂选择、组合键解析、macOS / Linux 键表、`pactl` 解析、默认麦克风切换 mock、看板热键校验；
- `tests/test_driver_check.py`：三平台驱动检测状态机（就绪 / 部分匹配 / 未安装）与卸载/下载引导；
- `tests/test_rt_output.py`：实时音频流式解码回归（首帧在 EOF 前产出、已播放音频不重复解码、关闭输入流可快速退出、`finish()` 写完并播放缓冲尾音后再关闭输出流、收尾超时强制停止）；
- `tests/test_rt_output_reliability.py`：实时输出缓冲可靠性（延迟/字节溢出中止而不截断、写入失败触发 `rt_write_error`、错误态 `finish()` 返回 `error`、动态收尾超时受配置上限约束、状态字段完整）；
- `tests/test_ws_security.py`：WebSocket Origin/可信 Host 校验、单连接/IP 配对失败限流与错误状态清理；
- `tests/test_audio_ownership.py`：多连接录音归属与状态同步（非持有者断开/结束不影响录音、持有者断线释放热键与资源、`audio_end` 等待实时输出收尾后才释放语音热键、持有者断线收尾超时仍兜底清理、过期 `recording_id` 拒绝、配对后轮换配对码并接管旧会话、非持有者不能释放语音热键）；
- `tests/test_config_platform.py`：平台专用配置分层（空关键字回退平台默认、显式自定义保留、首次启动只写最小覆盖字段、平台默认值不被固化、macOS 数据目录与其他平台基目录解析、`audio_routing` 状态与缓存、看板音频去向文案格式化）。

### 触控板延迟排查（长语音场景）

旧版 `src/core/rt_output.py` 每收到一个 250ms 音频分片都会从头重解码整段累积 WebM，CPU 占用随录音时长线性增长（120s 录音单片重解码约 109ms，4 片/s 约占单核 44%），长时间语音会话会拖慢事件循环与触控板响应。现已改为阻塞式输入流单次流式解码：容器只打开一次、已播放音频不重复解码、按文件头直接指定 `webm` / `mov` / `ogg` 避免格式探测缓冲，120s 音频一次性解码约 0.11s，开销与录音时长无关。同时手机端 `mouse_move` / `wheel` 增加约 60Hz 发送上限与 `ws.bufferedAmount` 背压合并，状态轮询不再每 5 秒重建快捷键 DOM；看板诊断日志限制 400 行并改为后台日志入队、主线程消费。

---

## 13. 三端发版（CI/CD）

- **语音口令**：对助手说「三端发版」（默认补丁号 +1 正式发布）；「三端发版 1.5.0」指定版本；「三端预发版」发 Pre-release；「三端发版状态」查询最新 Release 与流水线。发版提交后助手立即返回 GitHub Actions 进度链接，可自行查看进度。
- **执行入口（方案 A）**：助手在仓库根目录运行 `release.ps1`：

  ```powershell
  .\release.ps1                    # 补丁号 +1 正式发布
  .\release.ps1 -Version 1.5.0     # 指定版本
  .\release.ps1 -Prerelease        # 预发版
  .\release.ps1 -DryRun            # 只检查，不改文件不推送
  .\release.ps1 -Watch             # 可选：推送后在终端轮询 GitHub Release 直到完成（默认不等待）
  .\release.ps1 -Status            # 查询最近发布状态（未设 token 时自动读取本机 git 已保存的 GitHub 凭据）
  ```

- 注意：版本提交信息**不能带 `[skip ci]`**，否则 GitHub 会连带跳过 tag 推送导致发布流水线不启动；`build.yml` 已用 `paths-ignore: ['src/version.py']` 忽略纯版本提交。
- **默认不等待构建完成**：`release.ps1` 推送版本提交与 tag 后立即退出，并打印本次 GitHub Actions 进度页与 Release 下载页；直接打开 `https://github.com/btbj/Vobe/actions/workflows/release.yml` 即可自行查看实时进度，无需在本对话里等发版流程跑完。需要终端等待时才显式加 `-Watch`。

- **发布流水线** `.github/workflows/release.yml`：`prepare`（解析版本）→ `test`（全量单测 + 无头 selftest 门禁）→ `build`（Windows x64 / Linux x64 / macOS arm64 / macOS x64 四目标，产物附 `build-info.json`）→ `release`（生成 `SHA256SUMS.txt`，发布 GitHub Release，回写版本号到 main）→ `summary`。
- **产物下载与码云关系**：三端安装包与 `SHA256SUMS.txt` 只发布在 GitHub Release，不再镜像附件到码云（码云附件上传很慢）；`release.ps1` 仍会把 `main` 与版本 tag 同步到码云作为代码镜像。
- **日常 CI** `.github/workflows/build.yml`：push main / PR 时跑语法检查、全量单测与 xvfb 无头自检。
- **版本号**：单一来源 `src/version.py` 的 `APP_VERSION`，看板顶栏与 `/api/status` 的 `version` 字段读取同一值，由 `tools/set_version.py <x.y.z>` 改写。
- 方案细节见 `C:\Dev\Vobe\VOBE-CICD方案.md`。

---

## 14. 已知限制与路线图

- macOS / Linux 尚未完成真机回归（键鼠注入、默认麦克风切换、虚拟声卡实时输出需在对应系统实测）；
- Windows exe 未做代码签名（SmartScreen 提示）；macOS 为 ad-hoc 签名（首次需右键打开）；
- 自签 HTTPS 证书在鸿蒙浏览器 / 微信内置浏览器存在兼容性差异，推荐使用系统浏览器 / Chrome；
- macOS 下 pystray 与 Tk 主线程冲突，暂不启用托盘（关闭窗口即退出；顶栏「隐藏主界面」会最小化到任务栏）；
- 手机端需保持页面在前台亮屏，锁屏会中断录音；
- 暂不做云端中继、异地控制、账号与多用户权限（如需重新启用需单独立项评估）；
- 后续可选：Windows 代码签名、macOS Developer ID 公证、降噪/增益等音频增强、更多输入法热键模板。

---

## 15. 开源许可与致谢

### 15.1 本项目许可

VOBE 源码采用 **MIT License** 开源，许可全文见仓库根目录 [`LICENSE`](LICENSE)，Copyright (c) 2027 btbj。

- 你可以自由使用、复制、修改、合并、发布、分发、再授权或销售本软件的副本，包括商用与闭源集成；
- 唯一条件是保留版权声明与许可声明（在源码副本或重要部分中附带 `LICENSE` 文本）；
- 软件按「现状」提供，不附带任何明示或默示担保，作者不对使用后果承担责任。

### 15.2 第三方组件

本项目的图标与运行依赖来自开源社区，各自遵循其原始许可，**不因本项目采用 MIT 而改变**：

- 图标：[Lucide](https://lucide.dev/) `lucide-static@0.469.0`，ISC License（许可文本见 `assets/lucide/LICENSE`）；
- 主要依赖：`aiohttp`（Apache-2.0）、`qrcode`（BSD）、`Pillow`（HPND）、`cryptography`（Apache-2.0 / BSD-3-Clause）、`PyAV`（BSD-3-Clause）、`sounddevice`（MIT）、`numpy`（BSD-3-Clause）、`pystray`（LGPLv3）、`python-xlib`（LGPL-2.1+）、`pyobjc`（MIT）、`PyInstaller`（GPL-2.0 + bootloader exception）；各组件具体条款以对应仓库的 LICENSE 文件为准；
- 三端 Release 安装包使用 PyInstaller 打包，会一并分发上述第三方二进制/模块：PyInstaller 的 bootloader 例外允许打包产物按项目自选许可（MIT）分发，但再分发时仍需保留各第三方许可声明，并遵守 `pystray`（LGPLv3）等组件的条款；
- 界面截图均由本项目实际运行画面截取（Windows 11，v1.4.0）。

---

## 16. 参考资料

- 36 氪：《从600万创作者到AI办公桌：猛玛联名WorkBuddy，打响「AI语音入口」卡位战》 https://36kr.com/p/3968554513150472
- 经济观察网：《探路语音办公》（AhaKey‑X1 语音小键盘） http://www.eeo.com.cn/2026/0529/895471.shtml
- 36 氪：《语音输入戒指OASIS走红，Vibe Coding带火了一波AI硬件》 https://36kr.com/p/3880964231707525
- The Gadgeteer：*SecondBrain VoicePad replaces typing with five keys and your voice* https://the-gadgeteer.com/2026/11/24/secondbrain-voicepad/
- Future Device：*Vibe Coding Microphone: What to Look For* https://futuredevice.ai/blogs/news/vibe-coding-microphone
- SpeechBee：*Wispr Flow vs Aqua Voice (2026)* https://speechbee.app/compare/wispr-flow-vs-aqua-voice
- Blip AI：*Wispr Flow Alternatives in 2026* https://www.blipai.app/blog/wispr-flow-alternatives
- WebcamMicTest：《手机当电脑麦克风用的方法》（WO Mic） https://webcammictest.com/zh/mic/guides/phone-as-mic/
- 搜狐：《MicYou：把手机变成电脑的高清外接麦克风》 https://m.sohu.com/a/1078960259_115785/
- Deskflow 官网 https://deskflow.org/
- 本项目计划书 `C:\Dev\Vobe\VOBE项目计划书.md`、CI/CD 方案 `C:\Dev\Vobe\VOBE-CICD方案.md`
