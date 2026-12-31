(() => {
  const statusDot = document.getElementById('status-dot');
  const statusText = document.getElementById('status-text');
  const platformEl = document.getElementById('platform');
  const serverAddr = document.getElementById('server-addr');
  const pairLabel = document.getElementById('pair-code-label');
  const micBtn = document.getElementById('mic-btn');
  const audioInfo = document.getElementById('audio-info');
  const touchpad = document.getElementById('touchpad');
  const wheelbar = document.getElementById('wheelbar');

  let ws = null;
  let authed = false;
  let reconnectTimer = null;
  let reconnectDelay = 1000;
  let status = { pair_code: '', title: 'VOBE' };
  let mediaRecorder = null;
  let recording = false;
  let lastTouch = null;
  let lastWheelY = null;

  function setStatus(state, text) {
    statusDot.className = `dot ${state}`;
    statusText.textContent = text;
  }

  function wsUrl() {
    const proto = location.protocol === 'https:' ? 'wss' : 'ws';
    return `${proto}://${location.host}/ws`;
  }

  async function fetchStatus() {
    try {
      const res = await fetch('/api/status');
      status = await res.json();
      platformEl.textContent = `平台: ${status.platform || 'unknown'}`;
      serverAddr.textContent = location.host;
      pairLabel.textContent = `配对码: ${status.pair_code || ''}`;
      document.title = status.title || 'VOBE';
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

  function sendKey(code) { send({ type: 'key', code }); }
  document.querySelectorAll('.key-btn').forEach((btn) => {
    btn.addEventListener('click', () => sendKey(btn.dataset.code));
  });

  touchpad.addEventListener('touchstart', (e) => {
    const t = e.touches[0];
    lastTouch = { x: t.clientX, y: t.clientY };
  }, { passive: true });

  touchpad.addEventListener('touchmove', (e) => {
    if (!lastTouch) return;
    const t = e.touches[0];
    const dx = Math.round(t.clientX - lastTouch.x);
    const dy = Math.round(t.clientY - lastTouch.y);
    if (dx || dy) send({ type: 'mouse_move', dx, dy });
    lastTouch = { x: t.clientX, y: t.clientY };
  }, { passive: true });

  touchpad.addEventListener('touchend', (e) => {
    const moved = lastTouch;
    lastTouch = null;
    if (moved && e.changedTouches.length) send({ type: 'click', button: 'left' });
  });

  wheelbar.addEventListener('touchstart', (e) => {
    lastWheelY = e.touches[0].clientY;
  }, { passive: true });

  wheelbar.addEventListener('touchmove', (e) => {
    if (lastWheelY === null) return;
    const y = e.touches[0].clientY;
    const delta = Math.round((lastWheelY - y) * 1.5);
    if (delta) send({ type: 'wheel', delta });
    lastWheelY = y;
  }, { passive: true });

  wheelbar.addEventListener('touchend', () => { lastWheelY = null; });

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
