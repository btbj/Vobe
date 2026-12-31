# VOBE 一期工程

电脑端 Python 本地服务 + 手机网页遥控器。一期对接 Windows，代码结构保留 macOS / Linux 后续扩展空间。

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

```powershell
cd C:\Dev\Vobe\vobe
python -m pip install -r requirements.txt
python -m src.main
```

启动后控制台输出本机局域网地址和配对码；手机与电脑连接同一 Wi‑Fi，浏览器打开页面即可。

## 一期范围

- HTTP 页面托管、WebSocket 鉴权与控制指令。
- 鼠标相对移动、点击、滚轮、单键与组合键。
- 网页麦克风采集 WebM/Opus 分片并上传落盘。
- 平台抽象层隔离 Windows 专有调用；macOS / Linux 后续补齐。

## 自检

```powershell
python selftest.py
```

自检脚本会启动本地服务模拟客户端，验证鉴权、状态接口和音频二进制帧接收。
