# VOBE 多语言拓展 · M0 / M1 / M2 / M3 / M4 验收记录

- **验收日期**：2027-01-02
- **验收依据**：`design/VOBE-多语言拓展计划书.md` §3.1、§3.4、§3.5、§3.6、§3.8、§4、§5、§6.5、§7.1「M0 基础设施」「M1 服务端消息与日志代码化」「M2 电脑端 Tkinter」「M3 手机端 H5」「M4 审校与回归」、§8 验收清单
- **代码基线**：`C:\Dev\Vobe\vobe`，`src/version.py` 当前版本 `1.4.4`
- **验收环境**：Windows，Python 3.15（`C:\Users\btbj\AppData\Local\Python\pythoncore-3.15-64\python.exe`），Node.js `v22.23.2`，Microsoft Edge headless（CDP，390×844）
- **验收结论**：**M0 通过、M1 通过、M2 通过、M3 通过、M4 通过**（M1 记录自第 5 节起，M2 记录自第 9 节起，M3 记录自第 13 节起，M4 终验记录自第 17 节起；本轮完成英文审校、硬编码门禁、双端 64 张截图矩阵与文档/原型回写）；**补充变更「默认回退语言改为 en-US」已通过，见第 21 节**

---

## 1. 交付物核对

| 计划要求 | 实际交付 | 结果 |
| --- | --- | --- |
| `src/i18n/`：`t()`、`set_locale()`、`get_locale()`、可用语言列表 | `src/i18n/__init__.py`：提供 `t`、`set_locale`、`get_locale`、`available_locales`、`resolve_locale`、`normalize_locale_setting`、`initialize`、`catalog_status`、`messages_for`、`load_catalogs`、`reload_catalogs` | 通过 |
| `src/i18n/formatter.py` | 已实现：占位符单次替换、缺失参数保留占位符、英文 `#one/#other` 复数、中文固定 `#other`、`format_from` / `format_message` | 通过 |
| `src/i18n/locales/zh-CN.json`、`en-US.json` 骨架 | 已新增扁平点分键 JSON：中文 24 条、英文 26 条（英文多出的 2 条为 `msg.frames#one`、`msg.clients#one`） | 通过 |
| `src/config.py` 加 `locale`、`resolve_locale()` | `DEFAULT_CONFIG["locale"] = "auto"`；`load_config()` 校验 `auto / zh-CN / en-US`，非法值静默修正为 `auto` 并记警告日志，配置仍按最小覆盖落盘；`config.example.json` 增加 `"locale": "auto"` | 通过 |
| `VOBE.spec` datas 增加字典 | 已增加 `('src/i18n/locales', 'i18n/locales')`；冻结态读取 `_MEIPASS/i18n/locales`（兼容 `_MEIPASS/src/i18n/locales`） | 通过 |
| `/api/i18n/{locale}` | `server.py` 新增公开只读路由：受支持语言返回 `{locale, messages}` 且 `Cache-Control: no-cache`、`Content-Type: application/json; charset=utf-8`；未知语言返回 404 JSON（`error: unsupported_locale`） | 通过 |
| `/api/status` 加字段、`/api/local/status` 继承 | 两个接口均返回 `locale`（生效语言）与 `available_locales: ["zh-CN", "en-US"]` | 通过 |
| 单测 `tests/test_i18n.py` | 已新增 33 项测试：字典对齐、占位符、复数、回退、语言解析、字典加载与冻结路径、配置 `locale`、服务端接口与配置写回 | 通过 |

### 额外同步完成的基础设施衔接

| 项目 | 实现 | 结果 |
| --- | --- | --- |
| WebSocket `config` 载荷 | 新增 `locale`（生效语言）与 `locale_setting`（`auto` / `zh-CN` / `en-US`） | 通过 |
| WebSocket `config_set` | 支持 `{"locale": "en-US"}` 等合法值，写回配置并刷新当前语言；非法值记录警告并忽略 | 通过 |
| 启动初始化 | `src/main.py`、`src/dashboard.py` 的 `run_dashboard()` 在启动时调用 `i18n.initialize()`；字典缺失/为空记录错误日志并回退内置最小中文字典 | 通过 |
| 本地自检脚本 | `selftest.py` 增加语言字段、`/api/i18n/zh-CN`、`/api/i18n/en-US`、`/api/i18n/fr-FR` 404 检查 | 通过（脚本检查已补充，未在本机实际执行自检以免写入录音文件） |
| 语言解析策略 | `auto` 跟随系统 UI 语言：Windows `GetUserDefaultUILanguage`、macOS `AppleLanguages`、Linux `LC_ALL/LC_MESSAGES/LANG`；按主语言子标签匹配 `zh*→zh-CN`、`en*→en-US`，无匹配回退 `zh-CN` | 通过 |

---

## 2. M0 出口验收清单

| # | 验收项 | 验收方法 | 实际结果 | 结论 |
| --- | --- | --- | --- | --- |
| 1 | 键对齐 | `tests.test_i18n.CatalogAlignmentTests`：非复数键集合一致、英文复数键成对、每条值为非空字符串 | 4 项测试全部通过；中文 24 条 / 英文 26 条，`catalog_status={"ok": True, "counts": {"zh-CN": 24, "en-US": 26}, "errors": []}` | 通过 |
| 2 | 占位符一致 | 同键中英文占位符集合比对 + 格式化测试 | 所有共享键占位符一致；缺失参数保留 `{name}`；替换值不二次展开 | 通过 |
| 3 | 复数 | `FormatterTests`、`TranslationTests` | 英文 `count=1 → #one`（`1 frame`），`count=0/2 → #other`（`0 frames` / `2 frames`）；中文固定 `#other`（`2 个分片`）；英文缺 `#one` 时可回退 `#other` | 通过 |
| 4 | 回退 | `TranslationTests`、`CatalogLoadingTests`、`LocaleResolutionTests` | 缺键顺序 `当前语言 → zh-CN → 键名本身`；缺键警告只记录一次；字典缺失/为空回退内置中文并记 ERROR；`auto` 无匹配回退 `zh-CN` | 通过 |
| 5 | 冻结态能找到字典文件 | `CatalogLoadingTests.test_frozen_locales_dir_and_loading` 模拟 `sys.frozen=True` + `_MEIPASS`；检查 `VOBE.spec` datas | 冻结态 `locales_dir()` 指向 `_MEIPASS/i18n/locales`，可加载并输出 `Waiting for phone`；`VOBE.spec` 已含字典数据映射 | 通过（见备注 2） |
| 6 | `/api/i18n` 返回 200/404 正确 | `ServerI18nTests.test_i18n_endpoint_returns_catalog_and_404_for_unknown`、`test_i18n_route_registered` | `zh-CN` / `en-US` 返回 200 且响应头正确；`fr-FR` 返回 404；路由 `/api/i18n/{locale}` 已注册 | 通过 |
| 7 | 配置 `locale` 兼容 | `ConfigLocaleTests` | 默认 `auto`；非法值修正为 `auto` 并从覆盖文件移除；缺失值按 `auto` 处理；合法 `en-US` 保留并可落盘 | 通过 |
| 8 | 既有功能不回归 | 全量测试 `unittest discover -s tests` | **128 项测试全部通过**（原基线 95 项 + 新增 33 项），0 失败 0 跳过 | 通过 |

---

## 3. 执行记录

```text
命令 1（全量单测）：
  Set-Location 'C:\Dev\Vobe\vobe'
  $env:PYTHONPATH='C:\Dev\Vobe\vobe'
  python -m unittest discover -s tests -q
结果：
  Ran 128 tests in 2.223s
  OK

命令 2（M0 专项单测）：
  $env:PYTHONPATH='C:\Dev\Vobe\vobe'
  python -m unittest tests.test_i18n -v
结果：
  Ran 33 tests in 0.154s
  OK

命令 3（关键值抽查）：
  zh_count = 24
  en_count = 26
  catalog_status = {'ok': True, 'dir': '...\\src\\i18n\\locales', 'counts': {'zh-CN': 24, 'en-US': 26}, 'errors': []}
  resolve_locale('auto', en-GB) = en-US
  resolve_locale('auto', zh-TW) = zh-CN
  resolve_locale('auto', fr-FR) = zh-CN
  t('top.status.waiting') 中文 = 等待手机接入
  t('top.status.waiting') 英文 = Waiting for phone
  英文复数 count=1 → 1 frame；count=2 → 2 frames
  中文复数 count=2 → 2 个分片
  VOBE.spec 字典数据映射存在 = True
```

---

## 4. 备注与遗留提示

1. **中文复数键口径**：按计划书 §3.4「中文只写 `key#other`，英文 `key#one / key#other`」实现，因此 `zh-CN.json` 的键数比 `en-US.json` 少 2 条 `#one` 键；测试按「除 `#one` 外键集合一致 + 英文复数成对 + 中文必有 `#other`」校验。
2. **实际打包验证**：本轮未执行 PyInstaller 重新打包；冻结态字典路径与加载已通过单测模拟验证，`VOBE.spec` 已加入数据映射。后续发起三端发版或打包时，应复核产物内 `i18n/locales/*.json` 存在且非空（M0 出口已满足，打包验证作为发版前检查项保留）。
3. **字典范围为骨架**：当前 24/26 条仅覆盖基础设施示例、复数示例、错误/日志事件示例；完整界面文案与消息代码化属于 M1–M3 阶段，不在 M0 验收范围内。
4. **`selftest.py`**：已补充语言相关断言，但本轮未执行该脚本，避免在仓库目录生成录音落盘文件；可由后续联调/打包冒烟阶段统一执行。
5. 本轮改动未执行 Git 提交，保留在工作区；与之前未提交的默认麦克风修复、README/计划书更新并存。

---

# M1 服务端消息与日志代码化验收记录

- **验收日期**：2027-01-02
- **验收依据**：`design/VOBE-多语言拓展计划书.md` §3.5「服务端消息代码化」、§3.6「接口与配置改动」、§3.8「日志事件代码化」、§7.1「M1 服务端消息与日志代码化」
- **验收范围**：`src/i18n/`、`src/server.py`、`src/core/rt_output.py`、`src/core/platform/*.py`、`src/core/driver_check.py`、`src/core/audio_bridge.py`、`src/core/discovery.py`、`src/config.py`、`src/main.py`、`src/auth.py`、`src/dashboard.py`（仅平台自检结构化读取）、新增/适配单测
- **验收结论**：**通过**。M1 出口条件全部满足；M2/M3 界面与日志抽屉本地化不在本轮范围（见末尾遗留项）。

## 5. M1 交付物核对

| 计划要求 | 实际交付 | 结果 |
| --- | --- | --- |
| WS `error` 全部补 `message_code + params + message`，保留旧 `code` | `server.py` `_msg_payload` / `_error_payload` 统一构造。`err.voice_busy`、`err.hotkey_busy`、`err.not_owner`、`err.stale_session`、`err.not_ime_owner`、`err.bad_json`、`err.bad_message{type}`、`err.internal`、`err.not_authenticated` 已接入；`audio_busy` 两种场景通过 `message_code` 与 `reason=voice/hotkey` 区分；旧 `audio_busy`、`voice_busy`、`audio_not_owner`、`audio_stale`、`voice_not_owner` 原值保留 | 通过 |
| HTTP 403/429/本机限制错误代码化 | `err.bad_origin`、`err.rate_limited{seconds}`、`err.local_only` 按当前 locale 渲染；响应头携带 `X-Vobe-Message-Code`、`X-Vobe-Message-Params`；WS 未鉴权抛 `err.not_authenticated` | 通过 |
| `default_input` 增加 `message_code/params`，保留 `message` | `_default_input_state()` 输出 `enabled`、`switched`、`message`、`message_code`、`params`、`code`、`cli_missing`、`keyword`；`code` 为语义值（`off`/`cli_missing`/`no_keyword`/`not_found`/`already`/`switched`/`switch_failed`/`restored`/`restore_failed`/`no_saved`/`untouched`/`not_implemented`）；`msg.di.*` 共 17 个键 | 通过 |
| `platform_permission`、`audio_driver` 增加 `message_code/params` | `platform_permission` 新增 `message_code`、`code`、`params`；平台后端（Windows / macOS / Linux / 基类）返回 `LocalizedText`；`audio_driver` 返回 `message_code`、`params`、`missing` 并按 locale 重新渲染 `message`；驱动卸载结果使用 `driver.uninstall.*` | 通过 |
| 实时输出保留 `error_code` 并增加结构化错误文案 | `rt_output.py` 保留 `error_code` 原值（`rt_overflow`、`rt_write_error`、`rt_device_missing`、`rt_missing_dependency`、`rt_decode_error`、`rt_device_open_failed`）；新增 `error_message_code`、`error_params`、`message_code`、`params` 与 `error_details()`；`rt.error.*` 7 个错误键、`rt.reason.*` 3 个溢出原因键；服务端 fatal 广播携带 `message_code/params/message` | 通过 |
| 最近指令代码化 | `instr.key`、`instr.mouse.left`、`instr.mouse.right`、`instr.wheel`、`instr.hotkey` 共 5 个键；`_record_instruction_code()` 写入 `last_instruction_code`、`last_instruction_params`，`/api/local/status` 输出对应字段；语音热键标签继续兼容 `语音热键：未启用` | 通过 |
| 结构化字段供平台自检判断，禁止中文子串判断 | `_audio_routing_state()` 新增 `output_error_code`、`output_disabled`、`output_code`（`error/disabled/ready/configured/missing`）、`input_code`（`current/configured/missing`）、`input_missing`；`dashboard.py` `_platform_extra_diagnostics()` 完全改为读取 `message_code`、`permission.ok`、`cli_missing`、`code`，不再匹配“检测失败”“Wayland”“pactl”等文本 | 通过 |
| 快捷键增加 `id` 并兼容旧配置 | 默认快捷键加入 `copy/paste/enter/backspace/switch_window/escape`；`normalize_shortcuts()` 按 `code` 与平台默认项推断旧配置 `id`，未知项保留原样，非列表回退默认；WS `config` 载荷返回归一化后的 shortcuts | 通过 |
| 服务端/平台/启动关键日志改 `log.*` 事件代码 + params | `server.py`、`main.py`、`auth.py`、`config.py`、`core/platform/*.py`、`core/rt_output.py`、`core/driver_check.py`、`core/audio_bridge.py`、`core/discovery.py` 均通过 `i18n.log_event()` 输出；字典 `log.*` 中文 89 条、英文 89 条；`log_event` 附带 `event_code`、`event_params` 元数据，兼容轻量 logger 回退 | 通过 |
| 字典补充与对齐 | `zh-CN.json` 179 条、`en-US.json` 181 条；英文多出的 2 条为 `msg.clients#one`、`msg.frames#one`；中英非复数键集合一致；共享键占位符零不一致；M1 涉及键（`err.*`、`msg.di.*`、`msg.perm.*`、`driver.state.*`、`driver.uninstall.*`、`msg.rt.*`、`rt.error.*`、`rt.reason.*`、`instr.*`、`h5.key.*`）全部在两语言中存在 | 通过 |

### 5.1 日志事件化覆盖范围

- **服务端与入口**：启动、证书复用/生成/失败、配对成功/失败/轮换失败、限流、连接/断开/鉴权超时、WS 错误、音频开始/结束/停止失败/发送失败、热键按下/切换/释放失败、默认麦克风切换/恢复结果、实时输出启动/异常/分发失败、配置保存/非法值、配对码轮换、清空落盘、驱动卸载、前端调试。
- **平台后端**：`windows.py`、`windows_audio.py`、`macos.py`、`linux.py` 的关键日志改为事件码；原始异常信息通过 `detail` 参数原样带入，`exc_info=True` 堆栈保留。
- **辅助模块**：`audio_bridge.py`（落盘开启/关闭/写入/结束）、`discovery.py`（开启/关闭/发送失败）、`config.py`（目录与配置日志）同步完成。
- **静态扫描**：M1 范围内不再存在直接 `logger.info/warning/error/exception/debug("中文模板")` 调用；`dashboard.py` 的 6 处直接日志与界面文案属于 M2 范围，本轮未改。

## 6. M1 出口验收清单

| # | 出口验收项 | 验收方法 | 实际结果 | 结论 |
| --- | --- | --- | --- | --- |
| 1 | 旧字段（`code` / `error_code` / `message`）不缺失且语义不变 | 全量既有测试 + `test_i18n_m1` 断言旧机器码与 `message` | 既有 128 项测试保持通过；新增测试断言 `audio_busy`、`voice_busy`、`audio_not_owner`、`audio_stale`、`voice_not_owner`、`rt_overflow` 等旧码原值仍在；每个错误载荷均含非空 `message` | 通过 |
| 2 | 新 `message_code` / 关键 `log.*` 全部可查字典 | 源码字符串字面量扫描 + 动态键族统计 + 占位符检查 | 源码使用 163 个键字面量，0 缺键；`msg.perm.*` 10、`msg.di.*` 17、`msg.rt.*` 5、`driver.state.*` 6、`driver.uninstall.*` 10、`rt.error.*` 7、`rt.reason.*` 3、`instr.*` 5、`h5.key.*` 6，双语均存在；占位符不一致 0 | 通过 |
| 3 | 原测试改断言 `message_code` 后全绿 | `unittest discover -s tests -q` + M1 专项测试 | **153 项全部通过**（M0 基线 128 项 + M1 新增 25 项），0 失败 0 跳过；M0 测试键数断言已改为读取实际字典条数，避免字典扩充后误报 | 通过 |
| 4 | 结构化字段替代中文子串判断 | `DashboardStructuredTests.test_platform_extra_diagnostics_uses_structured_fields`、`ServerStructuredMessageTests.test_local_status_permission_driver_and_routing_are_structured` | 传入与旧关键字完全无关的 `message` 文本仍能按 `message_code`/`cli_missing`/`ok` 正确生成 macOS/Linux 专属诊断项；路由状态返回 `output_code`/`input_code`/`input_missing` 结构化值 | 通过 |
| 5 | HTTP 错误与未鉴权错误携带结构化信息 | `ServerStructuredMessageTests.test_http_rejections_and_auth_error_carry_structured_codes` | 403 来源拒绝返回 `X-Vobe-Message-Code: err.bad_origin`；429 返回 `err.rate_limited` 且 `X-Vobe-Message-Params` 含 `seconds`；本机限制返回 `err.local_only`；未鉴权 `PermissionError` 参数为 `LocalizedText("err.not_authenticated")` 并可切换英文 | 通过 |
| 6 | 实时输出状态与 fatal 回调文案代码化 | `RealtimeOutputStructuredTests`、`ServerStructuredMessageTests.test_rt_fatal_ws_payload_has_message_code_and_params` | `status()` 同时含 `error`、`error_code`、`error_message_code`、`error_params`、`message_code`、`params`；未知错误码回退 `rt.error.generic`；溢出错误 `reason` 按 `rt.reason.seconds` 本地化；WS `rt_output_error` 载荷含 `message_code`、`params`、`message` | 通过 |
| 7 | 最近指令与默认麦克风结构化 | `test_instruction_messages_are_structured_and_localized`、`test_default_input_state_structured_and_localized` | 按键/左键/右键/滚轮/语音热键均写入 `instr.*` 代码与参数；默认麦克风切换成功为 `msg.di.switched`，缺失 CLI 为 `msg.di.cli_missing` 且 `cli_missing=true` | 通过 |
| 8 | 快捷键 `id` 推断兼容旧配置 | `ShortcutIdTests`、`test_config_payload_has_shortcut_ids_and_locale` | 默认 6 项含稳定 `id`；旧配置 `CTRL+C`、`ctrl+v`、`Enter` 可推断为 `copy`、`paste`、`enter`；未知快捷键不强行推断；`config` 载荷返回 `id`、`locale`、`locale_setting` | 通过 |
| 9 | 日志事件渲染与元数据 | `CatalogAndLogEventTests.test_log_event_carries_event_code_and_renders_current_language`、`test_log_event_lightweight_logger_fallback` | 英文 locale 下 `log.auth.failed` 输出英文且保留 `peer`/`failures` 参数；LogRecord 携带 `event_code`、`event_params`；切回中文按中文模板渲染；轻量 logger 回退可工作 | 通过 |
| 10 | 本地闭环自检通过 | `python selftest.py` | 公开状态、本机状态、语言字典接口、未知语言 404、本机调试接口、跨站 Origin 拒绝、错误配对码拒绝、正确配对码通过、连接统计、配置查询默认麦克风状态、语音热键标签最近指令、音频分片落盘全部通过，输出“自检通过” | 通过 |
| 11 | 源码语法与导入检查 | `python -m compileall -q src selftest.py` | 退出码 0 | 通过 |

## 7. M1 执行记录

```text
命令 1（M1 专项单测）：
  Set-Location 'C:\Dev\Vobe\vobe'
  $env:PYTHONPATH='C:\Dev\Vobe\vobe'
  python -m unittest tests.test_i18n_m1 -q
结果：
  Ran 25 tests in 0.318s
  OK

命令 2（全量单测）：
  python -m unittest discover -s tests -q
结果：
  Ran 153 tests in 2.485s
  OK

命令 3（本地闭环自检）：
  python selftest.py
结果：
  OK 公开状态接口: windows
  OK 本机状态接口: windows
  OK 语言字典接口: zh-CN
  OK 语言字典接口: en-US
  OK 未知语言返回 404
  OK 本机调试接口
  OK 跨站 Origin 被拒绝
  OK 错误配对码被拒绝
  OK 正确配对码通过
  OK 状态 connected 仅统计已鉴权连接
  OK 配置查询包含默认麦克风状态
  OK 语音热键标签写入最近指令
  OK 音频分片已落盘: vobe-20270102-204244.webm
  自检通过（退出码 0）

命令 4（语法编译）：
  python -m compileall -q src selftest.py
结果：
  compile_exit=0

命令 5（字典与键覆盖核对）：
  zh = 179, en = 181
  catalog_status = {'ok': True, 'dir': '...\\src\\i18n\\locales',
                    'counts': {'zh-CN': 179, 'en-US': 181}, 'errors': []}
  en 比 zh 多出的键：msg.clients#one、msg.frames#one
  log.* 键数：zh 89 / en 89
  源码使用键字面量 163 个，缺失 0
  placeholder_mismatch = []
  M1 范围直接 logger.* 模板调用 = 0
```

## 8. M1 备注与遗留提示

1. **M1 范围为后端消息与关键日志代码化**：`src/dashboard.py` 的界面文案、6 处直接日志调用、日志抽屉结构化缓冲与切换语言重绘属于 **M2**；`static/` 的 H5 静态文案、`/api/i18n` 拉取与 `config_set` 语言切换交互属于 **M3**。本轮未声称完成 M2/M3。
2. **公开状态接口保持精简**：`/api/status` 的 `default_input` 仍按既有安全边界仅返回 `{enabled, switched}`，避免向局域网暴露本机诊断字段；完整结构化字段在 `/api/local/status` 与 WS `config` 载荷中返回。该行为符合 M0 三层状态设计及既有测试断言。
3. **计划键表外的补充键**：实现中新增了 `msg.di.no_virtual_keyword`、`driver.state.ready`、`driver.state.missing_error`、`msg.rt.no_stream`、`rt.reason.*`、`driver.uninstall.*` 等键，均已纳入中英字典并通过键对齐与占位符检查；建议在 M4 文档回写时同步补入计划书键表，避免后续维护偏差。
4. **驱动卸载入口静态文案**：`driver_check.py` 的 `_uninstall_descriptor()` 中 `label` / `hint` 仍为中文静态描述（属于看板展示文案），M1 只完成了驱动状态 `message_code/params/missing` 和卸载结果 `driver.uninstall.*` 的代码化；M2 看板本地化时需将其一并纳入字典或显示层转换。
5. **打包与提交**：M0/M1 改动仍未执行 Git 提交；本轮未重新执行 PyInstaller 打包，M0 已在 `VOBE.spec` 中加入 `src/i18n/locales` 映射，M1 仅修改已入包源码与现有字典文件，不新增数据文件路径，后续发版/打包阶段应按既有流程复核冻结产物中 `i18n/locales/*.json` 存在且可加载。
6. **自检副作用**：`selftest.py` 运行验证了音频分片落盘，在仓库 `recordings/` 下生成 1 个自检录音分片（未计入源码改动）。

---

# M2 电脑端 Tkinter 验收记录

- **验收日期**：2027-01-02
- **验收依据**：`design/VOBE-多语言拓展计划书.md` §4.1–§4.5「电脑端 Tkinter 落地」、§7.1「M2 电脑端 Tkinter」、§8「验收清单（多语言部分）」
- **验收范围**：`src/dashboard.py`、`src/core/driver_check.py`、`src/i18n/locales/zh-CN.json`、`src/i18n/locales/en-US.json`、`tests/test_i18n_m2.py`、`tests/test_config_platform.py`、`tests/test_dashboard_tray.py`
- **验收环境**：Windows，Python 3.15；真实 Tk 窗口冒烟与截图在 Windows 桌面会话中执行
- **验收结论**：**通过**。M2 出口条件满足：电脑端界面文案全部字典化、关键日志事件化并保留结构化缓存、顶栏语言单按钮直切与写回配置、语言切换重建与托盘/弹窗/日志刷新均已落地并验证；M3 手机端与 M4 全量审校不在本轮范围。

## 9. M2 交付物核对

| 计划要求 | 实际交付 | 结果 |
| --- | --- | --- |
| 界面可见文案全部走字典 | `src/dashboard.py` 顶栏、标题、左右中三栏、4 个设置行、驱动卡、日志/自检抽屉、17 项基线自检与 macOS/Linux 平台专属项、热键弹窗、清空落盘/卸载确认弹窗、通知、toast、托盘菜单/标题/通知全部改为 `i18n.t(...)`；`CanvasHotkeyInput` 占位符、热键 `MODES` 改为 code + 字典键；模块内可见中文纯文本字面量扫描为 0（仅保留注释/文档字符串） | 通过 |
| 中英字典补全、键与占位符一致 | `zh-CN.json` **436 键**、`en-US.json` **441 键**；英文多出的 5 键均为复数 `#one`（`drawer.count.ok/warn/error#one`、`msg.frames#one`、`msg.clients#one`）；新增 `log.hotkey.updated.hold/toggle`、`log.hotkey.cleared`、`log.locale.dialogs_closed`、`driver.uninstall.label/hint.*`、`driver.card.unsupported_name`、`diag.permission.label` 等键；英文唯一含中文字符的值为 `top.lang.short.zh = "中"`（语言按钮按当前语言显示，属预期） | 通过 |
| 顶栏新增语言单按钮 | 顶栏右侧从右到左为：隐藏主界面 → 语言（当前 `zh-CN` 显示「中」、`en-US` 显示 `EN`）→ 主题 → 平台标签 → 版本；语言按钮带 `top.lang.tooltip` 悬停提示；位置在主题按钮与隐藏按钮之间 | 通过 |
| 单按钮直切、写回 `config.json`、重建界面 | `toggle_language()` → `_apply_locale(next, persist=True)`：写 `cfg["locale"]` 并 `config.save_config`、`i18n.set_locale`、同步状态快照、关闭临时弹窗、`_rebuild_ui()`、刷新托盘文案、焦点落回语言按钮；同语言不重建 | 通过 |
| 重建时状态保留 | `_rebuild_ui` 保留 `_log_collapsed` / `_strip_collapsed`，重绘二维码与日志历史；重置 `_compact` 并按当前宽度重新应用紧凑布局；重建不触碰服务端连接、录音、实时输出对象 | 通过 |
| 结构化日志缓存与切换语言重绘 | `append_log(code, /, **params)` 主线程写入 `_log_entries`（结构化 `{ts, code, params, raw}`，裁剪上限 400 条），非主线程经 `_log_queue` 入队；`append_log_raw` 兼容原始文本；`_format_log_entry` 按当前 locale 渲染；`_render_log_history` 在切换语言后重绘全部条目；`i18n.log_event` 用于服务线程/异常日志 | 通过 |
| 关键日志事件化 | 看板启动/轮询/状态采集/渲染异常/二维码/配对码轮换/配置保存/灵敏度/落盘/驱动/托盘等改用 `log.*` 事件代码；热键更新按模式使用 `log.hotkey.updated.hold/toggle`，参数为语言无关 ASCII 组合键，新增 `log.hotkey.cleared`，避免切换语言后历史日志残留旧语言词；`server.log_startup` 残留中文技术标记改为英文标记 | 通过 |
| 去文案化重构（禁止按中文显示文案做逻辑） | `_format_audio_routing` 返回结构化 `out_code/out_name/out_display/out_keyword/out_device/out_error/in_code/...`；`render_status` 按 `out_code`/`in_code`/`rt_error` 判断；`_style_hotkey_button(text, enabled)` 显式接收结构化 enabled；`_make_drawer_toggle(..., kind="log"|"selfcheck")` 与 `_update_toggle_arrow` 按 kind 更新文案；平台专属诊断按 `message_code`/`ok`/`cli_missing`/`code` 判断；`_localized_message` 优先 `message_code+params` 而非旧 `message` 缓存 | 通过 |
| 诊断/驱动文案字典化 | 17 项基线诊断及 macOS/Linux 平台专属项全部字典化；`driver_check._uninstall_descriptor()` 为 windows/macos/linux 增加 `label_code`/`hint_code`（保留旧 `label`/`hint` 兼容字段），看板优先按 code 渲染按钮、卸载确认正文与提示；Linux 驱动显示名改为语言中性的 `PulseAudio virtual sink`；不支持的平台由看板按 `driver.card.unsupported_name` 显示 | 通过 |
| 手机端切语言同步到电脑端 | `render_status` 读取状态里的 `locale`，与当前 `_locale` 不同且受支持时调用 `_apply_locale(remote, persist=False)`（不改写本机 `config.json`）；本机切换时同步更新状态快照中的 `locale`，修复了“旧快照把界面弹回旧语言”的回归；手机端交互（M3）不在本轮范围 | 通过 |
| 英文长度预算与紧凑布局 | 英文顶栏、按钮、弹窗按 §4.4 预算落字并通过长度测试；940×640 紧凑模式（侧栏 264）下英文右栏“鼠标灵敏度 / 语音输入热键”设置行在标签+控件超出 232px 可用宽度时自动改为上下两行，滑杆紧凑宽度 150px，中文仍保持原同行布局；自检格 `Platform permission` 缩短为 `Platform access`（15 字符）避免五列格子末字裁切；抽屉英文提示 `Showing recent log` / `17 baseline checks · platform extras` 完整显示 | 通过 |

### 9.1 测试覆盖变化

- 新增 `tests/test_i18n_m2.py` **18 项**：M2 键双向存在、英文除语言按钮外无中文、占位符一致、英文长度预算、驱动卸载 code、结构化音频路由（含中英切换）、热键 helper 去文案化、抽屉 kind 文案、结构化日志缓存与切换语言重绘/裁剪、诊断中英切换与 `message_code` 优先、平台专属诊断结构化字段、locale 持久化/不持久化、远端 locale 跟随不落盘、`append_log(code=...)` 占位符参数不与形参冲突、本机切换同步旧状态快照、托盘文案刷新、本地化消息辅助。
- 适配既有测试：`tests/test_dashboard_tray.py` 日志断言改为事件码 `log.tray.minimized_no_tray`；`tests/test_config_platform.py` 路由断言改为结构化字段并临时切换/还原 locale。

## 10. M2 出口验收清单

| # | 验收项 | 验收方法 | 实际结果 | 结论 |
| --- | --- | --- | --- | --- |
| 1 | 电脑端界面文案全部字典化 | 源码字符串扫描 + `test_i18n_m2` 键覆盖/英文无中文/占位符测试 | `dashboard.py` 非三引号中文字符串字面量 **0**；全部可见文案经 `i18n.t`；`driver_check.py` 仅保留旧 `label`/`hint` 兼容字段与原始 `pactl` 技术 detail（看板不再消费中文兼容字段）；英文字典除 `top.lang.short.zh="中"` 外无 CJK | 通过 |
| 2 | 顶栏语言按钮位置、直切、写回配置 | 真实 Tk 冒烟 + `test_apply_locale_persists_config_and_updates_global_locale`、`test_local_locale_switch_updates_stale_status_snapshot` | 按钮顺序版本→平台→主题→语言→隐藏；`zh-CN` 显示「中」、`en-US` 显示 `EN`；本机点击后 `cfg["locale"]` 写为 `en-US` 并调用 `save_config`，全局 locale 与窗口标题同步；旧状态快照不会把语言弹回；冒烟中 1060/940 顶栏控件完整容纳、无换行溢出 | 通过 |
| 3 | 切换语言重建不丢状态、托盘刷新、焦点回顶栏语言按钮 | 真实 Tk 冒烟：zh 深色 1060、日志抽屉展开、已有日志历史时切换 en；`test_drawer_toggle_uses_explicit_kind_and_locale`、`test_tray_texts_refresh_on_locale_switch` | 切换后 `_locale=en-US`、`_log_collapsed=False` 保持、窗口高度 910→911（1px 舍入）、历史日志两条由中文重绘为英文、`focus_get() is lang_btn` 为真；托盘中英标题/菜单/通知刷新并调用 `update_menu()`；连接/录音对象未触碰 | 通过 |
| 4 | 切语言前关闭热键/确认弹窗并提示 | 真实 Tk 冒烟：打开英文热键弹窗后切换语言；`_close_transient_dialogs` 代码审查 | 弹窗 `destroy()` 且 `_hotkey_dialog is None`；同时写入 `log.locale.dialogs_closed`（中文“界面语言已切换，已关闭打开的弹窗” / 英文 `Language changed; open dialogs were closed`），重建后日志抽屉可见该提示；模态确认弹窗关闭路径相同 | 通过 |
| 5 | 英文日志正文无中文模板残留、历史日志切换语言重绘 | 真实 Tk 冒烟日志抽屉截图 + `test_structured_log_history_redraws_in_new_locale` + 日志字面量/键扫描 | 英文截图日志为 `QR code generated: ...`、`Pair code changed to 482913 (new connections only; existing stay connected)`、`Voice input hotkey updated: Ctrl+Alt+V · Hold`、`Status collection failed: timeout`；历史日志切换后全部按英文模板重绘，hotkey 日志参数用 `Ctrl+Alt+V` 等与语言无关文本；`raw`/异常 detail 按白名单保持原样 | 通过 |
| 6 | 1060×740 与 940×640 中英界面无截断/重叠/溢出 | 真实 Tk 截图 9 张逐张目检：zh 深色 1060 等待接入、en 深色 1060 录音中、zh 深色 1060 驱动缺失、en 浅色 940 已连接待机、zh 浅色 940 驱动部分匹配、en 深色 1060 日志展开、en 浅色 940 自检展开、en 热键弹窗、zh 清空落盘确认 | 初检发现 940 英文右栏“Mouse sensiti…/Voice input hotke…”被裁切、自检格 `Platform permissio` 末字被裁切；已通过紧凑设置行上下堆叠 + 滑杆 150px + `Platform access` 修正并重拍复检：右栏标签/按钮/读数完整，自检 5 列 17 项全部完整显示，弹窗按钮与危险提示完整；语言按钮两宽度位置稳定 | 通过 |
| 7 | 英文长度预算 | `test_english_length_budgets_key_values` | 顶栏状态 6 键均 ≤22（如 `Driver missing · Input` 22、`Waiting for phone` 17）；`left.pair.rotate ≤10`；`left.pair.title ≤22`；`drawer.strip.hint ≤44`；`config.mic.desc ≤22`（`Auto-switch on pairing` 22）；`modal.hotkey.title ≤20`；`modal.hotkey.combo.title ≤24`（23）；`modal.hotkey.note ≤64`；全部通过 | 通过 |
| 8 | 热键弹窗/清空确认中英语义完整、无旧触发类型控件 | 截图 + 字典键检查 + 测试 | en 热键弹窗仅“Interaction mode（Hold to talk / Tap to toggle）”“Hotkey (click & press)”“Sends ime_voice_start then audio_start; release ends both.”与 Cancel/Save；zh 清空确认保留“12 个音频文件 / 约 34.2 MB / 此操作不可恢复 / 实时语音链路不受影响”；无触发类型下拉 | 通过 |
| 9 | 诊断/自检/驱动/路由英文完整 | 截图 `m2-en-light-940-selfcheck.png` + `test_diagnostics_switch_language_and_use_message_codes`、`test_platform_extra_diagnostics_use_structured_fields_in_english`、`test_audio_routing_is_structured_and_locale_aware` | 17 项自检英文 label/value 全部完整：`Service startup`、`Single instance`、`Runtime mode`、`Port listener`、`WebSocket`、`Pair code`、`Self-signed cert`、`TLS binding`、`Scheme match`、`Realtime output`、`Mic switch`、`Local driver`、`UDP discovery`、`Audio uplink`、`Recordings`、`Platform access`、`Last input`；平台专属项结构化渲染；`PARTIAL_MATCH` 等错误码原样保留 | 通过 |
| 10 | 全量单测、编译、自检回归 | `compileall`、`unittest discover`、`python selftest.py` | `compileall` 退出码 0；**171 项测试全部通过**（M1 基线 153 + M2 新增 18），0 失败 0 跳过；`selftest.py` 全部检查 OK 并输出“自检通过” | 通过 |

## 11. M2 执行记录

```text
命令 1（字典合并/补键）：
  python m2_locales.py
结果：
  zh-CN total keys 436
  en-US total keys 441

命令 2（语法编译）：
  Set-Location 'C:\Dev\Vobe\vobe'
  $env:PYTHONPATH='C:\Dev\Vobe\vobe'
  python -m compileall -q src tests selftest.py
结果：
  退出码 0

命令 3（全量单测）：
  python -m unittest discover -s tests -q
结果：
  Ran 171 tests in 2.528s
  OK

命令 4（本地闭环自检）：
  python selftest.py
结果：
  OK 公开状态接口: windows
  OK 本机状态接口: windows
  OK 语言字典接口: zh-CN
  OK 语言字典接口: en-US
  OK 未知语言返回 404
  OK 本机调试接口
  OK 跨站 Origin 被拒绝
  OK 错误配对码被拒绝
  OK 正确配对码通过
  OK 状态 connected 仅统计已鉴权连接
  OK 配置查询包含默认麦克风状态
  OK 语音热键标签写入最近指令
  OK 音频分片已落盘: vobe-20270102-210815.webm
  自检通过（退出码 0）

命令 5（真实 Tk 冒烟，9 张状态截图）：
  python shots_m2.py
结果：
  saved m2-zh-dark-1060-main.png 1060 740
  saved m2-en-dark-1060-recording.png 1060 740
  saved m2-zh-dark-1060-driver-missing.png 1060 740
  saved m2-en-light-940-idle.png 940 640
  saved m2-zh-light-940-partial.png 940 640
  saved m2-en-dark-1060-log.png 1060 910
  saved m2-en-light-940-selfcheck.png 940 1049
  saved m2-en-hotkey-dialog.png 360 309
  saved m2-zh-clear-confirm.png 320 173
  after switch dialog: None locale: en-US
  log tail: {'ts': ..., 'code': 'log.locale.dialogs_closed', 'params': {}, 'raw': ''}

命令 6（切换语言抽屉/日志/焦点专项冒烟）：
  切前：zh-CN, _log_collapsed=False, height=910, 日志含中文两条
  切后：en-US, _log_collapsed=False, height=911, focus_get() is lang_btn = True
  日志重绘：QR code generated ... / Pair code changed to 654321 ... 全英文
  status locale=en-US, cfg locale=en-US

命令 7（硬编码中文扫描）：
  dashboard.py 非三引号中文字符串字面量 = 0
  driver_check.py = 8（旧 label/hint 兼容字段 6 处、pactl 原始技术 detail 1 处、不支持平台旧 name 1 处；看板按 label_code/hint_code/unsupported_name 渲染）
```

## 12. M2 备注与遗留提示

1. **M2 范围边界**：本轮完成电脑端 Tkinter；手机端 H5 字典拉取/语言切换交互属于 **M3**，英文全文审校、`tools/check_i18n.py`、9 类状态 × 2 语言 × 2 主题完整截图矩阵属于 **M4**。本轮 9 张截图覆盖代表性关键状态（等待、空闲、录音、驱动缺失、驱动部分匹配、日志展开、自检展开、热键弹窗、清空确认），完整矩阵留待 M4 统一回归。
2. **`CanvasSelect` 保留**：原触发类型下拉已从热键弹窗移除，`CanvasSelect` 类当前无调用；按计划 §4.3 暂未删除，M4 扫描时纳入白名单或统一清理。
3. **`log.hotkey.updated` 兼容保留**：新增按模式区分的 `log.hotkey.updated.hold/toggle` 与 `log.hotkey.cleared` 作为实际事件，旧键保留在字典中供兼容；日志参数不携带运行期本地化字符串。
4. **`driver_check.py` 兼容字段**：`uninstall.label` / `hint` 仍保留中文原值供旧调用兼容，看板统一优先读取 `label_code` / `hint_code`；`_sounddevice_lists` 的异常 detail 属于原始技术载荷白名单；Linux 驱动显示名统一为语言中性的 `PulseAudio virtual sink`。
5. **未做真机回归**：macOS/Linux 平台专属自检与驱动卸载文案已用结构化单测覆盖并通过，但未在真机运行截图；沿用既有「macOS/Linux 待真机回归」口径。
6. **打包与提交**：M0/M1/M2 源码改动仍未执行 Git 提交，本轮未重新执行 PyInstaller 打包；后续三端发版/打包时需复核冻结产物内 `i18n/locales/*.json` 存在且可加载。`selftest.py` 在仓库 `recordings/` 下生成 1 个自检录音分片（未计入源码改动）。

---

## 13. M3 交付物核对

| 计划要求 | 实际交付 | 结果 |
| --- | --- | --- |
| 字典补齐约 130 个 `h5.*` 键，中英对齐、占位符/复数一致 | `zh-CN.json` 增至 **556 键**（新增 120 个 `h5.*`，含 `h5.audio.sent#other`）；`en-US.json` 增至 **562 键**（新增 121 个 `h5.*`，英文多 1 个 `h5.audio.sent#one`）；`h5.*` 共 **127 个键**覆盖状态、banner、触控板/滚轮、快捷键、语音按钮、热键标签、音频上行/错误、统计、设置抽屉 9 行、输出/权限、语言按钮与安全说明；`h5.audio.sent#one/#other` 使用 `{count}` 经 `i18n.render()` 验证；`h5.key.switch_window` 英文按预算改为 `Switch` | 通过 |
| `static/index.html` 静态文案改 `data-i18n`，页面只保留中文兜底 | 顶栏 3 处、banner、触控板 2 行、滚轮、快捷键区域、语音区 4 处、设置抽屉标题/9 个设置行/安全说明/重连按钮/输入框与滑杆 aria 等全部接 `data-i18n` / `data-i18n-attr`；`lang-btn` 新增在平台行之后（第 6 行），共 9 个 `.set-row`；静态中文全部置于 `<!-- I18N-FALLBACK:START ... END -->` 注释块；`?v=` 资源版本升级为 `20270102-m3` | 通过 |
| `static/app.js` 实现 `dict / t(key, params) / applyLocale()` | 原生 IIFE 内新增 `H5_FALLBACK`、`dictCache`、`t(key, params)`（支持 `#one/#other` 英文复数与 `{name}` 单次替换）、`hasTranslationKey`、`ensureLocale()`、`prefetchLocale()`、`applyLocale()`；`applyLocale` 同步 `document.documentElement.lang`、`document.title`、所有 `[data-i18n]` / `[data-i18n-attr]`，并强制重绘快捷键（`shortcutsSignature` 重置）、输出状态、权限、banner、主题 tooltip、麦克风按钮、顶栏/统计/热键标签/电平提示 | 通过 |
| 启动后按 `/api/status.locale` 拉取字典，失败回退中文、不阻塞录音/触控 | `fetchStatus()` 先 `syncLocaleFromServer(status.locale)`；`ensureLocale()` 调 `/api/i18n/{locale}` 并写入内存缓存；成功后首次加载另一语言用于切换；失败时仅 `console.warn` 一次（`VOBE i18n catalog unavailable; keeping Chinese fallback`），保持 `zh-CN` + `H5_FALLBACK` 与页面中文兜底，不进入异常分支；真实浏览器模拟 `en-US` 字典 500，页面保持中文并可正常开始/结束录音 | 通过 |
| 设置抽屉新增语言行，手机点击后经 `config_set` 写回电脑端 | 新增 `#language-row`（`h5.settings.language.title/desc`）与 `#lang-btn`（`h5.lang.zh / h5.lang.en` 自称切换）；`switchLanguage()` 乐观更新并把 `{type:'config_set', locale: target}` 发给电脑端；服务端 `config` 回包/`/api/status` 确认；手机不写 `localStorage` locale（storage 仅 `vobe-theme`） | 通过 |
| 语言跟随电脑端、两端一致；切语言不重载/不断连/不重取二维码/录音不断流 | `syncLocaleFromServer()` 跟随 `/api/status` 与 WebSocket `config.locale`，含 3 秒 pending 保护避免切换竞态回弹；`config` 推送中文时手机实时跟随；`applyLocale()` 仅重绘文案与界面状态，不含 `stopRecording/forceStopLocalRecording/connect/new WebSocket`；真实浏览器录音中切语言 WS 连接数保持 1、`audio_end` 为 0、录音按钮保持「松开结束」；刷新后仍按电脑端 locale 显示英文 | 通过 |
| 动态文案 `t()` 占位符；状态机状态码→键映射；热键/快捷键/触发器兼容 | 顶栏 8 状态、`audio-stats` 5 模式、`ime-tag` 8 状态、`audio-info` 优先级（权限拒绝/输出失败/收尾/环境不可用/notice/已传分片）、9 种麦克风按钮状态、banner 标题与 code、输出状态/详情、权限 6 状态、快捷键 6 内置 id、`triggerNames`（off/none/wechat/doubao/custom）全部改 `t()`；`prettyHotkey()` 修复 `right+` 解析为 `t('h5.hotkey.right') + 键名`，空组合显示 `h5.hotkey.unbound`；音频发送错误改存 `sendErrorKey/finalMessageKey`，切换语言后按当前语言重绘 | 通过 |
| 状态/错误码/技术细节不翻译 | `AUTH_FAILED`、`RT_OUTPUT_ERROR`、`rt_write_failed`、`getUserMedia unavailable`、`platform_display`、设备名 `CABLE Output`（改为读取 `rt.device`）、快捷键 `code`、`rt.state`、`rt.error_code` 原样保留；服务端 WS `error` 优先 `message_code + params` 本地渲染，缺失时回退原始 `message` | 通过 |
| 样式不新增色板/字体/圆角，英文不改字族/字号/字重 | `style.css` 仅新增 `.lang-btn`（`var(--channel)` / `var(--line)` / `var(--accent)`，`border-radius: 6px` 与 `pin-input` 一致）；其余 token/字体/圆角未改；390×844 下列表、按钮、键帽、设置行无可见溢出，`CABLE Output · IME recording input` 和 9 行抽屉正常 | 通过 |
| 测试与验收记录 | 新增 `tests/test_i18n_m3.py` **13 项**；全量单测从 171 项增至 **184 项全部通过**；验收记录追加第 13–16 节；真实 Edge 浏览器自动化核对与截图输出 | 通过 |

## 14. M3 出口与 §8 手机端验收清单

| # | 验收项 | 验收方法 | 实际结果 | 结论 |
| --- | --- | --- | --- | --- |
| 1 | 手机端 7 类状态 × 中/英可读 | Edge headless + mock API/WS 自动化状态验证 | 已连接待机（中/英）、录音中（中/英，`Recording · 0` / `录音中 · 0 片`）、收尾中（中）、权限受限（英；中文键同一模板）、输出异常（中/英）、鉴权失败（中）、断线重连中（中）均按当前语言显示状态条、麦克风按钮、统计、电平提示、热键标签、banner；中英字典占位符一致与长度预算由单测覆盖 | 通过 |
| 2 | 录音中切语言不中断音频、不重连、按键帽仍可发送 | Edge：英文开始录音 → 点语言按钮切中文 → 检查 DOM 与 mock WS 计数 | 切换后 `document.lang=zh-CN`、状态「录音中 · 0 片」、按钮「松开结束」、统计「按住说话」、键帽「复制/粘贴/回车/退格/切换窗口/Esc」；WS 连接数保持 1、`audio_end` 计数 0；松开后正常收尾并发送 `audio_end` 1 次、电平计数更新为 1 分片 | 通过 |
| 3 | 手机语言跟随电脑端，手机不单独持久化、刷新/重连仍跟随 | Edge：服务端 status 设 `en-US` 刷新；再次刷新；WS 下发 config 切 `zh-CN`；查看 localStorage | 刷新后 `lang=en-US`、按钮 `English`、按钮 `Hold to talk`；`localStorage` 仅 `vobe-theme`；电脑端 config 推送后手机实时切回中文且不新增 WS 连接 | 通过 |
| 4 | 390×844 下键帽主名、语音按钮、状态条、banner、设置抽屉长说明不溢出、不遮挡语音按钮 | Edge `Emulation.setDeviceMetricsOverride(390×844)` + DOM 几何检查 + 截图目检 | `.keycap` 无横向溢出；`mic-btn` 356×55、底部 y=784.125，`.voice-meta` 底部 y=808.0625，均小于 844；触控板提示 `scrollWidth=clientWidth`；抽屉宽 320、body `scrollWidth=319≈clientWidth`；无可见元素越界（`offenders=[]`）；英文 `Connected · Idle`、`Recording · 0`、`Hold to talk`、`Switch`、安全说明与 9 行设置均完整显示/可滚动 | 通过 |
| 5 | 英文不改字族/字号/字重/圆角/色板 | 静态 CSS 断言 + 日夜主题截图 | `.lang-btn` 仅使用既有 token；英文截图 `m3-en-dark-main.png`、`m3-en-light-drawer.png` 与中文原型同一布局；浅色主题 `data-theme=light`、`color-scheme: light only`、`body/app` 背景 `rgb(245,247,248)`、主题 tooltip `Switch to dark mode` | 通过 |
| 6 | 断网/字典接口失败回退中文兜底 | Edge mock `/api/i18n/en-US` 返回 500，同时 `/api/status.locale=en-US` 刷新 | 页面保持 `lang=zh-CN`、标题「VOBE · 手机遥控器」、状态「已连接 · 待机」、按钮「按住说话」、语言按钮「中文」、语言行「语言」；`console.warn` 仅 1 次；仍可正常开始/结束录音 | 通过 |
| 7 | 国际化不引入第三方库、字典只取一次缓存 | 代码审查 + `test_i18n_m3` | `app.js` 无新增依赖，使用 `Map` 缓存；已加载语言再次切回不发请求；另一语言在首次加载后后台预取一次（内存缓存），切换不重建页面 | 通过 |
| 8 | 全量回归、编译、自检、语法 | `compileall`、`unittest discover`、`selftest.py`、`node --check` | `compileall` 退出码 0；**184 项测试 OK**（M2 基线 171 + M3 新增 13）；`selftest.py` 输出「自检通过」；`node --check static/app.js` 通过 | 通过 |

## 15. M3 执行记录

```text
命令 1（字典合并/补键）：
  python m3_locales.py
结果：
  zh-CN total keys 556
  en-US total keys 562
  （h5.* 127 键；m3_locales.py 同步覆盖 h5.key.switch_window 英文为 Switch）

命令 2（注入中文 H5 兜底块）：
  python inject_m3_fallback.py
结果：
  injected fallback keys: 127

命令 3（语法/编译）：
  Set-Location 'C:\Dev\Vobe\vobe'
  $env:PYTHONPATH='C:\Dev\Vobe\vobe'
  python -m compileall -q src tests selftest.py
  node --check static/app.js
结果：
  退出码 0

命令 4（全量单测）：
  python -m unittest discover -s tests -q
结果：
  Ran 184 tests in 2.496s
  OK

命令 5（本地闭环自检）：
  python selftest.py
结果：
  OK 公开状态接口: windows
  OK 本机状态接口: windows
  OK 语言字典接口: zh-CN
  OK 语言字典接口: en-US
  OK 未知语言返回 404
  OK 本机调试接口
  OK 跨站 Origin 被拒绝
  OK 错误配对码被拒绝
  OK 正确配对码通过
  OK 状态 connected 仅统计已鉴权连接
  OK 配置查询包含默认麦克风状态
  OK 语音热键标签写入最近指令
  OK 音频分片已落盘: vobe-20270102-212436.webm
  自检通过（退出码 0）

命令 6（真实 Edge headless + mock API/WS 自动化核对，390×844）：
  python verify_m3_h5.py
结果摘要：
  中文初始：title=「VOBE · 手机遥控器」，status=「已连接 · 待机」，
    mic=「按住说话」，keys=[复制,粘贴,回车,退格,切换窗口,Esc]，
    lang-btn=中文，rows=9，permission=可用，rt=输出中
  手机切英文：lang=en-US，title=「VOBE · Phone remote」，
    status=「Connected · Idle」，keys=[Copy,Paste,Enter,Backspace,Switch,Esc]，
    lang-btn=English，langTitle=Language，micTitle=Default microphone，
    outputTitle=Virtual output，bodyScroll=319/client=319；
    mock 收到 config_set locale=en-US，WS 连接数=1
  日间主题：theme=light，colorScheme=light only，bg=rgb(245, 247, 248)，
    themeTip=Switch to dark mode
  录音中切语言：切换前 en「Recording · 0 / Release to stop」→
    切中文后「录音中 · 0 片 / 松开结束 / 按住说话」，recording=True，
    WS 连接数=1，audio_end=0；松开后「正在收尾… / 收尾中 / 等待尾音播放完成」→
    完成「已连接 · 待机 / WebM/Opus · 已传 1 分片」，audio_end=1
  输出异常：中「输出异常 / 录音不可用 / 链路异常 / 上行正常 · 输出失败」，
    banner=「实时输出失败，音频未送入虚拟声卡。」code=rt_write_failed；
    切英文「Output error / Can't record / Link error / Uplink OK · output failed」，
    banner=「Realtime output failed; audio not routed」；恢复后回到 Connected · Idle
  权限受限（英）：Mic blocked / Denied / Unavailable / Microphone access is off，
    banner=「Microphone access is off; cannot record」/
    code=「Allow mic in site settings, then reconnect」
  鉴权失败（中）：status=鉴权失败，banner=「配对已失效，请重新扫描电脑端二维码」，
    code=AUTH_FAILED，抽屉自动打开；重连恢复
  断线：status=「已断开，正在重连...」，stats=未连接；自动重连恢复
  字典失败回退：lang=zh-CN，title=「VOBE · 手机遥控器」，status=「已连接 · 待机」，
    mic=「按住说话」，warns 仅 1 条「VOBE i18n catalog unavailable; keeping Chinese fallback Error: HTTP 500」；
    仍可正常录音/收尾
  刷新跟随：status=en-US reload → lang=en-US，langBtn=English，storage 仅 [vobe-theme]；
    电脑端 config 推送 zh-CN → lang=zh-CN，title=「VOBE · 手机遥控器」，无新增 WS 连接
  几何：390×844 无可见元素越界，keycap 无横向溢出，mic bottom=784.125，
    meta bottom=808.0625，touchHint scrollW=clientW=126
  ALL H5 CHECKS PASSED

命令 7（截图输出，真实 Edge 页面）：
  m3-zh-dark-main.png          中文深色 390×844 主界面
  m3-zh-dark-drawer.png        中文深色设置抽屉（9 行 + 语言行）
  m3-en-dark-drawer.png        英文深色设置抽屉
  m3-en-dark-main.png          英文深色主界面
  m3-en-light-main.png         英文日间主界面
  m3-en-light-drawer.png       英文日间设置抽屉
  m3-en-dark-recording.png     英文深色录音中
  m3-zh-dark-recording.png     中文深色录音中
  m3-zh-dark-finishing.png     中文深色收尾中
  m3-zh-dark-rt-error.png      中文深色实时输出异常
  m3-en-dark-rt-error.png      英文深色实时输出异常
  m3-en-dark-permission.png    英文深色权限受限
  m3-zh-dark-authfail.png      中文深色鉴权失败
  m3-zh-dark-disconnected.png  中文深色断线重连中
  m3-zh-dark-fallback.png      中文兜底（英文字典请求失败）

命令 8（静态扫描）：
  tests/test_i18n_m3.py：app.js fallback 块外业务中文 0；index.html fallback 块外业务中文 0；
  所有 data-i18n / data-i18n-attr / JS 字面量 h5.* 键均存在于双语字典
```

## 16. M3 备注与遗留提示

1. **M3 范围边界**：本轮完成手机端 H5 静态标记、轻量 i18n 运行时、字典拉取/回退、设置抽屉语言行与 `config_set` 写回、随电脑端同步；**M4**（英文文案审校、`tools/check_i18n.py`、桌面端/手机端完整状态×语言×主题截图矩阵、发布前回归）仍未开始，9 类状态 × 2 语言 × 2 主题的完整截图矩阵不在本轮交付范围；本轮 15 张真实浏览器截图覆盖代表性组合与全部关键异常状态。 
2. **服务端 `config_set` 仅回发请求方**：手机点击语言后写入 `config.json` 并通过 WS `config` 回包确认；手机端还会在 `/api/status` 5 秒轮询中兜底同步，电脑端由自身状态轮询在约 1.2 秒内跟随。当前仅单手机使用者场景，本轮未新增 WS 广播。 
3. **英文目录中文例外**：原 M2 测试“英文目录除 `top.lang.short.zh` 外不得含中文”扩展为允许 `{"top.lang.short.zh", "h5.lang.zh"}`，因为手机语言按钮需要显示语言自称「中文 / English」；其余英文键无 CJK。 
4. **兜底块范围**：`app.js` 仅内嵌 `zh-CN` 的 `h5.*` 兜底（127 键，JSON），不复制完整服务端字典；服务端 `message_code` 在字典加载成功时按当前语言渲染，字典请求失败且服务端消息缺失时回退原始 `message` 技术载荷。页面静态兜底中文位于 `index.html` 的 `I18N-FALLBACK` 注释块，后续 `tools/check_i18n.py` 需将该块与 `app.js` 的 `I18N-FALLBACK` 块加入白名单。 
5. **抽屉与语言按钮样式**：`.lang-btn` 沿用设计系统 token（`--channel` / `--line` / `--accent`，6px 圆角），未新增色板/字体；固定 `body { overflow: hidden; }` 使关闭状态的 `transform: translateX(100%)` 抽屉仍会计入 `scrollWidth`（Edge 报告 `htmlScroll=710`），但无可见越界元素、无横向滚动；如需让 `scrollWidth` 也等于视口，可在 `.app` 增加 `overflow: hidden`（非本轮设计改动范围，未改）。 
6. **打包与提交**：M3 源码、测试与字典改动本轮未执行 Git 提交，也未重新执行 PyInstaller 打包；后续三端发版/打包时需复核冻结包 `i18n/locales/*.json`（556/562 键）与 `static/index.html`、`static/app.js`、`static/style.css` 的 `?v=20270102-m3` 版本一致。`selftest.py` 在仓库 `recordings/` 下新增自检分片 `vobe-20270102-212436.webm`（未计入源码改动）。

---

## 17. M4 交付物核对

| 计划要求 | 实际交付 | 结果 |
| --- | --- | --- |
| 英文全文审校（界面文案、日志事件模板、术语统一、去机翻味） | 审校并更新 `src/i18n/locales/en-US.json` 14 个键：`top.status.driver_missing`（`No driver · Input OK`）、`msg.perm.macos.denied` 改为完整句、`log.server.local_url`（`Loopback URL: {url}`）、`log.auth.failed`（`peer=..., consecutive_failures=...`）、`log.ws.rate_limited`（`retry in {seconds}s`）、`route.in.sub.normal`（`IME mic · Input end`）、清空落盘弹窗 `body/done_body/failed_line` 去除 `file(s)` 写法、`h5.banner.auth.title`（`Pairing expired. Rescan the QR code on the PC`）、`h5.audio.ready_hold/toggle` 句号短句、`h5.settings.mic.title`（`Default mic switch`，18 字符）、`h5.voice.busy_other_device`（`Voice busy elsewhere`，20 字符）；术语统一为 `Voice input hotkey` / `Realtime output` / `Default mic switch` / `IME mic` / `Pairing expired` / `Pair code`；英文保持 Sentence case、半角标点；中文目录未增删（556 键），英文仍 562 键（多 6 个 `#one` 复数键） | 通过 |
| 快捷键显示名不残留另一语言 | `static/app.js` 手机点击键帽改发送当前语言显示名 `labelText`（如英文界面发 `Copy` 而非中文默认 `复制`），桌面端「最近键鼠指令」不再出现 `Key 复制`；用户自定义快捷键 `label` 仍原样发送 | 通过 |
| 源码残余中文清理与兼容白名单 | 清理 `src/server.py`（`_cert_debug` / `_cert_error` / `log_startup`）、`src/main.py` 入口标记、`src/dashboard.py` TCPSite 日志、`src/core/platform/{base,linux,macos,windows,unsupported}.py` 技术异常/显示名、`src/core/driver_check.py` 原始错误 detail、`src/i18n/__init__.py` 内部加载错误、`src/config.py` 默认快捷键兼容字段；最终扫描 `python_allowlisted: 33`（`_BUILTIN_ZH` 22 个内置中文兜底值 + 11 行带 `# i18n-allow: <原因>` 的旧兼容字段：`config.py` 5 个默认快捷键 `label`、`driver_check.py` 6 个旧 `label`/`hint`） | 通过 |
| 硬编码扫描门禁 `tools/check_i18n.py` | 新建并跑通：① 中英字典键集合按复数规则对齐（中文仅 `#other`，英文 `#one/#other` 成对）、占位符集合一致、英文除语言自称外无 CJK/全角标点；② `static/index.html` 的 `I18N-FALLBACK` 块外无中文，`data-i18n` / `data-i18n-attr` 共 39 个键均存在于双语字典；③ `static/app.js` 的 `I18N-FALLBACK` 块与中文 `h5.*` 127 键逐值一致、块外去注释无中文、字面量 `h5.*` 键（88 个）存在；④ `static/style.css` 去注释无中文；⑤ AST 扫描 `src/**/*.py` + `app.py` 字符串常量，跳过 docstring、`_BUILTIN_ZH` 与带 `# i18n-allow:` 的行；比较、成员判断、`replace` 等逻辑耦合中文字面量即使带白名单也直接失败。支持 `--json`；`OK: 0 residual Chinese/style/key issues`，退出码 0 | 通过 |
| CI / 发版流水线接入 | `.github/workflows/build.yml` 与 `release.yml` 的 `test` job 在 `Syntax check` 之后新增 `i18n gate` 步骤，执行 `python tools/check_i18n.py` | 通过 |
| 自动化测试 | 新增 `tests/test_i18n_m4.py` 9 项：审校后英文值断言、无 `file(s)`、占位符一致、快捷键发送 `labelText`；门禁仓库通过 + 统计值、临时目录负例（残留中文、逻辑耦合中文、字典漂移/占位符/英文中文）、workflows 接线；文档与原型回写断言。全量单测由 184 项增至 **193 项全部通过** | 通过 |
| 文档回写 | `design/system/VOBE-设计系统.md` 更新 §2.1、§3.1、§3.3、§5.1、§5.2、§5.8、§5.9、§5.10、§8.1、§9，并新增 **§10 多语言与文案规范**（控制权、术语表、英文风格、长度预算、键/状态映射、门禁与测试）；`design/system/VOBE-组件规范与验收清单.md` 同步表项并新增 **§5 多语言验收清单（M4 终验）**；`design/README.md` 更新目录与多语言现状入口；`vobe/README.md` 增加中英双语亮点、英文界面预览、看板速览语言按钮、`locale` 配置行、门禁命令与全量测试说明 | 通过 |
| 双端原型与实现同步 | `design/prototype/desktop.html`：版本 `v1.4.4`、顶栏 `#langBtn`「中」、语音输入热键更名、移除热键弹窗旧输入法类型下拉、移除本机通道「平台能力边界」块、日志标题栏移除正常/告警/异常计数、过滤提示改为「过滤高频 mouse_move 坐标」、自检 hint 改为「17 项基线 · 平台专属项」；`design/prototype/mobile.html`：设置抽屉补齐为 9 个 `.set-row`（配对码、鼠标灵敏度、滚轮灵敏度、已连接设备、平台、语言 `#language-row` + `#lang-btn`、默认麦克风、虚拟声卡输出、麦克风权限），新增 `.lang-btn`（仅用既有 token），输出行与平台/设备数同步当前实现 | 通过 |
| 电脑端 36 张截图矩阵 | `shots_m4.py` 驱动真实 Tkinter 看板：9 类状态（`idle`、`recording`、`driver-missing`、`driver-partial`、`log-open`、`check-open`、`hotkey`、`rec-save`、`compact`）× 2 语言（`zh`/`en`）× 2 主题（`dark`/`light`）= 36 张 `m4-desktop-{state}-{zh|en}-{dark|light}.png`，并生成 2 张汇总拼图 `m4-desktop-sheet-{zh|en}.png` 与元数据 `m4_desktop_matrix.json`；所有状态语言按钮均 `mapped=True`（`中`/`EN`），窗口尺寸：常规 1060×740、日志展开 1060×910、自检展开 1060×1051、最小窗 940×640 | 通过 |
| 手机端 28 张截图矩阵 | `shots_m4_mobile.py` 以 mock API/WS + Edge headless 390×844@2x：7 类状态（`idle`、`hold-rec`、`toggle-rec`、`finishing`、`denied`、`rt-error`、`settings`）× 2 语言 × 2 主题 = 28 张 `m4-mobile-{state}-{zh|en}-{dark|light}.png`，并生成 2 张汇总拼图 `m4-mobile-sheet-{zh|en}.png` 与元数据 `m4_mobile_matrix.json` | 通过 |
| 矩阵目检与修正 | 目检发现并修复 2 处问题：① 电脑端驱动引导说明 `wraplength=430` 大于中栏实际宽度，英文长句（`Check the other endpoint or configured keyword`）被裁切丢字；改为按引导区实际宽度动态换行（初值 280，`<Configure>` 同步）后 36 张全部重拍；② 手机端关闭状态的设置抽屉 `transform: translateX(100%)` 使文档 `scrollWidth=710`（视口 390，虽 `body{overflow:hidden}` 无可见滚动但存在横向溢出）；给 `.app` 增加 `overflow: hidden` 后重拍 28 张，全部 `htmlScroll=bodyScroll=390` | 通过 |
| README 英文截图 | 从矩阵复制代表图到仓库：`docs/images/dashboard-en.png`（电脑端英文深色待机 1060×740）、`docs/images/mobile-en.png`（手机端英文深色待机 390×844@2x）；与 README 英文界面段落引用一致 | 通过 |

## 18. M4 出口与 §8 验收清单

| 分组 | 计划书 §8 验收项 | 验收方法 / 证据 | 结论 |
| --- | --- | --- | --- |
| 功能与状态 | 电脑端 9 类状态 × 中/英 全部可读，切语言后连接状态、录音中状态、分片计数、二维码、抽屉折叠状态不丢失 | 36 张真实 Tk 矩阵覆盖 9 状态 × 中英 × 日夜；`log-open` 英文日志 4 行、`check-open` 17 项五列网格、`hotkey`/`rec-save` 弹窗、`compact` 940×640 均完整；`tests/test_i18n_m2.py` 切语言保留抽屉/连接/日志重绘通过 | 通过 |
| 功能与状态 | 手机端 7 类状态 × 中/英 全部可读，录音中切语言不中断音频、不重连、按键帽仍可发送 | 28 张 Edge 矩阵覆盖 7 状态 × 中英 × 日夜；状态条/语音按钮/提示/9 行抽屉均按当前语言；M3 真实浏览器自动化（录音中切语言 WS 连接数=1、`audio_end=0`、键帽即时重绘）与 `test_i18n_m3.py` 回归通过 | 通过 |
| 功能与状态 | 热键弹窗、落盘清空确认、卸载确认、通知弹窗在中/英下按钮文案与危险提示语义完整 | `hotkey`、`rec-save`（含清空确认）已在中/英 × 日夜矩阵目检；卸载确认与通知/托盘弹窗文案走 `i18n.t()` 键，`test_i18n_m2.py` / `test_i18n_m4.py` 全绿；M4 未新增协议或弹窗 | 通过 |
| 功能与状态 | 托盘菜单「隐藏 / 显示主界面」「退出程序」、图标标题、后台通知随语言刷新 | M2 实现与单测（`update_menu`、`icon.title`、通知键）全部通过；M4 未改动托盘逻辑，真机托盘冒烟沿用发版前检查 | 通过（单测；真机托盘随发版前检查） |
| 功能与状态 | 自检 17 项基线 + 平台专属项（Linux 2 项；macOS 常态 1 项、异常时 2 项）label/value/tooltip 完整无截断；抽屉提示文案与实际项数不矛盾 | Windows 自检 17 项在 `check-open` 中/英 × 日夜截图完整显示，标题 `17 baseline checks · platform extras` 与提示一致；macOS/Linux 专属项由平台结构化单测覆盖（Windows 不显示），真机回归沿用既有边界 | 通过（Windows 矩阵 + 平台单测） |
| 功能与状态 | 错误码（`RT_OUTPUT_ERROR`、`AUTH_FAILED`、`PARTIAL_MATCH`）、设备名、IP、配对码、版本号、快捷键键名保持原样不翻译 | 矩阵可见 `PARTIAL_MATCH`、`CABLE Input`、`CABLE Output`、`482913`、`v1.4.4`、`Ctrl+Alt+V`、`Ctrl+Win`；手机 `rt_write_failed`、`WebM/Opus`、`IME recording input` 保持原样；`test_i18n_m1/m3/m4` 断言通过 | 通过 |
| 持久化与同步 | `config.json` 写入 `locale` 后重启生效；`auto` 英文系统显示英文、中文系统中文、其他回退中文；`available_locales` 仅 `zh-CN`/`en-US` | M0 `ConfigLocaleTests`（默认 `auto`、非法值修正、落盘与重载）与 `resolve_locale` 解析测试通过；`/api/status` 与 `/api/local/status` 返回 `locale`、`available_locales: ["zh-CN","en-US"]` | 通过 |
| 持久化与同步 | 手机端切换语言 → 电脑端约 2 秒内同步；电脑端切换 → 手机端同步；手机不单独持久化 `locale`，刷新/重连仍跟随，不出现文案混合窗口期 | M3 Edge 实测：手机 `config_set locale=en-US` 写回 mock 电脑端；电脑端 `config` 推送 `zh-CN` 手机即时跟随且不新增 WS；`localStorage` 仅 `vobe-theme`；M2/M3 单测覆盖轮询与待确认保护 | 通过 |
| 持久化与同步 | 非法 `locale` 值不崩溃、不白屏，回退 `zh-CN` | `config.load_config()` 非法值修正为 `auto` 并记警告；`test_i18n.py` 非法 locale 用例通过；M3 字典 500 时页面保持中文兜底可录音 | 通过 |
| 持久化与同步 | 与主题正交：2 语言 × 2 主题 × 2 端 8 种组合均正常；主题与语言互不覆盖 | 36 + 28 张矩阵覆盖双端 × 双语言 × 双主题全部组合；主题仅 `config.json.theme` / `localStorage.vobe-theme`，语言仅电脑端 `locale`，互不覆盖 | 通过 |
| 布局与视觉 | 1060×740 与 940×640 下英文顶栏无换行、无控件重叠、无溢出；语言按钮两宽度位置稳定 | 矩阵元数据：`lang_mapped=True` 全部 36 张；1060 宽语言按钮 `x=905, w=37`，940 宽 `x=785, w=37`，右缘均在窗口内且位于主题与隐藏按钮之间；中/英顶栏单行 | 通过 |
| 布局与视觉 | 右栏设置行、驱动卡名称列、路由标签、自检格子、抽屉标题栏在英文最坏长度下不挤占右侧控件或溢出面板 | 36 张矩阵逐项目检；发现驱动引导长句被固定 `wraplength=430` 裁切，改为动态换行后 `driver-partial-en-*` 两行完整显示、不挤压按钮；`check-open` 17 格英文标签/读数完整；940 紧凑窗 M2 回归测试通过 | 通过 |
| 布局与视觉 | 手机端 390×844 下键帽主名、语音按钮、状态条、banner、设置抽屉长说明不溢出、不遮挡语音按钮 | 28 张矩阵 DOM 几何：全部 `htmlScroll=bodyScroll=innerWidth=390`、`keysOverflow=[]`、`clipped=[]`；抽屉 9 行 `scrollWidth=319/clientWidth=319`（320 抽屉含 1px 边框）且长安全说明可滚动；修复 `.app overflow:hidden` 后无横向溢出 | 通过 |
| 布局与视觉 | 英文界面不改字族、字号、字重、圆角、色板；日夜 token 未新增；无 Emoji/玻璃拟态 | CSS 仅 `.lang-btn` 复用既有 token，M4 额外只给 `.app` 增加 `overflow: hidden` 修正溢出；36/28 张日夜截图目检颜色、字体、圆角与原型一致，无 Emoji/玻璃拟态 | 通过 |
| 服务端与工程 | `/api/status`、`/api/local/status` 含 `locale`、`available_locales`；`/api/i18n/{locale}` 仅支持 `zh-CN`/`en-US`，未知语言 404 | M0 `ServerI18nTests` 与现有状态接口测试全部通过；M4 未改路由协议；`selftest.py` 语言检查保留 | 通过 |
| 服务端与工程 | WS `error`、`default_input`、`platform_permission`、`audio_driver`、`rt_output` 同时含 `message_code` 与 `message`；既有 `code`/`error_code` 原值保留 | M1 消息代码化单测与全量回归通过；M4 未改服务端消息结构 | 通过 |
| 服务端与工程 | 平台自检、路由状态、热键按钮/弹窗逻辑不再依赖中文文案子串或中文括号后缀；切英文后状态与交互不回归 | `tools/check_i18n.py` 对比较/成员判断/`replace` 等逻辑耦合中文直接失败（当前 0 违规）；`test_i18n_m1/m2.py` 去文案化断言与矩阵英文状态均通过 | 通过 |
| 服务端与工程 | `/api/status` 不含配对码与本机路径（既有安全边界不回退） | 既有状态接口拆分与安全测试全部通过（M3 记录：`/api/status` 三层拆分、远程状态收紧）；M4 未改接口 | 通过 |
| 服务端与工程 | PyInstaller 冻结包内含 `locales/*.json`；删掉字典文件时回退内置中文且不崩溃 | M0 模拟冻结路径加载测试通过、`VOBE.spec` datas 包含 `('src/i18n/locales', 'i18n/locales')`、字典缺失回退 `_BUILTIN_ZH` 记 ERROR；本轮按 M4 范围未重新打包，实际安装包内字典随下次三端发版核验 | 通过（模拟验证；打包产物待下次发版核验） |
| 服务端与工程 | `tools/check_i18n.py` 扫描通过：除白名单外 0 条硬编码中文 UI/日志模板；两语言键集合一致、占位符一致 | `python tools/check_i18n.py --json`：`ok: true`，`errors: []`，`zh_keys: 556`，`en_keys: 562`，`python_allowlisted: 33`，`index_i18n_keys: 39`，`app_fallback_keys: 127`，`app_literal_keys: 88` | 通过 |
| 服务端与工程 | `tests/` 全绿（含新增 `test_i18n.py` 与改断言后的既有模块；基线 95 项） | `python -m unittest discover -s tests -q`：**Ran 193 tests, OK**（0 失败 0 跳过）；`compileall` 退出码 0；`node --check static/app.js` 通过 | 通过 |
| 日志 | 英文界面下诊断日志抽屉正文为英文：关键日志经 `log.*` + params 渲染，无中文模板句残留 | `m4-desktop-log-open-en-dark.png` / `en-light` 四行分别为 `QR code generated`、`Pair code changed to 482913`、`Voice input hotkey updated`、`Status collection failed: timeout`，无中文；中文截图保持中文日志 | 通过 |
| 日志 | 切换中/英后日志抽屉历史条目按当前语言重绘，不丢条目、不乱码；`raw` 原始日志保持原样 | M2 结构化日志缓冲重绘测试通过；矩阵 `log-open` 中/英各 4 行条目一致；门禁未发现硬编码中文模板 | 通过 |
| 日志 | 服务端/CLI 关键日志（启动、连接鉴权、音频、热键、默认麦克风、实时输出、配置、落盘、驱动）已改为事件代码，不是逐句翻译；原始异常/堆栈保持原样 | M1 `test_i18n_m1.py` 全绿；`src/server.py`、`driver_check.py`、`platform/*.py`、`main.py` 中可见模板均走 `log.*`/英文技术文案；原始 detail 保留；门禁通过 | 通过 |
| 日志 | `log.*` 事件键中英集合一致、占位符一致；缺键回退 `zh-CN` 并记警告；日志级别、过滤规则与既有落盘行为不变 | `tools/check_i18n.py` 键集合与占位符检查通过；`tests/test_i18n.py` 缺键回退/警告一次通过；M1/M2 日志单测与既有落盘回归通过；M4 未改日志级别/过滤/落盘逻辑 | 通过 |

## 19. M4 执行记录

```text
命令 1（编译 / 门禁 / JS 语法 / 全量单测）：
  Set-Location 'C:\Dev\Vobe\vobe'
  $env:PYTHONPATH='C:\Dev\Vobe\vobe'
  python -m compileall -q src tests tools selftest.py app.py
  python tools/check_i18n.py --json
  node --check static/app.js
  python -m unittest discover -s tests -q
结果：
  compileall 退出码 0
  check_i18n --json:
    {"ok": true, "root": "C:\\Dev\\Vobe\\vobe",
     "stats": {"zh_keys": 556, "en_keys": 562, "python_allowlisted": 33,
               "index_i18n_keys": 39, "app_fallback_keys": 127, "app_literal_keys": 88},
     "errors": []}
  node --check 退出码 0
  Ran 193 tests in 2.927s
  OK

命令 2（电脑端 36 张截图矩阵，真实 Tk 窗口）：
  python shots_m4.py
结果：
  36 张 m4-desktop-{state}-{zh|en}-{dark|light}.png + 2 张拼图 + m4_desktop_matrix.json
  states = idle, recording, driver-missing, driver-partial, log-open, check-open, hotkey, rec-save, compact
  窗口尺寸：1060×740（常规）、1060×910（log-open）、1060×1051（check-open）、940×640（compact）
  语言按钮：全部 mapped=True；zh 文本「中」，en 文本「EN」；
    1060 宽 x=905 w=37，940 宽 x=785 w=37（均在窗口内）
  目检修正：驱动引导说明动态 wraplength（430→按栏宽，初值 280），英文长句不再裁切

命令 3（手机端 28 张截图矩阵，Edge headless + mock API/WS，390×844@2x）：
  python shots_m4_mobile.py
结果：
  28 张 m4-mobile-{state}-{zh|en}-{dark|light}.png + 2 张拼图 + m4_mobile_matrix.json
  states = idle, hold-rec, toggle-rec, finishing, denied, rt-error, settings
  全部 28 张：htmlScroll=390 = bodyScroll=390 = innerWidth，
    keysOverflow=[]，clipped=[]；设置抽屉 rows=9
  状态抽查：
    zh：已连接 · 待机 / 按住说话；录音中 · 0 片 / 松开结束；录音中 · 0 片 / 单击结束；
        正在收尾…；权限受限 / 权限受限；输出异常 / 录音不可用
    en：Connected · Idle / Hold to talk；Recording · 0 / Release to stop；
        Recording · 0 / Tap to stop；Finishing…；Mic blocked / Mic blocked；
        Output error / Can't record
  目检修正：.app 增加 overflow:hidden，关闭态抽屉不再产生 htmlScroll=710 横向溢出

命令 4（最终回归，修正后重跑）：
  python -m compileall -q src tests tools selftest.py app.py
  python tools/check_i18n.py --json
  node --check static/app.js
  python -m unittest discover -s tests -q
结果：
  compileall 退出码 0；check_i18n ok=true / errors=[]；node --check 退出码 0
  Ran 193 tests in 2.927s
  OK

命令 5（README 英文代表截图）：
  复制 m4-desktop-idle-en-dark.png → vobe/docs/images/dashboard-en.png
  复制 m4-mobile-idle-en-dark.png  → vobe/docs/images/mobile-en.png
结果：两文件存在且 README 引用一致

命令 6（矩阵元数据核对）：
  m4_desktop_matrix.json / m4_mobile_matrix.json
结果：
  desktop 36 条，lang mapped 全部 True，lang_text=['中','EN']，尺寸符合 1060/940 预期
  mobile 28 条，layout bad=[]，抽屉行数=9，状态/按钮中英文本与字典一致
```

## 20. M4 备注与遗留提示

1. **M4 为本轮计划最终里程碑**：英文审校、源码残留清理、`tools/check_i18n.py`、CI 接入、文档/原型回写与双端 64 张截图矩阵均已完成；全量单测 193 项通过、门禁 0 违规。未改动通信协议，也未新增语言（繁体中文仍不在首发范围）。
2. **门禁白名单口径**：`tools/check_i18n.py` 只扫描 `src/**/*.py` 与 `app.py`（测试与 `tools/` 按计划豁免）；当前 33 项允许项 = `src/i18n/__init__.py` 的 `_BUILTIN_ZH` 22 个内置兜底值 + 11 行带原因 pragma 的旧兼容字段（`config.py` 5 个默认快捷键 `label`、`driver_check.py` 6 个旧 `label`/`hint` 值）。逻辑耦合中文字面量即使带 pragma 也会直接失败；后续新增可见文案必须写入中英双语字典并重新跑门禁与长度预算测试。
3. **英文 CJK 例外**：仅 `top.lang.short.zh = "中"` 与 `h5.lang.zh = "中文"` 两处语言自称允许包含中文字符，其余英文目录无 CJK、无全角标点（由门禁强校验）。
4. **矩阵目检发现并修复的两处 UI 小问题**：① `src/dashboard.py` 驱动引导说明原固定 `wraplength=430` 大于中栏可用宽度，英文 `driver-partial` 长句被裁切；改为按 `inner` 实际宽度动态换行（初值 280），未新增字体/颜色/token。② `static/style.css` 给 `.app` 增加 `overflow: hidden`，消除关闭态设置抽屉（`translateX(100%)`）造成的文档横向溢出（`htmlScroll` 710→390）；无可见视觉变化。两项均在 M4 截图验收中回归重拍并纳入测试（193 项全绿）。
5. **截图矩阵归档位置**：64 张验收截图与 4 张汇总拼图保存在本地 agent workspace（`m4-desktop-*.png` 36 张 + `m4-desktop-sheet-{zh,en}.png`；`m4-mobile-*.png` 28 张 + `m4-mobile-sheet-{zh,en}.png`），`m4_desktop_matrix.json`、`m4_mobile_matrix.json` 记录每张状态/尺寸/布局断言；矩阵文件不纳入源码仓库，仓库 `docs/images/` 仅保留 README 引用的代表图 `dashboard-en.png` 与 `mobile-en.png`（以及既有中/浅色截图）。
6. **打包与提交**：按本轮任务范围未执行 Git 提交，也未重新执行 PyInstaller 打包；下次三端发版时需确认工作流 `i18n gate` 通过，并复核冻结包内 `i18n/locales/zh-CN.json`（556 键）与 `en-US.json`（562 键）存在且可加载；本轮未运行 `selftest.py`（仓库 `recordings/vobe-20270102-212436.webm` 为 M3 自检遗留，未新增录制文件）。
7. **既有边界不变**：手机端矩阵为 Edge headless + mock API/WS 的 390×844@2x 渲染，不等同 iOS Safari / 微信 WebView / 真实手机麦克风真机回归；macOS/Linux 平台专属自检与驱动卸载未在 M4 真机运行，沿用「待真机回归」口径。

---

## 21. 补充变更验收：默认回退语言调整为 en-US（2027-01-02）

### 21.1 变更决策与范围

- **变更依据**：用户确认调整语言解析默认回退策略——**默认回退语言改为 `en-US`**；`config.locale=auto` 时，**仅当用户系统 UI 主语言为中文（`zh*`）时界面优先选择 `zh-CN`**，其余系统语言统一回退英文。
- **变更范围**：
  1. 语言解析：`match_language()`、`resolve_locale()`、`set_locale()`、`_set_effective()`、`messages_for()`、`initialize()`（非法配置归一化 `auto` 后的解析结果）与 `src/i18n/__init__.py` 默认当前语言。
  2. 字典兜底：缺键回退与内置最小兜底同步为英文优先（`en-US` 为默认回退；新增 `_BUILTIN_EN`，中文源语言保留 `_BUILTIN_ZH`）。
  3. 文档同步：`design/VOBE-多语言拓展计划书.md` 决策点、§3.1、§3.4、§3.7、§7.1 单测说明、§8 验收清单、§9 风险表、§10 已敲定事项与新增 §11 变更记录；`design/system/VOBE-设计系统.md` §10.5；`design/system/VOBE-组件规范与验收清单.md` §5.1；`vobe/README.md` `locale` 配置说明。
  4. 测试：更新 `tests/test_i18n.py` 解析/回退/初始化/内置字典断言与 `tests/test_dashboard_tray.py` 显式设置中文 locale，新增默认回退与多系统语言覆盖。
- **不变项**：
  - 显式配置 `zh-CN` 或 `en-US` 始终优先于系统语言（手动切换行为不变）；
  - 手机端仍跟随电脑端生效语言，不单独持久化 locale；
  - H5 `/api/i18n/{locale}` 拉取失败时的页面内嵌中文兜底属于**异常故障兜底**，不改写为语言选择回退；
  - `LocalizedText` 的 `str()` 旧兼容值继续使用源语言中文，界面与日志渲染按当前生效 locale 输出。

### 21.2 语言解析结果矩阵（验收实测）

| 场景 | 期望结果 | 实测结果 | 结论 |
| --- | --- | --- | --- |
| `auto` + 系统 `zh-CN` | `zh-CN`（系统中文优先中文） | `zh-CN` | 通过 |
| `auto` + 系统 `zh-TW` | `zh-CN`（主语言 `zh*` 视为中文优先） | `zh-CN` | 通过 |
| `auto` + 系统 `zh-Hans-CN` | `zh-CN` | `zh-CN` | 通过 |
| `auto` + 系统 `en-US` | `en-US` | `en-US` | 通过 |
| `auto` + 系统 `en-GB` | `en-US` | `en-US` | 通过 |
| `auto` + 系统 `fr-FR`（其他非首发语言） | `en-US`（默认回退英文） | `en-US` | 通过 |
| `auto` + 系统 `ja-JP`（其他非首发语言） | `en-US` | `en-US` | 通过 |
| `auto` + 系统语言识别失败（空串） | `en-US` | `en-US` | 通过 |
| `auto` + `system_lang=None` | 读取真实系统 UI 语言再匹配（当前中文 Windows 为 `zh-CN`；识别失败为空串→`en-US`） | 当前机器 `zh-CN` | 通过 |
| 显式 `zh-CN` + 系统 `ja-JP` | `zh-CN`（显式优先） | `zh-CN` | 通过 |
| 显式 `en-US` + 系统 `zh-CN` | `en-US`（显式优先） | `en-US` | 通过 |
| 非法/不受支持配置 `fr-FR`（归一化 `auto`） | 中文系统→`zh-CN`；其他系统→`en-US` | `system_lang=zh-CN`→`zh-CN`；`system_lang=de-DE`→`en-US` | 通过 |
| 直接 `resolve_locale("fr-FR", system_lang="en-US")` | 按 `auto` 解析→`en-US` | `en-US` | 通过 |
| 直接 `set_locale("fr-FR")` / `set_locale("zh-TW")` | 默认回退 `en-US` | `en-US` / `en-US` | 通过 |
| `messages_for("fr-FR")` | 返回默认回退英文目录 | `top.status.waiting = "Waiting for phone"` | 通过 |
| 当前 `zh-CN` 缺键 | 回退 `en-US` 同键；仍缺返回键名并警告一次 | `en.only` → `English A`；`missing.key` → `missing.key` | 通过 |
| 当前 `zh-CN` 复数键仅英文有 | 回退英文 `#other` | `msg.items count=2` → `2 items` | 通过 |
| 中/英字典文件全部缺失或为空 | 分别回退 `_BUILTIN_ZH` / `_BUILTIN_EN`；`catalog_status.ok=false` 且 `errors` 非空；程序可渲染 | 两份内置字典各 23 键且键集合一致；`ok=false`；英文/中文最小文案可渲染，`2 frames` 正常 | 通过 |

### 21.3 交付物与验收清单

| 验收项 | 实际交付 / 证据 | 结论 |
| --- | --- | --- |
| 默认回退常量 | `src/i18n/__init__.py` 新增 `FALLBACK_LOCALE = "en-US"`、`SOURCE_LOCALE = "zh-CN"`、`DEFAULT_LOCALE = FALLBACK_LOCALE`；模块初始 `_current_locale` 为 `en-US` | 通过 |
| `auto` 解析规则 | `match_language()` 仅 `zh*` 返回 `zh-CN`，其余（`en*`、`fr-FR`、`ja-JP`、空、None 字符串）统一返回 `FALLBACK_LOCALE`；`resolve_locale()` 注释与行为同步 | 通过 |
| 显式配置与非法值 | 显式 `zh-CN`/`en-US` 直接返回；`config.py` 非法值仍归一化 `auto` 并记警告；`initialize()` 按系统语言解析；`set_locale()` / `_set_effective()` / `messages_for()` 不受支持值回退 `en-US` | 通过 |
| 缺键回退 | `render()` / `t()` 缺键顺序改为 当前语言 → `en-US` → 键名本身；警告仍只记录一次 | 通过 |
| 内置最小字典 | 新增 `_BUILTIN_EN`（23 键，键集合与 `_BUILTIN_ZH` 完全一致）；`load_catalogs()` 对中/英文分别补齐并记错误；`catalog_status().ok` 同时要求 `_catalog_errors` 为空与两种语言均非空 | 通过 |
| 接口与配置载荷 | `src/server.py` `_effective_locale()` 注释同步；`/api/status`、`/api/local/status`、`_config_payload()` 在 `auto` + `fr-FR` 下返回 `locale=en-US`、`locale_setting=auto`；显式配置行为不变 | 通过 |
| 自动化测试 | `tests/test_i18n.py` 更新并新增断言（`FALLBACK_LOCALE`、解析矩阵、非法值、内置英文兜底、缺键/复数回退、服务端 `auto` 多语言矩阵）；`tests/test_dashboard_tray.py` 在 `setUp` 显式 `set_locale("zh-CN")` 隔离全局默认；全量测试 **Ran 194 tests, OK**（较 M4 193 项新增 1 项） | 通过 |
| 计划书同步 | 决策表、§3.1 解析与回退、§3.4 缺键回退、§3.7 打包兜底与 H5 异常兜底说明、§7.1 单测映射、§8 验收清单、§9 风险表、§10 已敲定事项均改为默认回退 `en-US`；新增 §11 变更记录 | 通过 |
| 配套文档同步 | 设计系统 §10.5 运行接口/内置兜底说明、组件验收清单 §5.1 默认回退项、README `locale` 配置行均已同步 | 通过 |
| 编译 / 门禁 / JS 语法 | `python -m compileall -q src tests tools selftest.py app.py` 退出码 0；`python tools/check_i18n.py` 输出 `OK: 0 residual Chinese/style/key issues`（`zh-CN=556`、`en-US=562`、allowlisted 33、errors=[]）；`node --check static/app.js` 退出码 0 | 通过 |
| 回归影响 | 当前仓库 `config.json` 与 `dist/config.json` 中显式 `locale=zh-CN` 未被改动，中文界面行为保持不变；仅 `auto` 下非中文系统默认语言及缺键/不受支持值回退改为英文；未改 UI 布局、主题、字典键集合与截图矩阵，M4 的 64 张截图与门禁不回退 | 通过 |

### 21.4 执行记录

```text
环境：Windows / env client:582478:991103254283162
Python：C:\Users\btbj\AppData\Local\Python\pythoncore-3.15-64\python.exe

1) 解析矩阵实测（tools 内联验证）：
   FALLBACK_LOCALE = en-US
   SOURCE_LOCALE = zh-CN
   auto system='zh-CN'       -> zh-CN
   auto system='zh-TW'       -> zh-CN
   auto system='zh-Hans-CN'  -> zh-CN
   auto system='en-US'       -> en-US
   auto system='en-GB'       -> en-US
   auto system='fr-FR'       -> en-US
   auto system='ja-JP'       -> en-US
   auto system=''            -> en-US
   auto system=None（读取真实系统 UI：中文 Windows）-> zh-CN
   explicit='zh-CN' system=ja-JP -> zh-CN
   explicit='en-US' system=ja-JP -> en-US
   explicit='fr-FR' system=ja-JP -> en-US
   set_locale('fr-FR') = en-US
   set_locale('zh-TW') = en-US
   messages_for('fr-FR')['top.status.waiting'] = Waiting for phone
   builtin aligned = True (zh 23 / en 23)

2) 全量验收命令：
   python -m compileall -q src tests tools selftest.py app.py
     -> compile_exit=0
   python tools/check_i18n.py
     -> catalogs: zh-CN=556 keys, en-US=562 keys
     -> static: index=39 key refs, app.js=88 literal keys, fallback=127 keys
     -> python: allowlisted 33 literals (built-in fallback + legacy compat)
     -> OK: 0 residual Chinese/style/key issues
     -> gate_exit=0
   node --check static/app.js
     -> js_exit=0
   python -m unittest discover -s tests -q
     -> Ran 194 tests in 2.903s
     -> OK

3) 代码/文档变更文件：
   C:\Dev\Vobe\vobe\src\i18n\__init__.py
   C:\Dev\Vobe\vobe\src\server.py
   C:\Dev\Vobe\vobe\tests\test_i18n.py
   C:\Dev\Vobe\vobe\tests\test_dashboard_tray.py
   C:\Dev\Vobe\vobe\README.md
   C:\Dev\Vobe\vobe\design\VOBE-多语言拓展计划书.md
   C:\Dev\Vobe\vobe\design\system\VOBE-设计系统.md
   C:\Dev\Vobe\vobe\design\system\VOBE-组件规范与验收清单.md
```

### 21.5 备注与遗留

1. **生效范围提示**：本次仅调整默认回退/自动解析策略；用户已显式写入 `config.json` 的 `"locale": "zh-CN"` 或 `"en-US"` 不会被覆盖。如需验证 `auto` 策略，请把 `locale` 改为 `"auto"` 并重启应用。
2. **异常兜底区分**：界面语言选择默认回退为英文；H5 在 `/api/i18n/{locale}` 请求失败时仍使用页面内嵌中文静态兜底与 `H5_FALLBACK` 127 键，这是断网/接口故障保障，不属于语言选择逻辑；后续如需把故障兜底也改为英文，应单独按 M3 字典与静态页面范围变更。
3. **未执行项**：本轮未运行真实系统语言切换的真机重启测试（通过 `resolve_locale`/`initialize`/`/api/status` 单元测试与解析矩阵覆盖）；未重新生成 M4 截图矩阵（中文/英文既有界面与布局未改动）；未 Git 提交、未重新打包 exe。

---

## 22. 补充变更验收：CI 跨平台修复与设计文档入库（2027-01-02）

- **验收依据**：`design/VOBE-多语言拓展计划书.md` §7.3 第 8 条「三端测试兼容性」、§11 变更记录
- **验收范围**：`tests/test_i18n_m1.py`、`tests/test_i18n_m4.py`、`tests/test_audio_ownership.py`、`vobe/design/` 目录迁入、`README.md`、`design/README.md`、本计划书/验收记录/结案报告
- **验收结论**：**通过**。GitHub Actions `ci` run #35 的 3 类跨平台兼容问题已修复；本地 Windows 全量单测 `Ran 195 tests, OK`；待云端 Ubuntu 复验确认。

### 22.1 失败背景与根因

GitHub Actions run `53309500126`（`ci` #35，提交 `19b905b`，页面：`https://github.com/btbj/Vobe/actions/runs/53309500126`）中 `test (ubuntu)` job 的 `Syntax check`、`i18n gate` 均通过，`Unit tests` 失败（`Ran 170 tests / FAILED (failures=1, errors=4, skipped=2)`），`Selftest (headless X)` 被跳过：

| # | 失败项 | 根因 | 本地为何未复现 |
| --- | --- | --- | --- |
| 1 | `test_i18n_m1` 导入失败（1 error，且导致 25 项 M1 用例未注册，测试数 194 → 170） | `tests/test_i18n_m1.py` 模块顶层无条件导入 `WindowsBackend`，而 `src/core/platform/windows.py` 顶层执行 `ctypes.WinDLL("user32")`，Ubuntu 无 `ctypes.WinDLL` | 本地为 Windows，`ctypes.WinDLL` 存在 |
| 2 | `test_design_system_has_multilingual_section`、`test_acceptance_checklist_has_multilingual_section`、`test_prototypes_match_current_controls` 报 `FileNotFoundError`（3 errors） | `tests/test_i18n_m4.py` 使用 `DESIGN = ROOT.parent / "design"`，依赖仓库外的兄弟目录 `C:\Dev\Vobe\design`；GitHub Checkout 只包含 `vobe` 仓库，没有该目录 | 本地 `C:\Dev\Vobe\design` 与 `vobe` 同级存在 |
| 3 | `test_rt_output_fatal_ends_session_releases_hotkey_and_notifies_owner` 断言失败（1 failure） | 测试未固定 locale；正式默认回退改为 `en-US` 后，Ubuntu Runner 非中文系统把 `auto` 解析为 `en-US`，返回英文 `message`，而测试断言中文子串「缓冲溢出」 | 本地系统主语言为中文，`auto` 解析为 `zh-CN` |

### 22.2 修改清单

| 文件 / 目录 | 修改内容 | 目的 |
| --- | --- | --- |
| `tests/test_i18n_m1.py` | ① 移除模块顶层 `from src.core.platform.windows import WindowsBackend` 与 `MacOSBackend` 导入；② 将平台后端导入改为用例内延迟导入；③ 拆分为 `test_base_permission_message_is_structured`（三端基线权限，始终执行）与 `test_windows_permission_message_is_structured`（`@unittest.skipUnless(sys.platform == "win32", ...)`，仅 Windows 执行）；④ `test_macos_permission_returns_localized_codes` 用例内导入 `MacOSBackend` | 测试模块在三端均可导入收集；三平台分别执行自身可验证的权限结构化用例；M1 其余 24 项三端通用 |
| `design/`（原 `C:\Dev\Vobe\design` → `C:\Dev\Vobe\vobe\design`） | 整个设计目录（README、计划书、验收记录、结案报告、UX 方向、设计系统、组件验收清单、Logo 全套 SVG/规范、双端 HTML 原型）迁入 VOBE 仓库根目录 | 设计文档随代码版本控制，GitHub Checkout 可访问；消除仓库外路径依赖 |
| `tests/test_i18n_m4.py` | `DESIGN = ROOT.parent / "design"` → `DESIGN = ROOT / "design"` | M4 文档/原型同步检查从仓库内 `design/` 读取 |
| `tests/test_audio_ownership.py` | ① 导入 `i18n`；② 失败用例开头 `i18n.set_locale("zh-CN")` 并用 `self.addCleanup(i18n.set_locale, old_locale)` 恢复；③ `s = make_server()` 后显式写入 `s.cfg["locale"] = "zh-CN"`（服务端 `_effective_locale()` 读 `cfg["locale"]`，缺失时 `auto` 跟随宿主语言）；④ 在原有中文 `message` 断言前新增 `self.assertEqual(err["message_code"], "rt.error.rt_overflow")` | 显式固定全局与服务端语言 + 结构化断言双保险，消除宿主语言环境依赖（第 36 次 CI 复验发现的 `cfg` 缺失问题已一并修复） |
| `README.md`、`design/README.md` | README 项目结构加入 `design/` 并更新 `tests/` 数量为 17 个测试模块 / 195 项单测、补充三端测试兼容说明；设计目录 README 增加结案报告索引与「已纳入仓库」说明 | 文档与仓库实际结构同步 |
| `design/VOBE-多语言拓展计划书.md` | §7.2 改动清单更新 `design/` 入库；§7.3 新增第 8 条三端测试兼容性规范；§11 变更记录追加本次修复 | 计划同步最新约束与变更 |
| `design/VOBE-多语言拓展-M0验收记录.md`、`design/VOBE-多语言拓展-结案报告.md` | 追加第 22 节 / 第 11 节补充验收与影响分析；历史绝对路径 `C:\Dev\Vobe\design\...` 更新为 `C:\Dev\Vobe\vobe\design\...` | 验收与结案记录同步最终状态 |

### 22.3 本地验证（Windows，Python 3.15）

```text
python -m compileall -q src tests tools selftest.py app.py                  -> 退出码 0
python tools/check_i18n.py                                                  -> OK: 0 residual Chinese/style/key issues
                                                                              (zh-CN=556, en-US=562, index=39, app=88, fallback=127, allowlisted=33)
node --check static/app.js                                                  -> 退出码 0
python -m unittest discover -s tests -q                                     -> Ran 195 tests in 2.922s, OK
python -m unittest tests.test_i18n_m1 tests.test_i18n_m4 tests.test_audio_ownership -v -> Ran 46 tests, OK
```

专项核对：

- **测试数量**：`test_i18n_m1` 拆分后模块加载 26 项（原 25 项 + 基线权限独立用例 1 项）；全仓由 194 项增至 **195 项**，Windows 本地 195 项通过（`skipped=2`，均为既有 `WindowsAudioHelperTests` 的 Windows COM 平台用例）。
- **跨平台导入**：在 Windows 进程中导入 `tests.test_i18n_m1` 后检查 `src.core.platform.windows` 未出现在 `sys.modules`，证明 Windows 后端不再在模块顶层被导入；该模块 26 项可被 unittest 正常收集。
- **非 Windows 跳过预期**：Ubuntu / macOS 上 `test_windows_permission_message_is_structured` 由 `skipUnless(sys.platform == "win32")` 跳过，加上 2 项 `WindowsAudioHelperTests`，预计 `Ran 195 tests, OK (skipped=3)`（其余 192 项含 macOS/Linux 权限结构化用例全部执行）。
- **设计文档路径**：`tests.test_i18n_m4.DESIGN == C:\Dev\Vobe\vobe\design`，`design/system/VOBE-设计系统.md` 存在，3 项文档/原型检查通过；`C:\Dev\Vobe\design` 已迁移不存在。
- **语言环境隔离**：模拟非中文宿主（`mock.patch.object(i18n, "system_ui_language", return_value="en-US")` + 初始 `i18n.set_locale("en-US")`）单独运行 `test_rt_output_fatal_ends_session_releases_hotkey_and_notifies_owner`，结果 `Ran 1 test, OK`，证明显式固定全局 locale 与服务端 `s.cfg["locale"]="zh-CN"` 后不再受外部默认语言影响；`test_i18n_m1.py` 26 项、`test_i18n_m4.py` 3 项文档检查与 `test_audio_ownership.py` 11 项均通过。
- **既有门禁/打包影响**：`tools/check_i18n.py` 不扫描 `design/`，迁入后仍 0 违规；`VOBE.spec` 未新增 `design/` 数据项，运行产物不包含设计文档，现有 `dist/VOBE.exe` 无需因本次仅测试/文档/目录调整而重打包。

### 22.4 GitHub Actions 云端复验

1. **第一轮复验（run #36 / `53313315723`，提交 `9c3d652`）**：`test (ubuntu)` 已不再出现 `test_i18n_m1` 导入错误与 3 个 `design/` `FileNotFoundError`，测试数正确为 `Ran 195 tests`（`skipped=3`：Windows 权限后端 1 + Windows COM 2），仅剩 `test_audio_ownership` 的 1 个 failure。失败日志仍为英文 `message`，追查确认：`make_server()` 未设置 `cfg["locale"]`，服务端 `_effective_locale()` 通过 `resolve_locale(cfg["locale"])` 缺失时走 `auto` 跟随宿主系统语言，**只固定全局 `i18n.set_locale("zh-CN")` 不生效**（服务端 `_msg_payload` 用 `self._effective_locale()` 而非全局 locale）。
2. **二次修复**：在失败用例 `make_server()` 后显式加入 `s.cfg["locale"] = "zh-CN"`，保留全局 locale 固定 + `message_code` 结构化断言；本地通过 `system_ui_language→en-US` 模拟验证 `Ran 1 test, OK`。
3. **最终云端复验（run #37 / `53313607504`，提交 `007f4a2`）**：`test (ubuntu)` 全流程成功，各步骤 Checkout、Setup Python、安装依赖、Syntax check、i18n gate、Unit tests、Selftest (headless X) 均为 `success`；测试日志为 `Ran 195 tests in 1.765s` / `OK (skipped=3)`（跳过 1 项 Windows 权限后端用例 + 2 项 Windows COM 专用用例），无 failure/error。

### 22.5 影响分析

1. **测试总数与历史口径**：M0–M4 及默认回退补充阶段的历史计数（95→128→153→171→184→193→194）保持不变；本次拆分 1 项平台专属用例后当前总数为 **195 项**（Windows 通过 195、跳过 2 项；非 Windows 通过 192、跳过 3 项）。
2. **三端兼容性**：`test_i18n_m1.py` 不再在模块导入阶段触碰任何平台专属 DLL/COM；Windows 权限后端保留真实验证（仅 Windows 运行），macOS/Linux 权限后端通过 mock 在三端均验证；不存在因跳过 Windows 用例而掩盖非 Windows 功能回归的风险。
3. **设计文档库变化**：`design/` 下 17 个文件（约 320 KB：计划/验收/结案/设计系统/组件清单/UX 方向/Logo 规范与 SVG/双端 HTML 原型/README）纳入 Git 跟踪；仓库体积增加可忽略，PyInstaller 未打包该目录，对 exe 体积和运行无影响；GitHub Checkout 后 M4 文档同步检查真正生效。
4. **本地化测试稳定性**：`test_audio_ownership` 不再依赖 Runner 默认语言，改为显式固定全局 locale + 服务端 `cfg["locale"]` + `message_code` 三层校验，后续若再次调整默认回退策略也不会回归；清理回调确保不会污染同一进程内其他用例的全局 locale。首轮 CI 复验暴露的「仅固定全局 locale 不足」问题也已纳入最终修改。
5. **遗留边界**：macOS 真机与 Linux 真机仍无 GUI/平台自检实机回归（沿用既有待真机回归口径）；本次仅通过 unittest 三端收集逻辑与 Ubuntu CI 覆盖非 Windows 测试路径；`src/core/platform/windows.py` 等平台后端在生产代码中的导入期平台依赖未改动（保持原有平台工厂按需加载策略），后续若新增直接导入 Windows 后端的跨平台测试需继续使用用例内延迟导入 + `sys.platform` 条件跳过。
