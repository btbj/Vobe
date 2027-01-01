# VOBE 工程

电脑端 Python 本地服务 + 手机网页遥控器。一期对接 Windows，三期已补齐 macOS / Linux 平台后端（待对应系统真机验证）。二期补充二维码、按键配置、触控惯性与音频状态展示。

## 目录结构

```text
vobe/
├── config.json              # 端口、配对码、音频、鼠标、热键配置
├── requirements.txt
├── src/
│   ├── main.py              # 启动入口
│   ├── config.py            # 配置加载与目录（默认设备关键字/快捷键按平台区分）
│   ├── auth.py              # 配对鉴权
│   ├── server.py            # HTTP + WebSocket 服务与指令路由
│   ├── single_instance.py   # 单实例锁（Windows 互斥体 / POSIX flock）
│   ├── core/
│   │   ├── audio_bridge.py   # 音频分片接收与落盘
│   │   ├── driver_check.py   # 本地声卡桥接驱动检测、状态与卸载引导
│   │   └── platform/
│   │       ├── base.py       # 跨平台抽象接口与组合键解析
│   │       ├── factory.py    # 平台后端选择与平台默认值
│   │       ├── windows.py     # Windows SendInput 实现
│   │       ├── windows_audio.py # Windows 默认麦克风切换（COM）
│   │       ├── macos.py       # macOS Quartz CGEvent + SwitchAudioSource
│   │       ├── linux.py       # Linux X11 XTest + pactl
│   │       └── unsupported.py # 未实现平台占位
│   └── routes/
├── static/
│   ├── index.html
│   ├── style.css
│   └── app.js
├── tests/
│   └── test_platform.py     # 跨平台平台层单元测试（mock CLI，不依赖真实 mac/Linux）
│   └── test_driver_check.py # 声卡驱动检测状态机与卸载引导测试
├── recordings/              # 上传音频保存目录
└── logs/
```

## 启动

### 快捷启动（Windows）

双击 `启动VOBE.bat`：脚本会检查 Python 版本、依赖是否可用，必要时安装依赖，自动打开本机网页并启动服务。

如果依赖安装异常，可在 `C:\Dev\Vobe\vobe` 目录打开 PowerShell，先运行：

```powershell
python install_deps.py
```

再运行：

```powershell
python -m src.main
```

### 命令行启动

```powershell
cd C:\Dev\Vobe\vobe
python -m pip install -r requirements.txt
python -m src.main
```

启动后控制台输出局域网地址、本机回环地址和配对码；手机与电脑连接同一 Wi‑Fi，浏览器扫码或打开页面即可。

## 功能范围

- HTTP 页面托管、WebSocket 鉴权与控制指令。
- 鼠标相对移动、点击、滚轮、单键与组合键。
- 网页麦克风采集 WebM/Opus 分片并上传落盘。
- 二维码图片接口、快捷按键配置下发、音频上传帧数/字节统计。
- 触控板与滚轮抬起惯性衰减、前后端配置读取。
- 二期优化：手机端灵敏度/滚轮灵敏度滑块（运行期写回 config.json）、录音电平条与峰值诊断、默认麦克风自动切换/恢复（Windows COM，可配置 `audio.auto_switch_input`）、虚拟声卡实时输出（PyAV 解码 WebM/Opus → sounddevice 写入 CABLE Input，`audio.rt_output_enabled` 控制）、电脑看板语音输入法热键点击热修改（触发类型/交互模式/组合键）、手机端按热键模式发送对应标签并支持按住/单击两种交互、可选 UDP 局域网发现（`discovery.enabled`）、连接设备列表与默认输入状态展示。
- 平台抽象层隔离各系统专有调用，已提供 Windows（SendInput + COM）、macOS（Quartz CGEvent + SwitchAudioSource）、Linux（X11 XTest + pactl）三个后端。
- 电脑看板「本地驱动」卡片：只检测当前平台的声卡桥接组件（VB-Cable / BlackHole 2ch / PulseAudio 虚拟 sink），展示就绪、部分匹配、未安装状态；未安装时跳转官方下载页或复制创建命令，已就绪时提供卸载入口（Windows 调用系统卸载程序，macOS 复制 Homebrew 卸载命令，Linux 卸载对应 null-sink 模块）。

## macOS / Linux 运行说明

通用启动（两平台一致，先安装依赖）：

```bash
cd vobe
python3 -m pip install -r requirements.txt
python3 -m src.dashboard
```

### macOS

1. 授予辅助功能权限：系统设置 → 隐私与安全性 → 辅助功能，勾选运行 VOBE 的终端（Terminal / iTerm）或打包后的应用，然后重启程序。`/api/status` 的 `platform_permission` 会显示是否已授权。
2. 虚拟声卡：安装 [BlackHole](https://existential.audio/blackhole/)（2ch 即可），默认输出/输入设备关键字为 `BlackHole 2ch`；手机音频经 `core/rt_output.py` 写入 BlackHole，系统默认输入设为 BlackHole 即可被输入法采集。
3. 默认麦克风自动切换：安装 `SwitchAudioSource`（`brew install switchaudio-osx`），配置 `audio.auto_switch_input=true` 后，配对成功会切到关键字匹配的输入设备，断开/退出时恢复原输入；缺少该命令时只在状态里提示，不影响录音落盘。
4. 窗口图标使用 `assets/logo.png`（Tk `iconphoto`）。

### Linux

1. 会话：当前后端使用 X11 XTest，适用于 X11 会话及 XWayland 下的 X11 应用；原生 Wayland 会话无通用注入 API，程序会明确提示改用 X11 会话（例如 Ubuntu 登录界面选择 “Ubuntu on Xorg”），不会假装成功。
2. 依赖：`libX11` 与 `libXtst`（Debian/Ubuntu：`sudo apt install libx11-6 libxtst6`）。
3. 虚拟麦克风（PulseAudio / PipeWire-pulse）：创建一个名为 `vobe_sink` 的虚拟输出，其 monitor 源作为默认麦克风：

   ```bash
   pactl load-module module-null-sink sink_name=vobe_sink sink_properties=device.description=VOBE-Mic
   pactl set-default-source vobe_sink.monitor
   ```

   默认关键字 `output_device_keyword` / `input_device_keyword` 均为 `vobe_sink`，可按实际设备名修改。
4. 默认麦克风切换使用 `pactl`（`get-default-source` / `set-default-source` / `list sources`），配对成功切换、断开/退出恢复。
5. 热键：默认快捷键使用 `ctrl+c` 等，微信输入法热键默认 `ctrl+win`（映射为 Super）。

> 说明：以上 macOS / Linux 后端目前通过单元测试与 mock 验证了键表、组合键解析、快捷键校验与默认麦克风切换流程，尚未在对应系统真机实测。

## 打包为 Windows exe

### 前置条件

必须使用带完整 Tcl/Tk 的 Python 3.10+（`py` 启动器可用，且 `py -c "import tkinter; tkinter.Tk()"` 可正常弹窗）。若默认 `python` 指向沙箱/精简 Python，缺 `init.tcl` 时 PyInstaller 会排除 tkinter，产物双击无法打开界面。

### 打包命令

在带完整 Tcl/Tk 的 Python 环境下进入工程目录：

```powershell
py -m pip install -r requirements.txt
py -m PyInstaller VOBE.spec --noconfirm --clean
```

也可双击 `build_exe.bat`。产物位于 `dist/VOBE.exe`；分发时保留 exe 同级目录，程序会在 exe 所在目录生成 `logs/` 与 `recordings/`。

## 自检与单元测试

```powershell
python selftest.py
python -m unittest tests.test_platform tests.test_driver_check -v
```

自检脚本会启动本地服务模拟客户端，验证鉴权、状态接口和音频二进制帧接收；`tests/test_platform.py` 覆盖平台工厂选择、组合键解析、macOS / Linux 键表、`pactl` 解析、默认麦克风切换 mock 与看板热键校验；`tests/test_driver_check.py` 覆盖各平台驱动就绪/部分匹配/未安装状态与卸载引导。

## 三端发版（CI/CD）

- **语音口令**：对助手说「三端发版」（默认补丁号 +1 正式发布）；「三端发版 1.5.0」指定版本；「三端预发版」发 Pre-release；「三端发版状态」查询最新 Release 与流水线。
- **执行入口（方案 A）**：助手在本目录运行 `release.ps1`，等价于手动执行：

  ```powershell
  .\release.ps1                    # 补丁号 +1 正式发布
  .\release.ps1 -Version 1.5.0     # 指定版本
  .\release.ps1 -Prerelease        # 预发版
  .\release.ps1 -DryRun            # 只检查，不改文件不推送
  .\release.ps1 -Watch             # 推送后等待 GitHub Release 发布完成
  .\release.ps1 -Status            # 查询最近发布状态
  ```

- **流水线**：`.github/workflows/release.yml` —— `prepare`（解析版本）→ `test`（全量单测 + 无头 selftest）→ `build`（矩阵：Windows x64 / Linux x64 / macOS arm64 / macOS x64，产物附 `build-info.json`）→ `release`（生成 `SHA256SUMS.txt` 并发布 GitHub Release，回写版本号到 main）→ `mirror`（可选：配置 `GITEE_TOKEN` 后同步码云 Release）→ `summary`。
- **日常 CI**：`.github/workflows/build.yml` 只在 push main / PR 时跑语法检查、全量单测与无头自检，不再打包。
- **版本号**：单一来源 `src/version.py` 的 `APP_VERSION`，看板顶栏与 `/api/status` 的 `version` 字段读取同一值，由 `tools/set_version.py <x.y.z>` 改写。
- 方案细节见 `C:\Dev\Vobe\VOBE-CICD方案.md`。
