let currentState = "ONLINE";
let orbPhase = 0;

// --- Animated Futuristic Jarvis Neural Core Orb (HTML5 Canvas) ---
const canvas = document.getElementById("novaOrb");
const ctx = canvas.getContext("2d");

function stateColor(st) {
  const s = (st || "").toUpperCase();
  if (s.includes("PAUSED") || s.includes("ERROR")) return "#ff3b5c";
  if (s.includes("LISTEN")) return "#00e676";
  if (s.includes("APPROVAL") || s.includes("THINK")) return "#ffc400";
  return "#00e5ff";
}

function drawOrb() {
  const w = canvas.width, h = canvas.height;
  const cx = w / 2, cy = h / 2;
  ctx.clearRect(0, 0, w, h);

  const col = stateColor(currentState);
  const speed = currentState.includes("LISTEN") || currentState.includes("SPEAK") ? 0.07 :
                currentState.includes("THINK") ? 0.05 : 0.018;
  orbPhase += speed;

  // Outer glow
  const grad = ctx.createRadialGradient(cx, cy, 20, cx, cy, 145);
  grad.addColorStop(0, col + "55");
  grad.addColorStop(0.55, col + "18");
  grad.addColorStop(1, "rgba(0,0,0,0)");
  ctx.fillStyle = grad;
  ctx.beginPath();
  ctx.arc(cx, cy, 145, 0, Math.PI * 2);
  ctx.fill();

  // Rotating HUD arcs
  for (let i = 0; i < 3; i++) {
    const r = 74 + i * 24;
    const dir = i % 2 === 0 ? 1 : -1;
    const start = orbPhase * dir * (1 + i * 0.35);
    ctx.strokeStyle = col;
    ctx.lineWidth = i === 0 ? 3 : 2;
    ctx.globalAlpha = 0.85 - i * 0.22;
    ctx.beginPath();
    ctx.arc(cx, cy, r, start, start + Math.PI * 1.15);
    ctx.stroke();

    ctx.beginPath();
    ctx.arc(cx, cy, r, start + Math.PI * 1.35, start + Math.PI * 1.75);
    ctx.stroke();
  }

  // Reactive neural waveform bars around core
  const bars = 32;
  const ampBase = currentState.includes("LISTEN") || currentState.includes("SPEAK") ? 18 :
                  currentState.includes("THINK") ? 10 : 4;
  ctx.globalAlpha = 0.9;
  ctx.strokeStyle = col;
  ctx.lineWidth = 2.5;
  for (let i = 0; i < bars; i++) {
    const angle = (i / bars) * Math.PI * 2 + orbPhase * 0.4;
    const wave = Math.abs(Math.sin(orbPhase * 3 + i * 0.65)) * ampBase;
    const r1 = 52;
    const r2 = r1 + 6 + wave;
    ctx.beginPath();
    ctx.moveTo(cx + Math.cos(angle) * r1, cy + Math.sin(angle) * r1);
    ctx.lineTo(cx + Math.cos(angle) * r2, cy + Math.sin(angle) * r2);
    ctx.stroke();
  }

  // Inner geometric star / core
  ctx.globalAlpha = 1;
  ctx.fillStyle = "#02121a";
  ctx.beginPath();
  ctx.arc(cx, cy, 46, 0, Math.PI * 2);
  ctx.fill();
  ctx.strokeStyle = col;
  ctx.lineWidth = 2.5;
  ctx.stroke();

  ctx.fillStyle = col;
  ctx.font = "700 18px 'Segoe UI', sans-serif";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText("NOVA", cx, cy);

  requestAnimationFrame(drawOrb);
}
requestAnimationFrame(drawOrb);

// --- UI Helpers called by Python bridge via evaluate_js ---
function escapeHtml(s) {
  return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

window.novaAppendMessage = function(role, text, meta, ts) {
  const feed = document.getElementById("chatFeed");
  const div = document.createElement("div");
  div.className = "msg " + (role === "user" ? "msg-user" : role === "system" ? "msg-sys" : "msg-ai");
  const label = role === "user" ? "YOU (MALIK)" : role === "system" ? "SYSTEM" : ("NOVA PC " + (meta || "")).trim();
  div.innerHTML = `<div class="msg-meta">${escapeHtml(label)} • ${escapeHtml(ts || "")}</div><div>${escapeHtml(text)}</div>`;
  feed.appendChild(div);
  feed.scrollTop = feed.scrollHeight;
};

window.novaSetState = function(label) {
  currentState = String(label || "ONLINE").toUpperCase();
  const pill = document.getElementById("statePill");
  pill.textContent = currentState;
  pill.style.color = stateColor(currentState);
  pill.style.borderColor = stateColor(currentState);
};

window.novaSetBackendSub = function(text) {
  document.getElementById("backendSub").textContent = text;
};

window.novaUpdateTelemetry = function(t) {
  const circ = 163.4;
  const setG = (id, vid, pct) => {
    const p = Math.max(0, Math.min(100, Number(pct) || 0));
    document.getElementById(id).style.strokeDashoffset = (circ - (p / 100) * circ).toFixed(1);
    document.getElementById(vid).textContent = Math.round(p) + "%";
  };
  setG("gCpu", "vCpu", t.cpu_percent);
  setG("gRam", "vRam", t.ram_percent);
  setG("gDisk", "vDisk", t.disk_percent);
  document.getElementById("vNet").textContent = `↓${t.net_down_mbps} ↑${t.net_up_mbps} Mbps`;
  document.getElementById("vRamFree").textContent = `${t.ram_free_gb} / ${t.ram_total_gb} GB`;
  document.getElementById("vBatt").textContent = t.battery_text || "AC Power";
  document.getElementById("vTemp").textContent = t.temp_text || "N/A";
};

window.novaShowPause = function(show) {
  document.getElementById("pauseBanner").classList.toggle("show", !!show);
};

window.novaShowPermission = function(show, text) {
  const el = document.getElementById("permBanner");
  if (show) {
    document.getElementById("permText").textContent = text || "Permission requested";
    el.classList.add("show");
  } else {
    el.classList.remove("show");
  }
};

window.novaFocusInput = function() {
  const inp = document.getElementById("chatInput");
  inp.focus();
};

window.novaSetWizStatus = function(txt) {
  document.getElementById("wizStatus").textContent = txt;
};

window.novaSetAiStatus = function(txt) {
  document.getElementById("sAiStatus").textContent = txt;
};

window.novaOpenSetup = function() {
  openSetupModal();
};

// --- User Actions -> Python API ---
function api() {
  return window.pywebview && window.pywebview.api ? window.pywebview.api : null;
}

function sendChat() {
  const inp = document.getElementById("chatInput");
  const txt = inp.value.trim();
  if (!txt || !api()) return;
  inp.value = "";
  api().send_message(txt);
}

function quickSlash(cmd) {
  if (api()) api().send_message(cmd);
}

function startVoice() { if (api()) api().start_voice(); }
function stopSpeaking() { if (api()) api().stop_speaking(); }
function runOptimize() { if (api()) api().optimize_pc(); }
function hideToTray() { if (api()) api().hide_to_tray(); }
function resolveApproval(ok) { if (api()) api().resolve_approval(ok); }
function openPdfGuide() { if (api()) api().open_pdf_guide(); }
function testHindiGreeting() { if (api()) api().test_hindi_greeting(); }

async function togglePin() {
  if (!api()) return;
  const pinned = await api().toggle_pin();
  const btn = document.getElementById("pinBtn");
  btn.textContent = pinned ? "PINNED" : "PIN HUD";
  btn.classList.toggle("btn-active", !!pinned);
}

function confirmStopNova() {
  if (confirm("Stop Nova PC and its 24/7 Watchdog completely?")) {
    if (api()) api().stop_nova_pc();
  }
}

function openModal(id) { document.getElementById(id).classList.add("open"); }
function closeModal(id) { document.getElementById(id).classList.remove("open"); }

function switchTab(modalId, paneId, btn) {
  const root = document.getElementById(modalId);
  root.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
  root.querySelectorAll(".tab-pane").forEach(p => p.classList.remove("active"));
  btn.classList.add("active");
  document.getElementById(paneId).classList.add("active");
}

function populateModels(selectId, catalog, current) {
  const sel = document.getElementById(selectId);
  sel.innerHTML = "";
  const seen = new Set();
  catalog.forEach(m => {
    const opt = document.createElement("option");
    opt.value = m.tag;
    opt.textContent = `${m.tag} (${m.params}, ${m.size} — ${m.ram})`;
    sel.appendChild(opt);
    seen.add(m.tag);
  });
  if (current && !seen.has(current)) {
    const opt = document.createElement("option");
    opt.value = current;
    opt.textContent = current;
    sel.prepend(opt);
  }
  if (current) sel.value = current;
}

async function openSetupModal() {
  openModal("setupModal");
  if (!api()) return;
  const info = await api().get_bootstrap_info();
  document.getElementById("hwSummary").textContent = info.summary;
  populateModels("wizModel", info.catalog, info.recommended_tag);
}

function runZeroClickSetup() {
  if (!api()) return;
  const tag = document.getElementById("wizModel").value;
  document.getElementById("wizStatus").textContent = "Starting Zero-Click Local AI Setup & Self-Test...";
  api().run_zero_click_setup(tag);
}

async function openSettingsModal() {
  openModal("settingsModal");
  if (!api()) return;
  const payload = await api().get_settings_payload();
  const s = payload.settings;
  populateModels("sLocalModel", payload.catalog, s.ai.local.model);
  document.getElementById("sBackendMode").value = s.ai.backend_mode || "local_first";
  document.getElementById("sLocalUrl").value = s.ai.local.base_url || "";
  document.getElementById("sLocalTimeout").value = s.ai.local.read_timeout_seconds || 300;
  document.getElementById("sDisableThink").checked = !!s.ai.local.disable_thinking;
  document.getElementById("sQuickMode").checked = s.ai.quick_answer_mode !== false;

  document.getElementById("kGemini").value = s.ai.providers.gemini.api_key || "";
  document.getElementById("kGroq").value = s.ai.providers.groq.api_key || "";
  document.getElementById("kOpenRouter").value = s.ai.providers.openrouter.api_key || "";
  document.getElementById("kGrok").value = s.ai.providers.grok.api_key || "";
  document.getElementById("kCf").value = s.ai.providers.cloudflare.api_key || "";
  document.getElementById("kCfAcct").value = s.ai.providers.cloudflare.account_id || "";

  document.getElementById("sTtsEnabled").checked = !!s.voice.tts_enabled;
  document.getElementById("sVoiceMode").value = s.voice.voice_mode || "multi_voice";
  document.getElementById("sHindiVoice").value = s.voice.hindi_voice || "hi-IN-MadhurNeural";
  document.getElementById("sEngVoice").value = s.voice.english_voice || "en-IN-PrabhatNeural";
  document.getElementById("sWakeWord").checked = !!s.voice.wake_word_enabled;
  document.getElementById("sLidGreet").checked = !!s.voice.greet_on_lid_open;

  const acc = s.accessibility || {};
  document.getElementById("sBlindMode").checked = acc.blind_mode_enabled !== false;
  document.getElementById("sEarcons").checked = acc.audio_earcons !== false;
  document.getElementById("sAnnounceWin").checked = !!acc.announce_window_switches;
  document.getElementById("sCallWatch").checked = acc.incoming_call_watcher !== false;
  document.getElementById("sThinkPulse").checked = acc.thinking_audio_pulse !== false;

  document.getElementById("sAutoStart").checked = !!s.system.auto_start_with_windows;
  document.getElementById("sWatchdog").checked = !!s.system.run_24_7_watchdog;
  document.getElementById("sAutoOpt").checked = !!s.system.auto_optimize_on_startup;
  document.getElementById("sRequireY").checked = s.system.require_approval_for_guarded_tools !== false;

  const p = s.system.permissions || {};
  document.getElementById("pTerm").checked = !!p.terminal;
  document.getElementById("pFiles").checked = !!p.files_office;
  document.getElementById("pWeb").checked = !!p.web_videos;
  document.getElementById("pDl").checked = !!p.downloads;
  document.getElementById("pScreen").checked = !!p.screen_narration;
  document.getElementById("pGui").checked = !!p.gui_navigation;
}

async function saveSettings() {
  if (!api()) return;
  const data = {
    backend_mode: document.getElementById("sBackendMode").value,
    local_url: document.getElementById("sLocalUrl").value.trim(),
    local_model: document.getElementById("sLocalModel").value,
    local_timeout: parseInt(document.getElementById("sLocalTimeout").value || "300", 10),
    disable_thinking: document.getElementById("sDisableThink").checked,
    quick_answer_mode: document.getElementById("sQuickMode").checked,
    keys: {
      gemini: document.getElementById("kGemini").value.trim(),
      groq: document.getElementById("kGroq").value.trim(),
      openrouter: document.getElementById("kOpenRouter").value.trim(),
      grok: document.getElementById("kGrok").value.trim(),
      cloudflare: document.getElementById("kCf").value.trim(),
      cloudflare_account: document.getElementById("kCfAcct").value.trim(),
    },
    voice: {
      tts_enabled: document.getElementById("sTtsEnabled").checked,
      voice_mode: document.getElementById("sVoiceMode").value,
      hindi_voice: document.getElementById("sHindiVoice").value,
      english_voice: document.getElementById("sEngVoice").value,
      wake_word_enabled: document.getElementById("sWakeWord").checked,
      greet_on_lid_open: document.getElementById("sLidGreet").checked,
    },
    accessibility: {
      blind_mode_enabled: document.getElementById("sBlindMode").checked,
      audio_earcons: document.getElementById("sEarcons").checked,
      announce_window_switches: document.getElementById("sAnnounceWin").checked,
      incoming_call_watcher: document.getElementById("sCallWatch").checked,
      thinking_audio_pulse: document.getElementById("sThinkPulse").checked,
    },
    system: {
      auto_start_with_windows: document.getElementById("sAutoStart").checked,
      run_24_7_watchdog: document.getElementById("sWatchdog").checked,
      auto_optimize_on_startup: document.getElementById("sAutoOpt").checked,
      require_approval_for_guarded_tools: document.getElementById("sRequireY").checked,
      permissions: {
        terminal: document.getElementById("pTerm").checked,
        files_office: document.getElementById("pFiles").checked,
        web_videos: document.getElementById("pWeb").checked,
        downloads: document.getElementById("pDl").checked,
        screen_narration: document.getElementById("pScreen").checked,
        gui_navigation: document.getElementById("pGui").checked,
      },
    },
  };
  await api().save_settings_payload(data);
  closeModal("settingsModal");
}

function testProvider(name) {
  if (!api()) return;
  document.getElementById("sAiStatus").textContent = `Testing ${name}...`;
  api().test_provider(name);
}

function pullModelFromSettings() {
  if (!api()) return;
  const tag = document.getElementById("sLocalModel").value;
  document.getElementById("sAiStatus").textContent = `Pulling ${tag}...`;
  api().pull_local_model(tag);
}

window.addEventListener("pywebviewready", () => {
  if (api()) api().on_hud_ready();
});


// --- v4.0 Live Thinking Phase, Elapsed Timer, ETA & Word-by-Word Streaming ---
let thinkTimerHandle = null;
let thinkStartMs = 0;
let thinkEtaSec = 10;
let thinkTokens = 0;
let thinkTps = 0;
let streamMsgEl = null;

function fmtMMSS(sec) {
  const s = Math.max(0, Math.floor(sec));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return String(m).padStart(2, "0") + ":" + String(r).padStart(2, "0");
}

function renderThinkMetrics() {
  const elapsed = (Date.now() - thinkStartMs) / 1000;
  const rem = Math.max(1, Math.round(thinkEtaSec - elapsed));
  let txt = `Elapsed ${fmtMMSS(elapsed)}`;
  if (thinkTokens > 0) {
    txt += ` | ${thinkTokens} tokens (${thinkTps.toFixed(1)} tok/s)`;
  } else if (elapsed < thinkEtaSec) {
    txt += ` | Est. ~${rem}s left`;
  } else {
    txt += ` | Still working on CPU...`;
  }
  document.getElementById("thinkMetrics").textContent = txt;
}

window.novaStartThinking = function(phase, detail, pct, etaSec) {
  thinkStartMs = Date.now();
  thinkEtaSec = Number(etaSec) || 10;
  thinkTokens = 0;
  thinkTps = 0;
  document.getElementById("thinkPhase").textContent = phase || "Phase 1/4: Analyzing...";
  document.getElementById("thinkDetail").textContent = detail || "";
  document.getElementById("thinkBar").style.width = (pct || 15) + "%";
  document.getElementById("thinkingCard").classList.add("show");
  renderThinkMetrics();
  if (thinkTimerHandle) clearInterval(thinkTimerHandle);
  thinkTimerHandle = setInterval(renderThinkMetrics, 500);
};

window.novaUpdateThinking = function(phase, detail, pct, etaSec) {
  if (phase) document.getElementById("thinkPhase").textContent = phase;
  if (detail) document.getElementById("thinkDetail").textContent = detail;
  if (pct != null) document.getElementById("thinkBar").style.width = Math.min(100, Math.max(5, pct)) + "%";
  if (etaSec != null && etaSec > 0) thinkEtaSec = ((Date.now() - thinkStartMs) / 1000) + Number(etaSec);
  renderThinkMetrics();
};

window.novaStreamToken = function(fullText, tokenCount, tps) {
  thinkTokens = tokenCount || 0;
  thinkTps = tps || 0;
  renderThinkMetrics();
  const feed = document.getElementById("chatFeed");
  if (!streamMsgEl) {
    streamMsgEl = document.createElement("div");
    streamMsgEl.className = "msg msg-ai";
    streamMsgEl.innerHTML = `<div class="msg-meta">NOVA PC • LIVE STREAM</div><div class="stream-body"></div>`;
    feed.appendChild(streamMsgEl);
  }
  streamMsgEl.querySelector(".stream-body").textContent = fullText;
  feed.scrollTop = feed.scrollHeight;
};

window.novaFinishThinking = function(finalRole, finalText, meta, ts) {
  if (thinkTimerHandle) { clearInterval(thinkTimerHandle); thinkTimerHandle = null; }
  document.getElementById("thinkingCard").classList.remove("show");
  if (streamMsgEl) {
    streamMsgEl.remove();
    streamMsgEl = null;
  }
  if (finalText) {
    window.novaAppendMessage(finalRole || "assistant", finalText, meta || "", ts || "");
  }
};

window.novaShowCallBanner = function(show, text) {
  const el = document.getElementById("callBanner");
  if (show) {
    document.getElementById("callText").textContent = text || "Incoming call detected!";
    el.classList.add("show");
  } else {
    el.classList.remove("show");
  }
};

window.novaShowDictation = function(active, text) {
  const el = document.getElementById("dictateBanner");
  if (text) document.getElementById("dictateText").textContent = text;
  el.classList.toggle("show", !!active);
};

window.novaSetQuickBadge = function(on) {
  const btn = document.getElementById("quickBtn");
  if (!btn) return;
  btn.textContent = on ? "QUICK Q&A: ON" : "FULL MODE";
  btn.classList.toggle("btn-active", !!on);
};

async function toggleQuickMode() {
  if (!api()) return;
  const on = await api().toggle_quick_mode();
  window.novaSetQuickBadge(on);
}

function toggleDictation() { if (api()) api().toggle_dictation(); }
function answerCall() { if (api()) api().answer_call(); }
function declineCall() { if (api()) api().decline_call(); }
