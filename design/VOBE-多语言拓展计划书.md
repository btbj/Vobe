# VOBE 多语言拓展计划书

> 依据：`design/system/VOBE-设计系统.md`（下称「设计系统」）、`design/system/VOBE-组件规范与验收清单.md`（下称「验收清单」），以及 `C:\Dev\Vobe\vobe` 当前实现（2027-01-02 复核，**v1.4.4** 基线，95 项单元测试通过）。
> 性质：**只做方案规划，不改仓库代码**。落地时按本文里程碑推进，完成后回写设计系统与验收清单。
>
> **本次复核更新**：① 热键弹窗已改名为「语音输入热键」，仅保留交互模式（按住说话 / 单击切换）与组合键，不再提供触发类型下拉；② 右栏配置实际只有 4 个设置行，已无「平台能力边界」块；③ 补齐 `src/core/rt_output.py` 文案，并改为保留现有 WS `code` / 实时输出 `error_code` 的兼容策略（新增消息键统一用 `message_code`）；④ 补充所有「把中文文案当逻辑判断」的实际位置（路由文案标记、平台自检子串判断等）；⑤ 按实测修正 `app.js` 统计、macOS/Linux 自检项差异与版本号；⑥ 已敲定原 §10 的全部待拍板事项（中/英首发且不同期加繁体、手机语言跟随电脑端、日志需英文且关键日志事件代码化、顶栏单按钮直切、英文机翻初稿 + 术语表统一 + 人工审校定稿），并补充 §3.8「日志事件代码化」方案。`design/system/` 与 `design/prototype/` 中仍有旧版「触发类型 / 平台能力边界 / 语音输入法热键」描述，不在本次改动范围内，建议多语言落地时一并回写。

---

## 0. 结论摘要

**已确定方案：中 / 英双语先行（`zh-CN` 简体中文 + `en-US` 英文；默认回退语言 `en-US`，`auto` 下仅系统主语言为中文时优先 `zh-CN`；不同期加繁体中文），采用「前端字典 + 后端消息代码化 + 电脑端单一语言权威源 + 关键日志事件代码化」。**

| 决策点 | 已确定方案 |
| --- | --- |
| 首发语言 | `zh-CN`（简体中文）+ `en-US`（英文，默认回退）；**不同期加繁体中文**；`auto` 下仅系统主语言为中文（`zh*`）时优先 `zh-CN`，其余语言回退 `en-US`；字典键用 BCP-47，仅结构预留第三语言 / `zh-TW` |
| 语言权威源 | 电脑端 `config.json` 新增 `"locale": "auto" \| "zh-CN" \| "en-US"`，与 `"theme"` 同级 |
| 切换入口 | 电脑端顶栏**单按钮 `中 / EN` 直切**（显示当前语言）；手机端设置抽屉新增「语言」行，经 WebSocket `config_set` 写回电脑端 |
| 手机端语言来源 | 跟随电脑端（`/api/status` 下发生效语言），手机不单独持久化，两端永远一致；手机可切但写回电脑端，不做本地覆盖 |
| 服务端消息 | WS 错误、默认麦克风状态、权限、驱动、最近指令、实时输出等由「中文成句」改为 `message_code + params`，保留现有 `code` / `error_code` 与 `message` 兼容旧页面 |
| 日志正文 | **需要英文日志**：关键日志改为事件代码（`log.*` + params）按当前 locale 渲染，**不做逐句翻译**；原始异常/堆栈等技术载荷保持原样（详见 §3.8） |
| 英文定稿 | 机翻初稿 + 术语表统一 + 一轮人工审校定稿 |
| 预估规模 | 约 **480 条文案键**（含约 50 条日志事件键；中英各一份）；**10.5–12 人日**（单人，含英文审校与双主题回归） |

**原 §10 待拍板事项已全部敲定**：① 首发 `zh-CN + en-US`（默认回退 `en-US`，仅系统中文优先 `zh-CN`），不同期加繁体；② 手机端跟随电脑端、设置抽屉可切但写回电脑端；③ 日志正文需要英文，关键日志用事件代码而非逐句翻译；④ 顶栏单按钮 `中/EN` 直切；⑤ 英文文案按「机翻初稿 + 术语表统一 + 人工审校」定稿（详见 §10）。

---

## 1. 目标、范围与约束

### 1.1 目标

1. 电脑端 Tkinter 看板、手机端 H5、系统托盘、全部弹窗/抽屉/提示条，所有用户可见文案可在中 / 英之间即时切换，不重启进程、不刷新页面、不断开连接。
2. 语言与主题（日 / 夜）正交组合：2 语言 × 2 主题 × 2 端全部成立。
3. 不丢失任何既有功能；不虚构未实现能力；不破坏设计系统已定的布局、字体、色板与验收边界。
4. 建立可检查的质量门禁：键对齐、占位符一致、无硬编码中文残留。

### 1.2 覆盖范围（整个项目的用户可见界面）

| # | 界面 / 载体 | 代码位置 | 说明 |
| --- | --- | --- | --- |
| 1 | 电脑端看板：顶栏、左栏「输入源 · 手机」、中栏「路由 · 音频链路」、右栏「本机通道 · 配置」 | `src/dashboard.py` | Tkinter 原生控件 |
| 2 | 电脑端驱动卡与引导区（就绪 / 部分匹配 / 缺失 / 不支持） | `src/dashboard.py`、`src/core/driver_check.py` | 含下载链接、复制命令、卸载/确认 |
| 3 | 电脑端弹窗：语音输入热键弹窗、确认弹窗、通知弹窗、悬停 tooltip | `src/dashboard.py` | `Toplevel` 自绘控件；热键弹窗仅交互模式 + 组合键，无触发类型下拉 |
| 4 | 电脑端抽屉：诊断日志、链路自检（17 项基线 + 平台专属项：Linux 固定 2 项；macOS 常态 1 项，框架加载异常时追加 1 项） | `src/dashboard.py` | 含标题栏摘要、事件化日志正文、格子、详情 |
| 5 | 系统托盘：菜单项、图标悬停标题、隐藏提示通知 | `src/dashboard.py`（pystray） | 按窗口显隐切换「隐藏 / 显示主界面」 |
| 6 | 手机端 H5：状态条、banner、触控板、滚轮条、6 个快捷键、电平条与语音按钮、设置抽屉（8 行设置）、重连按钮 | `static/index.html`、`static/app.js`、`static/style.css` | 单页原生 HTML/CSS/JS（三文件，无构建工具）；`style.css` 仅注释含中文 |
| 7 | 运行时消息：WS 错误、鉴权失败原因、实时输出异常、默认麦克风切换状态、平台权限、最近键鼠指令 | `src/server.py`、`src/core/platform/*.py`、`src/core/rt_output.py` | 现为中文成句，被两端直接渲染 |
| 8 | 快捷键显示名（6 个默认键帽） | `src/config.py` `_default_shortcuts()`、`static/app.js` | 默认标签现为中文 |
| 9 | 窗口标题 / 托盘标题 / 通知 / 无障碍 `aria-label` `title` | `dashboard.py`、`static/index.html`、`app.js` | 易漏项，纳入清单 |

### 1.3 不做的事（本期明确排除）

- **不做**仓库文档（README、docs、`design/`）、启动脚本 `启动VOBE.bat`、测试代码注释的逐句翻译。
- **日志不做逐句翻译**：按 §3.8 把关键日志改为事件代码（`log.* + params`），按当前语言渲染；原始异常字符串、堆栈、对象 id 等技术载荷保持原样。CLI 启动日志（`src/main.py` logger 控制台输出）中的关键事件同样走事件代码表。
- **不做** RTL 从右到左布局、不做阿拉伯语/希伯来语。
- **不做** 阿拉伯数字与设备名、品牌名（VOBE、VB-Cable、BlackHole 2ch、CABLE Input/Output、微信输入法、豆包输入法、PulseAudio、Windows/macOS/Linux）的意译。
- **不做** 语音识别/翻译能力本身，不引入云端翻译，不新增账号或语言云同步。
- **不做** 繁体中文与第三语言落地（仅预留 `zh-TW` / 第三语言结构），不在本期引入 gettext `.mo`、ICU、前端 i18n 框架或构建工具。

### 1.4 必须遵守的约束（来自设计规范与项目真实情况）

- 设计系统 §3.1：界面字族 `"Segoe UI","PingFang SC","Microsoft YaHei",system-ui`，等宽 `Consolas/Menlo/Cascadia Mono`；Tkinter 只接受单一字族，按平台取栈内首选。**多语言不改字族栈，英文界面沿用同一 UI 字族**。
- 设计系统 §3.3：设备名超长尾部截断（`…`），不换行，完整名放 tooltip；本次需把该规则扩展到所有英文文案。
- 设计系统 §4.2：窗口 1060×740、最小 940×640；左右栏 300 / 最小窗 264，中栏弹性。**英文平均比中文宽 60%–100%，是本方案最大布局风险**。
- 设计系统 §5：组件形态、圆角、描边、按钮分层不变；语言切换只换文字，不新增卡片、不改栅格。
- 设计系统 §8.2 与当前代码：Tkinter 主题通过「按 token 重建主体界面」实现（实际链路为 `toggle_theme()` → `_apply_theme()` → `_rebuild_ui()`），**语言切换复用同一重建机制**。
- 设计系统 §9 的无构建工具约束，结合当前实际：H5 为原生 HTML/CSS/JS 三文件（`static/index.html`、`static/style.css`、`static/app.js`），不引入构建工具；主题由 `localStorage.vobe-theme` + `prefers-color-scheme` 决定，并在系统夜间模式下显式设置 `color-scheme` 防止日间模式被浏览器压暗。
- 设计禁区：无玻璃拟态、紫色渐变、霓虹、Emoji 图标；不虚构未实现能力。

---

## 2. 现状盘点

### 2.1 文案分布（AST 统计，不含注释与 docstring）

| 文件 | 中文字面量（实测） | 主要区域 | 性质 |
| --- | ---: | --- | --- |
| `src/dashboard.py` | **330** 条（289 个去重） | 顶栏+三栏布局、设置行、驱动卡、语音输入热键弹窗、日志抽屉、状态渲染、驱动引导、链路自检 | 静态 UI 标签、状态文案、自检说明、弹窗正文 |
| `static/index.html` | **39** 处（36 个去重片段） | 状态条、banner、触控板提示、滚轮条、语音区、设置抽屉 | 静态 HTML 文本 + `title`/`aria-label` |
| `static/app.js` | **146** 处（117 个去重片段，含少量注释） | 状态机、权限/输出/收尾分支、banner、设置项读写、热键显示 | 动态拼接文案、模板字符串 |
| `src/server.py` | 86 条（logger 除外） | WS/HTTP 错误、默认麦克风状态、最近指令、实时输出完成态、权限透传 | **后端直接输出中文成句**，经 WS / REST 下发到两端 |
| `src/core/rt_output.py` | 28 条 | 实时输出依赖缺失、设备打开/写入失败、缓冲溢出、解码失败等 `error` 文本 | 带 `error_code` 的中文成句，经 `audio.rt_output.error` 下发到两端 |
| `src/core/platform/*.py` | windows_audio 18 · macos 21 · linux 25 · windows 2 | `switch_default_input` / `restore_default_input` / `permission_status` 返回的 `message` | 同上：状态文案即函数返回值 |
| `src/core/driver_check.py` | 31 条 | 驱动检测结果 `message`、`hint` | 同上 + 部分日志 |
| `src/config.py` | 8 条 | `_default_shortcuts()` 六个中文标签（复制/粘贴/回车/退格/切换窗口/Esc） | **配置数据默认值**，经 `/api/status` 下发给 H5 渲染键帽，并作为「最近键鼠指令」回传 |
| `src/main.py` | 10 条 | CLI logger | 关键启动事件走 `log.*` 事件代码并按当前 locale 渲染；原始技术文本不译 |
| `src/core/platform/*.py`、`src/server.py`、`src/dashboard.py` 的日志调用 | 另有约 50 处 `append_log(...)` 与约 60 处 `logger.*(...)` 中文成句 | 诊断日志抽屉、控制台关键日志 | 按 §3.8 改为 `log.*` 事件键 + params，不作逐句翻译；原始异常/堆栈原样带入 |

> 当前基线：v1.4.4，共 95 项单元测试、12 个测试模块（均含中文断言/测试数据）全部通过；多语言改造后应保持全绿。`static/style.css` 仅有注释含中文，无界面文案。诊断日志抽屉当前只消费 `dashboard.append_log()` 的中文成句（`_log_queue` → `_append_log_main`），服务端 `logger` 只写控制台；日志事件化需同时覆盖抽屉与关键服务日志（§3.8）。

### 2.2 决定方案形态的技术事实

1. **三处语言资源各自为政**：桌面在 `dashboard.py` 构造函数里写死，手机在 `index.html` 静态文本 + `app.js` 字符串里写死，服务端又各自吐中文成句。没有一处集中字典，也没有任何 `locale` 概念（全仓 grep 为 0）。
2. **「显示成句」同时承担协议职责**：例如 `default_input.message`、`platform_permission.message`、`audio_driver.message`、`audio.rt_output.error`、WS `error.message`、`last_instruction`，以及看板 `_format_audio_routing` 生成的「（不可用）」「（输出关闭）」「（配置）」「未识别」标记，都是中文句子/后缀，手机端与看板直接 `.textContent = msg.message`、`str(...)` 或字符串子串判断使用。**多语言必须先把「状态码」与「显示文本」拆开**，否则英文用户看到的仍是服务端中文，且相关判断会失效。
3. **Tkinter 已有成熟的主题重建链路**：`toggle_theme()` → `_apply_theme()` → `_rebuild_ui()` 销毁并重建全部控件，保留抽屉折叠状态、重绘二维码与自检格。语言切换可复用同一条链路，不需要新机制。
4. **多处把「中文显示文案」当成逻辑判断**（最危险的回归点，已按当前代码核对）：
   - `_style_hotkey_button`：`disabled = text in ("未启用", "")` 用显示文本判断禁用态；
   - `_describe_hotkey` 返回「未启用 / {hotkey} · 按住|单击」成句；`_pretty_hotkey` 返回「右」前缀与「未绑定」，均会被后续样式/逻辑消费；
   - `_make_drawer_toggle`：`if title == "诊断日志"` 决定提示语与计数区；`_update_toggle_arrow` 目前用 `toggle is self._log_toggle` 判断而不是比较标题（但仍是隐式身份判断，建议改为显式 `kind="log"|"selfcheck"`）；
   - 热键弹窗：`self.MODES = [("按住说话","hold"),("单击切换","toggle")]`，`mode_var` 存中文标签，`mode_name_by_code` / `mode_map` 互查；弹窗已移除「触发类型」标签与 `CanvasSelect` 下拉，`CanvasSelect` 类虽保留在 `dashboard.py` 中但当前无调用；
   - `_format_audio_routing` 生成带中文括号后缀的展示串，`_refresh_audio_route` 再用 `"输出关闭" in out_text`、`"未识别" in in_text` 判断状态，并 `.replace("（不可用）"/"（输出关闭）"/"（配置）")` 清洗设备名；
   - `_platform_extra_diagnostics` 通过 `permission.message` / `default_input.message` 的中文子串做判断，如 `"检测失败"`、`"框架"`、`"找不到"`、`"Wayland"`、`"无法连接"`，以及依赖消息内含 `"SwitchAudioSource"` / `"pactl"` 判断 CLI 是否缺失。
   这些都必须先重构为 `code / 枚举 / 布尔 / 结构化字段`，再接字典，否则英文一上线逻辑即断。
5. **H5 以 `/api/status` 轮询 + WS `config` 消息同步状态**：手机端每几秒拉一次 `/api/status` 并执行 `applyConfigToUI()`，语言字段可以随该轮询自然同步；WS `config_set` 已有写回 `config.json` 的通道（当前接受 `mouse` 的 `sensitivity`/`wheel_ratio`/`inertia`、`ime.voice_mode`、`audio.auto_switch_input`），语言可照同一路径上报。当前 `config` 响应载荷字段为 `mouse`、`shortcuts`、`ime`、`default_input`，不含 `audio`。
6. **日志分为两条链路且当前均为中文成句**：电脑端诊断日志抽屉只显示 `dashboard.append_log()` 写入的内容（约 50 处调用，经 `_log_queue` 进入 `_append_log_main`，上限 400 行），服务端 `logger.*()` 只输出到控制台（约 60 处调用，见 `src/server.py`、`src/core/platform/*.py`、`src/core/rt_output.py` 等）。按已敲定决策，日志需要英文：必须将关键日志改为事件代码并按当前 locale 渲染，不能逐句翻译；抽屉需保存结构化日志条目以支持切换语言后重绘（详见 §3.8）。

### 2.3 语言相关代码位置索引（实施时对照）

| 主题 | 位置 |
| --- | --- |
| 配置默认值 | `src/config.py` `DEFAULT_CONFIG`（已有 `theme: "auto"`） |
| 托盘 | `dashboard.py` `_start_tray()`（`pystray.MenuItem` 两处、`pystray.Icon(..., "VOBE · 手机遥控器", menu)`）、`hide_main_window()` 的 `tray.notify(...)` |
| 弹窗默认按钮 | `dashboard.py` `_confirm_dialog(..., confirm_text="确认")`、`_notice_dialog` |
| 热键弹窗 | `dashboard.py` `open_hotkey_dialog()` 全部标签（已移除「触发类型」与 `CanvasSelect` 下拉，仅保留交互模式与组合键）、`CanvasHotkeyInput(placeholder="点击后按下组合键")` |
| 驱动卡与引导 | `dashboard.py` `_build_driver_card` / `render_driver` / `_driver_palette`；`core/driver_check.py` `message` |
| 链路自检 | `dashboard.py` `_build_diagnostics()`（17 项）与 `_platform_extra_diagnostics()`（Linux 2 项；macOS 常态 1 项、框架加载异常时 2 项）、`_render_strip` / `_show_tooltip` |
| 日志抽屉 | `dashboard.py` `_build_log_bar()`、`_make_drawer_toggle()`、`_update_toggle_arrow()`、`append_log()`、`_append_log_main()`、`_drain_ui_events()`；日志调用点见 `dashboard.py` 约 50 处 `append_log(...)`，服务端关键日志见 `server.py` / `platform/*.py` / `rt_output.py` 的 `logger.*` |
| 最近指令来源 | `server.py` `_record_instruction("左键单击"/"右键单击"/"滚轮滚动")`；按键取手机上报 `label`（默认快捷键中文标签），语音热键取 `ime_voice_start` 的 `label`（`语音热键：...`） |
| 默认麦克风状态 | `core/platform/windows_audio.py`、`macos.py`、`linux.py` 的 `_status` 返回值；Windows 为「默认麦克风：{device}」「默认麦克风已恢复：{device}」，macOS/Linux 为「默认麦克风已切换为 {device}」「默认麦克风已恢复为 {device}」 |
| 实时输出异常 | `core/rt_output.py` 的 `_error` / `_error_code`；现有错误码 `rt_overflow`、`rt_write_error`、`rt_device_missing`、`rt_missing_dependency`、`rt_decode_error`、`rt_device_open_failed` |
| 平台权限 | `server.py` `permission_status()` 返回值；macOS 辅助功能、Linux Wayland 提示 |
| H5 静态文本 | `static/index.html`（含 `title` / `aria-label`）；`static/style.css` 无用户可见文案 |
| H5 动态文本 | `static/app.js`：`refreshTopStatus` / `refreshUiState` / `updateMicButton` / `imeTagText` / `showBanner` / `applyAudioState` / `applyStatusToUI` / `applyConfigToUI` / `renderShortcuts` / `prettyHotkey`（「右」前缀、未绑定）；`triggerNames` 保留旧版触发名映射 |
| 快捷键默认标签 | `config.py` `_default_shortcuts()`；服务端 `_public_status_payload().shortcuts` |

---

## 3. 多语言架构设计

### 3.1 语言清单、解析与回退

- 支持列表：`zh-CN`、`en-US`；默认回退语言为 `en-US`；配置值 `"auto"` 表示跟随系统。**本期不同期上线 `zh-TW` 繁体中文**，仅在解析与资源结构上预留（后续新增 `zh-TW.json` 即可，不改代码）。
- `auto` 解析顺序：系统 UI 语言（Windows `GetUserDefaultUILanguage` / macOS `NSLocale` / Linux `LC_MESSAGES`）→ 仅按主语言子标签匹配：`zh*` → `zh-CN`（**仅系统语言为中文时界面优先中文**），其余（`en*`、其他未支持语言、空/识别失败）统一回退 `en-US`。
- 显式配置 `zh-CN` / `en-US` 始终优先于系统语言，不受 `auto` 规则影响。
- 非法或缺失的 `locale` 值：启动时静默修正为 `"auto"` 并记一条日志，不弹错；随后按上述 `auto` 规则解析（中文系统 → `zh-CN`，其余 → `en-US`）。直接调用 `set_locale()` / `messages_for()` 传入不受支持的值（如 `fr-FR`、`zh-TW`）时回退 `en-US`。
- H5 不做独立系统语言判断：直接使用服务端下发的生效语言（理由见 §3.2）；`/api/i18n/{locale}` 拉取失败时的页面内嵌中文兜底属于异常兜底，不是语言选择回退。

### 3.2 语言权威源与切换链路

```
                 ┌──────────────── 电脑端 Tkinter 看板 ────────────────┐
                 │ 顶栏 [中/EN] 按钮 ──► set_locale(locale)            │
                 │        │ 写 config.json（locale=zh-CN / en-US）      │
                 │        └─► _rebuild_ui()（复用主题重建链路）        │
                 └───────────────┬────────────────────────────────────┘
                                 │ 同一份 cfg 对象
                    ┌────────────▼─────────────┐
                    │ server：resolve_locale()  │──► /api/status 增加 locale / available_locales
                    │  WS config 载荷增加 locale │──► /api/i18n/{locale} 下发 H5 字典
                    └────────────┬─────────────┘
                                 │ 手机端轮询 /api/status 发现 locale 变化
                    ┌────────────▼─────────────┐
                    │ H5：拉取字典 → applyLocale() 重渲染静态 + 动态文案 │
                    │ 设置抽屉「语言」行 ──WS config_set{locale}──► 写回电脑端
                    └──────────────────────────┘
```

- 桌面端切换：写 `config.json` → 立即重建界面 → 托盘菜单/标题同步刷新（`tray.update_menu()`）。
- 手机端切换：设置抽屉点选 → 发 `config_set` → 服务端写 `config.json`、回 `config` 载荷；随后 `/api/status` 轮询带来新 `locale`，桌面端轮询 `/api/local/status` 也会感知并重建。两端最终一致，不存在双份状态。
- 与主题的差异：主题是「本机观感」，H5 自己存 `localStorage`；语言是「界面语言」，同一局域网里由电脑端统一决定更符合真实使用（手机只是这台电脑的遥控器）。

### 3.3 文案三层模型

| 层 | 例子 | 处理方式 |
| --- | --- | --- |
| A. 静态 UI 文案 | 栏目标题、按钮、设置行、自检项 label/detail、弹窗正文、banner、aria-label | 全部进字典，`t("key")` 引用 |
| B. 运行时状态消息 | WS 错误、默认麦克风状态、权限状态、驱动状态、实时输出状态、最近指令、上行状态 | 后端改为 `message_code + params`（保留现有 `code` / `error_code` 与 `message`）；显示端用字典翻译 |
| C. 不翻译内容 | 设备名、错误码（`RT_OUTPUT_ERROR`、`AUTH_FAILED`、`PARTIAL_MATCH`）、地址与 IP、配对码、版本号、快捷键键名（Ctrl/Shift/Enter…）、品牌名、用户自定义快捷键 label、原始异常字符串/堆栈/技术载荷 | 原样渲染或等宽显示，不查字典 |
| D. 运行日志 | 诊断日志抽屉正文与关键服务日志（启动、连接/鉴权、音频、热键、默认麦克风、实时输出、落盘、驱动、配置保存、错误） | 关键日志用 `log.<区域>.<事件>` 事件代码 + params 按当前 locale 渲染；不做逐句翻译；原始异常/堆栈/对象 id 原样保留（详见 §3.8） |

### 3.4 资源文件与键规范

**目录（单一来源，两端共用）：**

```
src/i18n/
├── __init__.py          # t(key, **params)、set_locale()、get_locale()、可用语言列表
├── formatter.py         # 占位符与复数选择
└── locales/
    ├── zh-CN.json
    └── en-US.json
```

- JSON 结构：扁平点分键（便于 diff 与扫描），值为字符串；不允许嵌套数组，复数用显式后缀键。
- 键命名：`<区域>.<组件>.<元素>[.<态>]`，区域限定 `top` / `left` / `route` / `config` / `driver` / `modal` / `drawer` / `tray` / `h5` / `err` / `msg` / `diag` / `instr` / `log`。
  示例：`top.status.waiting`、`left.pair.rotate`、`config.hotkey.disabled`、`diag.startup.label`、`h5.voice.hold`、`err.device_busy`、`diag.sum.ok`、`log.app.started`、`log.pair.rotated`、`log.rt.error`。
- 占位符：`{name}`、`{count}`、`{device}`、`{keyword}`、`{code}`、`{detail}`；**不允许位置参数**，替换只做一次，缺失参数保留占位符不崩溃。
- 复数：英文最小规则 `key#one` / `key#other`，中文只写 `key#other`；由 `formatter` 依据 `count`（英文 `1` 取 one）选择。适用：`Frames`、`clients connected`、`errors / warnings / ok`。
- 字典加载：启动时一次性载入全部语言（含日志事件键单份约 40–50 KB，仍无需懒加载）；缺键回退顺序 `当前语言 → en-US（默认回退）→ 键名本身`，并把缺键写入日志便于扫描。
- 禁止：在组件代码里写死可见文案或拼接整句（如 `"分片 " + str(n)` 改为 `t("msg.frames", count=n)`）。

### 3.5 服务端消息代码化（改造前后对照）

> **现状兼容前提**：协议里已有一部分机器码——WS `error.code`（`audio_busy` / `audio_not_owner` / `audio_stale` / `voice_busy` / `voice_not_owner`）与实时输出 `error_code`（`rt_overflow` / `rt_write_error` / `rt_device_missing` / `rt_missing_dependency` / `rt_decode_error` / `rt_device_open_failed`），前端与测试已依赖。本次**不改这些字段的原值与语义**，统一新增 `message_code`（字典键）与 `params`，`message` 继续按当前语言渲染。注意 `audio_busy` 同时承载「另一设备正在进行语音输入」和「另一设备正在使用语音热键」两种文案，需要新增 `reason`（或 `message_code` 区分）才能正确翻译。

| 现有中文成句 / 已有机器码（来源） | 新 `message_code` | `params` | 中文示例 | 英文示例 |
| --- | --- | --- | --- | --- |
| 另一设备正在进行语音输入（`audio_busy` / `voice_busy`） | `err.voice_busy` | — | 另一设备正在进行语音输入 | Another device is using voice input |
| 另一设备正在使用语音热键（`audio_busy`） | `err.hotkey_busy` | — | 另一设备正在使用语音热键 | Another device is using the voice hotkey |
| 非当前录音持有者，已忽略结束请求（`audio_not_owner`） | `err.not_owner` | — | … | Not the current recording owner; end ignored |
| 录音编号不匹配，已忽略过期结束请求（`audio_stale`） | `err.stale_session` | — | … | Recording ID mismatch; stale end ignored |
| 非当前语音持有者，已忽略热键释放（`voice_not_owner`） | `err.not_ime_owner` | — | … | Not the current voice owner; hotkey release ignored |
| 未知指令 / 无效 JSON / 内部错误（目前无 code） | `err.bad_message` / `err.bad_json` / `err.internal` | `{type}` | … | Unknown command: {type} / Invalid JSON / Internal error |
| HTTP 403/429 文本（仅本机可访问 / 来源校验失败 / 尝试次数过多，请稍后再试） | `err.local_only` / `err.bad_origin` / `err.rate_limited` | `{seconds}` | … | … |
| `default_input.message`：未启用自动切换 | `msg.di.off` | — | 未启用自动切换 | Auto-switch off |
| 未配置虚拟麦克风关键字 / 未配置默认麦克风关键字 | `msg.di.no_keyword` | — | … | No virtual mic keyword configured |
| 未找到虚拟麦克风（{keyword}）/ 未找到名称包含… | `msg.di.not_found` | `keyword`、`preview` | … | Virtual mic not found ({keyword}) |
| 默认麦克风已是 {device} | `msg.di.already` | `device` | … | Default mic is already {device} |
| 默认麦克风：{device} / 默认麦克风已切换为 {device} | `msg.di.switched` | `device` | … | Default mic: {device} |
| 切换默认麦克风失败：{detail} / 切换默认录音源失败：{detail} | `msg.di.switch_failed` | `detail` | … | Failed to switch default mic: {detail} |
| 默认麦克风已恢复：{device} / 默认麦克风已恢复为 {device} | `msg.di.restored` | `device` | … | Default mic restored: {device} |
| 恢复默认麦克风失败：{detail} | `msg.di.restore_failed` | `detail` | … | … |
| 缺少原默认麦克风记录 / 未改动默认麦克风 | `msg.di.no_saved` / `msg.di.untouched` | — | … | … |
| 平台权限：macOS 辅助功能未授权 / Linux Wayland 不支持注入 / 检测失败 | `msg.perm.<platform>.<state>` | `detail` | … | … |
| 驱动：未检测到桥接组件 / 仅识别到部分端点 | `driver.state.missing` / `driver.state.partial` | `name`、`missing` | … | … |
| 最近指令：按键 {label} / 左键单击 / 右键单击 / 滚轮滚动 / 语音热键标签 | `instr.key` / `instr.mouse.left` / `instr.mouse.right` / `instr.wheel` / `instr.hotkey` | `label`、`combo` | … | Key {label} / Left click / … / Voice hotkey: … |
| 实时输出状态：完成 / 超时强制停止 / 实时输出异常 / 无实时输出会话 | `msg.rt.finished` / `msg.rt.timeout` / `msg.rt.error` / `msg.rt.no_session` | `detail`、`code` | … | … |
| `rt_output.error`：缺少依赖 / 打开输出设备失败 / 写入输出设备失败 / 实时输出缓冲溢出 / 未找到音频流 / 解码失败（已有 `rt_*` `error_code`） | `rt.error.<error_code>` | `detail`、`reason` | … | … |

**兼容策略（关键）：**

- 服务端返回的每个消息对象**同时**携带新字段 `message_code`、`params`，以及按当前 `locale` 渲染好的 `message` 字符串。新桌面端与新 H5 优先读 `message_code + params` 本地翻译；旧缓存页面/旧桌面读到 `message` 仍可显示（只是语言跟随服务端当前设置）。
- **保留现有机器码**：WS `error.code`（`audio_busy`、`audio_not_owner`、`audio_stale`、`voice_busy`、`voice_not_owner`）和实时输出 `error_code`（`rt_*`）原值不动；测试和旧页面若断言这些字段继续成立。`audio_busy` 的两种文案用 `message_code` / `reason` 区分，不拆旧 `code`。
- `audio_driver.message`、`platform_permission.message`、`default_input.message` 保留同名字段，并新增 `message_code` / `params`；平台自检里基于中文子串的判断必须改为读取结构化字段（如 `platform_permission.ok/code`、`default_input.cli_missing` / `code`），不能继续匹配 `message` 文本。
- 内部状态 `rt.state` 等英文枚举不进 UI 原文，一律经 `msg.rt.<state>` 映射。

### 3.6 接口与配置改动

| 位置 | 现状 | 改动 |
| --- | --- | --- |
| `config.json` / `DEFAULT_CONFIG` | `"theme": "auto"` | 新增 `"locale": "auto"`（取值 `auto` / `zh-CN` / `en-US`）；`config.example.json` 同步注释 |
| `GET /api/status` | 无语言字段 | 增加 `"locale": "zh-CN"`（实际生效值）、`"available_locales": ["zh-CN","en-US"]` |
| `GET /api/local/status` | 同上 | 继承上述字段 |
| `GET /api/i18n/{locale}` | 不存在 | 新增：返回 `{"locale":"zh-CN","messages":{...}}`，仅允许 `available_locales`，带 `Cache-Control: no-cache` 与 `Content-Type: application/json; charset=utf-8`；不需鉴权（与 `/api/status` 同为公开只读，不含任何本机信息） |
| WS `config` 载荷 / `config_set` | `config` 响应当前返回 `type`、`mouse`、`shortcuts`、`ime`、`default_input`；`config_set` 接受 `mouse`、`ime.voice_mode`、`audio.auto_switch_input` | `config` 载荷增加 `locale`（生效语言）与 `locale_setting`（`auto` 或具体值）；`config_set` 接受 `{"locale":"en-US"}` 并 `save_config`；回包带新 `locale` 与 `saved` |
| WS `error` 消息 | 已有 `{"type":"error","code":"audio_busy"...,"message":"…"}`（部分错误无 `code`） | 保留现有 `code` 原值，新增 `message_code`、`params`；`message` 保留为当前语言渲染结果；无 `code` 的路径补 `message_code` |
| 快捷键 `web.shortcuts` | `[{label, code}]`，默认 label 中文 | 增加可选 `"id"`（`copy/paste/enter/backspace/switch_window/escape`）；显示名：有 `id` 走字典 `h5.key.<id>`，无 `id` 用用户 `label` 原文。兼容旧配置：按 `code` 与内置默认匹配推断 `id`，匹配不到才显示原 label |

### 3.7 字典分发：为什么 H5 从接口取而不是复制两份 JSON

- 设计系统 §9 规定 H5 无构建工具；当前实际为 `static/index.html`、`static/style.css`、`static/app.js` 三文件。把字典再拷一份到 `static/` 会出现「桌面改了字典、手机没跟上」的双源漂移。
- `/api/i18n/{locale}` 由同一后端进程从 `src/i18n/locales/` 读取，**中文与英文只维护一份**；手机端首屏 `await fetch('/api/i18n/' + locale)` 后渲染，失败时退回页面内联的中文兜底（异常兜底；正常语言解析默认回退 `en-US`，仅少量关键文案，避免白屏）。
- 打包：`VOBE.spec` 的 `datas` 增加 `src/i18n/locales/*.json`；冻结态从 `_MEIPASS` 读取（与 `static/`、`assets/` 同规则），启动自检加入「字典文件存在且条数 > 0」，缺失即记错误日志并回退对应语言的内置最小字典（英文默认回退 `_BUILTIN_EN`，中文源语言 `_BUILTIN_ZH`）。**这是 PyInstaller 打包最常见的坑，列入 M0 验收。**

### 3.8 日志事件代码化（已敲定：日志正文需要英文）

**原则**：日志正文在英文界面必须显示英文，但**不做逐句翻译**；把关键日志改为稳定的事件代码 + 参数，由字典按当前 `locale` 渲染。原始异常字符串、堆栈、对象 id、设备名等技术载荷保持原样。

- **事件记录模型**：新增 `log_event(code, level="info", **params)`（或 `append_log(code, **params)` 兼容入口），日志条目以结构化对象缓存：
  ```
  {"ts": "12:34:56", "level": "info", "code": "log.pair.rotated", "params": {"code": "123456"}}
  ```
  渲染格式沿用现有抽屉前缀 `[HH:MM:SS]` + `t(code, **params)`；原始日志文本走 `append_log_raw(text)` / `log_raw`，不查字典。
- **字典键规范**：统一使用 `log.<区域>.<事件>`，例如：
  - 应用/服务：`log.app.started`、`log.server.ready`、`log.tray.enabled`、`log.tray.hidden`、`log.server.error`
  - 配对/二维码：`log.qr.generated`、`log.qr.failed`、`log.pair.rotated`、`log.pair.rotate_failed`
  - 配置/音频：`log.save.enabled`、`log.save.disabled`、`log.save.cleared`、`log.save.clear_failed`、`log.hotkey.updated`、`log.mic.auto_on`、`log.mic.auto_off`、`log.config.saved`
  - 驱动：`log.driver.copied`、`log.driver.uninstalled`
  - 错误模板：`log.action_failed`（`"{action}" failed: {detail}`，`detail` 原样带入）
- **服务端关键日志**：`src/server.py`、`src/core/platform/*.py`、`src/core/rt_output.py`、`src/main.py` 的 `logger.info/warning/exception` 调用中的关键事件（启动/证书/配对成功失败/限流/设备连接断开/录音开始结束/语音热键按下释放失败/默认麦克风切换恢复/实时输出异常/配置保存/落盘清空/驱动卸载等）改为事件代码 + params，由日志格式化器按当前 locale 渲染 `message`；`exc_info` 堆栈和原始 `detail` 原样保留。低价值的调试痕迹（对象 id、`_server_thread 进入` 等）建议降级为 `DEBUG` 或移除，不进入用户可见抽屉。
- **电脑端诊断日志抽屉**：
  - `_log_queue` 改传结构化日志条目而不是预渲染字符串，避免跨线程渲染语言不一致。
  - `_append_log_main` 渲染 `[HH:MM:SS] {localized}`；`LOG_MAX_LINES = 400` 上限内保存结构化条目（如 `self._log_entries`）。
  - 切换语言触发 `_rebuild_ui()` 时，按新 locale 重绘缓冲中的历史日志条目，保证日志正文语言与界面一致；原始 `raw` 条目保持原样。
  - 兼容旧调用：`append_log("中文原始串")` 若无法映射事件键则按 raw 文本显示并记一次开发警告，避免运行中断。
- **不纳入翻译的日志**：Python 异常堆栈、底层库报错原文、证书/路径/设备名/对象 id、调试转储（如 `_cert_debug`）原样保留；不因多语言改变日志级别、过滤规则或落盘行为。
- **验收**：英文界面下日志抽屉与关键控制台日志无中文模板句残留（除原始异常/设备名）；中英切换后历史日志随当前语言重绘；日志模板与消息 `message_code` 共用同一 `t()` 与复数规则。

---

## 4. 电脑端 Tkinter 落地

### 4.1 切换入口与交互

- 位置：顶栏右侧，主题按钮与「隐藏主界面」之间，新增一个 36–40px 的 ghost 按钮，文案 `中` / `EN`；**已确定显示当前语言**（中文界面显示 `中`，英文界面显示 `EN`，悬停 tooltip「切换语言 / Switch language」）。
- 交互：点击在中 / 英两语言间即时直切，不做下拉；后续扩展第三语言时再升级为弹窗选择。
- 顶栏顺序（右→左）：`隐藏主界面` · [语言 中/EN] · [主题 ☾/☀] · 平台标签 · 版本号；即左→右为 `版本号 · 平台标签 · 主题 · 语言 · 隐藏主界面`，语言按钮位于主题按钮与隐藏按钮之间。

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ ▣ VOBE ●  Waiting for phone            v1.4.4  [Windows]  [☾] [EN]  [Hide]   │
└──────────────────────────────────────────────────────────────────────────────┘
```

### 4.2 各区域改造清单

| 区域 | 改造要点 | 预估键数 |
| --- | --- | ---: |
| 顶栏 | 状态文案（等待接入/已连接·录音中/驱动缺失·键鼠可用/驱动部分匹配…）、平台标签（`Windows` 不译）、隐藏主界面、语言按钮 tooltip | ~12 |
| 左栏 输入源 | 栏目标题、地址行「打开」、配对码说明与「更换配对码」、当前网卡、上行电平、`分片 {n}` | ~10 |
| 中栏 路由 | 栏目标题、任务大字（等待接入 / 录音中 · {n} 片 / 驱动缺失）、最近键鼠指令（读 `instr.code`）、输出/输入法两条路由链标签与设备去向句式、驱动行 | ~22 |
| 右栏 本机通道 | 4 个设置行：鼠标灵敏度（范围 0.2–3.0 说明）、语音输入热键（主行固定「语音输入热键」，右侧按钮未启用 / {Ctrl+V} · 按住）、音频本地落盘（默认关闭、`/recordings/` 路径不译、清空落盘按钮）、默认麦克风切换说明；**无「平台能力边界」块** | ~20 |
| 弹窗 | 语音输入热键弹窗 12 项（标题「语音输入热键」、交互模式、按住说话/单击切换、组合键、占位符、保存说明、错误提示；**无触发类型下拉**）；确认/通知弹窗默认按钮「确认/取消」；落盘清空二次确认正文（含对象与不可恢复说明） | ~24 |
| 驱动卡与引导 | 就绪/部分匹配/缺失/不支持标题与副标题、端点计数、卸载/复制卸载命令/复制命令、下载地址提示、卸载确认正文 | ~26 |
| 诊断日志抽屉 | 标题、折叠提示（已折叠/正在输出）、过滤提示、计数摘要 + **日志事件正文**（`log.*` 事件键，约 50 条；原始异常/堆栈/技术载荷不译） | ~8 外壳 + ~50 事件 |
| 链路自检抽屉 | 标题、展开提示（现文案为 `17 项三平台基线 · macOS/Linux 各 2 项专属`；实际 macOS「系统框架加载」仅异常时追加，建议改为动态/中性提示）、三色计数（正常/告警/异常）、17 项基线的 label/value/detail、平台专属项（Linux 2 项；macOS 常态 1 项、异常时 2 项）、tooltip 标题 | ~118 |
| 托盘 | 「隐藏主界面 / 显示主界面」、「退出程序」、图标标题、后台运行通知 | ~6 |
| 品牌 | `VOBE` 字标、`v1.4.4`、`Windows/macOS/Linux`、错误码、快捷键键名 | 0（不译） |

> 合计约 300 个键（`dashboard.py` 330 条字面量去重、去重复拼接后约 250 条静态/状态文案 + 约 50 条日志事件键；服务端/平台日志事件键另计入 M1 字典）。

### 4.3 复用重建机制：`_rebuild_ui()` 的改造与注意

1. **先解耦逻辑与显示**（§2.2 第 4 点，单独提交、行为不变）：`MODES` 改为 `[(code, key)]`，`mode_var` 存 `hold`/`toggle`；`_describe_hotkey` / `_style_hotkey_button` 改收结构化 enabled + 组合键与模式；`_make_drawer_toggle` 与 `_update_toggle_arrow` 改收显式 `kind: "log" | "selfcheck"`；`_format_audio_routing` 返回结构化结果（设备名 + `out_disabled` / `in_missing` / `out_error` + 原始关键字），不能再用中文括号后缀和子串 `in` 判断；`_platform_extra_diagnostics` 改读平台 `code` / 布尔标志（CLI 缺失、框架失败、Wayland 等），不能匹配 `message` 文本。清点并处理当前已无调用的 `CanvasSelect`（候选删除或纳入扫描白名单）。
2. **切换语言 = 写配置 + `_rebuild_ui()`**：与 `toggle_theme()` 完全同构；`_rebuild_ui()` 已保留 `_log_collapsed` / `_strip_collapsed`，需补充保留当前 `locale` 打开的弹窗状态，并在重建后按新语言重绘日志缓冲：
   - 热键弹窗开着时切语言：由于顶栏被重建且弹窗 `grab_set`，必须先 `destroy()` 旧 `Toplevel` 再重建（或禁止切换，建议前者，切换后关闭弹窗并提示）。列入验收。
   - 落盘/卸载确认弹窗同理：切换前关闭。
   - 日志抽屉：`_log_entries` 保留结构化事件记录，语言切换后按新 locale 重绘最近 400 行；`_log_queue` 改为传递结构化条目而不是中文成句（§3.8）。
3. **渲染函数全部走 `t()`**：`render_status()` / `render_driver()` / `_render_strip()` / `_build_diagnostics()` 内文案改键；`_render_strip` 的 tooltip 文本随语言变化，需销毁旧 tooltip 再显示。
4. **托盘**：`pystray` 菜单文本在创建时固化，语言切换后调用 `tray.update_menu()` 并更新 `icon.title`；`tray.notify` 文案每次调用时取 `t()`。
5. **窗口标题**：`self.root.title(...)` 若含中文一并走字典（当前主窗标题见 `run()`）。

### 4.4 英文长度与布局预算（Tkinter）

| 位置 | 可用宽度 | 中文基准 | 英文长度上限（字符） | 处理规则 |
| --- | --- | --- | --- | --- |
| 顶栏状态文字 | 1060 窗约 420px；940 最小窗约 300px | 等待手机接入（6 字） | 22 | 状态用短句：`Waiting for phone` / `Recording · 128`；超出不换行 |
| 顶栏右侧控件组 | 940 窗须完整容纳 | 版本+平台+主题+隐藏 | 隐藏按钮 ≤ 10（`Hide window`） | 新增语言按钮占用 ~40px，顺序为版本、平台、主题、语言、隐藏，需在 940 宽下实测算账 |
| 左栏宽 | 300 / 最小 264 | 更换配对码（5 字） | 10（`New code`） | 按钮随文案自适应宽，不固定宽度 |
| 配对码说明 | 264px | 6 位配对码 · 鉴权用 | 22（`6-digit pair code`） | 单行居中 |
| 路由标签 | 中栏弹性（最小窗约 300px） | 输出设备 · 写入虚拟声卡播放端 | 每行 ≤ 34 | 现有换行/间距不变，超长截断 |
| 路由设备名 | 中栏 | `CABLE Output`（不译） | 34（现有 `_shorten_device_name`） | 等宽截断，tooltip 显示全名 |
| 设置行标题 / 说明 | 右栏 300 / 264，右侧控件 ~110px 后余 ~130px | 鼠标灵敏度 / 范围 0.2 – 3.0 | 标题 ≤ 16，说明 ≤ 22 | 英文说明优先短词：`0.2 – 3.0 range`；说明最多两行 |
| 驱动名 / 副标题 | 名称列余量约 140px（已为按钮预留） | VB-Cable · Windows / 已识别 5 个匹配端点 | 名称不译；副标题 ≤ 24 | 沿用 `pack(side="right")` 预留宽度策略 |
| 驱动引导正文 | `wraplength=430` | 提示与命令说明 | ≤ 96 字符 | 允许 2 行，不缩字号 |
| 热键弹窗 | 宽 360，内宽 320 | 组合键（点击后按下按键） | 标题 ≤ 20，标签 ≤ 24，底注 ≤ 64 | 底注 `wraplength=320`；英文底注改写为短句，不直译长句 |
| 确认弹窗 | 宽 320 | 清空落盘确认正文 | 正文 ≤ 90，可 3 行 | 危险说明保留「对象 + 不可恢复」两要素 |
| 抽屉标题栏 | 1060/940 全宽 | 链路自检 + 17 项三平台基线 · macOS/Linux 各 2 项专属（现状；macOS 框架项仅异常时追加） | 标题 ≤ 12，提示 ≤ 40 | 建议中文改为「17 项基线 · 平台专属项」或动态计数；英文 `17 baseline checks · platform extras`（≤ 44） |
| 计数摘要 | 右侧 | 0 异常 / 0 告警 / 0 正常 | `0 errors` / `0 warnings` / `0 ok` | 等宽数字，三色不变 |
| 自检格子 | 2 列以上自适应 | 名称 4–6 字，值 4–10 字 | label ≤ 18，value ≤ 26 | value 过长走截断 + tooltip；detail 放 tooltip 可长（≤ 160 字符） |
| 诊断日志正文 | 抽屉全宽 `tk.Text` 只读区 | 关键事件短句 + 原始 detail | 事件模板尽量 ≤ 80 字符；`detail` 原样带入 | 事件模板短句化；异常 detail 允许换行/截断，不逐句翻译 |

- 统一规则：**英文文案不追加字号、不改字重、不改行高**；超预算先缩写（`Settings`→`Setup`、`Recording`→`Rec` 仅在极端处），仍超则截断并补 tooltip。
- 中英混排：英文句子中嵌入设备名、错误码、快捷键沿用现有等宽字体规则（设计系统 §3.3）。

### 4.5 Tkinter 落地注意点

- 字体：沿用现有 `UI_FONT / MONO_FONT / UI_FONT_SEMIBOLD` 选择逻辑；英文界面不需要换字体（Segoe UI / PingFang / Noto Sans 均含拉丁字形）。字号阶梯（12/13/14/18）不变。
- 自绘控件：`CanvasHotkeyInput` 占位符（「点击后按下组合键」）、`TokenScale` 读数、`OutlineButton` 文本全部走 `t()`；`CanvasHotkeyInput._ellipsize` 已按像素宽度截断，直接受益于长度预算；`CanvasSelect` 当前无调用（原触发类型下拉已从弹窗移除），`CanvasSelect._ellipsize` 随该类一并决定删除或保留。
- 逻辑判断去文案化：除 §4.3 列出的位置外，实施时全量扫描 `== "中文"`、`in ("中文"`、`"中文" in ...`、`.replace("（…）")`、`.startswith/.endswith("中文")`，重点覆盖 `_refresh_audio_route` 与 `_platform_extra_diagnostics`。
- `append_log` 保留现有调用兼容，但内部改存结构化日志事件（`log.*` + params，见 §3.8）；原生日志用 `append_log_raw()`；日志抽屉标题/提示/计数和日志正文事件均走字典。

---

## 5. 手机端 H5 落地

### 5.1 语言来源与切换

- 首屏：`index.html` 内联脚本先定主题（现有逻辑不动）；`app.js` 启动后从 `/api/status` 取 `locale` → 若与已加载字典不同则 `fetch('/api/i18n/'+locale)`，成功后 `applyLocale()`，同时 `document.documentElement.lang = locale`、`document.title` 更新。
- 切换入口：设置抽屉新增一行「语言 / Language」，右侧显示当前语言并可点击在两个语言间切换（或分段 `中文 | English`）。点击 → `send({type:'config_set', locale:'en-US'})` → 乐观更新 UI → 收到 `config` / 下次 `/api/status` 确认。
- 不断连、不重载页面、不重取二维码；切换时若正在录音，仅更新可见文案，不触碰音频会话。

### 5.2 文案接入方式（无构建工具、三静态文件约束下）

- `index.html`：静态节点加 `data-i18n="key"`（文本）或 `data-i18n-attr="title:key,aria-label:key"`；页面内只保留中文兜底（字典拉取失败时可见），其余由 `applyLocale()` 统一写入。**最终 `index.html` 的业务中文只允许存在于兜底块中并加注释标记**，便于扫描。
- `app.js`：新增 ~60 行的 `dict` / `t(key, params)` / `applyLocale()`；所有 `textContent = '中文'` 改 `t('…')`；模板字符串改占位符（如 `` `WebM/Opus · 已传 ${n} 分片` `` → `t('h5.audio.sent', {count:n, frames:n})`，英文复数由 `#one/#other` 处理）。
- `imeTagText` / `triggerNames`：当前手机会把 `ime.voice_trigger` 映射为「未启用 / 微信输入法 / 豆包输入法 / 自定义」；新配置由电脑端保存为 `off` / `custom`，但旧配置仍可能保留 `wechat` / `doubao`，因此保留兼容映射并全部纳入字典；热键弹窗界面已不再让用户选择触发类型。
- 状态机：`refreshTopStatus` / `updateMicButton` / `imeTagText` / `applyAudioState` 等函数不再拼整句，改为「状态码 → 键」映射表，再统一渲染；切换语言后直接重跑这些函数即可刷新当前态。
- `prettyHotkey`：键名（Ctrl/Shift/Enter…）不译；「右」前缀走 `t('h5.hotkey.right')`；「未绑定」走 `t('h5.hotkey.unbound')`。
- 设置抽屉「虚拟声卡输出」副标题里的 `CABLE Output · 输入法录音端`：设备名不译，后半句走字典。
- banner：`showBanner(level, title, code, source)` 改为 `showBanner(level, key, params, code, source)`，标题翻译、`code` 原样等宽。

### 5.3 区域改造清单

| 区域 | 改造要点 | 预估键数 |
| --- | --- | ---: |
| 状态条 | 状态文本 8 种（连接中 / 已连接·待机 / 录音中·{n} 片 / 正在收尾… / 权限受限 / 输出异常 / 鉴权失败 / 已断开，正在重连…）、主题与设置按钮 `title`/`aria-label`（非安全上下文提示在 banner 中） | ~15 |
| banner | 标题 + 副文案（非安全上下文、不支持录音、配对失效、实时输出失败、权限未开启） | ~10 |
| 触控板 / 滚轮条 | 引导提示两行、`aria-label`、竖排「滚轮」标签 | ~6 |
| 快捷键 | 键帽主名（内置 6 项走字典）、`aria-label` | ~8 |
| 语音区 | 按钮文案覆盖 9 种状态（连接后按住说话 / 按住说话 / 单击说话 / 松开结束 / 单击结束 / 正在收尾… / 录音不可用 / 另一设备语音占用中 / 请求麦克风...）＋ `audioInfo` 15 种动态句 ＋ `audio-stats` 6 种模式 ＋ `imeTag` 7 种 ＋ 热键提示 | ~42 |
| 设置抽屉 | 标题、**8 个设置行**（配对码、鼠标灵敏度、滚轮灵敏度、已连接设备、平台、默认麦克风、虚拟声卡输出、麦克风权限）标题与说明、开关 `aria-label`、权限值（检测中/已授权/未授权/可用/不支持/非安全上下文）、输出状态（输出中/输出异常/未启用/待机）、安全说明长段、断开并重连 | ~32 |
| 语音热键标签 | 未启用 / 自定义（新配置）；旧配置兼容：微信输入法 / 豆包输入法（英文：Off / Custom / WeChat IME / Doubao IME；弹窗已不提供触发类型选择） | ~4 |
| 其他 | 深色/浅色切换 tooltip（切换到夜间模式/切换到日间模式）、`document.title` | ~3 |

> 合计约 130 个键。

### 5.4 手机端布局预算（390×844 视口，CSS px）

| 位置 | 中文基准 | 英文上限 | 处理 |
| --- | --- | --- | --- |
| 状态条状态文字 | 录音中 · 128 片 | 18 字符（`Recording · 128`） | 单行，地址栏可让位，不换行 |
| 触控板引导 | 单指滑动移动 · 轻点左键 / 双指轻点右键 | 每行 ≤ 26 字符 | 两行，居中 |
| 滚轮条竖排标签 | 滚轮 | `Scroll`（6 字符竖排） | 竖排书写，条宽 40px 不变 |
| 键帽主名 | 切换窗口（4 字） | `Switch`（≤ 7 字符） | 键帽宽约 112px，主名 13px 单行；修饰符 `Alt+Tab` 不变 |
| 语音大按钮 | 连接后按住说话（7 字） | `Hold to talk` / `Tap to talk`（≤ 20 字符） | 文案短句化；不放进长句 |
| 电平条下方 meta | `WebM/Opus · 已传 128 分片` | `WebM/Opus · 128 frames sent` | 11px，单行省略 |
| 热键提示 tag | 语音热键：Ctrl+Alt+V 已按下 | `Voice hotkey: Ctrl+Alt+V held` | 单行，可尾部截断 |
| 设置行 标题/说明 | 鼠标灵敏度 / 范围 0.2 – 3.0 | 标题 ≤ 18，说明 ≤ 30 | 说明单行，超出省略 |
| 安全说明长段 | 约 60 字 | ≤ 220 字符 | 允许 4–5 行，允许抽屉内滚动 |
| banner 标题 / 码 | 实时输出失败，音频未送入虚拟声卡。 | ≤ 46 字符；码为英文错误码 | 标题最多两行，码等宽小字 |

- 快捷键 `id → 键名` 对照（中 / 英）：复制 Copy · 粘贴 Paste · 回车 Enter · 退格 Backspace · 切换窗口 Switch · Esc Esc（键名不译，只译前 5 个的显示名；`Esc` 中英一致）。

### 5.5 无构建工具约束下的实现边界

- 不引入 i18n 库；`t()` 为纯函数（~60 行），放 `app.js` 顶部。
- 字典为静态 JSON，`fetch` 一次后缓存在内存；版本随 `?v=` 参数更新（`app.js?v=…` 现有缓存破坏机制沿用）。
- 若 `/api/i18n/{locale}` 请求失败：保留页面内中文兜底并继续运行（不阻塞录音/触控），控制台记一次警告（异常兜底，不改语言解析默认回退 `en-US`）。

---

## 6. 对设计系统的规范增补（批准后回写）

### 6.1 字体与排版

- 不改字族栈与字号阶梯（§3.1 / §3.2）；新增一条：**英文界面使用同一 UI 字族的拉丁字形，不切换字体、不放大字号、不改变字重与行高**；`VOBE` 字标字距 2.5 不变。
- 新增「英文排版规则」：句子采用 Sentence case（按钮/标题/说明统一，不 Title Case）；`VOBE`、`Wi-Fi`、`WebM/Opus`、`HTTPS`、`UDP`、`IME`、`VB-Cable`、`BlackHole 2ch`、`CABLE Output` 等专有写法固定；英文不使用全角标点，中文不使用半角逗号。

### 6.2 文案语气与长度预算

- 新增「文案长度预算表」：把 §4.4、§5.4 两表收进设计系统附录，作为新增文案的准入标准（超预算必须在评审时改名，而不是上线后截断）。
- 规则：中文 ≤ 12 字的标签，英文尽量 ≤ 22 字符；说明类中文 ≤ 24 字，英文 ≤ 48 字符或 2 行；错误提示先「发生了什么」再「怎么办」；命令名与 API 名不译。
- 截断规则沿用 §3.3：所有单行标签超长尾部 `…`，完整内容进 tooltip / 悬停详情；手机端长段允许换行。

### 6.3 状态字典（设计系统 §6）的键映射

| 状态（§6） | 文案键（中英共用） | 英文示例 |
| --- | --- | --- |
| 等待接入 | `top.status.waiting` / `route.task.waiting` | Waiting for phone / Waiting |
| 已连接 · 待机 | `msg.state.idle` | Connected · Idle |
| 录音中 | `msg.state.recording`（`{frames}`） | Recording · {frames} frames |
| 正在收尾 | `h5.voice.finishing` | Finishing… |
| 驱动就绪 / 部分匹配 / 缺失 / 不支持 | `driver.state.ready` / `.partial` / `.missing` / `.unsupported` | Ready / Partial match / Not installed / Not supported |
| 实时输出失败 | `msg.rt.failed` + 错误码 | Realtime output failed… |
| 麦克风权限拒绝 | `h5.voice.denied` / `msg.state.mic_blocked` | Microphone blocked |
| 离线 / 超时 | `msg.state.disconnected` | Disconnected, reconnecting… |

### 6.4 数字、单位与复数

- 数字保持阿拉伯数字与现有格式（`1.0×`、`0.2–3.0`、`128`、`17 项` → `17 checks`）；字节单位 `B / KB / MB` 不译；`HTTP/HTTPS`、`ms`、`s` 单位不译。
- 英文复数：`frames`、`clients`、`errors`、`warnings`、`checks`、`devices` 走 `#one / #other`；中文只有 `#other`。
- 时间 `HH:MM:SS` 不涉及语言；日志时间戳不译。

### 6.5 需要回写的文档

1. `system/VOBE-设计系统.md`：新增 §10「多语言与文案规范」（语言清单、键规范、长度预算表、英文排版、状态字典键映射、日志事件代码规范、Tkinter/H5 落地补充：语言按钮、重建注意、`/api/i18n`）；同时修正 §5.9 热键弹窗描述（现有文档仍写「触发类型下拉」，实际项目已改为仅「交互模式 + 组合键」）及 §5.10 手机端设置抽屉清单（当前为 8 行：配对码、鼠标灵敏度、滚轮灵敏度、已连接设备、平台、默认麦克风、虚拟声卡输出、麦克风权限）。
2. `system/VOBE-组件规范与验收清单.md`：新增「多语言验收清单」（§8 本文）；同步修正热键弹窗/配置区旧的触发类型与平台能力边界描述。
3. `prototype/desktop.html`、`prototype/mobile.html`：当前原型仍保留「语音输入法热键」「触发类型」下拉和「平台能力边界」块，与 v1.4.4 实际界面有偏差；多语言落地改版时一并按当前实现更新。
4. `README.md`：原型/索引中补充语言切换说明与「英文界面」状态入口（可选）。

---

## 7. 实施计划

### 7.1 里程碑（建议单人串行；估算含自测，不含真机等待）

| 里程碑 | 内容 | 主要产物 | 预估 | 出口验收 |
| --- | --- | --- | ---: | --- |
| **M0 基础设施** | `src/i18n/`（`t()`、formatter、`locales/zh-CN.json`、`en-US.json` 骨架）、`config.py` 加 `locale`、`resolve_locale()`、`VOBE.spec` datas、`/api/i18n/{locale}`、`/api/status` 加字段、`/api/local/status` 继承 | 模块 + 单测 `tests/test_i18n.py` | 1.5 人日 | 单测：键对齐、占位符一致、复数、回退；冻结态能找到字典文件；`/api/i18n` 返回 200/404 正确 |
| **M1 服务端消息与日志代码化** | §3.5 全部 `message_code/params`：WS error、HTTP、`default_input`、`platform_permission`、驱动、实时输出（含 `rt_output.py`）、最近指令；保留现有 WS `code` / `error_code` / `message`；新增结构化字段供平台自检判断；快捷键 `id` 推断；服务端/平台/`main.py` 关键日志改 `log.*` 事件代码 + params（§3.8），原始异常/堆栈保留 | `server.py`、`rt_output.py`、`platform/*.py`、`driver_check.py`、`main.py` 改动 + 兼容单测 | 2–2.5 人日 | 旧字段（`code` / `error_code` / `message`）不缺失且语义不变；新 `message_code` / 关键 `log.*` 全部可查字典；原测试改断言 `message_code` 后全绿 |
| **M2 电脑端 Tkinter** | 去文案化重构（`MODES`、`_style_hotkey_button`、`_make_drawer_toggle`、`_update_toggle_arrow`、`_format_audio_routing` / `_refresh_audio_route`、`_platform_extra_diagnostics`）；330 条文案入字典；顶栏语言单按钮直切；`_rebuild_ui` 切换并重绘结构化日志缓冲；`append_log` 事件化（约 50 个调用点）；弹窗/托盘/通知刷新；自检 102 条；长度预算调整 | `dashboard.py` + 字典 zh/en | 3.5–4 人日 | 1060×740 与 940×640 下中英各 9 类状态截图核对；切语言不丢抽屉/连接/录音状态；日志抽屉正文随语言重绘 |
| **M3 手机端 H5** | `data-i18n` 静态改造、`app.js` `t()` 与状态重渲染、`/api/i18n` 拉取、设置抽屉语言行（9 行）、`config_set` 写回、`prettyHotkey` / `triggerNames` 等 | `index.html`、`app.js`、字典补齐 | 1.5–2 人日 | 7 类状态 × 中英 × 日夜；断网回退中文；录音中切语言不断流 |
| **M4 审校与回归** | 英文全文审校（含界面文案与日志事件模板；术语表统一、去机翻味）；双主题×双语×双端截图矩阵；扫描脚本接入；README/设计系统/验收清单回写 | 截图集、`tools/check_i18n.py`、文档更新 | 2 人日 | §8 验收清单逐项通过；扫描 0 残留；12 个既有测试模块 + 新增 `test_i18n.py` 全部通过（基线 95 项） |

**合计约 10.5–12 人日**（含日志事件代码化与英文日志回归）；已确定本期不同期上线繁体中文，若后续扩展 `zh-TW` 按新增语言文件处理，不重复改动代码。

### 7.2 改动文件清单（估算）

| 文件 | 改动性质 |
| --- | --- |
| `src/i18n/__init__.py`、`formatter.py`、`locales/zh-CN.json`、`locales/en-US.json` | 新增（含界面、消息、日志事件 `log.*` 键） |
| `src/config.py` | `DEFAULT_CONFIG.locale`、`_default_shortcuts()` 增加 `id`（保留 `label`） |
| `src/server.py` | `resolve_locale` 接入、`/api/i18n`、状态载荷字段、WS 错误 `message_code/params`（保留现有 `code`）、指令代码化、`config_set` 支持 `locale`、关键 `logger.*` 改事件代码 |
| `src/core/rt_output.py` | 保留 `error_code`；`error` 异常文本增加 `message_code/params`；关键日志事件化 |
| `src/core/platform/windows_audio.py`、`macos.py`、`linux.py`、`windows.py` | 状态文案 `message_code/params`；`permission_status` 返回结构化 code/标志供自检判断；关键日志事件化 |
| `src/core/driver_check.py` | 状态 `message_code` 与 `missing` 列表，保留 `message` |
| `src/main.py` | CLI 关键启动日志改 `log.*` 事件代码（`setup_logger` 使用当前 locale） |
| `src/dashboard.py` | 去文案化重构、全量 `t()`、语言按钮、重建切换、托盘刷新、`append_log` 事件化与日志缓冲重绘 |
| `static/index.html`、`static/app.js`、`static/style.css`（仅如需） | `data-i18n`、`t()`、语言行、状态重渲染 |
| `VOBE.spec`、`config.example.json` | datas 增加字典；示例增加 `locale` |
| `tests/test_i18n.py`（新增）、12 个涉及中文断言的既有测试 | 新增/改断言为 `message_code`（保留既有 WS `code` / 实时输出 `error_code` 断言）或经 `t()` 取文 |
| `design/`（`system/*.md`、`prototype/*.html`、`logo/*`、`README.md`） | 回写规范；目录纳入 VOBE 仓库并随代码版本控制，CI Checkout 可直接读取 |

> 本轮不改仓库代码；上表为 M0–M4 执行时的预期改动面。

### 7.3 测试策略

1. **键对齐单测**：`zh-CN.json` 与 `en-US.json` 键集合完全一致；每条值非空；同键占位符集合一致；`#one/#other` 成对存在。
2. **格式化单测**：缺参数不抛异常；未知键回退键名并记日志；`auto` 解析映射（`zh-TW`→`zh-CN`、`en-GB`→`en-US`、`fr-FR`→`en-US`、空/识别失败→`en-US`；非法显式值回退 `en-US`）。
3. **消息与日志事件代码化单测**：对每个 `message_code` 与 `log.*` 事件键断言两语言都能取到文案；旧 `message` 字段仍非空；既有 WS `code`（`audio_busy` / `voice_busy` / `audio_not_owner` / `audio_stale` / `voice_not_owner`）与实时输出 `error_code` 原值保持不变。另加结构化字段单测：平台诊断不再依赖中文 `message` 子串，路由状态不依赖中文括号标记；日志单测覆盖事件渲染、`params` 带入、原始 `detail` 原样保留、缺键回退、切换语言后缓冲重绘。
4. **硬编码扫描门禁**：`tools/check_i18n.py`（AST 扫 Python 字符串字面量、正则扫 `index.html` 与 `app.js` 字符串），中文残留只允许出现在：注释/docstring、`src/i18n/locales/zh-CN.json`、原始异常/技术参数（`detail` / `log_raw` / `append_log_raw`）、兜底块、测试与 `tools/`；`append_log` 与 `logger.*` 中的可见中文模板必须改为 `log.*` 事件代码。同时扫描比较/子串判断中的中文字面量（`==`、`in`、`.replace("（…）")` 等）。CI 或 pre-release 执行，非 0 即失败。
5. **伪本地化（可选，H5 优先）**：临时生成 `qps` 语言让每条值加长 1.35× 并加括号，快速暴露手机端溢出；Tkinter 端以英文实拍代替。
6. **截图矩阵**：Edge 无头 + 临时副本显式指定语言与主题（沿用既有 `headless` 经验：独立 `--user-data-dir`、直接打开 SVG 需 HTML 包裹），覆盖电脑 9 类状态 × 2 语言 × 2 主题、手机 7 类状态 × 2 语言 × 2 主题，重点看 940×640、长设备名、17 项自检格子、热键弹窗、设置抽屉长说明。
7. **真机回归**：Windows 10/11 实机（含托盘、通知、pystray 菜单刷新）；macOS / Linux 按既有「待真机回归」口径挂起；回归时补验平台专属自检项（Linux 2 项；macOS 常态 1 项、框架加载异常时 2 项）与权限文案。
8. **三端测试兼容性**：单元测试须在 Windows / macOS / Linux 三端可收集、可运行。平台专属后端（如 `WindowsBackend` 依赖 `ctypes.WinDLL`、`WindowsAudioHelperTests` 依赖 Windows COM）不得在测试模块顶层无条件导入，应在对应用例内延迟导入并用 `sys.platform` 条件跳过；本地化文案测试不得依赖宿主默认语言，须显式固定 locale（`addCleanup` 恢复）并同时断言结构化 `code` / `message_code`；设计系统、原型与验收文档放入仓库 `design/`，测试路径以仓库根为基准（`ROOT / "design"`），避免 CI Checkout 找不到仓库外文件。

### 7.4 发布与兼容

- 旧 H5 缓存：`index.html` / `app.js` 的 `?v=` 版本号同步升级（如 `20270102-theme` → 新串）。
- 旧 `config.json`：无 `locale` 字段按 `auto` 处理；写回时只写用户改过的字段（现有 `save_config` 语义）。
- 旧桌面端连新服务端 / 新桌面端连旧服务端：新服务端始终带 `message`，旧端可显示；新端对缺失 `message_code` 的旧服务端回退读 `message`，不崩。
- 日志兼容：旧 `append_log("中文原始串")` 调用可按 raw 文本显示并记开发警告，不中断运行；`log.*` 缺键回退 `en-US` 文案/键名；原始异常 `detail` 不翻译。
- 回滚：字典、`message_code`、`log.*` 为纯新增能力；若需回滚，仅撤 `locale` 读写与事件化调用即可恢复纯中文，不影响协议与既有 `code` / `error_code`。

---

## 8. 验收清单（多语言部分，落地时并入验收清单文档）

**功能与状态**
- [ ] 电脑端 9 类状态 × 中/英 全部可读，切语言后连接状态、录音中状态、分片计数、二维码、抽屉折叠状态不丢失。
- [ ] 手机端 7 类状态 × 中/英 全部可读，录音中切语言不中断音频、不重连、按键帽仍可发送。
- [ ] 热键弹窗、落盘清空确认、卸载确认、通知弹窗在中/英下按钮文案与危险提示语义完整。
- [ ] 托盘菜单「隐藏 / 显示主界面」「退出程序」、图标标题、后台通知随语言刷新。
- [ ] 自检 17 项基线 + 平台专属项（Linux 2 项；macOS 常态 1 项、框架加载异常时 2 项）在中/英下 label、value、tooltip 完整，无截断乱码；抽屉提示文案与实际展示项数不矛盾。
- [ ] 错误码（`RT_OUTPUT_ERROR`、`AUTH_FAILED`、`PARTIAL_MATCH`）、设备名、IP、配对码、版本号、快捷键键名保持原样不翻译。

**持久化与同步**
- [ ] `config.json` 写入 `locale` 后重启生效；`auto` 在英文系统上首次启动显示英文，在中文系统（`zh-CN`/`zh-TW`/`zh-Hans` 等）显示中文，其他语言（如 `fr-FR`/`ja-JP`）回退英文；`available_locales` 仅含 `zh-CN`、`en-US`（本期不同期上线 `zh-TW`）。
- [ ] 手机端切换语言 → 电脑端 ~2 秒内（轮询周期）同步；电脑端切换 → 手机端同步；手机不单独持久化 `locale`，刷新/重连后仍跟随电脑端，两端不出现文案混合窗口期。
- [ ] 非法 `locale` 值不崩溃、不白屏：归一化为 `auto` 后按系统语言解析（中文→`zh-CN`，其余→`en-US`）；直接传入不受支持值的回退 `en-US`。
- [ ] 与主题正交：2 语言 × 2 主题 × 2 端 8 种组合均正常；主题偏好与语言偏好互不覆盖。

**布局与视觉（设计系统约束）**
- [ ] 1060×740 与 940×640 下英文界面顶栏无换行、无控件重叠、无溢出；语言按钮在两种宽度下位置稳定。
- [ ] 右栏设置行、驱动卡名称列、路由标签、自检格子、抽屉标题栏在英文最坏长度（§4.4 上限）下不挤占右侧控件或溢出面板。
- [ ] 手机端 390×844 下键帽主名、语音按钮、状态条、banner、设置抽屉长说明不溢出、不遮挡语音按钮。
- [ ] 英文界面不改字族、字号、字重、圆角、色板；日/夜两套 token 未新增未授权颜色；无 Emoji、无玻璃拟态。

**服务端与工程**
- [ ] `/api/status`、`/api/local/status` 含 `locale`、`available_locales`；`/api/i18n/{locale}` 仅返回受支持语言（本期 `zh-CN` / `en-US`），未知语言 404。
- [ ] WS `error`、`default_input`、`platform_permission`、`audio_driver`、`rt_output` 同时含 `message_code` 与 `message`；既有 WS `code` / 实时输出 `error_code` 原值保留，旧页面仍可显示。
- [ ] 平台自检、路由状态、热键按钮/弹窗逻辑均不再依赖中文文案子串或中文括号后缀；切换英文后状态与交互不回归。
- [ ] `/api/status` 不含配对码与本机路径（既有安全边界不回退）。
- [ ] PyInstaller 冻结包内含 `locales/*.json`；删掉字典文件时程序分别回退对应语言的内置最小字典（英文默认回退 `_BUILTIN_EN`，中文源语言 `_BUILTIN_ZH`）且不崩溃。
- [ ] `tools/check_i18n.py` 扫描通过：除白名单外 0 条硬编码中文 UI 文案 / 日志模板；两语言键集合一致、占位符一致。
- [ ] `tests/` 全绿（含新增 `test_i18n.py` 与改断言后的 12 个既有测试模块；基线 95 项）。

**日志（英文日志与事件代码化）**
- [ ] 英文界面下诊断日志抽屉正文为英文：关键日志通过 `log.*` 事件代码 + params 渲染，无中文模板句残留（原始异常、设备名、路径、堆栈除外）。
- [ ] 切换中 / 英后日志抽屉历史条目按当前语言重绘，不丢条目、不乱码；`raw` 原始日志保持原样。
- [ ] 服务端 / CLI 关键日志（启动、连接鉴权、音频、热键、默认麦克风、实时输出、配置、落盘、驱动）已改为事件代码，不是逐句翻译；原始异常字符串与堆栈保持原样。
- [ ] `log.*` 事件键中英集合一致、占位符一致；缺键回退 `en-US` 并记警告；日志级别、过滤规则与既有落盘行为不变。

---

## 9. 风险与对策

| 风险 | 可能性 | 影响 | 对策 |
| --- | --- | --- | --- |
| 英文普遍比中文长，固定宽度控件溢出 / 顶栏拥挤 | 高 | 高 | 先定 §4.4 / §5.4 长度预算与缩写表；M2/M3 每个区域按预算落字；940×640 实拍逐项核对；单行截断 + tooltip 兜底 |
| 显示文案被当逻辑判断，英文上线后禁用态/抽屉提示/热键模式/路由状态/平台自检失效 | 高 | 高 | M2 第一步单独提交「去文案化重构」，用现有测试保护；扫描 `== "…"`、`in "…"`、`.replace("（…）")`，覆盖 `_format_audio_routing`、`_refresh_audio_route`、`_platform_extra_diagnostics` |
| 服务端消息代码化影响 12 个测试模块与线上旧缓存页面 | 中 | 中 | 保留现有 `code` / `error_code` / `message` 兼容字段，新增 `message_code/params`；旧测试改断言 `message_code` 同时保留机器码断言；灰度期双字段并行；`?v=` 缓存版本升级 |
| PyInstaller 打包漏掉字典文件导致冻结版语言异常 | 中 | 中 | `VOBE.spec` datas 增加 + 启动自检校验字典 + 缺失回退对应语言内置最小字典（英文 `_BUILTIN_EN` / 中文 `_BUILTIN_ZH`）并记日志；M0 验收强制覆盖 |
| 手机端字典拉取慢/失败导致首屏空白或闪中文 | 中 | 中 | 页面内保留中文兜底并先渲染，字典到达后 `applyLocale()` 覆盖；失败只记警告不阻塞 |
| 语言切换重建界面时打断正在进行的弹窗/输入 | 中 | 中 | 切换前关闭模态弹窗；`_rebuild_ui` 保留抽屉、二维码、焦点到顶栏语言按钮；录音状态不触碰 |
| 托盘菜单/通知文案不刷新（pystray 缓存） | 中 | 低 | 切换后调用 `update_menu()` 并更新 `icon.title`；列入验收 |
| 术语不统一（如「配对码」多种英译） | 中 | 中 | §6.3 术语表 + M4 统一审校；字典中同一概念只允许一个英文词 |
| 日志事件化遗漏或历史日志残留旧语言 | 中 | 中 | §3.8 事件键表 + 扫描门禁禁止可见日志中文模板；`_log_entries` 存结构化条目，切换语言重绘；M1/M2 验收覆盖中英切换截图与单测 |
| 原始异常/技术 detail 含中文被误判为漏译 | 中 | 低 | 明确白名单：异常堆栈、设备名、路径、对象 id、`log_raw` 保持原样；验收只检查模板句，不要求翻译原始技术载荷 |
| 后续扩展繁体或第三语言 | 低 | 中 | 已确定本期不同期上线 `zh-TW`；架构按 BCP-47 与 JSON 字典预留，新增语言 = 新增一个 JSON 文件 + 截图回归，不动代码 |
| 平台专属文案（macOS 辅助功能、Linux Wayland）未在真机核对 | 中 | 低 | 跟随既有「macOS/Linux 待真机回归」口径挂起；回归时按清单补验 |

**术语表（首批固定译法）**

| 中文 | 英文 | 说明 |
| --- | --- | --- |
| 配对码 | Pair code | 6 位码，不用 passcode/pin code |
| 看板 | Dashboard | 仅文档/说明使用，界面中通常不出现 |
| 输入源 · 手机 | Input · Phone | 左栏标题 |
| 路由 · 音频链路 | Routing · Audio path | 中栏标题 |
| 本机通道 · 配置 | Local channel · Settings | 右栏标题 |
| 语音输入热键 | Voice input hotkey | 弹窗标题 |
| 按住说话 / 单击切换 | Hold to talk / Tap to toggle | 交互模式 |
| 链路自检 | Link self-check | 抽屉标题 |
| 诊断日志 | Diagnostic log | 抽屉标题 |
| 落盘 | Save to disk | 设置项「音频本地落盘」= Save recordings |
| 上行电平 | Uplink level | 左栏读数 |
| 分片 | Frames | 音频分片计数单位 |
| 正在收尾… | Finishing… | 状态，保留省略号 |
| 最近键鼠指令 | Last input | 中栏读数 |
| 默认麦克风切换 | Default mic switch | 设置项 |
| 虚拟声卡输出 | Virtual audio output | 设置项 |
| 微信输入法 / 豆包输入法 | WeChat IME / Doubao IME | 仅旧配置兼容与手机端 `triggerNames` 映射；热键弹窗不再提供触发类型选择 |
| 隐藏主界面 / 显示主界面 | Hide window / Show window | 顶栏与托盘共用 |

---

## 10. 已敲定事项（原待拍板事项，已全部确认）

1. **首发语言清单**：首发 `zh-CN`（简体中文）+ `en-US`（英文，默认回退）；`auto` 下仅系统主语言为中文（`zh*`）时优先显示中文，其余语言统一回退英文；**不同期加繁体中文**（`zh-TW`），仅在 BCP-47 解析与资源结构上预留。
2. **手机端语言控制权**：手机端语言**跟随电脑端**；手机设置抽屉可切换语言，但选择**写回电脑端** `config.json`，不在手机本地单独持久化，保证两端永远一致。
3. **日志正文语言**：日志正文**需要英文**；关键日志改为**事件代码**（`log.*` + params）按当前 locale 渲染，**不做逐句翻译**；原始异常、堆栈、设备名、路径、对象 id 原样保留（§3.8）。
4. **语言按钮形态**：顶栏**单按钮** `中 / EN` 直切（显示当前语言），位于主题按钮与隐藏主界面按钮之间。
5. **英文文案定稿流程**：机翻初稿 + 术语表统一 + 人工审校定稿（M4 完成审校；审校范围含界面文案、`message_code` 文案与日志事件模板）。

---

## 11. 变更记录

- **2027-01-02**：语言解析默认回退由 `zh-CN` 调整为 `en-US`：`auto` 下仅系统主语言为中文（`zh*`）时优先 `zh-CN`，其余语言（`en*`、其他未支持语言、空/识别失败）统一回退 `en-US`；显式 `zh-CN` / `en-US` 不受影响；非法配置归一化为 `auto` 后按系统语言解析；缺键回退与内置兜底同步为 `en-US` 优先（`_BUILTIN_EN` 与 `_BUILTIN_ZH` 分别兜底）。验收见 `VOBE-多语言拓展-M0验收记录.md` 第 21 节。
- **2027-01-02（CI 跨平台修复与设计文档入库）**：针对 GitHub Actions `ci` run #35（提交 `19b905b`）的 Ubuntu `test (ubuntu)` 失败：① `tests/test_i18n_m1.py` 移除顶层 `WindowsBackend` / `MacOSBackend` 导入，平台后端改为用例内延迟导入；Windows 权限后端用例加 `@unittest.skipUnless(sys.platform == "win32", ...)`，并拆分为三端可运行的基线权限用例与 Windows 专属用例，其余 macOS/Linux 用例三端均可执行；② `design/` 从仓库外迁入仓库根目录 `design/`，`tests/test_i18n_m4.py` 的 `DESIGN` 改为 `ROOT / "design"`，CI Checkout 可直接读取设计系统/原型；③ `tests/test_audio_ownership.py` 的实时输出致命错误用例显式固定有效语言：全局 `i18n.set_locale("zh-CN")`（`addCleanup` 恢复）并给测试服务端配置写入 `s.cfg["locale"] = "zh-CN"`（服务端 `_effective_locale()` 按 `cfg["locale"]` 解析，缺失时 `auto` 跟随宿主系统语言，CI 非中文环境会落到 `en-US`），同时新增 `message_code=rt.error.rt_overflow` 结构化断言后再校验中文 `message`，彻底消除对宿主系统语言的依赖。CI run #36 首轮复验发现仅固定全局 locale 不足以覆盖服务端配置解析，已补齐服务端 `cfg["locale"]` 固定并再次复验。全量单测由 194 项增至 **195 项**（拆分基线权限用例 +1；Windows 本地 195 项通过、跳过 2 项 Windows COM 用例；非 Windows 预计跳过 3 项：1 项 Windows 权限后端 + 2 项 Windows COM 用例）。验收见 `VOBE-多语言拓展-M0验收记录.md` 第 22 节。

---

*文档结束。按 §7 里程碑执行时，把 §6 规范增补回写到 `design/system/`。*
