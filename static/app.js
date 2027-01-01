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
  const imeTag = document.getElementById('ime-tag');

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
    if (themeBtn) {
      const tip = next === 'light' ? '切换到夜间模式' : '切换到日间模式';
      themeBtn.setAttribute('aria-label', tip);
      themeBtn.setAttribute('title', tip);
    }
  }

  function initTheme() {
    let saved = null;
    try { saved = localStorage.getItem('vobe-theme'); } catch (err) { /* ignore */ }
    applyTheme(saved || (window.matchMedia && matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark'));
    themeBtn.addEventListener('click', () => {
      applyTheme(document.documentElement.dataset.theme === 'light' ? 'dark' : 'light');
    });
  }

  function showBanner(level, title, code, source) {
    if (!banner) return;
    bannerSource = source || '';
    banner.classList.remove('hidden', 'warn', 'error');
    banner.classList.add(level === 'error' ? 'error' : 'warn');
    bannerTitle.textContent = title;
    bannerCode.textContent = code || '';
    bannerIcon.setAttribute('href', level === 'error' ? '#i-circle-alert' : '#i-triangle-alert');
  }

  function hideBanner(source) {
    if (!banner) return;
    if (source && bannerSource !== source) return;
    banner.classList.add('hidden');
    banner.classList.remove('warn', 'error');
    bannerSource = '';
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
    if (!micSupported()) { setStatus('error', '权限受限'); return; }
    if (permissionDenied) { setStatus('error', '权限受限'); return; }
    if (rtFailed) { setStatus('error', '输出异常'); return; }
    if (recording) { setStatus('accent', `录音中 · ${framesReceived} 片`); return; }
    if (connState === 'authfail') { setStatus('error', '鉴权失败'); return; }
    if (connState === 'disconnected') { setStatus('error', '已断开，正在重连...'); return; }
    if (finalizingSession) { setStatus('warn', '正在收尾…'); return; }
    if (connState !== 'connected') { setStatus('idle', '连接中...'); return; }
    setStatus('ok', '已连接 · 待机');
  }

  function refreshUiState() {
    refreshTopStatus();
    if (audioStats) {
      let mode = '待机';
      if (!micSupported() || permissionDenied) mode = '不可用';
      else if (rtFailed) mode = '链路异常';
      else if (recording) mode = imeMode === 'toggle' ? '单击切换' : '按住说话';
      else if (finalizingSession) mode = '收尾中';
      else if (connState !== 'connected') mode = '未连接';
      audioStats.textContent = mode;
    }
    if (imeTag) {
      const info = imeInfo();
      let text;
      if (!micSupported()) text = '请用系统浏览器打开 HTTPS 地址';
      else if (permissionDenied) text = '请到系统浏览器设置中允许录音';
      else if (rtFailed) text = '请检查虚拟声卡与输入法麦克风';
      else if (recording) text = info.enabled ? `语音热键：${prettyHotkey(info.hotkey)} 已按下` : '语音热键：未启用';
      else if (finalizingSession) text = '热键释放中，请勿重复按下';
      else if (info.enabled) text = `语音热键：${prettyHotkey(info.hotkey)} · ${info.mode === 'toggle' ? '单击' : '按住'}`;
      else text = '语音热键：未启用';
      imeTag.textContent = text;
    }
    if (touchpad) touchpad.classList.toggle('disabled', !!permissionDenied);
    if (micBtn) micBtn.classList.toggle('recording', !!recording);
    if (audioInfo) {
      if (permissionDenied) audioInfo.textContent = '麦克风权限未开启';
      else if (rtFailed) audioInfo.textContent = '上行正常 · 输出失败';
      else if (finalizingSession) audioInfo.textContent = '等待尾音播放完成';
      else if (!micSupported()) audioInfo.textContent = '当前环境无法录音';
    }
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

  function renderShortcuts() {
    const items = status.shortcuts || [];
    const signature = JSON.stringify(items);
    if (signature === shortcutsSignature) return;
    shortcutsSignature = signature;
    keyGrid.innerHTML = '';
    items.forEach((item) => {
      const btn = document.createElement('button');
      btn.className = 'keycap';
      const label = document.createElement('span');
      label.textContent = item.label;
      const code = document.createElement('small');
      code.textContent = item.code;
      btn.append(label, code);
      btn.addEventListener('click', () => {
        if (navigator.vibrate) navigator.vibrate(15);
        send({ type: 'key', code: item.code, label: item.label });
      });
      keyGrid.appendChild(btn);
    });
  }

  function updateAudioStats() {
    audioInfo.textContent = `WebM/Opus · 已传 ${framesReceived} 分片`;
    refreshUiState();
  }

  function detectMicPermission() {
    if (!window.isSecureContext) {
      micPermission.textContent = '非安全上下文';
      micBtn.classList.add('error');
      micLabel.textContent = '请用系统浏览器打开 HTTPS 地址';
      showBanner('warn', '当前为非安全上下文，浏览器可能禁止录音', 'HTTPS / 本地安全上下文', 'secure');
      refreshUiState();
      return;
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      micPermission.textContent = '不支持';
      micBtn.classList.add('error');
      micLabel.textContent = '当前浏览器不支持录音';
      showBanner('warn', '当前浏览器不支持录音接口', 'getUserMedia unavailable', 'support');
      refreshUiState();
      return;
    }
    if (micPermission.textContent !== '已授权' && micPermission.textContent !== '未授权') micPermission.textContent = '可用';
    micBtn.classList.remove('error');
    hideBanner('secure');
    hideBanner('support');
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
    return String(code || '').split('+').map((p) => p.trim()).filter(Boolean).map((p) => {
      const low = p.toLowerCase();
      if (low.startsWith('right+')) {
        const base = low.split('+')[1];
        return '右' + (names[base] || base.toUpperCase());
      }
      if (names[low]) return names[low];
      if (low.length === 1) return low.toUpperCase();
      if (/^f\d+$/.test(low)) return low.toUpperCase();
      return low.charAt(0).toUpperCase() + low.slice(1);
    }).join('+');
  }

  function imeInfo() {
    const ime = status.ime || {};
    const trigger = String(ime.voice_trigger || 'off').toLowerCase();
    const mode = String(ime.voice_mode || 'hold').toLowerCase() === 'toggle' ? 'toggle' : 'hold';
    let hotkey = String(ime.voice_hotkey || '').trim();
    if (trigger === 'wechat' && !hotkey) hotkey = 'ctrl+win';
    const triggerNames = { off: '未启用', none: '未启用', wechat: '微信输入法', doubao: '豆包输入法', custom: '自定义' };
    const enabled = trigger !== 'off' && trigger !== 'none' && trigger !== '' && !!hotkey;
    return { trigger, mode, hotkey, enabled, triggerName: triggerNames[trigger] || trigger };
  }

  function idleLabel() { return imeInfo().mode === 'toggle' ? '单击说话' : '按住说话'; }
  function activeLabel() { return imeInfo().mode === 'toggle' ? '单击结束' : '松开结束'; }

  function imeTagText() {
    const info = imeInfo();
    if (!info.enabled) return '语音热键：未启用';
    const modeText = info.mode === 'toggle' ? '单击切换' : '按住说话';
    return `语音热键：${info.triggerName} · ${prettyHotkey(info.hotkey)}（${modeText}）`;
  }

  function applyImeToUI() {
    imeMode = imeInfo().mode;
    updateMicButton();
    refreshUiState();
  }

  function updateMicButton() {
    if (!window.isSecureContext) {
      micBtn.disabled = true;
      if (!recording) micLabel.textContent = '请用系统浏览器打开 HTTPS 地址';
      return;
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      micBtn.disabled = true;
      if (!recording) micLabel.textContent = '当前浏览器不支持录音';
      return;
    }
    if (permissionDenied) {
      micBtn.disabled = true;
      micLabel.textContent = '权限受限';
      return;
    }
    if (rtFailed) {
      micBtn.disabled = true;
      micLabel.textContent = '录音不可用';
      return;
    }
    if (finalizingSession) {
      // 等待最后一帧 dataavailable → arrayBuffer → ws.send 完成后再发结束标记
      micBtn.disabled = true;
      micLabel.textContent = '正在收尾…';
      return;
    }
    if (!authed) {
      micBtn.disabled = true;
      if (!recording) micLabel.textContent = '连接后按住说话';
      return;
    }
    if (audioState.active && !audioState.owner) {
      micBtn.disabled = true;
      micLabel.textContent = '另一设备语音占用中';
      return;
    }
    micBtn.disabled = false;
    if (!starting) micLabel.textContent = recording ? activeLabel() : idleLabel();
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
        audioInfo.textContent = '另一台设备正在语音输入';
      }
      updateMicButton();
      return;
    }
    if (!audioState.active) {
      localAudioEndPending = false;
      // 仅在已确认录音编号时停止本地采集，避免快速重录时旧 audio_ended 误停新一轮
      if (recording && currentRecordingId) {
        forceStopLocalRecording();
        audioInfo.textContent = '电脑端已结束本次语音采集';
      }
      updateMicButton();
      return;
    }
    // 服务端确认当前连接持有进行中的录音
    if (recording) {
      if (audioState.recording_id && currentRecordingId && audioState.recording_id !== currentRecordingId) {
        forceStopLocalRecording();
        audioInfo.textContent = '录音会话已更新，请重新开始';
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

  function applyStatusToUI(st) {
    if (!st) return;
    drawerClients.textContent = String(st.connected || 0);
    const sw = st.default_input || {};
    const micOn = Boolean(sw.enabled);
    drawerMicSwitch.classList.toggle('on', micOn);
    drawerMicSwitch.setAttribute('aria-pressed', String(micOn));
    const rt = (st.audio || {}).rt_output || {};
    if (rt.running) drawerRtOutput.textContent = '输出中';
    else if (rt.error) drawerRtOutput.textContent = '输出异常';
    else if (rt.enabled === false) drawerRtOutput.textContent = '未启用';
    else drawerRtOutput.textContent = '待机';
    const rtDetail = rt.error
      ? `${rt.error_code ? '[' + rt.error_code + '] ' : ''}${rt.error}`
      : (rt.state ? `状态=${rt.state} 缓冲≈${Number(rt.queued_ms || 0)}ms` : '');
    drawerRtOutput.title = [rtDetail, rt.device || ''].filter(Boolean).join(' · ');
    if (rt.error) {
      rtFailed = true;
      const queued = Number(rt.queued_ms || 0);
      const rtCode = `${rt.error_code || 'RT_OUTPUT_ERROR'}${queued > 0 ? ` · 缓冲水位 ${(queued / 1000).toFixed(1)}s` : ''}`;
      showBanner('error', '实时输出失败，音频未送入虚拟声卡。', rtCode, 'rt');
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
          audioInfo.textContent = uplinkActive ? '录音会话已更新，请重新开始' : '电脑端已结束本次语音采集';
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
      serverAddr.textContent = location.host;
      platformEl.textContent = status.platform_display || status.platform || 'unknown';
      if (document.activeElement !== pairInput && status.pair_code) pairInput.value = status.pair_code;
      document.title = status.title || 'VOBE';
      renderShortcuts();
      detectMicPermission();
      applyStatusToUI(status);
    } catch (err) {
      audioInfo.textContent = '状态获取失败';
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
          audioInfo.textContent = '配对已失效，请重新扫描电脑端二维码';
          showBanner('warn', '配对已失效，请重新扫描电脑端二维码', 'AUTH_FAILED', 'auth');
          openDrawer();
        }
      }
      if (msg.type === 'audio_started') {
        if (recording && msg.recording_id) currentRecordingId = Number(msg.recording_id);
        const rt = msg.rt_output || {};
        if (rt.error) {
          rtFailed = true;
          showBanner('error', '实时输出失败，音频未送入虚拟声卡。', msg.rt_output.error_code || 'RT_OUTPUT_ERROR', 'rt');
        }
        updateMicButton();
        refreshUiState();
      }
      if (msg.type === 'audio_ended') {
        if (msg.reason !== 'rt_error') {
          if (msg.output_result === 'timeout') {
            audioInfo.textContent = '实时输出收尾超时，尾音可能未完整播放';
          } else if (msg.output_result === 'error') {
            audioInfo.textContent = '实时输出异常，部分语音可能未播放';
          }
        }
        applyAudioState(msg.audio_state || { active: false, recording_id: 0, owner: false });
      }
      if (msg.type === 'rt_output_error') {
        const text = msg.message || '实时输出异常，已结束本次语音输入';
        forceStopLocalRecording();
        localAudioEndPending = false;
        currentRecordingId = 0;
        rtFailed = true;
        refreshUiState();
        audioInfo.textContent = '上行正常 · 输出失败';
        showBanner('error', '实时输出失败，音频未送入虚拟声卡。', msg.error_code || 'RT_OUTPUT_ERROR', 'rt');
        updateMicButton();
      }
      if (msg.type === 'audio_state') {
        applyAudioState(msg);
      }
      if (msg.type === 'config') {
        status.mouse = msg.mouse || status.mouse;
        status.shortcuts = msg.shortcuts || status.shortcuts;
        if (msg.ime) status.ime = msg.ime;
        renderShortcuts();
        applyConfigToUI();
        applyImeToUI();
      }
      if (msg.type === 'error') {
        audioInfo.textContent = msg.message || '错误';
        if (msg.audio_state) applyAudioState(msg.audio_state);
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
      audioInfo.textContent = '连接异常：' + (err && err.message ? err.message : 'TLS 或 WS 握手失败');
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
      sendError: '',
      finalMessage: '',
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
      session.sendError = '网络拥塞，已结束本次语音输入';
      clearSessionDrainTimer(session);
      if (recording) {
        stopRecording(session.sendError);
      } else if (finalizingSession === session) {
        session.finalMessage = session.finalMessage || session.sendError;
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
            session.sendError = '网络异常，音频分片发送中断';
            if (recording) {
              stopRecording(session.sendError);
            } else {
              audioInfo.textContent = session.sendError;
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
          session.sendError = '音频分片发送失败';
          audioInfo.textContent = session.sendError;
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
      audioInfo.textContent = '另一台设备正在语音输入，请稍后再试';
      updateMicButton();
      return;
    }
    starting = true;
    micLabel.textContent = '请求麦克风...';
    let stream = null;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (err) {
      starting = false;
      permissionDenied = true;
      micPermission.textContent = '未授权';
      audioInfo.textContent = '麦克风权限未开启';
      showBanner('warn', '麦克风权限未开启，无法采集语音。', '在浏览器站点设置中允许录音后重连', 'permission');
      micLabel.textContent = '权限受限';
      micBtn.disabled = true;
      refreshUiState();
      return;
    }
    starting = false;
    permissionDenied = false;
    hideBanner('permission');
    micPermission.textContent = '已授权';
    // 首次授权弹窗会打断按住手势（touchend/touchcancel 已触发）：
    // 此时手指已抬起或连接已断开，就不能进入录音状态，否则两端状态会错位。
    if (!buttonHeld || !authed || !ws || ws.readyState !== WebSocket.OPEN) {
      releaseStream(stream);
      micLabel.textContent = idleLabel();
      if (authed) audioInfo.textContent = `麦克风已就绪，请${imeMode === 'toggle' ? '单击' : '按住'}说话`;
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
      audioInfo.textContent = '录音初始化失败：' + (err.message || err.name);
      micLabel.textContent = idleLabel();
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
      if (recording) audioInfo.textContent = '录音器异常，正在结束本次收音';
    };
    // 先真正启动录音器，再通知电脑端开始采集，避免出现“电脑端采集中但手机没录”的错位。
    try {
      recorder.start(250);
    } catch (err) {
      releaseStream(stream);
      micStream = null;
      mediaRecorder = null;
      audioSession = null;
      audioInfo.textContent = '录音启动失败：' + (err.message || err.name);
      updateMicButton();
      return;
    }
    recording = true;
    startLevelMeter(stream);
    micBtn.classList.add('recording');
    updateMicButton();
    refreshUiState();
    send({ type: 'ime_voice_start', label: imeTagText(), mode: imeMode });
    send({ type: 'audio_start' });
  }

  function stopRecording(reasonMessage) {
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
    if (reasonMessage) session.finalMessage = reasonMessage;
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
          session.sendError = session.sendError || '网络异常，已结束本次语音输入';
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
        const notice = session.sendError || session.finalMessage;
        if (finalizingSession === session) {
          finalizingSession = null;
          updateMicButton();
        }
        updateAudioStats();
        if (notice) audioInfo.textContent = notice;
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
    micPermission.textContent = '检测中';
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

  // 定期刷新状态，让电脑端看板热修改语音热键后手机端标签和按钮文案能及时同步
  setInterval(() => { if (!document.hidden) fetchStatus(); }, 5000);

  fetchStatus().then(connect);
})();
