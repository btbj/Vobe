# VOBE 设计系统 · 方向 A「机架通道」

> 适用范围：电脑端 Tkinter 原生看板（默认 1060×740，最小 940×640）与手机端单页 H5（无构建工具）。
> 本系统只约束已实现能力；未实现的云端中继、异地控制、多用户、语音识别/润色一律不进入界面。
> 设计禁区：玻璃拟态、紫色渐变、赛博朋克霓虹、Emoji 图标。

## 1. 设计原则

1. **信号流优先**：界面按「手机输入 → 路由 → 本机通道」的真实音频链路组织，不做并列信息卡片。
2. **状态分级**：正常态克制，异常态才占用视觉权重；健康信息默认收起为读数行。
3. **硬件哑光质感**：深色哑光面板、1px 硬描边、等宽读数；不使用投影堆叠与发光渐变。
4. **双端一致**：桌面与手机共用同一套色彩、状态语义、图标风格与品牌图形；组件形态按平台控件能力适配。

## 2. 色彩 Tokens

### 2.1 主题机制

- **双主题**：`dark`（夜间，默认）与 `light`（日间）；切换即时生效、不重启、不刷新页面/窗口。
- 首屏主题：优先读取本地保存值；无保存值时跟随系统 `prefers-color-scheme`。H5 存 `localStorage`，Tkinter 存 `config.json` 的 `theme` 字段（`dark` / `light`）。
- 同一套 Token 名在两主题下仅取值不同；组件、图标、Logo 一律引用 Token，禁止在组件内写死 HEX。
- 切换入口：电脑端顶栏右侧月亮/太阳按钮；手机端顶部状态条右侧图标按钮。图标随主题互换，不新增文字标签。
- 语言按钮：电脑端顶栏在主题按钮与「隐藏主界面」之间放置短文字按钮（`中` / `EN`）；手机端放在设置抽屉「语言」行（`中文` / `English`）。语言切换即时重绘当前界面，不重启、不重连、不打断录音，详见 §10。
- 对比度：日间主文字 `#161B1E` 对白底 ≥ 7:1；日间强调绿 `#0FA978` 用于描边与文字，夜间强调绿 `#3CE3A2` 用于发光读数与激活态。

### 2.2 夜间（dark）Tokens

| Token | HEX | 用途 |
| --- | --- | --- |
| `canvas` | `#0E1113` | 窗口底、最外层背景 |
| `panel` | `#161A1D` | 三栏面板底 |
| `channel` | `#1F2429` | 通道条/控件面 |
| `line` | `#2D333A` | 普通分隔线、卡片描边 |
| `line-strong` | `#3D444D` | 悬停/强调描边、输入框边 |
| `log-bg` | `#0B0E10` | 日志控制台底 |
| `accent` | `#3CE3A2` | 品牌标识、主操作读数、通道激活态 |
| `accent-hover` | `#66ECBC` | 强调色悬停 |
| `accent-soft` | `#1E3A30` | 强调色浅底（开关开启底、按压态） |
| `ok` | `#35C789` | 连接就绪、驱动就绪、自检通过 |
| `warn` | `#F0A04B` | 驱动部分匹配、待切换、告警 |
| `error` | `#F2605C` | 实时输出失败、注入失败、异常 |
| `idle` | `#5C6570` | 待机/未启用/离线灰点 |
| `text` | `#F1F4F5` | 主文字 |
| `text-2` | `#9AA4AE` | 次级说明、标签、占位 |
| `text-disabled` | `#59616B` | 禁用态文字 |

### 2.3 日间（light）Tokens

| Token | HEX | 用途 |
| --- | --- | --- |
| `canvas` | `#F5F7F8` | 窗口底、最外层背景 |
| `panel` | `#FFFFFF` | 三栏面板底 |
| `channel` | `#EDF1F3` | 通道条/控件面 |
| `line` | `#DCE2E6` | 普通分隔线、卡片描边 |
| `line-strong` | `#C3CCD2` | 悬停/强调描边、输入框边 |
| `log-bg` | `#F0F3F4` | 日志控制台底 |
| `accent` | `#0FA978` | 品牌标识、主操作读数、通道激活态 |
| `accent-hover` | `#0C8F66` | 强调色悬停 |
| `accent-soft` | `#DCEFE7` | 强调色浅底（开关开启底、按压态） |
| `ok` | `#1F9D6B` | 连接就绪、驱动就绪、自检通过 |
| `warn` | `#C97A2B` | 驱动部分匹配、待切换、告警 |
| `error` | `#D64541` | 实时输出失败、注入失败、异常 |
| `idle` | `#9AA4AC` | 待机/未启用/离线灰点 |
| `text` | `#161B1E` | 主文字 |
| `text-2` | `#5B6670` | 次级说明、标签、占位 |
| `text-disabled` | `#A6AEB6` | 禁用态文字 |

### 2.4 状态色使用规则

- 状态色只出现在：状态点、通道灯、读数数字、告警描边/标签；**不做大面积底色填充**。
- 一个界面同时出现多状态时，错误 > 告警 > 正常 > 待机；同屏只高亮最高权重项。
- 品牌色为品牌绿，不使用红/绿状态色做品牌或装饰；夜间面板为冷调炭灰，不偏暖黄。

## 3. 字体与排版

### 3.1 字族

- **界面无衬线**：`"Segoe UI", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif`
- **英文界面**：沿用同一字族与字号阶梯，不单独引入英文字体；Windows 走 Segoe UI，macOS 走 system-ui / PingFang SC 的拉丁回退，保持字重与行高不变。
- **等宽读数**：`Consolas, Menlo, "Cascadia Mono", monospace`（设备名、分片数、地址、配对码、版本号、错误码）

### 3.2 字号阶梯

| 层级 | 字号/字重 | 用途 |
| --- | --- | --- |
| `caption` | 12 / 400，`text-2` | 栏目标签、说明文字 |
| `body` | 13 / 400，`text` | 普通读数、设置项文字 |
| `body-strong` | 13 / 600，`text` | 行标题、主按钮文字 |
| `section` | 14 / 600，`text` | 面板小标题 |
| `task-head` | 18 / 600，`text` | 首屏任务状态大字（录音中/等待接入） |
| `mono-num` | 13 / 400，等宽 | 分片数、设备名、地址、错误码 |

### 3.3 排版规则

- 中文与数字/英文混排时，数字与英文走等宽字族，保持读数对齐。
- 英文界面使用 Sentence case，不使用全大写标题、装饰性斜体或全角标点；长度预算见 §10.4，超长时按既有省略/换行规则处理，不压缩字号或字重。
- 行高 1.45；标签与读数之间用 8px 间距；同一行状态点与文字垂直居中，点直径 8px。
- 设备名超长时尾部截断（`…`），不换行；完整名放入 tooltip/悬停详情。

## 4. 间距与尺寸

### 4.1 间距阶梯（4px 基准）

`4 / 8 / 12 / 16 / 20 / 24 / 32`

### 4.2 桌面端栅格

- 窗口默认 1060×740，最小 940×640；外面板边距 16，栏间距 12。
- 三栏宽度比例：输入源 300 / 路由 1fr / 本机通道 300；最小窗下左右两栏各压到 264，中栏弹性。
- 面板内边距 16；通道条内边距 12；控件间距 8。

### 4.3 圆角 / 描边 / 材质

| 元素 | 圆角 | 描边 |
| --- | --- | --- |
| 面板/通道条 | 6px | 1px `line` |
| 按钮/输入框/开关 | 6px / 4px | 1px `line-strong`（悬停 `accent`） |
| 状态标签 | 4px | 无边框 |
| 快捷键键帽 | 6px | 1px `line` |

- 材质：哑光平面；通道条顶部可加 1px 内高光（`rgba(255,255,255,0.04)`），不使用投影、不使用渐变（电平表刻度除外）。

## 5. 组件库

### 5.1 顶栏（Top Bar）

- 高度 44；左：品牌标记 + `VOBE` 字标 + 状态点 + 运行状态文字；右：版本号（等宽）、平台标签、主题按钮、语言按钮（`中` / `EN`）、「隐藏主界面」按钮。
- 分隔：底部 1px `line`；托盘菜单按显隐切换「隐藏主界面 / 显示主界面」；关闭窗口固定为退出程序；单实例锁。

### 5.2 三栏面板

| 栏 | 内容 | 折叠规则 |
| --- | --- | --- |
| 输入源 · 手机 | 自适应二维码、地址（复制/打开）、配对码（更换）、网卡 IP、连接状态、上行电平 | 未连接时二维码为主视觉；连接后压缩为通道头部 |
| 路由 · 音频链路 | 上行电平表、分片数、最近键鼠指令、输出设备去向、输入法麦克风去向 | 两条去向各为一段路由链 + 状态灯 |
| 本机通道 | 驱动状态条、鼠标灵敏度、语音输入热键、落盘开关、默认麦克风切换 | 4 个配置行，点击进入对应弹窗/开关 |

### 5.3 状态点与通道灯

- 8px 圆点：`ok / warn / error / idle`；录音中为 `accent` 脉冲（桌面端静态脉冲环，H5 可 1.2s 呼吸）。
- 通道灯为 6×14 竖条，颜色同上，置于路由链两端。

### 5.4 电平表（Level Meter）

- 竖置 12px 宽、24 段刻度；桌面端 Canvas 自绘，`after()` 50–100ms 刷新；H5 端 div 刻度。
- 未连接全灰；上行中按电平点亮 0–24 段；超量程段 `error` 色。

### 5.5 路由链（Route Chain）

- 形态：`节点标签 — 设备名（等宽）— 状态灯`；两段：输出设备 → 输入法麦克风。
- 异常时该段描边 `error`，右侧显示错误码（等宽）；悬停看详情。

### 5.6 设置行（Setting Row）

- 一行：左侧标签 + 次级说明，右侧控件（数值/开关/按钮/键帽）；行高 44，行间 1px `line`。
- 控件类型：数值 + 滑块、开关、文字按钮（弹窗入口）、键帽展示。

### 5.7 按钮

| 类型 | 样式 | 用途 |
| --- | --- | --- |
| 主按钮 | `accent` 文字 + `channel` 底 + `accent` 描边 | 更换配对码、卸载、复制命令等主动作 |
| 次按钮 | `text-2` 文字 + `line` 描边 | 复制、打开、关闭 |
| 危险按钮 | `error` 文字 + `error` 描边 | 清空落盘（二次确认后） |
| 禁用 | `text-disabled` + `line` | 未启用热键、未连接时的语音操作 |

### 5.8 抽屉（诊断日志 / 链路自检）

- 底部两个独立抽屉，向下展开撑高窗口，**不挤压上部三栏**；标题栏常驻：诊断日志只显示展开状态提示，不显示正常/告警/异常计数；链路自检显示计数摘要（`N 正常 / N 告警 / N 异常`）。
- 日志：`log-bg` 控制台，等宽 12px，过滤提示「过滤高频 mouse_move 坐标」位于展开页左下角；自检：17 项三平台基线 + macOS/Linux 各 2 项专属，格子 2 列以上自适应，悬停详情。

### 5.9 弹窗（Modal）

- 遮罩 `rgba(0,0,0,0.55)`；弹窗 `panel` 底、6px 圆角、1px `line-strong`（在 Windows 上禁用系统标题栏描边，避免与 DWM 圆角重叠）；宽 360（热键）/ 320（确认）。
- 语音输入热键弹窗：仅保留「交互模式」（按住说话 / 单击切换）与「组合键」（Canvas 自绘输入框，点击后按下按键捕获），保存即生效。
- 确认弹窗：标题 + 说明 + 取消/确认；危险操作确认文案写明对象（清空落盘将删除 recordings/ 下全部文件）。

### 5.10 手机端组件

- **状态条**：左状态点 + 文字，中地址（等宽），右设置按钮。
- **触控板**：大块 `channel` 面，居中十字引导提示；单指移动、轻点左键、双指右键；惯性。
- **滚轮条**：右侧等高纵向条，上下箭头 + 滑块；拖动映射滚轮，带惯性。
- **快捷键**：两行三列键帽；主键名 + 修饰符次级文字；平台修饰符 Windows/Linux `Ctrl`、macOS `Cmd`。
- **语音按钮**：底部全宽；按住说话/单击切换两种模式；旁置电平刻度；状态文案：连接后按住说话 / 录音中 · N 片 / 正在收尾… / 权限受限 / 输出异常。
- **设置抽屉**：右侧滑出，固定 **9 个设置行**（其中 2 行灵敏度下方带滑杆）：配对码、鼠标灵敏度、滚轮灵敏度、已连接设备、平台、语言（`#language-row` 与 `#lang-btn`，位于平台之后、默认麦克风之前）、默认麦克风、虚拟声卡输出、麦克风权限；底部断开并重连。语言按钮点击后把 locale 写回电脑端，手机语言始终跟随电脑端。

## 6. 状态字典（双端共用）

| 状态 | 触发条件 | 视觉表现 |
| --- | --- | --- |
| 等待接入 | 服务运行，无已鉴权连接 | 输入源二维码主视觉；电平全灰；路由 `idle` |
| 已连接 · 待机 | 已鉴权，无音频上行 | 状态点 `ok`；分片 0；最近指令展示最近一条；电平待命 |
| 录音中 | 语音会话进行中 | 任务大字 `录音中 · N 片`；语音按钮 `accent`；电平跳动；热键已按下 |
| 正在收尾 | 松开后等待尾音播完与热键释放 | 按钮文案「正在收尾…」；电平衰减；禁止重复按下 |
| 驱动就绪 | 当前平台桥接组件检测通过 | 驱动行 `ok` 灯；提供卸载/复制卸载命令 |
| 驱动部分匹配 | 关键字匹配到部分设备 | `warn` 灯；展示已识别设备名与待核对项 |
| 驱动缺失 | 未检测到桥接组件 | `warn` 行展开：下载地址 + 复制命令；语音链路不可用，键鼠仍可用 |
| 实时输出失败 | 解码/写入设备失败，`rt_output_error` | 路由链输出段 `error` + 错误码；上行电平保留；不判定为手机端故障 |
| 麦克风权限拒绝 | 手机端未授权录音 | 手机端输入面置灰 + 权限引导条；看板标注「权限受限」 |
| 离线/超时 | 连接断开、鉴权超时 | 状态点 `idle`；回收热键与音频资源；看板回到等待接入 |

## 7. 动效规范

- **节奏**：状态切换 120–160ms ease-out；电平刷新 50–100ms；不使用弹跳、回弹、长动画。
- **按压反馈**：按钮按下 1px 内缩描边；H5 `:active` 同效。
- **错误提示**：异常段闪烁 2 次后保持常亮；不做持续报警闪烁。
- **桌面端限制**：Tkinter 不使用 CSS 式动画；脉冲/呼吸仅用静态环或 `after()` 定时切换两态。

## 8. Tkinter 落地规范

### 8.1 控件映射

| 设计组件 | Tkinter 实现 |
| --- | --- |
| 三栏面板 | `ttk.Frame` + 面板底色；栏内 `Frame` 通道条 |
| 状态点/通道灯/电平表 | `Canvas` 自绘（圆点、竖条、刻度段） |
| 按钮 | Canvas 自绘 `Button`（超采样圆角、借用字体家族名实现 600 字重）；颜色按 tokens 配置 |
| 开关 | Canvas 自绘滑动开关，四态配色同步 |
| 滑块 | Canvas / ttk 主题化滑块，灵敏度 0.2–3.0、滚轮 0.5–4.0，步长 0.1 |
| 分段/下拉 | 按住/单击用 Canvas 分段按钮；热键弹窗不再使用 `ttk.Combobox`，旧的 Canvas 自绘下拉已从设置路径移除 |
| 日志控制台 | `tk.Text` 只读，等宽字体，`log-bg` 底 |
| 弹窗 | `Toplevel` + 居中；遮罩用半透明 `Frame` 或直接模式对话框 |
| 二维码 | 现有 `qrcode` 矩阵 Canvas 自绘，自适应静区 |

### 8.2 字体与颜色配置

- 启动时读取 tokens 字典统一配置；不要在代码里散落十六进制色值。tokens 按 `dark` / `light` 两套取值，主题字段存 `config.json` 的 `theme`。
- Tkinter 无 CSS 热重载：切换主题后按字典重建 `ttk.Style` 配色并刷新各控件；顶栏月亮/太阳按钮写入配置后即时重绘，不重启进程。
- 字体分两组：`UI_FONT`、`MONO_FONT`；Windows 确认解释器带完整 Tcl/Tk（参照既有打包规范）。

### 8.3 响应式与最小窗

- 940×640 下：左右栏 264，中栏弹性；隐藏面板内次要说明文字；抽屉展开时窗口高度可增至上限，上部三栏不压缩。
- 二维码在栏内按可用宽度自适应，保留静区，不固定 200×200。

### 8.4 图标与品牌资产

- 界面图标沿用 Lucide 线性 1.5px 描边；品牌图形使用本目录 `logo/` 下 SVG，打包前栅格化为 PNG（16/24/32/256），托盘单色图标为反白单色。
- 图标来源单一矢量文件，避免依赖系统 emoji 字体。

### 8.5 数据与状态边界

- 看板只读 `/api/local/status` 与 `/api/debug`；配对码、本机路径不进入公开 `/api/status`。
- 界面不展示未实现的能力（云端、异地、多用户、AI 润色）；设置项未启用时保持禁用，不做占位入口。

## 9. H5 落地规范

- 单文件 HTML/CSS/JS，不引入构建工具与框架；图标内联 SVG sprite。
- 主题挂在 `<html data-theme="dark|light">`，tokens 以 CSS 变量下发；切换按钮写 `localStorage.vobe-theme`，无保存值时跟随 `prefers-color-scheme`。
- 色彩/字体/间距直接引用本系统 tokens；触控板、滚轮条、按键事件沿用现有 `app.js` 链路，不改通信协议。
- 界面语言：`<html lang="zh-CN|en-US">`，静态节点用 `data-i18n` / `data-i18n-attr` 标记，中文兜底放在 `I18N-FALLBACK` 块；运行时 `t()` / `applyLocale()`（详见 §10）。手机端不持久化 locale，始终跟随电脑端 `/api/status.locale` 与 WebSocket `config.locale`。
- 安全上下文：录音依赖 HTTPS；权限拒绝、离线、输出异常三类状态必须在页面内有明确反馈入口。
- 视口：`maximum-scale=1, user-scalable=no`；适配系统浏览器与 Chrome，不依赖微信 WebView 专有能力。

## 10. 多语言与文案规范

> 适用范围：电脑端 Tkinter 看板与手机端 H5；当前首发语言 `zh-CN`（简体中文）与 `en-US`（英文），不包含繁体中文。规划与出口条款见 `../VOBE-多语言拓展计划书.md` §5 / §8，验收记录见 `../VOBE-多语言拓展-M0验收记录.md`。

### 10.1 语言控制权与切换入口

- **单一控制面**：电脑端 `config.json` 的 `locale`（`zh-CN` / `en-US` / `auto`）是唯一持久化来源；手机端不写 `localStorage` 语言键，只保留 `vobe-theme` 主题键。
- **电脑端**：顶栏「隐藏主界面」左侧短按钮 `中` / `EN`，点击即时切到另一语言并写回 `config.json`；不改变窗口尺寸，不重启服务，不打断已有连接。悬停 tooltip 为「切换语言 / Switch language」。
- **手机端**：设置抽屉第 6 行「语言」的 `.lang-btn` 显示语言自称 `中文` / `English`，点击发送 `config_set {locale: ...}` 写回电脑端；手机端先乐观重绘，再由 `/api/status.locale`、WebSocket `config.locale` 校准。页面刷新、断线重连、电脑端切换语言后，手机端自动跟随，两端始终一致。
- **控制面分离**：主题仍各端独立（桌面 `config.json.theme`、手机 `localStorage.vobe-theme`）；语言跟电脑端，主题不跨端强制。

### 10.2 术语表（中英固定译法）

| 中文 | English | 说明 / 备注 |
| --- | --- | --- |
| 语音输入热键 | Voice input hotkey | 项目已取消「语音输入法热键」旧称与输入法类型选择；H5 短标签可用 `Voice hotkey`（对应中文「语音热键」），日志动作事件用 `Voice hotkey` 短称 |
| 交互模式 | Interaction mode | 仅两种：按住说话 = `Hold to talk`，单击切换 = `Tap to talk` |
| 组合键 | Hotkey combo | 弹窗字段标题 `Hotkey (click & press)`（24 字符预算） |
| 默认麦克风切换 | Default mic switch | 桌面配置行；手机设置行标题为 `Default mic switch`（18 字符上限），说明 `配对时自动切换到虚拟录音端` = `Auto-switch to virtual input`；桌面说明 `配对时自动切到虚拟录音端，断开恢复` = `Auto-switch on pairing` |
| 实时输出 | Realtime output | 全项目统一拼写 `Realtime`，不写 `Real-time`；异常状态 `Output error` |
| 虚拟声卡输出 | Virtual audio output | 桌面完整标题；手机设置行因 18 字符预算使用 `Virtual output` |
| 输入法麦克风 | IME mic | 路由链第二段；正常副标题 `IME mic · Input end`，等待态 `IME mic · Waiting for input` |
| 路由 · 音频链路 | Routing · Audio path | 中栏标题；`输入源 · 手机` = `Input · Phone`，`本机通道 · 配置` = `Local channel · Settings` |
| 链路自检 | Link self-check | 抽屉标题；简称 self-check |
| 诊断日志 | Diagnostics | 抽屉标题；过滤提示 `过滤高频 mouse_move 坐标` = `High-frequency mouse_move coordinates filtered` |
| 驱动缺失 / 部分匹配 / 就绪 | No driver / Partial match / Ready | 顶栏状态 `键鼠可用` 紧凑写作 `Input OK`（`No driver · Input OK`） |
| 配对码 | Pair code | 不译作 PIN / passcode；`更换配对码` = `New code` |
| 配对已失效 | Pairing expired | Banner 标题句：`Pairing expired. Rescan the QR code on the PC` |
| 正在收尾… | Finishing… | 语音结束等待尾音与热键释放；按钮同文案 |
| 权限受限 / 麦克风权限 | Mic blocked / Mic permission | 状态条短词 `Mic blocked`；banner 用完整 `Microphone access is off` |
| 输出异常 / 录音不可用 | Output error / Can't record | 实时输出失败时的状态条与按钮 |
| 音频本地落盘 | Local audio saving | 默认关闭，仅调试手动开启；清空 `Clear recordings` |
| 隐藏主界面 / 显示主界面 | Hide window / Show window | 顶栏按钮与托盘菜单动态切换 |
| 浅色 / 深色主题 | Light / Dark mode | 切换 tooltip：`Switch to dark mode` / `Switch to light mode` |

### 10.3 英文文案风格

- 使用 **Sentence case**（首词与专有名词大写），不使用全大写标题或感叹号；按钮使用动词短语（`New code`、`Clear files`、`Hold to talk`）。
- 不使用 `file(s)`、`click here`、`Please wait a moment` 之类机翻/冗余表达；状态与错误优先用短句，技术码单独展示且不翻译（`AUTH_FAILED`、`RT_OUTPUT_ERROR`、`rt_write_failed`、`getUserMedia unavailable`、`CABLE Output`）。
- 标点只使用半角英文标点；分隔符沿用中点 `·`（U+00B7），流程箭头用 `→`。英文目录除语言自称 `top.lang.short.zh = "中"`、`h5.lang.zh = "中文"` 外不得出现任何 CJK 字符或全角标点（由门禁强校验）。
- 设备名、地址、配对码、版本号、错误码继续走等宽字体；英文不新增字族、字号、字重或圆角 token。
- 中文文案避免旧称「语音输入法热键」「触发类型」「平台能力边界」；弹窗与 README 统一为「语音输入热键」，仅保留交互模式与组合键。

### 10.4 英文长度预算与断行

| 位置 | 上限（字符） | 示例 / 处理 |
| --- | --- | --- |
| 顶栏运行状态（桌面） | 22 | `No driver · Input OK`（20）、`Driver partial match`（22） |
| 手机状态条 | 18 | `Connected · Idle`（15）、`Recording · 128`（15）、`Mic blocked`（11） |
| 手机语音大按钮 | 20 | `Hold to talk`、`Release to stop`、`Voice busy elsewhere` |
| 触控板提示每行 | 26 | `Slide · tap = left click` / `Double-tap = right click` |
| 滚轮竖排短词 | 8 | `Wheel` |
| 快捷键键帽主名 | 7 | `Copy`、`Paste`、`Enter`、`Backspace`；`switch_window` 固定 `Switch`（6），`escape` = `Esc` |
| 电平 meta 单行 | 40 | `WebM/Opus · 128 frames sent`（含单数 `#one` 模板） |
| Banner 标题 | 46 | `Pairing expired. Rescan the QR code on the PC`（45） |
| 设置行标题 / 说明 | 18 / 30 | `Default mic switch`（18）、`Syncs phone and desktop`（23） |
| 安全说明 | 220 | 可滚动，允许换行 |
| 弹窗说明 | 按 320/360 宽换行 | 保留换行符，不省略关键影响说明（例如清空落盘「不影响正在进行的实时语音」） |

### 10.5 文案键与状态映射约定

- 字典：`src/i18n/locales/zh-CN.json`（556 键）、`en-US.json`（562 键，英文多 6 个复数 `#one`）；扁平点分键，UTF-8 无 BOM。中文仅 `#other`，英文 `#one` / `#other`；占位符名称必须逐键一致。
- 运行接口（`src/i18n/__init__.py`）：`t(key, params) -> str`（模块导出别名 `render`）、`set_locale()`、`initialize()`、`resolve_locale()`、`available_locales()`、`log_event()`、`localize_value()`；**默认回退语言为 `en-US`**：`auto` 下仅系统主语言为 `zh*` 时优先 `zh-CN`，其余（`en*`/未知/空/识别失败）回退 `en-US`，显式 `zh-CN`/`en-US` 始终优先；缺键顺序 当前语言 → `en-US` → 键名，并对缺失键只警告一次。
- 服务端与日志：业务路径统一渲染 `*_code + params` 或调用 `i18n.log_event()`，日志记录器附加 `event_code` 结构化字段；原始异常/技术 detail 不翻译。界面/日志事件模板全部进入 `log.*` / `msg.*` / `err.*` 键，禁止在业务代码中硬编码中文可见文案。
- 手机端（`static/app.js`）：轻量原生 i18n 不引入第三方库；`dict` 从 `/api/i18n/{locale}` 拉取一次并内存缓存（`Map`），失败仅 `console.warn` 一次并保持 `zh-CN` + 内嵌 `H5_FALLBACK`（127 个 `h5.*` 键，须与中文 `h5.*` 字典逐值一致）；`t(key, params)` 支持 `{name}` 与英文复数 `#one/#other`；`applyLocale()` 只重绘文案/`document.title`/`document.documentElement.lang`/`data-i18n`/`data-i18n-attr`/状态与按钮，不调用 `stopRecording`、`forceStopLocalRecording`、`connect` 或新建 WebSocket；`ensureLocale()` 后台预取另一语言，切换不刷新页面。
- H5 状态机使用语义状态而非中文 `textContent` 判断（如 `micPermissionState`）；音频会话的错误与结束提示保存 i18n 键名（`sendErrorKey` / `finalMessageKey`），切语言时随当前语言重绘；banner 的 code 可保存 `{key, params}` 结构化对象以支持重绘。
- 内置兜底：`src/i18n/__init__.py` 的 `_BUILTIN_EN`（英文默认回退）与 `_BUILTIN_ZH`（中文源语言）仅在对应字典文件整体缺失/为空时保证程序可启动，不是正常文案来源；`LocalizedText` 的 `str()` 值固定使用源语言中文做旧兼容，界面/日志渲染按当前 locale 输出。
- 可见性边界：用户自定义快捷键 `label` 与旧配置中文 `label` 作为兼容数据保留但不直接作为英文界面文案；H5 点击键帽发送当前语言下的显示名，桌面端「最近键鼠指令」不会残留中文默认键名；所有内置快捷键显示名按稳定 `id` 查 `h5.key.*`。

### 10.6 门禁与测试

- **发布前门禁**：`python tools/check_i18n.py`（CI `build.yml` 与 `release.yml` 的 test job 均执行）。检查项：字典键集合（含复数规则）与占位符一致；英文目录除语言自称外无 CJK、无全角标点；`index.html` 在 `I18N-FALLBACK` 块外无中文且所有 `data-i18n` / `data-i18n-attr` 键存在；`app.js` 兜底块与中文 `h5.*` 字典逐值一致、块外无中文、字面量键存在；`style.css` 注释外无中文；`src/**/*.py` 与 `app.py` 业务字符串无中文（`_BUILTIN_ZH` 与带 `# i18n-allow: <原因>` 的旧兼容字段白名单除外）；比较、成员判断、`replace` 等逻辑耦合中文即使带白名单也直接失败。
- **自动化测试**：`tests/test_i18n.py`、`test_i18n_m1.py`、`test_i18n_m2.py`、`test_i18n_m3.py`、`test_i18n_m4.py` 覆盖基础设施、服务端消息/日志代码化、桌面端控件与紧凑布局、H5 字典/标记/兜底/语言写回、英文审校与门禁脚本自身回归。
- **截图矩阵（M4）**：电脑端 9 类状态 × 2 语言 × 2 主题 = 36 张；手机端 7 类状态 × 2 语言 × 2 主题 = 28 张；真实 Edge 无头 + 真实 Tk 窗口渲染，390×844 无横向溢出，940×640 与 1060×740 下英文不截断，验收记录见 `../VOBE-多语言拓展-M0验收记录.md` 第 17–20 节。
