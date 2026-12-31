(() => {
  const statusDot = document.getElementById('status-dot');
  const statusText = document.getElementById('status-text');
  const platformEl = document.getElementById('platform');
  const serverAddr = document.getElementById('server-addr');
  const pairLabel = document.getElementById('pair-code-label');
  const micBtn = document.getElementById('mic-btn');
  const audioInfo = document.getElementById('audio-info');
  const audioStats = document.getElementById('audio-stats');
  const touchpad = document.getElementById('touchpad');
  const wheelbar = document.getElementById('wheelbar');
  const keyGrid = document.getElementById('key-grid');
  const qrImg = document.getElementById('qr-img');

  let ws = null;
  let authed = false;
  let reconnectTimer = null;
  let reconnectDelay = 1000;
  let status = { pair_code: '', title: 'VOBE', shortcuts: [], mouse: {} };
  let mediaRecorder = null;
  let recording = false;

  let lastTouch = null;
  let lastTouchTime = 0;
  let touchVelocity = { x: 0, y: 0 };
  let inertiaTimer = null;

  let lastWheelY = null;
  let lastWheelTime = 0;
  let wheelVelocity = 0;
  let wheelInertiaTimer = null;

  function setStatus(state, text) {
    statusDot.className = `dot ${state}`;
    statusText.textContent = text;
  }

  function wsUrl() {
    const proto = location.protocol === 'https:' ? 'wss' : 'ws';
    return `${proto}://${location.host}/ws`;
  }

  function renderShortcuts() {
    keyGrid.innerHTML = '';
    (status.shortcuts || []).forEach((item) => {
      const btn = document.createElement('button');
      btn.className = 'key-btn';
      btn.textContent = item.label;
      btn.dataset.code = item.code;
      btn.addEventListener('click', () => send({ type: 'key', code: item.code }));
      keyGrid.appendChild(btn);
    });
  }

  function renderAudioStats(stats) {
    if (!stats || !stats.active) {
      audioStats.textContent = '';
      return;
    }
    const kb = (stats.bytes / 1024).toFixed(1);
    audioStats.textContent = `已上传 ${stats.frames} 帧 · ${kb} KB`;
  }

  async function fetchStatus() {
    try {
      const res = await fetch('/api/status');
      status = await res.json();
      platformEl.textContent = `平台: ${status.platform || 'unknown'}`;
      serverAddr.textContent = location.host;
      pairLabel.textContent = `配对码: ${status.pair_code || ''}`;
      document.title = status.title || 'VOBE';
      qrImg.src = '/api/qrcode';
      renderShortcuts();
      renderAudioStats(status.audio && status.audio.stats);
    } catch (err) {
      audioInfo.textContent = '状态获取失败';
    }
  }

  function connect() {
    setStatus('waiting', '连接中');
    ws = new WebSocket(wsUrl());

    ws.onopen = () => {
      reconnectDelay = 1000;
      ws.send(JSON.stringify({ type: 'auth', code: status.pair_code || '000000' }));
    };

    ws.onmessage = (event) => {
      let msg;
      try { msg = JSON.parse(event.data); } catch { return; }
      if (msg.type === 'auth_result') {
        authed = msg.ok;
        if (authed) {
          setStatus('online', '已连接');
          micBtn.disabled = false;
        } else {
          setStatus('offline', '配对失败');
        }
      }
      if (msg.type === 'config') {
        status.mouse = msg.mouse || status.mouse;
        status.shortcuts = msg.shortcuts || status.shortcuts;
        renderShortcuts();
      }
      if (msg.type === 'error') {
        audioInfo.textContent = msg.message || '错误';
      }
    };

    ws.onclose = () => {
      authed = false;
      micBtn.disabled = true;
      stopRecording();
      setStatus('offline', '已断开');
      scheduleReconnect();
    };

    ws.onerror = () => ws.close();
  }

  function scheduleReconnect() {
    clearTimeout(reconnectTimer);
    reconnectTimer = setTimeout(() => {
      reconnectDelay = Math.min(reconnectDelay * 2, 10000);
      connect();
    }, reconnectDelay);
  }

  function send(payload) {
    if (ws && ws.readyState === WebSocket.OPEN && authed) {
      ws.send(JSON.stringify(payload));
    }
  }

  function clamp(v, min, max) { return Math.max(min, Math.min(max, v)); }

  touchpad.addEventListener('touchstart', (e) => {
    stopInertia();
    const t = e.touches[0];
    lastTouch = { x: t.clientX, y: t.clientY };
    lastTouchTime = Date.now();
    touchVelocity = { x: 0, y: 0 };
  }, { passive: true });

  touchpad.addEventListener('touchmove', (e) => {
    if (!lastTouch) return;
    const t = e.touches[0];
    const now = Date.now();
    const dt = Math.max(now - lastTouchTime, 1);
    const dx = Math.round(t.clientX - lastTouch.x);
    const dy = Math.round(t.clientY - lastTouch.y);
    if (dx || dy) send({ type: 'mouse_move', dx, dy });
    touchVelocity.x = 0.6 * (dx / dt) + 0.4 * touchVelocity.x;
    touchVelocity.y = 0.6 * (dy / dt) + 0.4 * touchVelocity.y;
    lastTouch = { x: t.clientX, y: t.clientY };
    lastTouchTime = now;
  }, { passive: true });

  touchpad.addEventListener('touchend', (e) => {
    const shouldClick = lastTouch && e.changedTouches.length;
    lastTouch = null;
    if (shouldClick) send({ type: 'click', button: 'left' });
    if (status.mouse.inertia !== false) startTouchInertia();
  });

  function startTouchInertia() {
    if (!status.mouse.inertia) return;
    const vx = touchVelocity.x;
    const vy = touchVelocity.y;
    if (Math.abs(vx) < 0.02 && Math.abs(vy) < 0.02) return;
    stopInertia();
    inertiaTimer = setInterval(() => {
      vx *= 0.9;
      vy *= 0.9;
      const dx = Math.round(vx * 16);
      const dy = Math.round(vy * 16);
      if (Math.abs(vx) < 0.02 && Math.abs(vy) < 0.02) { stopInertia(); return; }
      if (dx || dy) send({ type: 'mouse_move', dx, dy });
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
    const y = e.touches[0].clientY;
    const now = Date.now();
    const dt = Math.max(now - lastWheelTime, 1);
    const ratio = Number(status.mouse.wheel_ratio || 1.5);
    const delta = Math.round((lastWheelY - y) * ratio);
    if (delta) send({ type: 'wheel', delta });
    wheelVelocity = 0.6 * ((lastWheelY - y) / dt) + 0.4 * wheelVelocity;
    lastWheelY = y;
    lastWheelTime = now;
  }, { passive: true });

  wheelbar.addEventListener('touchend', () => {
    lastWheelY = null;
    startWheelInertia();
  });

  function startWheelInertia() {
    if (!status.mouse.inertia) return;
    let v = wheelVelocity;
    if (Math.abs(v) < 0.02) return;
    stopWheelInertia();
    wheelInertiaTimer = setInterval(() => {
      v *= 0.9;
      const delta = Math.round(v * 24);
      if (Math.abs(v) < 0.02) { stopWheelInertia(); return; }
      if (delta) send({ type: 'wheel', delta });
    }, 16);
  }

  function stopWheelInertia() {
    if (wheelInertiaTimer) { clearInterval(wheelInertiaTimer); wheelInertiaTimer = null; }
  }

  async function startRecording() {
    if (recording) return;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mime = MediaRecorder.isTypeSupported('audio/webm;codecs=opus') ? 'audio/webm;codecs=opus' : '';
      mediaRecorder = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
      mediaRecorder.ondataavailable = (e) => {
        if (e.data && e.data.size && ws && ws.readyState === WebSocket.OPEN) {
          e.data.arrayBuffer().then((buf) => ws.send(buf));
        }
      };
      send({ type: 'ime_voice_start' });
      send({ type: 'audio_start' });
      mediaRecorder.start(250);
      recording = true;
      micBtn.classList.add('recording');
      micBtn.textContent = '正在说话…';
      audioInfo.textContent = '录音中，松开停止';
    } catch (err) {
      audioInfo.textContent = '麦克风不可用：' + (err.message || err.name);
    }
  }

  function stopRecording() {
    if (!recording) return;
    recording = false;
    micBtn.classList.remove('recording');
    micBtn.textContent = '连接后按住说话';
    if (mediaRecorder && mediaRecorder.state !== 'inactive') mediaRecorder.stop();
    mediaRecorder?.stream?.getTracks().forEach((t) => t.stop());
    send({ type: 'audio_end' });
    send({ type: 'ime_voice_end' });
    audioInfo.textContent = '音频已停止上传';
    renderAudioStats(null);
  }

  micBtn.addEventListener('touchstart', (e) => {
    e.preventDefault();
    startRecording();
  });
  micBtn.addEventListener('touchend', (e) => {
    e.preventDefault();
    stopRecording();
  });

  fetchStatus().then(connect);
})();
