(() => {
  const qrImg = document.getElementById('qr-img');
  const serverUrl = document.getElementById('server-url');
  const pairCode = document.getElementById('pair-code');
  const platformPill = document.getElementById('platform-pill');
  const connState = document.getElementById('conn-state');
  const connSub = document.getElementById('conn-sub');
  const audioState = document.getElementById('audio-state');
  const audioSub = document.getElementById('audio-sub');
  const lastInstruction = document.getElementById('last-instruction');
  const instructionTime = document.getElementById('instruction-time');
  const sensitivity = document.getElementById('sensitivity');
  const voiceMode = document.getElementById('voice-mode');
  const saveEnabled = document.getElementById('save-enabled');
  const nicSelect = document.getElementById('nic-select');
  const nicOption = document.getElementById('nic-option');
  const copyUrl = document.getElementById('copy-url');
  const logToggle = document.getElementById('log-toggle');
  const logBody = document.getElementById('log-body');

  function setDot(el, cls, text) {
    el.innerHTML = `<span class="dot ${cls}"></span> ${text}`;
  }

  async function refresh() {
    try {
      const res = await fetch('/api/status');
      const s = await res.json();
      const ip = s.lan_ip || location.hostname;
      const url = `http://${ip}:${s.port}`;
      serverUrl.textContent = url;
      pairCode.textContent = s.pair_code;
      platformPill.textContent = s.platform || 'unknown';
      sensitivity.textContent = `${Number(s.mouse.sensitivity).toFixed(1)}x`;
      voiceMode.textContent = s.ime.voice_mode || 'hold';
      saveEnabled.textContent = s.audio.save_enabled ? '已开启' : '已关闭';
      nicOption.textContent = `当前网卡：${ip}`;

      qrImg.src = `/api/qrcode?t=${Date.now()}`;

      if (s.connected > 0) {
        setDot(connState, 'green', '已连接');
        connSub.textContent = `${ip} · ${s.session_uptime || '本次会话'}`;
      } else {
        setDot(connState, 'red', '未连接');
        connSub.textContent = '等待手机接入';
      }

      const stats = s.audio.stats || {};
      const frames = stats.frames || 0;
      if (frames > 0) {
        setDot(audioState, 'amber', '采集中');
      } else {
        setDot(audioState, 'gray', '待机');
      }
      audioSub.textContent = `WebM/Opus · ${frames} 分片`;

      lastInstruction.textContent = s.last_instruction || '—';
      instructionTime.textContent = s.last_instruction_time ? `${s.last_instruction_time} · 注入成功` : '暂无记录';
    } catch (err) {
      setDot(connState, 'red', '状态获取失败');
    }
  }

  copyUrl.addEventListener('click', async () => {
    const text = serverUrl.textContent;
    try {
      await navigator.clipboard.writeText(text);
      copyUrl.textContent = '已复制';
      setTimeout(() => (copyUrl.textContent = '复制'), 1200);
    } catch {
      copyUrl.textContent = '复制失败';
    }
  });

  logToggle.addEventListener('click', () => logBody.classList.toggle('open'));

  refresh();
  setInterval(refresh, 1500);
})();
