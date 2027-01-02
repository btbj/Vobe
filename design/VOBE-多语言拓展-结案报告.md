# VOBE 多语言拓展项目结案报告

- **结案日期**：2027-01-02
- **项目基线**：VOBE v1.4.4（`C:\Dev\Vobe\vobe`，`src/version.py`）
- **依据文档**：
  - `design/VOBE-多语言拓展计划书.md`（含 §11 变更记录）
  - `design/VOBE-多语言拓展-M0验收记录.md`（M0–M4 第 1–20 节 + 补充变更第 21 节 + CI 跨平台修复第 22 节）
  - `design/system/VOBE-设计系统.md` §10、`design/system/VOBE-组件规范与验收清单.md` §5
- **结案结论**：**通过（Closed）**。计划中的 M0–M4 全部里程碑均已完成并通过出口验收；后续补充变更「默认回退语言调整为 `en-US`」已实施并通过专项验收；针对 GitHub Actions run #35 的跨平台 CI 修复与 `design/` 入库补充变更已完成（见第 11 节）。全量单测 **195 项**通过（M0–M4 与回退补充阶段 194 项；CI 修复拆分 1 项平台专属用例后为 195 项）、`tools/check_i18n.py` 门禁 0 违规、双端 64 张截图矩阵完成并目检、计划/设计系统/验收清单/原型/README 已同步更新。无阻塞性未决问题。
- **收尾状态（2027-01-02）**：已完成本地重新打包（`dist/VOBE.exe`，71,280,212 字节，SHA-256 `2F512C494F2C6CFDF0D20795B45FF3DD6FE92538C0704C05DD7B805763BD5A1E`）、Git 提交 `19b905b`（`feat(i18n): 落地中英双语支持并默认回退英文`）并推送至 GitHub 与码云；随后完成 GitHub Actions CI 跨平台修复、`design/` 迁入仓库并更新计划/验收/结案文档（第 11 节）。

---

## 1. 执行摘要

VOBE 多语言拓展以 **简体中文（`zh-CN`）+ 英文（`en-US`）** 为首发语言，目标是在不重启进程、不刷新页面、不断开连接的前提下，使电脑端 Tkinter 看板、系统托盘、全部弹窗/抽屉/提示条与手机端 H5 的全部用户可见文案支持中/英即时切换，并建立可自动检查的防硬编码门禁。

项目按计划完成五个里程碑：

| 里程碑 | 核心成果 | 验收结果 | 累计单测 |
| --- | --- | --- | ---: |
| M0 基础设施 | `src/i18n/` 基础设施、字典与复数/占位符格式化、`config.locale`、`/api/i18n/{locale}`、状态接口语言字段、`VOBE.spec` 字典打包 | 通过 | 128 |
| M1 服务端消息与日志代码化 | WS/HTTP 错误、默认麦克风、平台权限、驱动、实时输出、最近指令全部 `message_code + params`；关键日志 `log.*` 事件化；保留旧 `code`/`error_code`/`message` 兼容字段 | 通过 | 153 |
| M2 电脑端 Tkinter | 电脑端可见文案全量字典化、去文案化逻辑重构、顶栏语言单按钮直切、`_rebuild_ui()` 重建切换、结构化日志缓存重绘、托盘/弹窗/自检/驱动跟随刷新 | 通过 | 171 |
| M3 手机端 H5 | `index.html` 全量 `data-i18n` 标记、`app.js` 原生 i18n 运行时与 `H5_FALLBACK`、设置抽屉语言行与 `config_set` 写回、跟随电脑端同步、录音中切语言不断流 | 通过 | 184 |
| M4 审校与回归 | 英文全文人工审校、源码中文残留清理、`tools/check_i18n.py` 门禁并接入 CI/发版流水线、双端 64 张（36+28）截图矩阵、文档/原型/README 回写 | 通过 | 193 |
| 补充变更 | 默认回退语言由 `zh-CN` 调整为 `en-US`；`auto` 下仅系统主语言为中文（`zh*`）时优先 `zh-CN`；缺键与内置兜底同步英文优先 | 通过（第 21 节） | 194 |
| CI 跨平台修复与设计文档入库 | `test_i18n_m1` 三端兼容改造（平台后端用例内延迟导入、Windows 权限用例条件跳过）；`design/` 迁入仓库并改 `DESIGN = ROOT / "design"`；`test_audio_ownership` 显式固定语言 + 结构化断言 | 通过（第 22 节） | 195 |

**核心量化结果**

| 指标 | 计划 / 基线 | 结案实际 |
| --- | --- | --- |
| 支持语言 | 中/英双语，首发不含繁体中文 | `zh-CN`、`en-US`；`zh-TW`/第三语言仅结构预留 |
| 文案键规模 | 预估约 480 键 | 中文 **556 键**、英文 **562 键**（英文多 6 个 `#one` 复数键；`h5.*` 127 键） |
| 自动化测试 | 基线 95 项，要求保持全绿 | **195 项全部通过**（第 21 节末 194 项；CI 修复拆分平台基线权限用例 +1；共 17 个测试模块） |
| 硬编码门禁 | 计划要求扫描 0 残留 | `tools/check_i18n.py` 通过：`zh=556`、`en=562`、`index=39` 键引用、`app.js` 字面量键 88、`fallback=127`、`allowlisted=33`、`errors=[]` |
| 视觉回归 | 计划要求双端双语双主题矩阵 | 电脑端 **36 张**（9 状态 × 2 语言 × 2 主题）+ 手机端 **28 张**（7 状态 × 2 语言 × 2 主题）= **64 张**，均目检与布局检查通过 |
| CI 门禁 | 接入 CI/发版流水线 | `build.yml`、`release.yml` 的 `test` job 在 `Syntax check` 后执行 `tools/check_i18n.py`；GitHub Actions run #35 暴露的 3 类跨平台测试兼容问题已修复（第 11 节） |
| 默认语言策略 | 初版 `auto` 无匹配回退 `zh-CN` | 结案策略：默认回退 **`en-US`**；`auto` 仅系统主语言 `zh*` 优先 `zh-CN`，显式 `zh-CN`/`en-US` 始终优先 |

---

## 2. 目标、范围与约束达成情况

### 2.1 目标达成

| 计划目标（§1.1） | 结案达成情况 | 结论 |
| --- | --- | --- |
| 电脑端看板、手机端 H5、托盘、弹窗/抽屉/提示全部可见文案中/英即时切换，不重启、不刷新、不断连 | 电脑端顶栏 `中/EN` 单按钮触发 `_apply_locale()` + `_rebuild_ui()`；手机端设置抽屉第 6 行语言按钮经 `config_set` 写回电脑端并 `applyLocale()` 重绘；真实 Tk 与 Edge 自动化证实录音中切语言 WS 连接数保持 1、`audio_end` 不提前发送 | 达成 |
| 语言与主题正交（2 语言 × 2 主题 × 2 端） | 64 张矩阵覆盖全部 8 种组合；主题仅由 `config.json.theme`/`localStorage.vobe-theme` 控制，语言仅由电脑端 `config.json.locale` 决定，互不覆盖 | 达成 |
| 不丢失既有功能、不破坏设计系统布局/字体/色板/验收边界 | 保留旧 WS `code`/实时输出 `error_code`/`message` 兼容字段；未新增色板、字体、圆角 token；`.lang-btn` 复用既有 token；M2–M4 长度预算与紧凑布局回归通过 | 达成 |
| 建立可检查质量门禁：键对齐、占位符一致、无硬编码中文残留 | `tools/check_i18n.py` 检查字典键集合/复数/占位符、英文 CJK/全角标点、HTML/JS/CSS 残留中文、Python AST 中文字面量及逻辑耦合中文；0 违规并接入 CI | 达成 |

### 2.2 范围与排除项

- **已覆盖**：电脑端 Tkinter 看板与顶栏/三栏/驱动卡/弹窗/日志与自检抽屉/托盘/通知/无障碍属性；手机端 H5 状态条、banner、触控板、滚轮条、快捷键、电平与语音按钮、9 行设置抽屉、重连按钮；服务端 WS/HTTP 消息、默认麦克风/权限/驱动/实时输出/最近指令；关键服务端与 CLI 日志事件。
- **明确未纳入本期（与计划 §1.3 一致）**：繁体中文与第三语言落地、RTL、仓库文档逐句翻译、日志逐句翻译（用事件代码替代）、语音识别/翻译能力、第三方 i18n 框架或构建工具。H5 字典请求失败时的页面内嵌中文静态兜底仍保留为异常故障兜底，不属于语言选择回退。

### 2.3 关键决策落地对照（计划 §0 / §10）

| 决策点 | 确定方案 | 实际落地 | 验收证据 |
| --- | --- | --- | --- |
| 首发语言与默认回退 | `zh-CN` + `en-US`；默认回退 `en-US`；`auto` 仅系统主语言 `zh*` 时优先 `zh-CN`；不同期加繁体 | `i18n.FALLBACK_LOCALE = "en-US"`、`SOURCE_LOCALE = "zh-CN"`；`match_language()`：`zh*→zh-CN`，其余→`en-US`；显式配置优先 | 验收记录 §21.2 解析矩阵、§21.3 交付表；`test_i18n.py` 多语言矩阵 |
| 语言权威源 | 电脑端 `config.json` 新增 `locale` | `DEFAULT_CONFIG["locale"]="auto"`；`config.load_config()` 校验 `auto/zh-CN/en-US`，非法值归一化 `auto` 并记警告；`/api/status`、`/api/local/status`、WS `config` 带 `locale`/`locale_setting` | 验收记录 §1、§21.3；`ConfigLocaleTests`、`ServerI18nTests` |
| 切换入口 | 电脑端顶栏单按钮 `中/EN`；手机端设置抽屉语言行写回电脑端 | 顶栏按钮位于主题按钮与隐藏按钮之间；手机第 6 行 `#lang-btn` 发送 `config_set{locale}`；手机不持久化 locale | 验收记录 §9、§13、§21；M3 Edge 自动化与 M4 截图 |
| 手机端语言来源 | 跟随电脑端，两端始终一致 | `/api/status` 轮询 + WS `config.locale` 双通道同步，3 秒 pending 保护避免回弹；`applyLocale()` 不重建页面/不重连 | 验收记录 §14 第 3 项；`test_i18n_m3.py`、M3 真机模拟 |
| 服务端消息 | `message_code + params + message`，保留旧机器码 | `server.py` 统一 `_msg_payload`/`_error_payload`；WS/HTTP/默认麦克风/权限/驱动/实时输出/最近指令全面结构化；旧 `code`/`error_code`/`message` 保留 | 验收记录 §5–§7；`test_i18n_m1.py` 25 项 |
| 日志正文 | 英文日志，关键日志事件代码化不逐句翻译 | `i18n.log_event()` + `log.*` 事件键 + params；看板 `_log_entries` 结构化缓存，切语言按当前 locale 重绘，原始异常/堆栈原样保留 | 验收记录 §5.1、§10 第 5 项、§17；M4 英文日志抽屉截图 |
| 英文定稿 | 机翻初稿 + 术语表统一 + 人工审校 | M4 审校 14 个英文键，去除 `file(s)` 等机翻写法；统一 `Voice input hotkey`、`Realtime output`、`Default mic switch`、`IME mic`、`Pair code`、`Pairing expired` 等术语；快捷键发送当前语言 `labelText` | 验收记录 §17、§18；`test_i18n_m4.py` 审校断言 |

---

## 3. 交付物清单与项目实际状态

### 3.1 代码与工程交付

| 类别 | 交付物 | 说明 |
| --- | --- | --- |
| i18n 基础设施 | `src/i18n/__init__.py`、`src/i18n/formatter.py`、`src/i18n/locales/zh-CN.json`、`en-US.json` | 字典加载/回退/格式化/语言解析/事件日志渲染；`_BUILTIN_EN` 与 `_BUILTIN_ZH` 各 23 键内置最小兜底；缺键顺序 当前语言→`en-US`→键名 |
| 配置与启动 | `src/config.py`、`src/main.py`、`selftest.py` | `locale` 配置默认 `auto`、非法值归一化；启动调用 `i18n.initialize()`；自检增加语言接口与 404 检查 |
| 服务端与平台 | `src/server.py`、`src/core/rt_output.py`、`src/core/platform/*.py`、`src/core/driver_check.py`、`src/auth.py`、`src/core/audio_bridge.py`、`src/core/discovery.py` | 消息代码化、结构化状态字段、关键日志事件化、`/api/i18n/{locale}`、状态接口语言字段、`config_set` 语言写回 |
| 电脑端 | `src/dashboard.py` | 全量字典化、结构化解耦、语言按钮与重建切换、日志结构化缓存、托盘/弹窗/自检/驱动刷新；驱动引导说明按栏宽动态换行 |
| 手机端 | `static/index.html`、`static/app.js`、`static/style.css` | 原生 i18n 运行时、数据标记、`H5_FALLBACK` 127 键、语言行、随电脑端同步；`.app { overflow: hidden }` 消除关闭态抽屉横向溢出；无新增字体/色板 token |
| 门禁与 CI | `tools/check_i18n.py`、`.github/workflows/build.yml`、`.github/workflows/release.yml` | 本地/CI/发版 test job 均执行门禁；支持 `--json` 与临时目录负例测试 |
| 打包配置 | `VOBE.spec`、`config.example.json` | `datas` 包含 `('src/i18n/locales', 'i18n/locales')`；示例配置含 `locale` |
| 自动化测试 | `tests/test_i18n.py`、`test_i18n_m1.py`、`test_i18n_m2.py`、`test_i18n_m3.py`、`test_i18n_m4.py` 及既有测试适配 | 5 个新增模块共 98 项；全仓 17 个测试模块、194 项全绿 |
| README 截图 | `docs/images/dashboard-en.png`、`docs/images/mobile-en.png` | 取自 M4 矩阵的电脑端/手机端英文深色待机代表图，供 README 英文界面预览 |

### 3.2 文档交付

| 文档 | 更新内容 |
| --- | --- |
| `design/VOBE-多语言拓展计划书.md` | 决策表、§3.1 解析与回退、§3.4 缺键回退、§3.7 打包/H5 兜底、§7.1 测试策略、§8 验收清单、§9 风险表、§10 已敲定事项同步最终方案；新增 §11 变更记录（默认回退 `en-US`） |
| `design/VOBE-多语言拓展-M0验收记录.md` | M0–M4 完整验收记录第 1–20 节；补充变更第 21 节（默认回退 `en-US` 解析矩阵、交付物、执行记录与备注） |
| `design/system/VOBE-设计系统.md` | 新增 §10 多语言与文案规范；更新 §10.5 默认回退/缺键/内置兜底说明 |
| `design/system/VOBE-组件规范与验收清单.md` | 同步顶栏/热键弹窗/日志抽屉/设置抽屉等项目；新增 §5 多语言验收清单（M4 终验）及默认回退验收项 |
| `design/prototype/desktop.html`、`mobile.html` | 同步语言按钮、语音输入热键弹窗精简、移除平台能力边界块/日志计数、9 行手机设置抽屉与语言行等当前实现 |
| `design/README.md`、`vobe/README.md` | 同步原型/规范/验收记录目录与多语言现状；README 增加中英双语说明、英文预览、`locale` 配置行与门禁命令 |
| `docs/images/` | 新增 `dashboard-en.png`、`mobile-en.png` 代表截图 |

### 3.3 当前仓库实际状态（收尾完成后核查）

- 仓库 `C:\Dev\Vobe\vobe` 当前 `HEAD` 为 `19b905b`（提交信息 `feat(i18n): 落地中英双语支持并默认回退英文`），Git 工作区干净；该提交已推送至 GitHub（`github`）与码云（`origin`），两端 `refs/heads/main` 均为 `19b905b3f8405042965e0d8680d66014c89ba736`。本次未修改 `src/version.py`（仍为 `1.4.4`）、未打新 tag；`push main` 已触发 GitHub Actions `build.yml`，云端结果以 GitHub Actions 页面为准。
- 本地 `dist/VOBE.exe` 已重新打包：2027-01-02 22:18:12，71,280,212 字节，SHA-256 `2F512C494F2C6CFDF0D20795B45FF3DD6FE92538C0704C05DD7B805763BD5A1E`。使用固定 Python 3.15 解释器执行 `python -m PyInstaller VOBE.spec --noconfirm --clean`，退出码 0；归档共 204 个条目，核验包含 `i18n\locales\zh-CN.json`（556 键）与 `en-US.json`（562 键）、`static\index.html`、`static\app.js`、`static\style.css`、48 个 `assets\*` 文件，且从归档提取的双语 JSON 可正常解析。
- 打包前复跑校验全部通过：`compileall` 退出码 0；`tools/check_i18n.py` 输出 `OK: 0 residual Chinese/style/key issues`；`node --check static/app.js` 退出码 0；全量单测 `Ran 194 tests, OK`。
- 仓库根目录 `config.json` 与 `dist/config.json` 仍显式写有 `"locale": "zh-CN"`（用户本机配置，未被改动），因此本机界面仍显示中文；只有将 `locale` 设为 `auto` 或显式切换语言时才会体验新的回退策略。
- M4 截图矩阵（64 张）与 4 张汇总拼图、两份矩阵元数据 JSON 保存在本地 agent workspace，不纳入源码仓库；仓库只保留 README 引用的代表截图。

---

## 4. 质量验证与验收结果

### 4.1 自动化与门禁

| 验证项 | 结案结果 |
| --- | --- |
| `python -m compileall -q src tests tools selftest.py app.py` | 退出码 0 |
| `node --check static/app.js` | 退出码 0 |
| `python tools/check_i18n.py` | `OK: 0 residual Chinese/style/key issues`；`zh-CN=556`、`en-US=562`、`index=39`、`app.js` 字面量键 88、`fallback=127`、`allowlisted=33`、`errors=[]` |
| `python -m unittest discover -s tests -q` | **Ran 194 tests, OK**（0 失败 0 跳过） |
| 门禁负例覆盖 | `test_i18n_m4.py` 覆盖残留中文、逻辑耦合中文、字典漂移/占位符/英文含中文、CI 接线与文档/原型回写断言 |
| 兼容边界 | 旧 WS `code`、实时输出 `error_code`、`message` 字段全部保留；旧 `config.json` 无 `locale` 按 `auto`；旧 `append_log` 原始文本经 `raw` 保留；旧桌面端/旧 H5 缓存可继续显示服务端 `message` |

### 4.2 视觉与交互验收

- **电脑端 36 张矩阵**（真实 Tk 窗口）：`idle / recording / driver-missing / driver-partial / log-open / check-open / hotkey / rec-save / compact` × 中/英 × 深/浅；常规 1060×740、日志展开 1060×910、自检展开 1060×1051、紧凑 940×640。语言按钮全部可见且位置稳定（1060 宽 `x=905,w=37`；940 宽 `x=785,w=37`）。
- **手机端 28 张矩阵**（Edge headless + mock API/WS，390×844@2x）：`idle / hold-rec / toggle-rec / finishing / denied / rt-error / settings` × 中/英 × 深/浅；全部 28 张 `htmlScroll = bodyScroll = innerWidth = 390`、键帽无横向溢出、无控件裁切，设置抽屉 9 行。
- **矩阵目检发现并修复的问题**：
  1. 电脑端驱动引导说明原固定 `wraplength=430` 大于中栏可用宽度，`driver-partial` 英文长句被裁切丢字；改为按引导区实际宽度动态换行（初值 280，`<Configure>` 同步），重拍 36 张后完整显示。
  2. 手机端关闭态设置抽屉 `translateX(100%)` 使文档 `scrollWidth=710` 产生隐性横向溢出；给 `.app` 增加 `overflow: hidden` 后重拍 28 张，全部 `scrollWidth=390`。
- **英文长度预算**：顶栏状态 ≤22、手机状态条 ≤18、语音大按钮 ≤20、触控板提示行 ≤26、键帽主名 ≤7、meta ≤40、banner 标题 ≤46、设置行标题/说明 ≤18/30、安全说明 ≤220，均纳入测试并在矩阵中核对。
- **主题正交**：中/英 × 深/浅全部组合由矩阵覆盖，语言切换不修改主题 token，主题切换不覆盖语言设置。

### 4.3 补充变更验收（默认回退 `en-US`）

| 场景 | 结果 |
| --- | --- |
| `auto` + 系统 `zh-CN` / `zh-TW` / `zh-Hans-CN` | `zh-CN`（系统中文优先中文） |
| `auto` + 系统 `en-US` / `en-GB` / `fr-FR` / `ja-JP` / 空串 | `en-US`（默认回退英文） |
| 显式 `zh-CN`（系统 `ja-JP`）/ 显式 `en-US`（系统 `zh-CN`） | 显式配置优先，分别为 `zh-CN` / `en-US` |
| 非法配置 `fr-FR` 归一化 `auto` | 中文系统→`zh-CN`；其他系统→`en-US` |
| 直接传入不受支持值 `fr-FR` / `zh-TW` 给 `set_locale()`、`messages_for()` | 回退 `en-US` / 返回英文目录 |
| 缺键回退 | 当前语言 → `en-US` → 键名；缺键警告只记录一次；复数键可回退英文 `#other` |
| 中英字典文件全部缺失/为空 | 分别回退 `_BUILTIN_ZH` / `_BUILTIN_EN`（各 23 键、键集合一致），`catalog_status.ok=false` 且 `errors` 非空，程序不崩溃 |

---

## 5. 计划与实际偏差及处理

| 计划项 | 计划设定 | 实际结果 | 偏差处理与结论 |
| --- | --- | --- | --- |
| 文案键规模 | 预估约 480 键 | 中文 556 键 / 英文 562 键 | 超出预估主要因 M3 手机端补齐 127 个 `h5.*` 键及 M1/M2 服务端消息与日志事件细项；已全部通过键对齐/占位符/门禁检查，属合理范围扩展 |
| 默认回退语言 | 计划初版 `auto` 无匹配回退 `zh-CN` | 结案变更为默认回退 `en-US`，仅系统中文优先 `zh-CN` | 按用户确认的补充变更实施并同步计划书 §3.1/§8/§11、设计系统 §10.5、验收清单 §5.1 与 README；新增验收记录 §21，测试增至 194 项 |
| 日志语言 | 原界面日志仅中文模板 | 英文正文 + 关键日志 `log.*` 事件代码（中英各 89 条日志键） | 按敲定决策完成事件化；原始异常/堆栈/设备名/路径原样保留；`LocalizedText` 的 `str()` 固定源语言中文仅作旧兼容，界面/日志按当前 locale 渲染 |
| 手机端设置抽屉 | 计划初稿写 8 行 | 实际 9 行（新增语言行，位于第 6 行） | 原型、设计系统、组件验收清单、README 与测试已同步为 9 行 |
| UI 小问题 | 计划未列出 | 英文驱动引导换行裁切、手机关闭态抽屉 `scrollWidth` 溢出 | 在 M4 矩阵目检中发现并修复；未新增字体/色板/token，重拍矩阵并通过 193 项回归 |
| 工时估算 | 约 10.5–12 人日 | 未单独记录实际工时 | 按 M0–M4 顺序完成并留痕验收记录；不作为结案阻塞项 |

---

## 6. 主要风险与应对结果

| 风险 | 结案状态 | 实际应对与结果 |
| --- | --- | --- |
| 英文比中文长导致布局溢出/裁切 | 已控制 | 长度预算 + 940×640 紧凑布局堆叠/缩写 + 36/28 张矩阵目检；修复驱动引导动态换行，矩阵复检通过 |
| 中文显示文案被当逻辑判断导致英文下功能失效 | 已消除 | M1 服务端输出结构化 `code/params/permission.ok/cli_missing/output_code` 等；M2 看板去文案化；门禁对 `==`/`in`/`replace` 等逻辑耦合中文直接报错（0 违规） |
| 服务端消息代码化破坏旧客户端/旧测试 | 已控制 | 保留 WS `code`、实时输出 `error_code`、`message` 兼容字段；既有断言改读 `message_code`/结构化字段并保留机器码断言；全量回归通过 |
| PyInstaller 冻结包漏字典/路径不同 | 已控制（已重打包复核） | `VOBE.spec` datas 加入字典；冻结态路径模拟测试通过；内置双语言兜底；2027-01-02 22:18 重新打包产物（204 条目）实测归档含 `i18n\locales\zh-CN.json`（556 键）与 `en-US.json`（562 键）、`static/*`、48 个 `assets/*`，提取的双语 JSON 可正常解析 |
| 手机首屏/字典拉取失败白屏 | 已控制 | 页面内嵌中文静态兜底 + `H5_FALLBACK` 127 键；失败只 `console.warn` 一次、不阻塞录音/触控；属于故障兜底，不改变语言解析默认回退 `en-US` |
| 手机端与电脑端语言不一致/切换回弹 | 已控制 | 电脑端单一权威源 + `/api/status` 轮询 + WS `config` 推送 + 3 秒 pending 保护；双端真机模拟与 64 张矩阵覆盖 |
| 日志切语言历史条目残留旧语言 | 已控制 | 看板 `_log_entries` 结构化缓存 + 切换语言重绘；热键等参数使用语言无关 ASCII；英文日志截图无中文模板残留 |
| 术语不统一/机翻味 | 已控制 | M4 逐项审校 14 个英文键并统一术语；`check_i18n.py` 禁止 `file(s)` 等写法（由 M4 测试断言）；后续新增文案需先入双语字典并通过门禁 |
| 平台专属项（macOS/Linux）真机差异 | 留作既有边界 | 以结构化字段与平台单元测试覆盖；macOS/Linux 真机回归沿用项目既有「待真机回归」口径，不阻塞本次结案 |

---

## 7. 文档与资产索引

| 资产 | 位置 / 说明 |
| --- | --- |
| 多语言计划书 | `design/VOBE-多语言拓展计划书.md` |
| 验收记录（M0–M4 + 补充变更） | `design/VOBE-多语言拓展-M0验收记录.md`（§1–§20、§21） |
| 设计系统（含 §10 多语言规范） | `design/system/VOBE-设计系统.md` |
| 组件规范与验收清单（含 §5 多语言验收） | `design/system/VOBE-组件规范与验收清单.md` |
| 双端原型 | `design/prototype/desktop.html`、`design/prototype/mobile.html` |
| 设计文档入口 | `design/README.md` |
| 项目说明与配置/测试命令 | `vobe/README.md` |
| 门禁脚本 | `vobe/tools/check_i18n.py` |
| CI / 发版工作流 | `vobe/.github/workflows/build.yml`、`release.yml` |
| 字典 | `vobe/src/i18n/locales/zh-CN.json`（556 键）、`en-US.json`（562 键） |
| 截图矩阵 | 本地 workspace：`m4-desktop-*.png` 36 张 + `m4-mobile-*.png` 28 张 + 4 张汇总拼图 + `m4_desktop_matrix.json` / `m4_mobile_matrix.json`（不纳入源码仓库） |
| README 英文截图 | `vobe/docs/images/dashboard-en.png`、`vobe/docs/images/mobile-en.png` |
| 当前打包产物 | `vobe/dist/VOBE.exe`（2027-01-02 22:18:12，71,280,212 字节，SHA-256 `2F512C494F2C6CFDF0D20795B45FF3DD6FE92538C0704C05DD7B805763BD5A1E`，含最终默认回退变更） |

---

## 8. 变更记录

| 日期 | 变更 | 验收与文档同步 |
| --- | --- | --- |
| 2027-01-02 | M0–M4 多语言拓展依次实施并通过验收；英文审校、门禁脚本、64 张截图矩阵、文档/原型回写完成 | 验收记录 §1–§20；全量单测 193 项 |
| 2027-01-02 | 语言解析默认回退由 `zh-CN` 调整为 `en-US`；`auto` 下仅系统主语言为 `zh*` 时优先 `zh-CN`；显式配置优先；缺键与内置兜底同步 `en-US` 优先 | 计划书 §0/§3.1/§3.4/§3.7/§7.1/§8/§9/§10/§11；设计系统 §10.5；验收清单 §5.1；README `locale` 行；验收记录 §21；全量单测 194 项 |
| 2027-01-02 | 结案收尾：重新打包 `dist/VOBE.exe`；提交 `19b905b` 并推送至 GitHub 与码云；打包前复跑 `compileall`、i18n 门禁、`node --check` 与 194 项单测 | 本报告 §3.3、§6、§9、§10 同步更新；仓库工作区干净，GitHub/码云 `main` 均指向 `19b905b` |
| 2027-01-02 | CI 跨平台修复与设计文档入库：`test_i18n_m1.py` 三端兼容改造；`design/` 迁入仓库并把 `test_i18n_m4.py` 的 `DESIGN` 改为 `ROOT / "design"`；`test_audio_ownership.py` 固定 `zh-CN` 并新增 `message_code` 结构化断言；计划书 §7.2/§7.3/§11、验收记录 §22、本报告 §1/§8/§10/§11 同步更新 | 全量单测由 194 项增至 195 项；本地 Windows 195 项通过；`design/` 17 个文件纳入 Git；GitHub Actions #35 根因全部处理；二次修复 `007f4a2` 排除 #36 服务端 locale 夹具问题后，run #37 `53313607504` 云端通过（195 项 / skipped=3 / Selftest success，详见第 11 节与验收记录 §22） |

---

## 9. 后续事项

原「Git 提交与推送」「重新打包 exe」两项已在 2027-01-02 收尾完成（见 §3.3）。以下为正式发版与真机回归阶段的建议事项，不改变项目已结案的结论：

| # | 事项 | 现状 | 建议动作 / 完成标准 |
| --- | --- | --- | --- |
| 1 | 本机配置验证 | `config.json` / `dist/config.json` 显式 `locale=zh-CN`，本机仍中文 | 如需验证新 `auto` 策略，将 `locale` 改为 `auto` 并重启：中文系统显示中文，非中文系统显示英文；不要把测试用配置覆盖用户配置 |
| 2 | H5 故障兜底语言 | `/api/i18n/{locale}` 请求失败仍显示页面内嵌中文静态兜底与 `H5_FALLBACK` 127 键 | 当前明确属于异常故障兜底，不影响语言解析默认回退 `en-US`；如产品要求故障兜底也改英文，另行立项修改 `index.html` 静态兜底块、`app.js` `FALLBACK_LOCALE`/`H5_FALLBACK` 与相关门禁测试 |
| 3 | macOS/Linux 与真机回归 | 本轮真实验证环境为 Windows 真实 Tk + Edge headless 390×844@2x mock；macOS/Linux 平台专属自检、权限文案未做真机回归 | 发版前按既有口径在 macOS/Linux 实机补验平台专属自检（Linux 2 项、macOS 常态 1 项/异常 2 项）与驱动/权限文案；手机端补验 iOS Safari/微信 WebView 与真实麦克风 |
| 4 | 正式发版与云端构建 | 本地 `main` 与 GitHub/码云已同步至 `19b905b`；`build.yml` 已随 push 触发；未提升版本号、未打 release tag | 需要正式发版时按既有发布流程提升版本、打 tag 并执行三端发版，确认 GitHub Actions `i18n gate` 与三端构建结果 |
| 5 | 截图矩阵归档 | 64 张矩阵与拼图仅存本地 workspace，未纳入仓库 | 保留在本地验收档案即可；若团队需要归档，可在不影响 `check_i18n.py` 与仓库体积的前提下另行存放 |

---

## 10. 结案意见

VOBE 多语言拓展项目计划内的基础设施、服务端消息与日志代码化、电脑端 Tkinter、手机端 H5、英文审校与门禁回归均已完成并通过验收；补充的默认回退语言调整也已实现、同步写入计划书并通过专项验收。项目交付物、测试证据、门禁与文档闭环完整；2027-01-02 已完成本地重新打包、Git 提交 `19b905b` 并推送至 GitHub 与码云；随后完成了针对 GitHub Actions run #35 的 CI 跨平台修复与 `design/` 文档入库（第 11 节）。**同意结案并归档**；后续仅保留既有平台真机回归与正式发版流程（第 9 节）。

---

## 11. 补充记录：GitHub Actions CI 跨平台修复与 design 文档入库（2027-01-02）

### 11.1 背景与根因

GitHub Actions `ci` run `53309500126`（#35，提交 `19b905b`）的 `test (ubuntu)` job 在 `Unit tests` 阶段失败（`Ran 170 tests / FAILED (failures=1, errors=4, skipped=2)`），`Syntax check` 与 `i18n gate` 均通过，`Selftest (headless X)` 因前一步失败被跳过。三类根因及处理如下：

| 根因 | 失败证据 | 修改 | 结果 |
| --- | --- | --- | --- |
| `tests/test_i18n_m1.py` 顶层无条件导入 `WindowsBackend`，而 `windows.py` 导入期调用 `ctypes.WinDLL("user32")`，Ubuntu 无 `WinDLL`，导致 M1 模块导入失败、25 项用例未注册 | `ImportError ... test_i18n_m1` / `AttributeError: module 'ctypes' has no attribute 'WinDLL'` | 移除顶层 `WindowsBackend` / `MacOSBackend` 导入，改为用例内延迟导入；拆出三端基线权限用例 `test_base_permission_message_is_structured` 与 Windows 专属用例 `test_windows_permission_message_is_structured`（`@unittest.skipUnless(sys.platform == "win32", ...)`）；macOS 用例内导入 `MacOSBackend` | M1 模块在三端可导入收集 26 项；Windows 本地 26 项全跑；非 Windows 跳过 1 项 Windows 权限用例，其余 25 项（含 macOS/Linux 权限结构化、服务端消息、日志事件、Dashboard/Realtime 结构化）照常运行 |
| `tests/test_i18n_m4.py` 使用 `DESIGN = ROOT.parent / "design"` 读取仓库外兄弟目录 `C:\Dev\Vobe\design`，GitHub Checkout 只有 `vobe` 仓库，导致 3 个文档/原型测试 `FileNotFoundError` | `/home/runner/work/Vobe/design/system/...` 不存在 | `design/` 整个目录从 `C:\Dev\Vobe\design` 迁入仓库根 `C:\Dev\Vobe\vobe\design`；`DESIGN = ROOT / "design"`；README/设计 README 同步说明 | 3 个 M4 文档/原型检查在仓库内找到文件并通过；CI Checkout 可真实校验设计系统/验收清单/双端原型同步 |
| `test_audio_ownership.py` 的实时输出致命错误用例未固定 locale，却断言中文子串「缓冲溢出」；Ubuntu Runner 非中文系统按默认 `en-US` 返回英文 | `AssertionError: '缓冲溢出' not found in 'Realtime output buffer overflow...'` | 用例开头 `i18n.set_locale("zh-CN")` 并用 `self.addCleanup(i18n.set_locale, old_locale)` 恢复；`s = make_server()` 后显式设置 `s.cfg["locale"] = "zh-CN"`（服务端 `_effective_locale()` 按配置解析，缺失时 `auto` 跟随宿主语言）；新增 `self.assertEqual(err["message_code"], "rt.error.rt_overflow")` 结构化断言后再校验中文 `message` | 显式语言隔离 + 结构化断言双保险；在 `system_ui_language→en-US` 与全局 `en-US` 模拟下单独运行该用例仍通过（run #36 首轮复验暴露仅固定全局 locale 不足，已补 `cfg["locale"]` 固定） |

### 11.2 三个修改的实际影响与问题排除

| 修改 | 实际影响 | 已排除的问题 / 边界 |
| --- | --- | --- |
| 1. `test_i18n_m1.py` 三端兼容改造 | 全仓测试由 194 项增至 **195 项**（原“基线+Windows 权限”合并用例拆为 2 项）；历史 M0–M4 里程碑计数保持不变；Windows 本地 195 项通过（跳过 2 项既有 `WindowsAudioHelperTests` Windows COM 用例）；非 Windows 预计 `Ran 195, OK (skipped=3)`（Windows 权限 1 + Windows COM 2） | 排除 Ubuntu `ImportError` 与 M1 25 项被隐藏的问题；未改动 `src/core/platform/windows.py` 的生产导入策略，Windows 权限后端仍在 Windows 真实验证；后续新增跨平台测试须继续延迟导入平台专属后端并条件跳过，不得在顶层导入 `windows`/`windows_audio` |
| 2. `design/` 迁入仓库并改 `DESIGN = ROOT / "design"` | `vobe/design/` 下 17 个文件（约 320 KB：README、计划书、验收记录、结案报告、UX 设计方向、设计系统、组件验收清单、Logo 规范与 8 个 SVG、双端 HTML 原型）纳入 Git；仓库根 `README.md` 项目结构新增 `design/` 并更新测试数（17 模块 / 195 项）；`C:\Dev\Vobe\design` 原路径不再存在；历史验收记录 3 处绝对路径更新为 `C:\Dev\Vobe\vobe\design\...` | 排除 GitHub Checkout 缺 `design/` 的 3 个 `FileNotFoundError`；`tools/check_i18n.py` 不扫描 `design/`，迁入后仍 0 违规；`VOBE.spec` 未打包 `design/`，exe 体积/运行不受影响，现有 `dist/VOBE.exe`（SHA-256 `2F51...`）无需因本次仅测试/文档/目录调整而重打包；设计稿相对引用（`system/`、`prototype/`、`logo/`）随整目录迁移保持有效 |
| 3. `test_audio_ownership` 显式固定语言 + 结构化断言 | 用例不再依赖宿主默认 locale；全局 locale 通过 `addCleanup` 恢复现场，服务端 `s.cfg["locale"]="zh-CN"` 固定 `_effective_locale()` 解析；成功断言 `code`、`message_code` 与中文 `message` 三层 | 排除 Ubuntu 英文系统下中文断言失败；已用 `system_ui_language→en-US` 模拟复测通过；首轮 CI #36 发现仅固定全局 locale 无法覆盖服务端 `_msg_payload` 的 `cfg` 解析，二次修复补齐；不影响其他用例 locale（清理恢复旧值） |

**本地收尾验证（Windows，Python 3.15）**：`compileall` 退出码 0；`tools/check_i18n.py` 输出 `OK: 0 residual Chinese/style/key issues`（556/562 键、39 索引键、88 字面量键、127 兜底键、33 白名单）；`node --check static/app.js` 退出码 0；全量 `Ran 195 tests in 2.922s, OK`；专项 `test_i18n_m1 + test_i18n_m4 + test_audio_ownership` 共 46 项通过；在模拟 `system_ui_language→en-US` 且初始全局 `en-US` 条件下单独运行 `test_rt_output_fatal_...` 结果为 `Ran 1 test, OK`；导入 `tests.test_i18n_m1` 后 `src.core.platform.windows` 未进入 `sys.modules`；`tests.test_i18n_m4.DESIGN == C:\Dev\Vobe\vobe\design`。

**云端复验**：第一次推送（提交 `9c3d652`，run #36 / `53313315723`）已验证 M1 三端导入、`design/` 路径、测试收集数 `Ran 195 tests` 与 `skipped=3` 均符合预期，仅失败于 `test_audio_ownership` 用例：其服务端 `_msg_payload` 使用 `self._effective_locale()` 读取 `cfg["locale"]`，测试夹具未提供该键而走 `auto→en-US`，说明仅固定全局 `i18n` locale 不足。二次修复提交 `007f4a2` 在用例中显式写入 `s.cfg["locale"] = "zh-CN"` 并同步文档；推送后 **run #37 / `53313607504` 全流程 `success`**，`test (ubuntu)` 的 Syntax check、i18n gate、Unit tests、Selftest (headless X) 均通过，测试日志为 `Ran 195 tests in 1.765s` / `OK (skipped=3)`（Windows 权限后端 1 + Windows COM 2），M0–M4 全部多语言单测在 Ubuntu 云端通过。

**遗留边界**：macOS/Linux 实机 GUI 与平台自检真机回归仍按既有口径挂起；本次未修改运行时业务代码，已打包的 `dist/VOBE.exe` 继续有效；版本号保持 `1.4.4`、未打新 tag。
