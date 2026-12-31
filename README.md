# VOBE 工程

电脑端 Python 本地服务 + 手机网页遥控器。一期对接 Windows，代码结构保留 macOS / Linux 后续扩展空间。二期补充二维码、按键配置、触控惯性与音频状态展示。

## 目录结构

```text
vobe/
├── config.json              # 端口、配对码、音频、鼠标、热键配置
├── requirements.txt
├── src/
│   ├── main.py              # 启动入口
│   ├── config.py            # 配置加载与目录
│   ├── auth.py              # 配对鉴权
│   ├── server.py            # HTTP + WebSocket 服务与指令路由
│   ├── core/
│   │   ├── audio_bridge.py   # 音频分片接收与落盘
│   │   └── platform/
│   │       ├── base.py       # 跨平台抽象接口
│   │       ├── factory.py    # 平台后端选择
│   │       ├── windows.py     # 一期 Windows SendInput 实现
│   │       └── unsupported.py # 未实现平台占位
│   └── routes/
├── static/
│   ├── index.html
│   ├── style.css
│   └── app.js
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
- 平台抽象层隔离 Windows 专有调用；macOS / Linux 后续补齐。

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

## 自检

```powershell
python selftest.py
```

自检脚本会启动本地服务模拟客户端，验证鉴权、状态接口和音频二进制帧接收。
