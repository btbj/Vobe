(() => {
  const app = document.getElementById('app');
  const statusDot = document.getElementById('status-dot');
  const statusText = document.getElementById('status-text');
  const serverAddr = document.getElementById('server-addr');
  const platformEl = document.getElementById('drawer-platform');
  const micBtn = document.getElementById('mic-btn');
  const micLabel = document.getElementById('mic-label');
  const audioInfo = document.getElementById('audio-info');
  const audioStats = document.getElementById('audio-stats');
  const touchpad = document.getElementById('touchpad');
  const wheelbar = document.getElementById('wheelbar');
  const wheelThumb = document.getElementById('wheel-thumb');
  const keyGrid = document.getElementById('key-grid');
  const settingsBtn = document.getElementById('settings-btn');
  const settingsDrawer = document.getElementById('settings-drawer');
  const settingsMask = document.getElementById('settings-mask');
  const closeDrawer = document.getElementById('close-drawer');
  const pairInput = document.getElementById('pair-input');
  const reconnectBtn = document.getElementById('reconnect-btn');
  const micPermission = document.getElementById('mic-permission');
  const levelMeter = document.getElementById('level-meter');
  const themeBtn = document.getElementById('theme-btn');
  const iconMoon = document.getElementById('icon-moon');
  const iconSun = document.getElementById('icon-sun');
  const banner = document.getElementById('status-banner');
  const bannerTitle = document.getElementById('banner-title');
  const bannerCode = document.getElementById('banner-code');
  const bannerIcon = document.getElementById('banner-icon');
  const sensRange = document.getElementById('sens-range');
  const sensValue = document.getElementById('sens-value');
  const wheelRange = document.getElementById('wheel-range');
  const wheelValue = document.getElementById('wheel-value');
  const drawerClients = document.getElementById('drawer-clients');
  const drawerMicSwitch = document.getElementById('drawer-mic-switch');
  const drawerRtOutput = document.getElementById('drawer-rt-output');
  const drawerRtDevice = document.getElementById('drawer-rt-device');
  const imeTag = document.getElementById('ime-tag');
  const langBtn = document.getElementById('lang-btn');

  let ws = null;
  let authed = false;
  let reconnectTimer = null;
  let reconnectDelay = 1000;
  let stopReconnect = false;
  const urlPairCode = (() => {
    try { return (new URLSearchParams(location.search).get('code') || '').trim(); }
    catch (err) { return ''; }
  })();
  if (/^\d{6}$/.test(urlPairCode)) pairInput.value = urlPairCode;
  let status = { pair_code: '', title: 'VOBE', shortcuts: [], mouse: {} };
  let audioState = { active: false, recording_id: 0, owner: false };
  let currentRecordingId = 0;
  let localAudioEndPending = false;
  let mediaRecorder = null;
  let audioSession = null;
  let finalizingSession = null;
  let recording = false;
  let buttonHeld = false;
  let starting = false;
  let micStream = null;
  let audioCtx = null;
  let analyser = null;
  let levelTimer = null;
  let levelBuf = null;
  let lastDebugAt = 0;
  let bytesReceived = 0;
  let framesReceived = 0;
  let lastTouch = null;
  let lastTouchTime = 0;
  let touchVelocity = { x: 0, y: 0 };
  let inertiaTimer = null;
  let lastWheelY = null;
  let lastWheelTime = 0;
  let wheelVelocity = 0;
  let wheelInertiaTimer = null;
  let rafPending = false;
  let pendingMove = { dx: 0, dy: 0 };
  let lastMoveSentAt = 0;
  let moveRetryTimer = null;
  let wheelRafPending = false;
  let pendingWheel = 0;
  let lastWheelSentAt = 0;
  let wheelRetryTimer = null;
  let shortcutsSignature = '';
  let statusFetching = false;
  let imeMode = 'hold';
  // 顶栏/语音区状态机：连接态、权限拒绝、实时输出失败三类异常来源分离
  let connState = 'connecting';
  let permissionDenied = false;
  let rtFailed = false;
  let bannerSource = '';
  let bannerState = null;
  let statusLoaded = false;
  let micPermissionState = 'checking';
  let audioInfoNotice = null;
  let pendingLocale = '';
  let pendingLocaleUntil = 0;
  let prefetchedOther = false;
  // 触控板上限约 60Hz 发送，并在 WS 发送缓冲积压时合并等待，避免越用越延迟
  const MOVE_MIN_INTERVAL_MS = 16;
  const WHEEL_MIN_INTERVAL_MS = 16;
  const WS_BUFFER_HIGH = 1024;
  const QUEUE_RETRY_MS = 24;
  // 音频上行背压：分片串行发送，WebSocket 发送缓冲区过高时等待回落，避免延迟无限累积
  const AUDIO_WS_BUFFER_HIGH = 256 * 1024;
  const AUDIO_PENDING_HIGH = 512 * 1024;
  const AUDIO_SEND_WAIT_TIMEOUT_MS = 8000;
  const AUDIO_STOP_CHAIN_TIMEOUT_MS = 4000;

  const LEVEL_SEGMENTS = 18;
  let levelSegments = [];

  // ---------- 手机端轻量 i18n ----------
  // 字典按需从 /api/i18n/{locale} 拉取一次并缓存在内存；失败时使用页面内中文与 H5_FALLBACK 兜底。
  const FALLBACK_LOCALE = 'zh-CN';
  const H5_FALLBACK = /* I18N-FALLBACK:START */{
  "h5.voice.hold": "按住说话",
  "h5.key.copy": "复制",
  "h5.key.paste": "粘贴",
  "h5.key.enter": "回车",
  "h5.key.backspace": "退格",
  "h5.key.switch_window": "切换窗口",
  "h5.key.escape": "Esc",
  "h5.doc.title": "VOBE · 手机遥控器",
  "h5.status.connecting": "连接中...",
  "h5.status.connected_idle": "已连接 · 待机",
  "h5.status.recording": "录音中 · {frames} 片",
  "h5.status.finishing": "正在收尾…",
  "h5.status.permission_limited": "权限受限",
  "h5.status.output_error": "输出异常",
  "h5.status.auth_failed": "鉴权失败",
  "h5.status.disconnected": "已断开，正在重连...",
  "h5.theme.toggle": "切换日 / 夜主题",
  "h5.theme.to_dark": "切换到夜间模式",
  "h5.theme.to_light": "切换到日间模式",
  "h5.top.settings": "设置",
  "h5.banner.default_title": "提示",
  "h5.banner.secure.title": "当前为非安全上下文，浏览器可能禁止录音",
  "h5.banner.secure.code": "HTTPS / 本地安全上下文",
  "h5.banner.support.title": "当前浏览器不支持录音接口",
  "h5.banner.auth.title": "配对已失效，请重新扫描电脑端二维码",
  "h5.banner.rt.title": "实时输出失败，音频未送入虚拟声卡。",
  "h5.banner.rt.buffer_code": "{code} · 缓冲水位 {seconds}s",
  "h5.banner.permission.title": "麦克风权限未开启，无法采集语音。",
  "h5.banner.permission.code": "在浏览器站点设置中允许录音后重连",
  "h5.track.aria": "触控板",
  "h5.track.hint1": "单指滑动移动 · 轻点左键",
  "h5.track.hint2": "双指轻点右键",
  "h5.wheel.aria": "滚轮条",
  "h5.wheel.label": "滚轮",
  "h5.keys.aria": "快捷键",
  "h5.key.aria": "快捷键：{label} ({code})",
  "h5.voice.toggle": "单击说话",
  "h5.voice.hold_end": "松开结束",
  "h5.voice.toggle_end": "单击结束",
  "h5.voice.hold_after_connect": "连接后按住说话",
  "h5.voice.requesting": "请求麦克风...",
  "h5.voice.need_https": "请用系统浏览器打开 HTTPS 地址",
  "h5.voice.browser_unsupported": "当前浏览器不支持录音",
  "h5.voice.unavailable": "录音不可用",
  "h5.voice.busy_other_device": "另一设备语音占用中",
  "h5.voice.allow_in_browser": "请到系统浏览器设置中允许录音",
  "h5.voice.check_output": "请检查虚拟声卡与输入法麦克风",
  "h5.voice.releasing": "热键释放中，请勿重复按下",
  "h5.voice.hotkey_off": "语音热键：未启用",
  "h5.voice.hotkey_held": "语音热键：{hotkey} 已按下",
  "h5.voice.hotkey_ready": "语音热键：{hotkey} · {mode}",
  "h5.voice.hotkey_summary": "语音热键：{trigger} · {hotkey}（{mode}）",
  "h5.ime.mode.hold": "按住说话",
  "h5.ime.mode.toggle": "单击切换",
  "h5.ime.trigger.off": "未启用",
  "h5.ime.trigger.wechat": "微信输入法",
  "h5.ime.trigger.doubao": "豆包输入法",
  "h5.ime.trigger.custom": "自定义",
  "h5.hotkey.right": "右",
  "h5.hotkey.unbound": "未绑定",
  "h5.audio.sent_zero": "WebM/Opus · 已传 0 分片",
  "h5.audio.sent#other": "WebM/Opus · 已传 {count} 分片",
  "h5.audio.denied": "麦克风权限未开启",
  "h5.audio.uplink_ok_output_fail": "上行正常 · 输出失败",
  "h5.audio.wait_tail": "等待尾音播放完成",
  "h5.audio.unavailable": "当前环境无法录音",
  "h5.audio.status_fetch_failed": "状态获取失败",
  "h5.audio.network_congested": "网络拥塞，已结束本次语音输入",
  "h5.audio.send_interrupted": "网络异常，音频分片发送中断",
  "h5.audio.send_failed": "音频分片发送失败",
  "h5.audio.busy_other_device": "另一台设备正在语音输入，请稍后再试",
  "h5.audio.busy_other": "另一台设备正在语音输入",
  "h5.audio.pc_stopped": "电脑端已结束本次语音采集",
  "h5.audio.session_updated": "录音会话已更新，请重新开始",
  "h5.audio.init_failed": "录音初始化失败：{detail}",
  "h5.audio.start_failed": "录音启动失败：{detail}",
  "h5.audio.recorder_error": "录音器异常，正在结束本次收音",
  "h5.audio.ready_hold": "麦克风已就绪，请按住说话",
  "h5.audio.ready_toggle": "麦克风已就绪，请单击说话",
  "h5.audio.connect_error_detail": "连接异常：{detail}",
  "h5.audio.connect_error_tls": "连接异常：TLS 或 WS 握手失败",
  "h5.audio.error_generic": "错误",
  "h5.audio.tail_timeout": "实时输出收尾超时，尾音可能未完整播放",
  "h5.audio.output_error": "实时输出异常，部分语音可能未播放",
  "h5.stats.idle": "待机",
  "h5.stats.unavailable": "不可用",
  "h5.stats.link_error": "链路异常",
  "h5.stats.finishing": "收尾中",
  "h5.stats.disconnected": "未连接",
  "h5.drawer.title": "连接与设置",
  "h5.drawer.reconnect": "断开并重连",
  "h5.settings.pair.title": "配对码",
  "h5.settings.pair.desc": "看板当前 6 位码",
  "h5.settings.pair.aria": "6 位配对码",
  "h5.settings.sens.title": "鼠标灵敏度",
  "h5.settings.sens.desc": "范围 0.2 – 3.0",
  "h5.settings.wheel.title": "滚轮灵敏度",
  "h5.settings.wheel.desc": "范围 0.5 – 4.0",
  "h5.settings.clients.title": "已连接设备",
  "h5.settings.clients.desc": "当前唯一语音持有者",
  "h5.settings.platform.title": "平台",
  "h5.settings.platform.desc": "当前电脑端系统",
  "h5.settings.language.title": "语言",
  "h5.settings.language.desc": "两端界面语言保持一致",
  "h5.settings.language.switch": "切换界面语言",
  "h5.lang.zh": "中文",
  "h5.lang.en": "English",
  "h5.settings.mic.title": "默认麦克风",
  "h5.settings.mic.desc": "配对时自动切换到虚拟录音端",
  "h5.settings.mic.aria": "默认麦克风切换",
  "h5.settings.output.title": "虚拟声卡输出",
  "h5.settings.output.role": "输入法录音端",
  "h5.settings.permission.title": "麦克风权限",
  "h5.settings.permission.desc": "浏览器录音权限",
  "h5.settings.security_note": "若当前为 HTTP 且浏览器禁止录音，触控板与快捷键仍可使用；语音输入需启用 HTTPS 或更换支持局域网 HTTP 录音的浏览器。",
  "h5.output.running": "输出中",
  "h5.output.error": "输出异常",
  "h5.output.disabled": "未启用",
  "h5.output.idle": "待机",
  "h5.output.state_detail": "状态={state} 缓冲≈{ms}ms",
  "h5.permission.checking": "检测中",
  "h5.permission.insecure": "非安全上下文",
  "h5.permission.unsupported": "不支持",
  "h5.permission.granted": "已授权",
  "h5.permission.denied": "未授权",
  "h5.permission.available": "可用",
  "h5.audio.network_ended": "网络异常，已结束本次语音输入"
}/* I18N-FALLBACK:END */;
  const dictCache = new Map();
  let locale = FALLBACK_LOCALE;
  let messages = null;
  let i18nWarned = false;
  let localeRequestSeq = 0;

  function normalizeLocale(value) {
    return value === 'en-US' ? 'en-US' : 'zh-CN';
  }

  function lookupTemplate(key) {
    if (messages && Object.prototype.hasOwnProperty.call(messages, key)) return messages[key];
    if (Object.prototype.hasOwnProperty.call(H5_FALLBACK, key)) return H5_FALLBACK[key];
    return null;
  }

  function t(key, params) {
    params = params || {};
    const count = Object.prototype.hasOwnProperty.call(params, 'count')
      ? params.count
      : params.frames;
    let template = null;
    if (count !== undefined && count !== null) {
      if (locale === 'en-US' && Number(count) === 1) template = lookupTemplate(`${key}#one`);
      if (template === null) template = lookupTemplate(`${key}#other`);
    }
    if (template === null) template = lookupTemplate(key);
    if (template === null || template === undefined) return '';
    return String(template).replace(/\{([a-zA-Z0-9_]+)\}/g, (match, name) => (
      Object.prototype.hasOwnProperty.call(params, name) ? String(params[name]) : match
    ));
  }

  function hasTranslationKey(key) {
    return lookupTemplate(key) !== null;
  }

  function localizeServerPayload(payload, fallbackKey) {
    const code = payload && payload.message_code;
    if (typeof code === 'string' && code && hasTranslationKey(code)) {
      return t(code, payload.params || {});
    }
    if (payload && payload.message) return String(payload.message);
    return fallbackKey ? t(fallbackKey) : '';
  }

  function noticeText(notice) {
    if (!notice) return '';
    if (notice.server) return localizeServerPayload(notice.server, notice.fallbackKey);
    return t(notice.key, notice.params || {});
  }

  function updateThemeButtonTip() {
    if (!themeBtn) return;
    const light = document.documentElement.dataset.theme === 'light';
    const tip = t(light ? 'h5.theme.to_dark' : 'h5.theme.to_light');
    if (!tip) return;
    themeBtn.setAttribute('aria-label', tip);
    themeBtn.setAttribute('title', tip);
  }

  function renderLanguageButton() {
    if (!langBtn) return;
    const label = t(locale === 'en-US' ? 'h5.lang.en' : 'h5.lang.zh');
    if (label) langBtn.textContent = label;
    const tip = t('h5.settings.language.switch');
    if (tip) {
      langBtn.setAttribute('title', tip);
      langBtn.setAttribute('aria-label', tip);
    }
  }

  function applyLocale() {
    document.documentElement.lang = locale;
    const docTitle = t('h5.doc.title');
    if (docTitle) document.title = docTitle;
    document.querySelectorAll('[data-i18n]').forEach((el) => {
      const key = el.getAttribute('data-i18n');
      if (!key) return;
      const value = t(key);
      if (value !== '') el.textContent = value;
    });
    document.querySelectorAll('[data-i18n-attr]').forEach((el) => {
      const spec = el.getAttribute('data-i18n-attr') || '';
      spec.split(',').forEach((pair) => {
        const idx = pair.indexOf(':');
        if (idx <= 0) return;
        const attr = pair.slice(0, idx).trim();
        const key = pair.slice(idx + 1).trim();
        const value = t(key);
        if (attr && value !== '') el.setAttribute(attr, value);
      });
    });
    updateThemeButtonTip();
    renderLanguageButton();
    renderPermissionState();
    if (bannerState) renderBanner();
    shortcutsSignature = '';
    renderShortcuts();
    if (statusLoaded) renderOutputStatus((status.audio || {}).rt_output || {});
    updateMicButton();
    refreshUiState();
  }

  async function fetchCatalog(target) {
    const res = await fetch(`/api/i18n/${encodeURIComponent(target)}`, { cache: 'no-store' });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    if (!data || !data.messages || typeof data.messages !== 'object') throw new Error('bad catalog');
    return data.messages;
  }

  async function ensureLocale(target) {
    const next = normalizeLocale(target);
    if (dictCache.has(next)) {
      messages = dictCache.get(next);
      locale = next;
      applyLocale();
      return true;
    }
    const seq = ++localeRequestSeq;
    try {
      const table = await fetchCatalog(next);
      dictCache.set(next, table);
      if (seq !== localeRequestSeq) return true;
      messages = table;
      locale = next;
      applyLocale();
      return true;
    } catch (err) {
      if (!i18nWarned) {
        i18nWarned = true;
        try { console.warn('VOBE i18n catalog unavailable; keeping Chinese fallback', err); } catch (e) { /* ignore */ }
      }
      if (!messages) {
        locale = FALLBACK_LOCALE;
        applyLocale();
      }
      return false;
    }
  }

  async function prefetchLocale(target) {
    const next = normalizeLocale(target);
    if (dictCache.has(next)) return;
    try {
      const table = await fetchCatalog(next);
      if (!dictCache.has(next)) dictCache.set(next, table);
    } catch (err) { /* 背景预取失败不提示，真正切换时按 ensureLocale 兜底 */ }
  }

  async function syncLocaleFromServer(serverLocale) {
    const target = normalizeLocale(serverLocale);
    if (pendingLocale) {
      const expired = Date.now() >= pendingLocaleUntil;
      if (!expired && target !== pendingLocale) {
        status.locale = pendingLocale;
        return;
      }
      if (target === pendingLocale || expired) pendingLocale = '';
    }
    if (messages && locale === target) {
      status.locale = target;
      return;
    }
    status.locale = target;
    await ensureLocale(target);
  }

  function switchLanguage() {
    const target = locale === 'en-US' ? 'zh-CN' : 'en-US';
    pendingLocale = target;
    pendingLocaleUntil = Date.now() + 3000;
    status.locale = target;
    if (dictCache.has(target)) {
      messages = dictCache.get(target);
      locale = target;
      applyLocale();
      send({ type: 'config_set', locale: target });
      return;
    }
    // 乐观更新：先把选择写回电脑端；字典到达后整体切换文案，避免出现中英混排窗口。
    send({ type: 'config_set', locale: target });
    ensureLocale(target).then((ok) => {
      if (!ok) {
        pendingLocale = '';
        status.locale = locale;
        renderLanguageButton();
      }
    });
  }

  function buildLevelSegments() {
    levelMeter.innerHTML = '';
    levelSegments = [];
    for (let i = 0; i < LEVEL_SEGMENTS; i += 1) {
      const bar = document.createElement('i');
      levelMeter.appendChild(bar);
      levelSegments.push(bar);
    }
  }

  const THEME_BG = { dark: '#0E1113', light: '#F5F7F8' };

  function applyTheme(theme) {
    const next = theme === 'light' ? 'light' : 'dark';
    const root = document.documentElement;
    root.setAttribute('data-theme', next);
    // 同步 color-scheme 与 meta：系统处于夜间模式时，显式声明 only light 可阻止手机浏览器
    // 继续按深色渲染页面/地址栏；theme-color 让状态栏与页面背景保持一致。
    root.style.colorScheme = next === 'light' ? 'only light' : 'dark';
    const metaCs = document.getElementById('meta-color-scheme');
    if (metaCs) metaCs.setAttribute('content', next);
    const metaTc = document.getElementById('meta-theme-color');
    if (metaTc) metaTc.setAttribute('content', THEME_BG[next]);
    try { localStorage.setItem('vobe-theme', next); } catch (err) { /* ignore */ }
    // SVG 元素没有 HTMLElement.hidden 属性，直接赋值只是挂一个 JS 属性，不会隐藏节点；
    // 必须操作 hidden 特性，才能让 CSS [hidden] 生效并真正切换太阳/月亮图标。
    if (iconMoon) iconMoon.toggleAttribute('hidden', next === 'light');
    if (iconSun) iconSun.toggleAttribute('hidden', next !== 'light');
    updateThemeButtonTip();
  }

  function initTheme() {
    let saved = null;
    try { saved = localStorage.getItem('vobe-theme'); } catch (err) { /* ignore */ }
    applyTheme(saved || (window.matchMedia && matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark'));
    themeBtn.addEventListener('click', () => {
      applyTheme(document.documentElement.dataset.theme === 'light' ? 'dark' : 'light');
    });
  }

  function resolveBannerCode(code) {
    if (code && typeof code === 'object') return t(code.key, code.params || {});
    return code || '';
  }

  function renderBanner() {
    if (!banner || !bannerState) return;
    banner.classList.remove('hidden', 'warn', 'error');
    const level = bannerState.level === 'error' ? 'error' : 'warn';
    banner.classList.add(level);
    bannerTitle.textContent = t(bannerState.titleKey, bannerState.params || {});
    bannerCode.textContent = resolveBannerCode(bannerState.code);
    bannerIcon.setAttribute('href', level === 'error' ? '#i-circle-alert' : '#i-triangle-alert');
  }

  function showBanner(level, titleKey, params, code, source) {
    if (!banner) return;
    bannerSource = source || '';
    bannerState = {
      level: level === 'error' ? 'error' : 'warn',
      titleKey,
      params: params || {},
      code: code || '',
    };
    renderBanner();
  }

  function hideBanner(source) {
    if (!banner) return;
    if (source && bannerSource !== source) return;
    banner.classList.add('hidden');
    banner.classList.remove('warn', 'error');
    bannerSource = '';
    bannerState = null;
  }

  function normalizeStatus(state) {
    const map = { green: 'ok', amber: 'warn', red: 'error', waiting: 'idle' };
    return map[state] || state || 'idle';
  }

  function setStatus(state, text) {
    statusDot.className = `dot ${normalizeStatus(state)}`;
    statusText.textContent = text;
  }

  function micSupported() {
    return !!(window.isSecureContext && navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
  }

  function refreshTopStatus() {
    if (!micSupported()) { setStatus('error', t('h5.status.permission_limited')); return; }
    if (permissionDenied) { setStatus('error', t('h5.status.permission_limited')); return; }
    if (rtFailed) { setStatus('error', t('h5.status.output_error')); return; }
    if (recording) { setStatus('accent', t('h5.status.recording', { frames: framesReceived, count: framesReceived })); return; }
    if (connState === 'authfail') { setStatus('error', t('h5.status.auth_failed')); return; }
    if (connState === 'disconnected') { setStatus('error', t('h5.status.disconnected')); return; }
    if (finalizingSession) { setStatus('warn', t('h5.status.finishing')); return; }
    if (connState !== 'connected') { setStatus('idle', t('h5.status.connecting')); return; }
    setStatus('ok', t('h5.status.connected_idle'));
  }

  function renderPermissionState() {
    if (!micPermission) return;
    const text = t(`h5.permission.${micPermissionState}`);
    if (text) micPermission.textContent = text;
  }

  function setMicPermissionState(state) {
    micPermissionState = state;
    renderPermissionState();
  }

  function setAudioInfoNotice(key, params) {
    audioInfoNotice = key ? { key, params: params || {} } : null;
    renderAudioInfo();
  }

  function setAudioInfoServerNotice(payload, fallbackKey) {
    audioInfoNotice = { server: payload || {}, fallbackKey: fallbackKey || '' };
    renderAudioInfo();
  }

  function renderAudioInfo() {
    if (!audioInfo) return;
    let text;
    if (permissionDenied) text = t('h5.audio.denied');
    else if (rtFailed) text = t('h5.audio.uplink_ok_output_fail');
    else if (finalizingSession) text = t('h5.audio.wait_tail');
    else if (!micSupported()) text = t('h5.audio.unavailable');
    else if (audioInfoNotice) text = noticeText(audioInfoNotice);
    else text = t('h5.audio.sent', { frames: framesReceived, count: framesReceived });
    if (text !== '') audioInfo.textContent = text;
  }

  function refreshUiState() {
    refreshTopStatus();
    if (audioStats) {
      let modeKey = 'h5.stats.idle';
      if (!micSupported() || permissionDenied) modeKey = 'h5.stats.unavailable';
      else if (rtFailed) modeKey = 'h5.stats.link_error';
      else if (recording) modeKey = imeMode === 'toggle' ? 'h5.ime.mode.toggle' : 'h5.voice.hold';
      else if (finalizingSession) modeKey = 'h5.stats.finishing';
      else if (connState !== 'connected') modeKey = 'h5.stats.disconnected';
      audioStats.textContent = t(modeKey);
    }
    if (imeTag) {
      const info = imeInfo();
      let text;
      if (!window.isSecureContext) text = t('h5.voice.need_https');
      else if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) text = t('h5.voice.browser_unsupported');
      else if (permissionDenied) text = t('h5.voice.allow_in_browser');
      else if (rtFailed) text = t('h5.voice.check_output');
      else if (recording) {
        text = info.enabled
          ? t('h5.voice.hotkey_held', { hotkey: prettyHotkey(info.hotkey) })
          : t('h5.voice.hotkey_off');
      } else if (finalizingSession) text = t('h5.voice.releasing');
      else if (info.enabled) {
        text = t('h5.voice.hotkey_ready', {
          hotkey: prettyHotkey(info.hotkey),
          mode: info.mode === 'toggle' ? t('h5.ime.mode.toggle') : t('h5.ime.mode.hold'),
        });
      } else text = t('h5.voice.hotkey_off');
      imeTag.textContent = text;
    }
    if (touchpad) touchpad.classList.toggle('disabled', !!permissionDenied);
    if (micBtn) micBtn.classList.toggle('recording', !!recording);
    renderAudioInfo();
  }

  function renderLevel(pct, hot) {
    if (!levelSegments.length) return;
    const active = Math.round((clamp(pct, 0, 100) / 100) * levelSegments.length);
    levelSegments.forEach((bar, index) => {
      bar.classList.toggle('on', index < active);
      bar.classList.toggle('hot', hot && index >= levelSegments.length - 3);
    });
  }

  function wsUrl() {
    const proto = location.protocol === 'https:' ? 'wss' : 'ws';
    return `${proto}://${location.host}/ws`;
  }

  const SHORTCUT_I18N = {
    copy: 'h5.key.copy',
    paste: 'h5.key.paste',
    enter: 'h5.key.enter',
    backspace: 'h5.key.backspace',
    switch_window: 'h5.key.switch_window',
    escape: 'h5.key.escape',
  };

  function shortcutLabel(item) {
    const id = item && item.id;
    if (id && Object.prototype.hasOwnProperty.call(SHORTCUT_I18N, id)) {
      const translated = t(SHORTCUT_I18N[id]);
      if (translated) return translated;
    }
    return (item && item.label) || '';
  }

  function renderShortcuts() {
    const items = status.shortcuts || [];
    const signature = JSON.stringify(items.map((item) => [item.id || '', item.code || '', item.label || ''])) + `|${locale}`;
    if (signature === shortcutsSignature) return;
    shortcutsSignature = signature;
    keyGrid.innerHTML = '';
    items.forEach((item) => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'keycap';
      const labelText = shortcutLabel(item);
      const label = document.createElement('span');
      label.textContent = labelText;
      const code = document.createElement('small');
      code.textContent = item.code;
      const aria = t('h5.key.aria', { label: labelText, code: item.code });
      if (aria) btn.setAttribute('aria-label', aria);
      btn.append(label, code);
      btn.addEventListener('click', () => {
        if (navigator.vibrate) navigator.vibrate(15);
        // 发送当前语言下的显示名，电脑端「最近键鼠指令」不会残留另一种语言的默认键帽名。
        send({ type: 'key', code: item.code, label: labelText });
      });
      keyGrid.appendChild(btn);
    });
  }

  function updateAudioStats() {
    audioInfoNotice = null;
    renderAudioInfo();
    refreshUiState();
  }

  function detectMicPermission() {
    if (!window.isSecureContext) {
      setMicPermissionState('insecure');
      micBtn.classList.add('error');
      showBanner('warn', 'h5.banner.secure.title', null, { key: 'h5.banner.secure.code' }, 'secure');
      updateMicButton();
      refreshUiState();
      return;
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      setMicPermissionState('unsupported');
      micBtn.classList.add('error');
      showBanner('warn', 'h5.banner.support.title', null, 'getUserMedia unavailable', 'support');
      updateMicButton();
      refreshUiState();
      return;
    }
    if (micPermissionState !== 'granted' && micPermissionState !== 'denied') {
      setMicPermissionState('available');
    }
    micBtn.classList.remove('error');
    hideBanner('secure');
    hideBanner('support');
    updateMicButton();
    refreshUiState();
  }

  function applyConfigToUI() {
    const mouse = status.mouse || {};
    const sens = Number(mouse.sensitivity || 1.0);
    const ratio = Number(mouse.wheel_ratio || 1.5);
    if (document.activeElement !== sensRange) sensRange.value = String(sens);
    sensValue.textContent = `${sens.toFixed(1)}×`;
    if (document.activeElement !== wheelRange) wheelRange.value = String(ratio);
    wheelValue.textContent = `${ratio.toFixed(1)}×`;
  }

  function prettyHotkey(code) {
    const names = {
      ctrl: 'Ctrl', control: 'Ctrl', shift: 'Shift', alt: 'Alt', win: 'Win', enter: 'Enter',
      return: 'Enter', backspace: 'Backspace', tab: 'Tab', escape: 'Esc', esc: 'Esc', space: 'Space',
      delete: 'Delete', del: 'Delete', home: 'Home', end: 'End', left: 'Left', up: 'Up',
      right: 'Right', down: 'Down', capslock: 'CapsLock',
    };
    const tokens = String(code || '').split('+').map((p) => p.trim()).filter(Boolean);
    if (!tokens.length) return t('h5.hotkey.unbound');
    const parts = [];
    for (let i = 0; i < tokens.length; i += 1) {
      const low = tokens[i].toLowerCase();
      if (low === 'right' && i + 1 < tokens.length) {
        const next = tokens[i + 1].toLowerCase();
        i += 1;
        const base = next.length === 1 ? next.toUpperCase() : (names[next]
          || (/^f\d+$/.test(next) ? next.toUpperCase() : next.charAt(0).toUpperCase() + next.slice(1)));
        parts.push(t('h5.hotkey.right') + base);
        continue;
      }
      if (names[low]) parts.push(names[low]);
      else if (low.length === 1) parts.push(low.toUpperCase());
      else if (/^f\d+$/.test(low)) parts.push(low.toUpperCase());
      else parts.push(low.charAt(0).toUpperCase() + low.slice(1));
    }
    return parts.join('+');
  }

  function imeInfo() {
    const ime = status.ime || {};
    const trigger = String(ime.voice_trigger || 'off').toLowerCase();
    const mode = String(ime.voice_mode || 'hold').toLowerCase() === 'toggle' ? 'toggle' : 'hold';
    let hotkey = String(ime.voice_hotkey || '').trim();
    if (trigger === 'wechat' && !hotkey) hotkey = 'ctrl+win';
    const triggerKeys = {
      off: 'h5.ime.trigger.off',
      none: 'h5.ime.trigger.off',
      wechat: 'h5.ime.trigger.wechat',
      doubao: 'h5.ime.trigger.doubao',
      custom: 'h5.ime.trigger.custom',
    };
    const triggerName = triggerKeys[trigger] ? t(triggerKeys[trigger]) : trigger;
    const enabled = trigger !== 'off' && trigger !== 'none' && trigger !== '' && !!hotkey;
    return { trigger, mode, hotkey, enabled, triggerName };
  }

  function idleLabel() { return t(imeInfo().mode === 'toggle' ? 'h5.voice.toggle' : 'h5.voice.hold'); }
  function activeLabel() { return t(imeInfo().mode === 'toggle' ? 'h5.voice.toggle_end' : 'h5.voice.hold_end'); }

  function imeTagText() {
    const info = imeInfo();
    if (!info.enabled) return t('h5.voice.hotkey_off');
    const modeKey = info.mode === 'toggle' ? 'h5.ime.mode.toggle' : 'h5.ime.mode.hold';
    return t('h5.voice.hotkey_summary', {
      trigger: info.triggerName,
      hotkey: prettyHotkey(info.hotkey),
      mode: t(modeKey),
    });
  }

  function applyImeToUI() {
    imeMode = imeInfo().mode;
    updateMicButton();
    refreshUiState();
  }

  function updateMicButton() {
    if (!window.isSecureContext) {
      micBtn.disabled = true;
      if (!recording) micLabel.textContent = t('h5.voice.need_https');
      return;
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      micBtn.disabled = true;
      if (!recording) micLabel.textContent = t('h5.voice.browser_unsupported');
      return;
    }
    if (permissionDenied) {
      micBtn.disabled = true;
      micLabel.textContent = t('h5.status.permission_limited');
      return;
    }
    if (rtFailed) {
      micBtn.disabled = true;
      micLabel.textContent = t('h5.voice.unavailable');
      return;
    }
    if (finalizingSession) {
      // 等待最后一帧 dataavailable → arrayBuffer → ws.send 完成后再发结束标记
      micBtn.disabled = true;
      micLabel.textContent = t('h5.status.finishing');
      return;
    }
    if (!authed) {
      micBtn.disabled = true;
      if (!recording) micLabel.textContent = t('h5.voice.hold_after_connect');
      return;
    }
    if (audioState.active && !audioState.owner) {
      micBtn.disabled = true;
      micLabel.textContent = t('h5.voice.busy_other_device');
      return;
    }
    micBtn.disabled = false;
    if (starting) micLabel.textContent = t('h5.voice.requesting');
    else micLabel.textContent = recording ? activeLabel() : idleLabel();
  }

  function forceStopLocalRecording() {
    // 仅停止本地采集与 UI，不向服务端发送 audio_end（用于服务端状态已结束或已属于其他设备）
    if (!recording && !starting && !micStream && !audioSession && !finalizingSession) return;
    const session = audioSession || finalizingSession;
    recording = false;
    starting = false;
    buttonHeld = false;
    currentRecordingId = 0;
    localAudioEndPending = false;
    micBtn.classList.remove('recording');
    if (session) {
      session.active = false;
      session.abortSending = true;
      session.pendingChunks = 0;
      session.pendingBytes = 0;
      clearSessionDrainTimer(session);
      if (session.resolveStop) session.resolveStop();
      const rec = session.recorder;
      if (rec) {
        rec.ondataavailable = null;
        rec.onstop = null;
        if (rec.state !== 'inactive') {
          try { rec.stop(); } catch (err) { /* ignore */ }
        }
      }
      releaseStream(session.stream);
    }
    if (mediaRecorder && mediaRecorder.state !== 'inactive') {
      try { mediaRecorder.onstop = null; mediaRecorder.stop(); } catch (err) { /* ignore */ }
    }
    if (audioSession === session) audioSession = null;
    if (finalizingSession === session) finalizingSession = null;
    stopLevelMeter();
    releaseStream(mediaRecorder?.stream || micStream);
    micStream = null;
    mediaRecorder = null;
    updateAudioStats();
    updateMicButton();
    refreshUiState();
  }

  function applyAudioState(state) {
    if (!state) return;
    audioState = {
      active: !!state.active,
      recording_id: Number(state.recording_id || 0),
      owner: !!state.owner,
    };
    if (audioState.active && !audioState.owner) {
      if (recording || starting || finalizingSession) {
        forceStopLocalRecording();
        setAudioInfoNotice('h5.audio.busy_other');
      }
      updateMicButton();
      return;
    }
    if (!audioState.active) {
      localAudioEndPending = false;
      // 仅在已确认录音编号时停止本地采集，避免快速重录时旧 audio_ended 误停新一轮
      if (recording && currentRecordingId) {
        forceStopLocalRecording();
        setAudioInfoNotice('h5.audio.pc_stopped');
      }
      updateMicButton();
      return;
    }
    // 服务端确认当前连接持有进行中的录音
    if (recording) {
      if (audioState.recording_id && currentRecordingId && audioState.recording_id !== currentRecordingId) {
        forceStopLocalRecording();
        setAudioInfoNotice('h5.audio.session_updated');
        updateMicButton();
        return;
      }
      if (!currentRecordingId && audioState.recording_id) currentRecordingId = audioState.recording_id;
      updateMicButton();
      return;
    }
    if (!starting && !localAudioEndPending) {
      // 服务端认为本连接仍在录音但本地已停止：主动结束以对齐状态
      send({ type: 'audio_end', recording_id: audioState.recording_id });
    }
    updateMicButton();
  }

  function renderOutputStatus(rt) {
    if (!drawerRtOutput) return;
    rt = rt || {};
    if (rt.running) drawerRtOutput.textContent = t('h5.output.running');
    else if (rt.error) drawerRtOutput.textContent = t('h5.output.error');
    else if (rt.enabled === false) drawerRtOutput.textContent = t('h5.output.disabled');
    else drawerRtOutput.textContent = t('h5.output.idle');
    const localizedError = rt.error_message_code
      ? t(rt.error_message_code, rt.error_params || {})
      : '';
    const rtDetail = rt.error
      ? `${rt.error_code ? `[${rt.error_code}] ` : ''}${localizedError || rt.error}`
      : (rt.state ? t('h5.output.state_detail', { state: rt.state, ms: Number(rt.queued_ms || 0) }) : '');
    drawerRtOutput.title = [rtDetail, rt.device || ''].filter(Boolean).join(' · ');
    if (drawerRtDevice && rt.device) drawerRtDevice.textContent = rt.device;
  }

  function applyStatusToUI(st) {
    if (!st) return;
    drawerClients.textContent = String(st.connected || 0);
    const sw = st.default_input || {};
    const micOn = Boolean(sw.enabled);
    drawerMicSwitch.classList.toggle('on', micOn);
    drawerMicSwitch.setAttribute('aria-pressed', String(micOn));
    const rt = (st.audio || {}).rt_output || {};
    renderOutputStatus(rt);
    if (rt.error) {
      rtFailed = true;
      const queued = Number(rt.queued_ms || 0);
      const code = rt.error_code || 'RT_OUTPUT_ERROR';
      const rtCode = queued > 0
        ? { key: 'h5.banner.rt.buffer_code', params: { code, seconds: (queued / 1000).toFixed(1) } }
        : code;
      showBanner('error', 'h5.banner.rt.title', null, rtCode, 'rt');
    } else if (rtFailed) {
      rtFailed = false;
      hideBanner('rt');
    }
    // 用 /api/status 校准音频上行状态，防止推送消息丢失或刷新后界面残留“录音中”
    const uplink = st.audio_uplink || null;
    if (uplink) {
      const uplinkActive = !!uplink.active;
      const uplinkId = Number(uplink.recording_id || 0);
      if (recording && !starting && currentRecordingId && !localAudioEndPending) {
        if (!uplinkActive || (uplinkId && uplinkId !== currentRecordingId)) {
          forceStopLocalRecording();
          setAudioInfoNotice(uplinkActive ? 'h5.audio.session_updated' : 'h5.audio.pc_stopped');
        }
      } else if (!uplinkActive && audioState.active && audioState.owner) {
        audioState = { active: false, recording_id: 0, owner: false };
      }
      updateMicButton();
    }
    applyConfigToUI();
    applyImeToUI();
    refreshUiState();
  }

  async function fetchStatus() {
    if (statusFetching) return;
    statusFetching = true;
    try {
      const res = await fetch('/api/status');
      status = await res.json();
      statusLoaded = true;
      serverAddr.textContent = location.host;
      platformEl.textContent = status.platform_display || status.platform || 'unknown';
      if (document.activeElement !== pairInput && status.pair_code) pairInput.value = status.pair_code;
      await syncLocaleFromServer(status.locale);
      if (!prefetchedOther) {
        prefetchedOther = true;
        prefetchLocale(locale === 'en-US' ? 'zh-CN' : 'en-US');
      }
      renderShortcuts();
      detectMicPermission();
      applyStatusToUI(status);
    } catch (err) {
      setAudioInfoNotice('h5.audio.status_fetch_failed');
    } finally {
      statusFetching = false;
    }
  }

  function connect() {
    stopReconnect = false;
    connState = 'connecting';
    refreshUiState();
    const socket = new WebSocket(wsUrl());
    ws = socket;

    socket.onopen = () => {
      if (ws !== socket) return;
      reconnectDelay = 1000;
      socket.send(JSON.stringify({ type: 'auth', code: pairInput.value || status.pair_code || '' }));
    };

    socket.onmessage = (event) => {
      if (ws !== socket) return;
      let msg;
      try { msg = JSON.parse(event.data); } catch { return; }
      if (msg.type === 'auth_result') {
        authed = !!msg.ok;
        if (authed) {
          if (msg.pair_code) {
            status.pair_code = msg.pair_code;
            pairInput.value = msg.pair_code;
            // 扫码 URL 中的配对码是一次性的：配对后从地址栏移除，避免刷新页面复用已失效的旧码
            try {
              const clean = new URL(location.href);
              if (clean.searchParams.has('code')) {
                clean.searchParams.delete('code');
                history.replaceState(null, '', clean.pathname + clean.search + clean.hash);
              }
            } catch (err) { /* ignore */ }
          }
          currentRecordingId = 0;
          localAudioEndPending = false;
          connState = 'connected';
          rtFailed = false;
          hideBanner('auth');
          hideBanner('rt');
          applyAudioState(msg.audio_state || { active: false, recording_id: 0, owner: false });
          updateMicButton();
          refreshUiState();
          sendConfigGet();
        } else {
          stopReconnect = true;
          connState = 'authfail';
          updateMicButton();
          refreshUiState();
          setAudioInfoNotice('h5.banner.auth.title');
          showBanner('warn', 'h5.banner.auth.title', null, 'AUTH_FAILED', 'auth');
          openDrawer();
        }
      }
      if (msg.type === 'audio_started') {
        if (recording && msg.recording_id) currentRecordingId = Number(msg.recording_id);
        const rt = msg.rt_output || {};
        if (rt.error) {
          rtFailed = true;
          showBanner('error', 'h5.banner.rt.title', null, msg.rt_output.error_code || 'RT_OUTPUT_ERROR', 'rt');
        }
        updateMicButton();
        refreshUiState();
      }
      if (msg.type === 'audio_ended') {
        applyAudioState(msg.audio_state || { active: false, recording_id: 0, owner: false });
        if (msg.reason !== 'rt_error') {
          if (msg.output_result === 'timeout') setAudioInfoNotice('h5.audio.tail_timeout');
          else if (msg.output_result === 'error') setAudioInfoNotice('h5.audio.output_error');
        }
      }
      if (msg.type === 'rt_output_error') {
        forceStopLocalRecording();
        localAudioEndPending = false;
        currentRecordingId = 0;
        rtFailed = true;
        refreshUiState();
        showBanner('error', 'h5.banner.rt.title', null, msg.error_code || 'RT_OUTPUT_ERROR', 'rt');
        updateMicButton();
      }
      if (msg.type === 'audio_state') {
        applyAudioState(msg);
      }
      if (msg.type === 'config') {
        if (msg.locale !== undefined) syncLocaleFromServer(msg.locale);
        status.mouse = msg.mouse || status.mouse;
        status.shortcuts = msg.shortcuts || status.shortcuts;
        if (msg.ime) status.ime = msg.ime;
        renderShortcuts();
        applyConfigToUI();
        applyImeToUI();
      }
      if (msg.type === 'error') {
        if (msg.audio_state) applyAudioState(msg.audio_state);
        setAudioInfoServerNotice(msg, 'h5.audio.error_generic');
      }
    };

    socket.onclose = () => {
      if (ws !== socket) return;
      authed = false;
      buttonHeld = false;
      currentRecordingId = 0;
      localAudioEndPending = false;
      connState = 'disconnected';
      resetMoveQueue();
      resetWheelQueue();
      stopRecording();
      audioState = { active: false, recording_id: 0, owner: false };
      micBtn.disabled = true;
      updateMicButton();
      refreshUiState();
      if (!stopReconnect) {
        scheduleReconnect();
      }
    };

    socket.onerror = (err) => {
      if (err && err.message) setAudioInfoNotice('h5.audio.connect_error_detail', { detail: err.message });
      else setAudioInfoNotice('h5.audio.connect_error_tls');
      try { socket.close(); } catch (e) { /* ignore */ }
    };
  }

  function scheduleReconnect() {
    clearTimeout(reconnectTimer);
    reconnectTimer = setTimeout(() => {
      reconnectDelay = Math.min(reconnectDelay * 2, 10000);
      connect();
    }, reconnectDelay);
  }

  function sendConfigGet() {
    send({ type: 'config_get' });
  }

  function send(payload) {
    if (ws && ws.readyState === WebSocket.OPEN && authed) ws.send(JSON.stringify(payload));
  }

  function isMicAvailable() {
    return window.isSecureContext && navigator.mediaDevices && navigator.mediaDevices.getUserMedia;
  }

  function canSendControl() {
    return !!(ws && ws.readyState === WebSocket.OPEN && authed);
  }

  function nowMs() {
    return (typeof performance !== 'undefined' && performance.now) ? performance.now() : Date.now();
  }

  function resetMoveQueue() {
    pendingMove = { dx: 0, dy: 0 };
    rafPending = false;
    lastMoveSentAt = 0;
    if (moveRetryTimer) { clearTimeout(moveRetryTimer); moveRetryTimer = null; }
  }

  function scheduleMoveFlush(delay) {
    if (moveRetryTimer) return;
    moveRetryTimer = setTimeout(() => {
      moveRetryTimer = null;
      if (rafPending) return;
      if (!pendingMove.dx && !pendingMove.dy) return;
      rafPending = true;
      requestAnimationFrame(flushMove);
    }, Math.max(0, delay));
  }

  function flushMove() {
    rafPending = false;
    if (!pendingMove.dx && !pendingMove.dy) return;
    if (!canSendControl()) {
      pendingMove = { dx: 0, dy: 0 };
      return;
    }
    const now = nowMs();
    const since = now - lastMoveSentAt;
    if (since < MOVE_MIN_INTERVAL_MS) {
      scheduleMoveFlush(MOVE_MIN_INTERVAL_MS - since);
      return;
    }
    if ((ws.bufferedAmount || 0) > WS_BUFFER_HIGH) {
      scheduleMoveFlush(QUEUE_RETRY_MS);
      return;
    }
    const payload = { type: 'mouse_move', dx: pendingMove.dx, dy: pendingMove.dy };
    pendingMove = { dx: 0, dy: 0 };
    try {
      ws.send(JSON.stringify(payload));
      lastMoveSentAt = now;
    } catch (err) {
      pendingMove.dx += payload.dx;
      pendingMove.dy += payload.dy;
      scheduleMoveFlush(QUEUE_RETRY_MS);
    }
  }

  function queueMove(dx, dy) {
    pendingMove.dx += dx;
    pendingMove.dy += dy;
    if (rafPending || moveRetryTimer) return;
    rafPending = true;
    requestAnimationFrame(flushMove);
  }

  function resetWheelQueue() {
    pendingWheel = 0;
    wheelRafPending = false;
    lastWheelSentAt = 0;
    if (wheelRetryTimer) { clearTimeout(wheelRetryTimer); wheelRetryTimer = null; }
  }

  function scheduleWheelFlush(delay) {
    if (wheelRetryTimer) return;
    wheelRetryTimer = setTimeout(() => {
      wheelRetryTimer = null;
      if (wheelRafPending) return;
      if (!pendingWheel) return;
      wheelRafPending = true;
      requestAnimationFrame(flushWheel);
    }, Math.max(0, delay));
  }

  function flushWheel() {
    wheelRafPending = false;
    if (!pendingWheel) return;
    if (!canSendControl()) {
      pendingWheel = 0;
      return;
    }
    const now = nowMs();
    const since = now - lastWheelSentAt;
    if (since < WHEEL_MIN_INTERVAL_MS) {
      scheduleWheelFlush(WHEEL_MIN_INTERVAL_MS - since);
      return;
    }
    if ((ws.bufferedAmount || 0) > WS_BUFFER_HIGH) {
      scheduleWheelFlush(QUEUE_RETRY_MS);
      return;
    }
    const delta = pendingWheel;
    pendingWheel = 0;
    try {
      ws.send(JSON.stringify({ type: 'wheel', delta }));
      lastWheelSentAt = now;
    } catch (err) {
      pendingWheel += delta;
      scheduleWheelFlush(QUEUE_RETRY_MS);
    }
  }

  function queueWheel(delta) {
    pendingWheel += delta;
    if (wheelRafPending || wheelRetryTimer) return;
    wheelRafPending = true;
    requestAnimationFrame(flushWheel);
  }

  function clamp(v, min, max) { return Math.max(min, Math.min(max, v)); }

  touchpad.addEventListener('touchstart', (e) => {
    stopInertia();
    const t = e.touches[0];
    lastTouch = { x: t.clientX, y: t.clientY };
    lastTouchTime = Date.now();
    touchVelocity = { x: 0, y: 0 };
    if (e.touches.length === 2) {
      send({ type: 'click', button: 'right' });
    }
  }, { passive: true });

  touchpad.addEventListener('touchmove', (e) => {
    if (!lastTouch) return;
    e.preventDefault();
    const t = e.touches[0];
    const now = Date.now();
    const dt = Math.max(now - lastTouchTime, 1);
    const dx = Math.round(t.clientX - lastTouch.x);
    const dy = Math.round(t.clientY - lastTouch.y);
    if (dx || dy) queueMove(dx, dy);
    touchVelocity.x = 0.6 * (dx / dt) + 0.4 * touchVelocity.x;
    touchVelocity.y = 0.6 * (dy / dt) + 0.4 * touchVelocity.y;
    lastTouch = { x: t.clientX, y: t.clientY };
    lastTouchTime = now;
  }, { passive: false });

  touchpad.addEventListener('touchend', (e) => {
    const shouldClick = lastTouch && e.changedTouches.length;
    const wasMove = Math.abs(touchVelocity.x) > 0.08 || Math.abs(touchVelocity.y) > 0.08;
    lastTouch = null;
    if (shouldClick && !wasMove) send({ type: 'click', button: 'left' });
    if (status.mouse.inertia !== false) startTouchInertia();
  });

  touchpad.addEventListener('touchcancel', () => {
    lastTouch = null;
    touchVelocity = { x: 0, y: 0 };
    stopInertia();
  });

  function startTouchInertia() {
    if (status.mouse.inertia === false) return;
    const vx = touchVelocity.x;
    const vy = touchVelocity.y;
    if (Math.abs(vx) < 0.02 && Math.abs(vy) < 0.02) return;
    stopInertia();
    inertiaTimer = setInterval(() => {
      touchVelocity.x *= 0.9;
      touchVelocity.y *= 0.9;
      const dx = Math.round(touchVelocity.x * 16);
      const dy = Math.round(touchVelocity.y * 16);
      if (Math.abs(touchVelocity.x) < 0.02 && Math.abs(touchVelocity.y) < 0.02) return stopInertia();
      if (dx || dy) queueMove(dx, dy);
    }, 16);
  }

  function stopInertia() {
    if (inertiaTimer) { clearInterval(inertiaTimer); inertiaTimer = null; }
  }

  wheelbar.addEventListener('touchstart', (e) => {
    stopWheelInertia();
    lastWheelY = e.touches[0].clientY;
    lastWheelTime = Date.now();
    wheelVelocity = 0;
  }, { passive: true });

  wheelbar.addEventListener('touchmove', (e) => {
    if (lastWheelY === null) return;
    e.preventDefault();
    const y = e.touches[0].clientY;
    const now = Date.now();
    const dt = Math.max(now - lastWheelTime, 1);
    const ratio = Number(status.mouse.wheel_ratio || 1.5);
    const delta = Math.round((lastWheelY - y) * ratio);
    if (delta) queueWheel(delta);
    wheelVelocity = 0.6 * ((lastWheelY - y) / dt) + 0.4 * wheelVelocity;
    lastWheelY = y;
    lastWheelTime = now;
    const rect = wheelbar.getBoundingClientRect();
    const pct = clamp(((y - rect.top) / rect.height) * 100, 15, 85);
    wheelThumb.style.top = `${pct}%`;
  }, { passive: false });

  wheelbar.addEventListener('touchend', () => {
    lastWheelY = null;
    startWheelInertia();
  });

  wheelbar.addEventListener('touchcancel', () => {
    lastWheelY = null;
    wheelVelocity = 0;
    stopWheelInertia();
  });

  function startWheelInertia() {
    if (status.mouse.inertia === false) return;
    let v = wheelVelocity;
    if (Math.abs(v) < 0.02) return;
    stopWheelInertia();
    wheelInertiaTimer = setInterval(() => {
      v *= 0.9;
      const delta = Math.round(v * 24);
      if (Math.abs(v) < 0.02) return stopWheelInertia();
      if (delta) queueWheel(delta);
    }, 16);
  }

  function stopWheelInertia() {
    if (wheelInertiaTimer) { clearInterval(wheelInertiaTimer); wheelInertiaTimer = null; }
  }

  function releaseStream(stream) {
    if (stream) stream.getTracks().forEach((t) => t.stop());
  }

  function startLevelMeter(stream) {
    try {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return;
      audioCtx = new Ctx();
      const source = audioCtx.createMediaStreamSource(stream);
      analyser = audioCtx.createAnalyser();
      analyser.fftSize = 256;
      source.connect(analyser);
      levelBuf = new Uint8Array(analyser.fftSize);
      lastDebugAt = 0;
      levelTimer = setInterval(() => {
        if (!analyser || !levelBuf) return;
        analyser.getByteTimeDomainData(levelBuf);
        let peak = 0;
        let sum = 0;
        for (let i = 0; i < levelBuf.length; i += 1) {
          const v = (levelBuf[i] - 128) / 128;
          if (Math.abs(v) > peak) peak = Math.abs(v);
          sum += v * v;
        }
        const rms = Math.sqrt(sum / levelBuf.length);
        const pct = clamp(Math.round(Math.max(peak, rms * 1.6) * 100), 0, 100);
        renderLevel(pct, pct > 80);
        const now = Date.now();
        if (now - lastDebugAt >= 800) {
          lastDebugAt = now;
          send({ type: 'debug', bytes: bytesReceived, peak: Math.round(peak * 1000) });
        }
      }, 80);
    } catch (err) {
      // 电平显示失败不影响正常录音推流
    }
  }

  function stopLevelMeter() {
    if (levelTimer) { clearInterval(levelTimer); levelTimer = null; }
    analyser = null;
    levelBuf = null;
    if (audioCtx) {
      try { audioCtx.close(); } catch (err) { /* ignore */ }
      audioCtx = null;
    }
    renderLevel(0, false);
  }

  function createAudioSession(recorder, stream) {
    let resolveStop;
    const stoppedPromise = new Promise((resolve) => { resolveStop = resolve; });
    return {
      recorder,
      stream,
      chain: Promise.resolve(),
      active: true,
      stopping: false,
      captureDone: false,
      pendingChunks: 0,
      pendingBytes: 0,
      abortSending: false,
      drainTimer: null,
      sendErrorKey: '',
      finalMessageKey: '',
      stoppedPromise,
      resolveStop,
    };
  }

  function clearSessionDrainTimer(session) {
    if (session && session.drainTimer) {
      clearTimeout(session.drainTimer);
      session.drainTimer = null;
    }
  }

  function waitForAudioSendSlot(session, timeoutMs) {
    return new Promise((resolve) => {
      const deadline = nowMs() + timeoutMs;
      const check = () => {
        session.drainTimer = null;
        if (!session.active || session.abortSending) return resolve(false);
        if (!ws || ws.readyState !== WebSocket.OPEN || !authed) return resolve(false);
        if (ws.bufferedAmount <= AUDIO_WS_BUFFER_HIGH) return resolve(true);
        if (nowMs() >= deadline) return resolve(false);
        session.drainTimer = setTimeout(check, 30);
      };
      check();
    });
  }

  function waitWithTimeout(promise, timeoutMs, timeoutValue) {
    return new Promise((resolve) => {
      let settled = false;
      const timer = setTimeout(() => {
        if (settled) return;
        settled = true;
        resolve(timeoutValue);
      }, timeoutMs);
      promise.then((value) => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        resolve(value);
      }, () => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        resolve(timeoutValue);
      });
    });
  }

  function enqueueAudioChunk(session, blob) {
    if (!session || !session.active || !blob || !blob.size) return;
    session.pendingChunks += 1;
    session.pendingBytes += blob.size;
    if (session.pendingBytes > AUDIO_PENDING_HIGH && !session.abortSending) {
      // 压缩流分片不能静默丢弃，否则服务端 demuxer 会损坏；超限时明确结束本次收音
      session.abortSending = true;
      session.pendingChunks = Math.max(0, session.pendingChunks - 1);
      session.pendingBytes = Math.max(0, session.pendingBytes - blob.size);
      session.sendErrorKey = 'h5.audio.network_congested';
      clearSessionDrainTimer(session);
      if (recording) {
        stopRecording(session.sendErrorKey);
      } else if (finalizingSession === session) {
        session.finalMessageKey = session.finalMessageKey || session.sendErrorKey;
      }
      return;
    }
    // 串行读取并发送：保证分片顺序，且只有 arrayBuffer 读取与 ws.send 都完成后才进入下一片
    session.chain = session.chain.then(async () => {
      try {
        if (!session.active || session.abortSending) return;
        const buf = await blob.arrayBuffer();
        if (!session.active || session.abortSending) return;
        const slotReady = await waitForAudioSendSlot(session, AUDIO_SEND_WAIT_TIMEOUT_MS);
        if (!slotReady) {
          if (session.active && !session.abortSending) {
            session.abortSending = true;
            session.sendErrorKey = 'h5.audio.send_interrupted';
            if (recording) {
              stopRecording(session.sendErrorKey);
            } else {
              session.finalMessageKey = session.finalMessageKey || session.sendErrorKey;
              setAudioInfoNotice(session.sendErrorKey);
            }
          }
          return;
        }
        if (ws && ws.readyState === WebSocket.OPEN && authed) {
          ws.send(buf);
          framesReceived += 1;
          bytesReceived += blob.size;
          updateAudioStats();
        }
      } catch (err) {
        if (session.active) {
          session.abortSending = true;
          session.sendErrorKey = 'h5.audio.send_failed';
          setAudioInfoNotice(session.sendErrorKey);
        }
      } finally {
        session.pendingChunks = Math.max(0, session.pendingChunks - 1);
        session.pendingBytes = Math.max(0, session.pendingBytes - blob.size);
      }
    });
  }

  async function startRecording() {
    if (recording || starting || finalizingSession || !isMicAvailable()) return;
    if (audioState.active && !audioState.owner) {
      setAudioInfoNotice('h5.audio.busy_other_device');
      updateMicButton();
      return;
    }
    starting = true;
    updateMicButton();
    let stream = null;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (err) {
      starting = false;
      permissionDenied = true;
      setMicPermissionState('denied');
      audioInfoNotice = null;
      showBanner('warn', 'h5.banner.permission.title', null, { key: 'h5.banner.permission.code' }, 'permission');
      micBtn.disabled = true;
      updateMicButton();
      refreshUiState();
      return;
    }
    starting = false;
    permissionDenied = false;
    hideBanner('permission');
    setMicPermissionState('granted');
    // 首次授权弹窗会打断按住手势（touchend/touchcancel 已触发）：
    // 此时手指已抬起或连接已断开，就不能进入录音状态，否则两端状态会错位。
    if (!buttonHeld || !authed || !ws || ws.readyState !== WebSocket.OPEN) {
      releaseStream(stream);
      if (authed) setAudioInfoNotice(imeMode === 'toggle' ? 'h5.audio.ready_toggle' : 'h5.audio.ready_hold');
      updateMicButton();
      refreshUiState();
      return;
    }
    micStream = stream;
    let recorder = null;
    try {
      const mime = MediaRecorder.isTypeSupported('audio/webm;codecs=opus') ? 'audio/webm;codecs=opus' : '';
      recorder = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
    } catch (err) {
      releaseStream(stream);
      micStream = null;
      setAudioInfoNotice('h5.audio.init_failed', { detail: (err && (err.message || err.name)) || 'Error' });
      updateMicButton();
      refreshUiState();
      return;
    }
    mediaRecorder = recorder;
    framesReceived = 0;
    bytesReceived = 0;
    currentRecordingId = 0;
    localAudioEndPending = false;
    const session = createAudioSession(recorder, stream);
    audioSession = session;
    recorder.ondataavailable = (e) => {
      if (e.data && e.data.size) enqueueAudioChunk(session, e.data);
    };
    recorder.onstop = () => {
      // onstop 在最后一次 dataavailable 之后触发，标志采集侧所有分片已入队
      session.captureDone = true;
      if (session.resolveStop) session.resolveStop();
    };
    recorder.onerror = () => {
      session.captureDone = true;
      if (session.resolveStop) session.resolveStop();
      if (recording) setAudioInfoNotice('h5.audio.recorder_error');
    };
    // 先真正启动录音器，再通知电脑端开始采集，避免出现“电脑端采集中但手机没录”的错位。
    try {
      recorder.start(250);
    } catch (err) {
      releaseStream(stream);
      micStream = null;
      mediaRecorder = null;
      audioSession = null;
      setAudioInfoNotice('h5.audio.start_failed', { detail: (err && (err.message || err.name)) || 'Error' });
      updateMicButton();
      refreshUiState();
      return;
    }
    recording = true;
    audioInfoNotice = null;
    startLevelMeter(stream);
    micBtn.classList.add('recording');
    updateMicButton();
    refreshUiState();
    send({ type: 'ime_voice_start', label: imeTagText(), mode: imeMode });
    send({ type: 'audio_start' });
  }

  function stopRecording(reasonKey) {
    if (!recording) {
      if (starting) updateMicButton();
      return;
    }
    const session = audioSession;
    const rid = currentRecordingId;
    recording = false;
    localAudioEndPending = true;
    currentRecordingId = 0;
    micBtn.classList.remove('recording');
    stopLevelMeter();
    if (!session) {
      releaseStream(mediaRecorder?.stream || micStream);
      micStream = null;
      mediaRecorder = null;
      send({ type: 'audio_end', recording_id: rid });
      send({ type: 'ime_voice_end', label: imeTagText() });
      updateAudioStats();
      updateMicButton();
      refreshUiState();
      return;
    }
    finalizingSession = session;
    session.stopping = true;
    if (reasonKey) session.finalMessageKey = reasonKey;
    updateMicButton();
    refreshUiState();
    const recorder = session.recorder;
    if (recorder && recorder.state !== 'inactive') {
      try {
        recorder.stop();
      } catch (err) {
        session.captureDone = true;
        if (session.resolveStop) session.resolveStop();
      }
    } else {
      session.captureDone = true;
      if (session.resolveStop) session.resolveStop();
    }
    // 兜底超时：避免异常环境下 onstop 不触发导致麦克风/热键无法收尾
    const stopTimeout = new Promise((resolve) => { setTimeout(resolve, 1500); });
    Promise.race([session.stoppedPromise, stopTimeout])
      .then(() => waitWithTimeout(
        session.chain, AUDIO_STOP_CHAIN_TIMEOUT_MS, '__chain_timeout__'
      ))
      .then((chainResult) => {
        const chainTimedOut = chainResult === '__chain_timeout__';
        if (chainTimedOut) {
          session.abortSending = true;
          clearSessionDrainTimer(session);
          session.sendErrorKey = session.sendErrorKey || 'h5.audio.network_ended';
        }
        // 所有分片按顺序发送完毕后，才发送音频结束与热键结束标记
        const wasActive = session.active;
        releaseStream(session.stream);
        if (micStream === session.stream) micStream = null;
        if (audioSession === session) audioSession = null;
        if (mediaRecorder === recorder) mediaRecorder = null;
        if (wasActive && authed && ws && ws.readyState === WebSocket.OPEN) {
          send({ type: 'audio_end', recording_id: rid });
          send({ type: 'ime_voice_end', label: imeTagText() });
        } else if (!wasActive || !authed || !ws || ws.readyState !== WebSocket.OPEN) {
          localAudioEndPending = false;
        }
        session.active = false;
        clearSessionDrainTimer(session);
        const noticeKey = session.sendErrorKey || session.finalMessageKey;
        if (finalizingSession === session) {
          finalizingSession = null;
          updateMicButton();
        }
        updateAudioStats();
        if (noticeKey) setAudioInfoNotice(noticeKey);
      })
      .catch(() => {
        releaseStream(session.stream);
        if (micStream === session.stream) micStream = null;
        if (audioSession === session) audioSession = null;
        if (mediaRecorder === recorder) mediaRecorder = null;
        session.active = false;
        session.abortSending = true;
        clearSessionDrainTimer(session);
        if (finalizingSession === session) {
          finalizingSession = null;
          updateMicButton();
        }
        refreshUiState();
        localAudioEndPending = false;
        if (authed && ws && ws.readyState === WebSocket.OPEN) {
          send({ type: 'audio_end', recording_id: rid });
          send({ type: 'ime_voice_end', label: imeTagText() });
        }
      });
    updateAudioStats();
    updateMicButton();
    refreshUiState();
  }

  micBtn.addEventListener('touchstart', (e) => {
    e.preventDefault();
    if (imeInfo().mode === 'toggle') {
      // 单击切换模式：点一下开始，再点一下结束
      if (recording) { buttonHeld = false; stopRecording(); }
      else { buttonHeld = true; startRecording(); }
      return;
    }
    buttonHeld = true;
    startRecording();
  });
  micBtn.addEventListener('touchend', (e) => {
    e.preventDefault();
    if (imeInfo().mode === 'toggle') return;
    buttonHeld = false;
    stopRecording();
  });
  micBtn.addEventListener('touchcancel', () => {
    if (imeInfo().mode === 'toggle') return;
    buttonHeld = false;
    stopRecording();
  });

  function openDrawer() { app.classList.add('drawer-open'); }
  function closeDrawerPanel() { app.classList.remove('drawer-open'); }
  settingsBtn.addEventListener('click', () => { openDrawer(); fetchStatus(); });
  if (closeDrawer) closeDrawer.addEventListener('click', closeDrawerPanel);
  settingsMask.addEventListener('click', closeDrawerPanel);

  sensRange.addEventListener('input', () => {
    sensValue.textContent = `${Number(sensRange.value).toFixed(1)}×`;
  });
  sensRange.addEventListener('change', () => {
    const value = Number(sensRange.value);
    status.mouse = { ...(status.mouse || {}), sensitivity: value };
    send({ type: 'config_set', mouse: { sensitivity: value } });
  });
  wheelRange.addEventListener('input', () => {
    wheelValue.textContent = `${Number(wheelRange.value).toFixed(1)}×`;
  });
  wheelRange.addEventListener('change', () => {
    const value = Number(wheelRange.value);
    status.mouse = { ...(status.mouse || {}), wheel_ratio: value };
    send({ type: 'config_set', mouse: { wheel_ratio: value } });
  });
  drawerMicSwitch.addEventListener('click', () => {
    const next = !drawerMicSwitch.classList.contains('on');
    drawerMicSwitch.classList.toggle('on', next);
    drawerMicSwitch.setAttribute('aria-pressed', String(next));
    send({ type: 'config_set', audio: { auto_switch_input: next } });
  });
  if (langBtn) langBtn.addEventListener('click', switchLanguage);

  reconnectBtn.addEventListener('click', () => {
    if (recording) {
      buttonHeld = false;
      stopRecording();
    }
    stopReconnect = true;
    clearTimeout(reconnectTimer);
    const oldSocket = ws;
    ws = null;
    if (oldSocket) {
      oldSocket.onopen = null;
      oldSocket.onmessage = null;
      oldSocket.onclose = null;
      oldSocket.onerror = null;
      try { oldSocket.close(); } catch (err) { /* ignore */ }
    }
    authed = false;
    permissionDenied = false;
    rtFailed = false;
    audioInfoNotice = null;
    setMicPermissionState('checking');
    hideBanner('permission');
    hideBanner('rt');
    currentRecordingId = 0;
    localAudioEndPending = false;
    audioState = { active: false, recording_id: 0, owner: false };
    resetMoveQueue();
    resetWheelQueue();
    micBtn.disabled = true;
    updateMicButton();
    refreshUiState();
    closeDrawerPanel();
    connect();
  });

  document.addEventListener('visibilitychange', () => {
    if (document.hidden && recording) {
      buttonHeld = false;
      stopRecording();
    }
  });

  buildLevelSegments();
  initTheme();
  applyLocale();

  // 定期刷新状态，让电脑端看板热修改语音热键后手机端标签和按钮文案能及时同步
  setInterval(() => { if (!document.hidden) fetchStatus(); }, 5000);

  fetchStatus().then(connect);
})();
