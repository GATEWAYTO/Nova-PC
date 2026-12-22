/* Nova PC v5.0 — Frameless Glass Cockpit Controller */
const api = () => (window.pywebview && window.pywebview.api) ? window.pywebview.api : null;

let currentOrbState = "24/7 ONLINE";
let spectrumLevels = [24, 38, 52, 40, 62, 48, 70, 55, 44, 60, 36, 28];

// --- Live Clock ---
function updateClock() {
  const now = new Date();
  const timeStr = now.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  const dateStr = now.toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" });
  const ct = document.getElementById("clockTime");
  const cd = document.getElementById("clockDate");
  if (ct) ct.textContent = timeStr;
  if (cd) cd.textContent = dateStr;
}
setInterval(updateClock, 1000);
updateClock();

// --- Animated Spectrum Bars ---
function initSpectrum() {
  const box = document.getElementById("spectrumBox");
  if (!box) return;
  box.innerHTML = "";
  for (let i = 0; i < 12; i++) {
    const bar = document.createElement("div");
    bar.className = "spec-bar";
    bar.style.height = spectrumLevels[i] + "%";
    box.appendChild(bar);
  }
}
function pulseSpectrum(boost) {
  const bars = document.querySelectorAll(".spec-bar");
  bars.forEach((b, idx) => {
    const base = boost ? 45 : 18;
    const h = Math.min(98, Math.max(10, Math.round(base + Math.random() * (boost ? 50 : 48))));
    spectrumLevels[idx] = h;
    b.style.height = h + "%";
  });
}
initSpectrum();
setInterval(() => {
  const active = /THINK|LISTEN|SPEAK|DICTAT/i.test(currentOrbState);
  pulseSpectrum(active);
}, 650);

// --- Targeting-Reticle Multi-Ring Neural Core Orb ---
(function initOrb() {
  const canvas = document.getElementById("orbCanvas");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  let t = 0;

  function draw() {
    t += 0.025;
    const w = canvas.width, h = canvas.height, cx = w / 2, cy = h / 2;
    ctx.clearRect(0, 0, w, h);

    let color = "#00e5ff";
    let speed = 1.0;
    if (/THINK|RUNNING/i.test(currentOrbState)) { color = "#ffca28"; speed = 2.4; }
    else if (/LISTEN|DICTAT/i.test(currentOrbState)) { color = "#00e676"; speed = 2.0; }
    else if (/PAUSED/i.test(currentOrbState)) { color = "#ff4f6d"; speed = 0.3; }
    else if (/SPEAK/i.test(currentOrbState)) { color = "#66f0ff"; speed = 1.8; }

    // Outer glow
    const grad = ctx.createRadialGradient(cx, cy, 12, cx, cy, 155);
    grad.addColorStop(0, color + "44");
    grad.addColorStop(0.55, color + "14");
    grad.addColorStop(1, "transparent");
    ctx.fillStyle = grad;
    ctx.beginPath(); ctx.arc(cx, cy, 155, 0, Math.PI * 2); ctx.fill();

    // Dashed outer ring
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(t * 0.35 * speed);
    ctx.strokeStyle = color + "88";
    ctx.lineWidth = 2.5;
    ctx.setLineDash([16, 10, 4, 10]);
    ctx.beginPath(); ctx.arc(0, 0, 146, 0, Math.PI * 2); ctx.stroke();
    ctx.restore();

    // Counter-rotating tech arcs
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(-t * 0.7 * speed);
    ctx.strokeStyle = color;
    ctx.lineWidth = 4;
    for (let i = 0; i < 4; i++) {
      const a0 = i * (Math.PI / 2) + 0.15;
      ctx.beginPath(); ctx.arc(0, 0, 114, a0, a0 + 0.95); ctx.stroke();
    }
    ctx.restore();

    // Inner precision ticks
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(t * 1.1 * speed);
    ctx.strokeStyle = color + "aa";
    ctx.lineWidth = 2;
    for (let i = 0; i < 24; i++) {
      const a = (i / 24) * Math.PI * 2;
      const r1 = (i % 3 === 0) ? 74 : 82;
      ctx.beginPath();
      ctx.moveTo(Math.cos(a) * r1, Math.sin(a) * r1);
      ctx.lineTo(Math.cos(a) * 90, Math.sin(a) * 90);
      ctx.stroke();
    }
    ctx.restore();

    // Pulsing center core
    const pulse = 44 + Math.sin(t * 3 * speed) * 5;
    ctx.fillStyle = color + "28";
    ctx.strokeStyle = color;
    ctx.lineWidth = 2.5;
    ctx.beginPath(); ctx.arc(cx, cy, pulse, 0, Math.PI * 2); ctx.fill(); ctx.stroke();

    ctx.fillStyle = "#ffffff";
    ctx.font = "800 22px Segoe UI, sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText("NOVA", cx, cy);

    requestAnimationFrame(draw);
  }
  draw();
})();

// --- Python -> JS Callbacks ---
window.novaSetState = function(label) {
  currentOrbState = label || "24/7 ONLINE";
  const el = document.getElementById("orbState");
  if (el) el.textContent = currentOrbState.toUpperCase();
};

window.novaSetBackendSub = function(sub) {
  const el = document.getElementById("backendSub");
  if (el) el.textContent = sub;
};

window.novaSetQuickBadge = function(on) {
  const btn = document.getElementById("quickBtn");
  if (!btn) return;
  btn.textContent = on ? "QUICK Q&A: ON" : "FULL MODE";
  btn.classList.toggle("btn-active", !!on);
};

window.novaAppendMessage = function(role, text, meta, ts) {
  const feed = document.getElementById("chatFeed");
  if (!feed) return;
  const div = document.createElement("div");
  div.className = "msg " + (role === "user" ? "msg-user" : (role === "assistant" ? "msg-ai" : "msg-sys"));
  const who = role === "user" ? "YOU" : (role === "assistant" ? "NOVA PC" : "SYSTEM");
  const metaTxt = [who, meta, ts].filter(Boolean).join(" • ");
  div.innerHTML = `<div class="msg-meta">${escapeHtml(metaTxt)}</div><div>${escapeHtml(text)}</div>`;
  feed.appendChild(div);
  feed.scrollTop = feed.scrollHeight;
};

window.novaUpdateTelemetry = function(d) {
  if (!d) return;
  const setText = (id, v) => { const e = document.getElementById(id); if (e) e.textContent = v; };
  const setW = (id, pct) => { const e = document.getElementById(id); if (e) e.style.width = Math.min(100, Math.max(2, pct)) + "%"; };

  setText("cpuVal", Math.round(d.cpu_percent || 0) + "%");
  setW("cpuBar", d.cpu_percent || 0);
  setText("ramVal", Math.round(d.ram_percent || 0) + "%");
  setW("ramBar", d.ram_percent || 0);
  setText("battVal", d.battery_text || "AC");
  setText("tempTag", "TEMP " + (d.temp_text || "N/A"));
  setText("netVal", `NET ↓${(d.net_down_mbps || 0).toFixed(1)} ↑${(d.net_up_mbps || 0).toFixed(1)} Mbps`);
  setText("ramFreeVal", `Free: ${(d.ram_free_gb || 0).toFixed(1)}/${(d.ram_total_gb || 0).toFixed(0)} GB`);

  // Render glowing vertical storage drive bars
  const sb = document.getElementById("storageBars");
  if (sb && Array.isArray(d.disks) && d.disks.length) {
    sb.innerHTML = d.disks.slice(0, 6).map((dk, idx) => {
      const pct = Math.min(100, Math.max(5, Math.round(dk.percent || 0)));
      const cls = idx % 2 === 0 ? "" : "cyan";
      const lbl = (dk.mount || dk.device || "C:").slice(0, 3);
      return `<div class="drive-col" title="${escapeHtml(lbl)} ${pct}% used">
        <div class="drive-pillar-bg"><div class="drive-pillar-fg ${cls}" style="height:${pct}%"></div></div>
        <div class="drive-lbl">${escapeHtml(lbl)}</div>
      </div>`;
    }).join("");
    setText("diskTag", `${d.disks.length} DRIVE${d.disks.length > 1 ? "S" : ""}`);
  }
};

// --- Thinking Phase, Elapsed Timer, ETA & Live Streaming ---
let thinkTimerHandle = null, thinkStartMs = 0, thinkEtaSec = 10, thinkTokens = 0, thinkTps = 0, streamMsgEl = null;

function fmtMMSS(sec) {
  const s = Math.max(0, Math.floor(sec));
  return String(Math.floor(s / 60)).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0");
}

function renderThinkMetrics() {
  const elapsed = (Date.now() - thinkStartMs) / 1000;
  const rem = Math.max(1, Math.round(thinkEtaSec - elapsed));
  let txt = `Elapsed ${fmtMMSS(elapsed)}`;
  if (thinkTokens > 0) txt += ` | ${thinkTokens} tok (${thinkTps.toFixed(1)} tok/s)`;
  else if (elapsed < thinkEtaSec) txt += ` | Est. ~${rem}s`;
  else txt += ` | Working...`;
  const el = document.getElementById("thinkMetrics");
  if (el) el.textContent = txt;
}

window.novaStartThinking = function(phase, detail, pct, etaSec) {
  thinkStartMs = Date.now(); thinkEtaSec = Number(etaSec) || 10; thinkTokens = 0; thinkTps = 0;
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
  thinkTokens = tokenCount || 0; thinkTps = tps || 0;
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
  if (streamMsgEl) { streamMsgEl.remove(); streamMsgEl = null; }
  if (finalText) window.novaAppendMessage(finalRole || "assistant", finalText, meta || "", ts || "");
};

// --- Banners & Visual Board ---
window.novaShowPermission = function(show, desc) {
  document.getElementById("permText").textContent = desc || "";
  document.getElementById("permBanner").classList.toggle("show", !!show);
};
window.novaShowCallBanner = function(show, text) {
  document.getElementById("callText").textContent = text || "Incoming call!";
  document.getElementById("callBanner").classList.toggle("show", !!show);
};
window.novaShowDictation = function(active, text) {
  if (text) document.getElementById("dictateText").textContent = text;
  document.getElementById("dictateBanner").classList.toggle("show", !!active);
};
window.novaShowPause = function(show) {
  document.getElementById("pauseBanner").classList.toggle("show", !!show);
};
window.novaFocusInput = function() {
  const inp = document.getElementById("chatInput");
  if (inp) inp.focus();
};
window.novaShowVisual = function(title, svgMarkup) {
  document.getElementById("visualTitle").textContent = (title || "VISUAL EXPLANATION").toUpperCase();
  document.getElementById("visualCanvasBox").innerHTML = svgMarkup;
  document.getElementById("visualModal").classList.add("open");
};

// --- Day Planner & Memory Vault UI ---
window.novaRenderTasks = function(tasks) {
  const list = document.getElementById("plannerList");
  const tag = document.getElementById("taskCountTag");
  if (!list) return;
  const arr = Array.isArray(tasks) ? tasks : [];
  const pending = arr.filter(t => !t.completed).length;
  if (tag) tag.textContent = `${pending} PENDING`;
  if (!arr.length) {
    list.innerHTML = `<div style="font-size:11px;color:var(--muted);padding:8px 4px;">No tasks yet. Add one below or say "add task".</div>`;
    return;
  }
  list.innerHTML = arr.map(t => `
    <div class="task-item ${t.completed ? "done" : ""}">
      <input type="checkbox" ${t.completed ? "checked" : ""} onchange="togglePlannerTaskUI(${t.id})" />
      <div class="task-title">
        ${escapeHtml(t.title)}
        ${t.due_time ? `<span class="task-time">⏰ ${escapeHtml(t.due_time)}</span>` : ""}
      </div>
      <button class="task-del" onclick="deletePlannerTaskUI(${t.id})" title="Delete">✕</button>
    </div>
  `).join("");
};

window.novaRenderMemories = function(mems) {
  const arr = Array.isArray(mems) ? mems : [];
  const tag = document.getElementById("memCountTag");
  if (tag) tag.textContent = `${arr.length} FACT${arr.length === 1 ? "" : "S"}`;
  const box = document.getElementById("memoryList");
  if (!box) return;
  if (!arr.length) {
    box.innerHTML = `<div style="color:var(--muted);font-size:12px;padding:8px;">No permanent memories saved yet.</div>`;
    return;
  }
  box.innerHTML = arr.map(m => `
    <div class="task-item">
      <div class="task-title">#${m.id} — ${escapeHtml(m.fact)}</div>
      <button class="task-del" onclick="deleteMemoryUI(${m.id})">✕</button>
    </div>
  `).join("");
};

async function addPlannerTaskUI() {
  const titleEl = document.getElementById("taskTitleIn");
  const timeEl = document.getElementById("taskTimeIn");
  const title = (titleEl.value || "").trim();
  const due = (timeEl.value || "").trim();
  if (!title) return;
  titleEl.value = ""; timeEl.value = "";
  if (api()) {
    const tasks = await api().add_planner_task(title, due);
    window.novaRenderTasks(tasks);
  }
}
async function togglePlannerTaskUI(id) {
  if (api()) window.novaRenderTasks(await api().toggle_planner_task(id));
}
async function deletePlannerTaskUI(id) {
  if (api()) window.novaRenderTasks(await api().delete_planner_task(id));
}
async function addMemoryUI() {
  const inp = document.getElementById("memInput");
  const txt = (inp.value || "").trim();
  if (!txt) return;
  inp.value = "";
  if (api()) window.novaRenderMemories(await api().add_memory(txt));
}
async function deleteMemoryUI(id) {
  if (api()) window.novaRenderMemories(await api().delete_memory(id));
}

// --- Actions ---
function sendInput() {
  const inp = document.getElementById("chatInput");
  const txt = (inp.value || "").trim();
  if (!txt) return;
  inp.value = "";
  if (api()) api().send_message(txt);
  else window.novaAppendMessage("user", txt, "Preview", "");
}
function quickSlash(cmd) { if (api()) api().send_message(cmd); }
function startVoice() { if (api()) api().start_voice(); }
function toggleDictation() { if (api()) api().toggle_dictation(); }
function answerCall() { if (api()) api().answer_call(); }
function declineCall() { if (api()) api().decline_call(); }
function resolveApproval(ok) { if (api()) api().resolve_approval(ok); }
function hideToTray() { if (api()) api().hide_to_tray(); }
function optimizePC() { if (api()) api().optimize_pc(); }
function testGreeting() { if (api()) api().test_hindi_greeting(); }
function openPdfGuide() { if (api()) api().open_pdf_guide(); }
function stopNovaPC() { if (api() && confirm("Stop Nova PC and 24/7 Watchdog completely?")) api().stop_nova_pc(); }

async function togglePin() {
  if (!api()) return;
  const p = await api().toggle_pin();
  document.getElementById("pinBtn").classList.toggle("btn-active", !!p);
}
async function toggleQuickMode() {
  if (!api()) return;
  window.novaSetQuickBadge(await api().toggle_quick_mode());
}

function openVisualModal() { document.getElementById("visualModal").classList.add("open"); }
function openVisualPrompt() { openVisualModal(); document.getElementById("diagramTopicIn").focus(); }
function requestDiagramUI() {
  const inp = document.getElementById("diagramTopicIn");
  const topic = (inp.value || "").trim();
  if (!topic) return;
  inp.value = "";
  closeModal("visualModal");
  if (api()) api().send_message("/diagram " + topic);
}
async function openMemoryModal() {
  document.getElementById("memoryModal").classList.add("open");
  if (api()) window.novaRenderMemories(await api().get_memories());
}
function openHelpModal() { document.getElementById("helpModal").classList.add("open"); }
function closeModal(id) { document.getElementById(id).classList.remove("open"); }

window.novaOpenSetup = openSetupModal;
async function openSetupModal() {
  document.getElementById("setupModal").classList.add("open");
  if (!api()) return;
  const info = await api().get_bootstrap_info();
  document.getElementById("pcSpecsBox").textContent = info.summary || "";
  const sel = document.getElementById("wizModelSelect");
  sel.innerHTML = (info.catalog || []).map(m =>
    `<option value="${escapeHtml(m.tag)}" ${m.tag === info.recommended_tag ? "selected" : ""}>${escapeHtml(m.name)} (${escapeHtml(m.size)})</option>`
  ).join("");
}
function runZeroClickSetup() {
  const tag = document.getElementById("wizModelSelect").value;
  if (api()) api().run_zero_click_setup(tag);
}
window.novaSetWizStatus = function(s) { document.getElementById("wizStatus").textContent = s; };
window.novaSetAiStatus = function(s) { document.getElementById("aiTestStatus").textContent = s; };

async function openSettingsModal() {
  document.getElementById("settingsModal").classList.add("open");
  if (!api()) return;
  const payload = await api().get_settings_payload();
  const s = payload.settings || {};
  const ai = s.ai || {}, loc = ai.local || {}, prov = ai.providers || {};
  const v = s.voice || {}, acc = s.accessibility || {}, sys = s.system || {}, perms = sys.permissions || {};

  document.getElementById("sBackendMode").value = ai.backend_mode || "local_first";
  const mSel = document.getElementById("sLocalModel");
  mSel.innerHTML = (payload.catalog || []).map(m =>
    `<option value="${escapeHtml(m.tag)}" ${m.tag === loc.model ? "selected" : ""}>${escapeHtml(m.name)}</option>`
  ).join("");
  document.getElementById("sLocalUrl").value = loc.base_url || "http://127.0.0.1:11434/v1/chat/completions";
  document.getElementById("sLocalTimeout").value = loc.read_timeout_seconds || 300;
  document.getElementById("sDisableThink").checked = loc.disable_thinking !== false;
  document.getElementById("sQuickMode").checked = ai.quick_answer_mode !== false;
  document.getElementById("sFlashAttn").checked = loc.flash_attention !== false;

  document.getElementById("kGemini").value = (prov.gemini || {}).api_key || "";
  document.getElementById("kGroq").value = (prov.groq || {}).api_key || "";
  document.getElementById("kOpenAI").value = (prov.openai || {}).api_key || "";
  document.getElementById("kAnthropic").value = (prov.anthropic || {}).api_key || "";
  document.getElementById("kOpenRouter").value = (prov.openrouter || {}).api_key || "";
  document.getElementById("kGrok").value = (prov.grok || {}).api_key || "";
  document.getElementById("kCloudflare").value = (prov.cloudflare || {}).api_key || "";
  document.getElementById("kCloudflareAcct").value = (prov.cloudflare || {}).account_id || "";

  document.getElementById("sTts").checked = v.tts_enabled !== false;
  document.getElementById("sWake").checked = !!v.wake_word_enabled;
  document.getElementById("sLidGreet").checked = v.greet_on_lid_open !== false;
  document.getElementById("sBlindMode").checked = acc.blind_mode_enabled !== false;
  document.getElementById("sAnnounceWin").checked = !!acc.announce_window_switches;
  document.getElementById("sCallWatch").checked = acc.incoming_call_watcher !== false;
  document.getElementById("sThinkPulse").checked = acc.thinking_audio_pulse !== false;
  document.getElementById("sAutoStart").checked = sys.auto_start_with_windows !== false;
  document.getElementById("sGuard").checked = sys.require_approval_for_guarded_tools !== false;
  document.getElementById("sGuiPerm").checked = perms.gui_navigation !== false;
}

async function saveSettings() {
  if (!api()) return;
  const d = {
    backend_mode: document.getElementById("sBackendMode").value,
    local_model: document.getElementById("sLocalModel").value,
    local_url: document.getElementById("sLocalUrl").value,
    local_timeout: Number(document.getElementById("sLocalTimeout").value || 300),
    disable_thinking: document.getElementById("sDisableThink").checked,
    quick_answer_mode: document.getElementById("sQuickMode").checked,
    flash_attention: document.getElementById("sFlashAttn").checked,
    keys: {
      gemini: document.getElementById("kGemini").value,
      groq: document.getElementById("kGroq").value,
      openai: document.getElementById("kOpenAI").value,
      anthropic: document.getElementById("kAnthropic").value,
      openrouter: document.getElementById("kOpenRouter").value,
      grok: document.getElementById("kGrok").value,
      cloudflare: document.getElementById("kCloudflare").value,
      cloudflare_account: document.getElementById("kCloudflareAcct").value,
    },
    voice: {
      tts_enabled: document.getElementById("sTts").checked,
      wake_word_enabled: document.getElementById("sWake").checked,
      greet_on_lid_open: document.getElementById("sLidGreet").checked,
    },
    accessibility: {
      blind_mode_enabled: document.getElementById("sBlindMode").checked,
      announce_window_switches: document.getElementById("sAnnounceWin").checked,
      incoming_call_watcher: document.getElementById("sCallWatch").checked,
      thinking_audio_pulse: document.getElementById("sThinkPulse").checked,
    },
    system: {
      auto_start_with_windows: document.getElementById("sAutoStart").checked,
      require_approval_for_guarded_tools: document.getElementById("sGuard").checked,
      permissions: { gui_navigation: document.getElementById("sGuiPerm").checked },
    },
  };
  await api().save_settings_payload(d);
  closeModal("settingsModal");
}

function testProvider(name) { if (api()) api().test_provider(name); }
function pullSelectedModel() {
  const tag = document.getElementById("sLocalModel").value;
  if (api()) api().pull_local_model(tag);
}

function escapeHtml(str) {
  return String(str || "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// Boot hook (works in both pywebview and standalone Termux browser preview!)
window.addEventListener("pywebviewready", () => {
  if (api()) api().on_hud_ready();
});
window.addEventListener("DOMContentLoaded", () => {
  setTimeout(() => {
    if (!api()) {
      // Browser / Termux Preview Mode sample data
      window.novaUpdateTelemetry({
        cpu_percent: 28, ram_percent: 48, ram_free_gb: 8.3, ram_total_gb: 16,
        net_down_mbps: 12.4, net_up_mbps: 3.2, battery_text: "92% ⚡", temp_text: "54°C",
        disks: [{ mount: "C:", percent: 62 }, { mount: "D:", percent: 41 }, { mount: "E:", percent: 24 }],
      });
      window.novaRenderTasks([
        { id: 1, title: "Revise Physics Electrostatics", due_time: "18:00", completed: false },
        { id: 2, title: "Test Nova PC v5.0 on GTX 1650", due_time: "21:00", completed: false },
      ]);
      window.novaRenderMemories([
        { id: 1, fact: "PC Specs: GTX 1650 (4GB VRAM) + 16GB RAM (8GB free)" },
      ]);
      window.novaAppendMessage("assistant", "Nova PC v5.0 Frameless Glass Cockpit Preview! Run NovaPC-Setup.exe on Windows 10/11 for full local AI, voice & PC control.", "Preview", "LIVE");
    }
  }, 500);
});
