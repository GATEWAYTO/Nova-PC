/* Nova PC v1.0 — Modular Glass Cockpit & Widget Studio Controller */
const api = () => (window.pywebview && window.pywebview.api) ? window.pywebview.api : null;

let currentOrbState = "24/7 ONLINE";
let spectrumLevels = [24, 38, 52, 40, 62, 48, 70, 55, 44, 60, 36, 28];
let cachedFonts = [];
let cachedTemplates = [];
let cachedWidgets = [];
let cachedTelemetry = {};
const activeTimers = {};

const SCALE_MAP = { small: 0.9, normal: 1.0, large: 1.15, xl: 1.3 };
const ANCHOR_LIST = [
  ["top-left", "Top Left"],
  ["top-center", "Top Center"],
  ["top-right", "Top Right"],
  ["left-middle", "Left Middle"],
  ["right-middle", "Right Middle"],
  ["bottom-left", "Bottom Left"],
  ["bottom-center", "Bottom Center"],
  ["bottom-right", "Bottom Right"],
  ["custom", "Custom (Dragged X/Y)"],
];

// --- Live Clock ---
function updateClock() {
  const now = new Date();
  const ct = document.getElementById("clockTime");
  const cd = document.getElementById("clockDate");
  if (ct) ct.textContent = now.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  if (cd) cd.textContent = now.toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" });
  // Update any World Clock widgets
  document.querySelectorAll("[data-world-offset]").forEach(el => {
    const off = Number(el.getAttribute("data-world-offset") || 0);
    const utcMs = now.getTime() + now.getTimezoneOffset() * 60000;
    const z = new Date(utcMs + off * 60000);
    el.textContent = z.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  });
}
setInterval(updateClock, 1000);
updateClock();

// --- Dynamic Font & Appearance Applier ---
window.novaApplyAppearance = function(cfg) {
  if (!cfg) return;
  const root = document.documentElement;
  if (cfg.font_face_css) {
    const st = document.getElementById("customFontFaceStyle");
    if (st) st.textContent = cfg.font_face_css;
  }
  if (cfg.font_css) root.style.setProperty("--nova-font", cfg.font_css);
  const sc = SCALE_MAP[cfg.font_scale] || 1.0;
  root.style.setProperty("--nova-scale", String(sc));

  const modeBtn = document.getElementById("layoutQuickBtn");
  if (modeBtn && cfg.hud_layout_mode) {
    const map = { floating_4panel: "HUD: 4-POPUP", minimal_popup: "HUD: MINIMAL", full_cockpit: "HUD: FULL" };
    modeBtn.textContent = map[cfg.hud_layout_mode] || "HUD: 4-POPUP";
  }
};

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
initSpectrum();
setInterval(() => {
  const boost = /THINK|LISTEN|SPEAK|DICTAT|WORK/i.test(currentOrbState);
  document.querySelectorAll(".spec-bar").forEach((b, idx) => {
    const h = Math.min(98, Math.max(10, Math.round((boost ? 44 : 18) + Math.random() * 48)));
    spectrumLevels[idx] = h;
    b.style.height = h + "%";
  });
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
    let color = "#00e5ff", speed = 1.0;
    if (/THINK|RUNNING|WORK/i.test(currentOrbState)) { color = "#ffca28"; speed = 2.4; }
    else if (/LISTEN|DICTAT/i.test(currentOrbState)) { color = "#00e676"; speed = 2.0; }
    else if (/PAUSED/i.test(currentOrbState)) { color = "#ff4f6d"; speed = 0.3; }
    else if (/SPEAK/i.test(currentOrbState)) { color = "#66f0ff"; speed = 1.9; }

    const grad = ctx.createRadialGradient(cx, cy, 12, cx, cy, 155);
    grad.addColorStop(0, color + "44");
    grad.addColorStop(0.55, color + "14");
    grad.addColorStop(1, "transparent");
    ctx.fillStyle = grad;
    ctx.beginPath(); ctx.arc(cx, cy, 155, 0, Math.PI * 2); ctx.fill();

    ctx.save(); ctx.translate(cx, cy); ctx.rotate(t * 0.35 * speed);
    ctx.strokeStyle = color + "88"; ctx.lineWidth = 2.5; ctx.setLineDash([16, 10, 4, 10]);
    ctx.beginPath(); ctx.arc(0, 0, 146, 0, Math.PI * 2); ctx.stroke();
    ctx.restore();

    ctx.save(); ctx.translate(cx, cy); ctx.rotate(-t * 0.7 * speed);
    ctx.strokeStyle = color; ctx.lineWidth = 4;
    for (let i = 0; i < 4; i++) {
      const a0 = i * (Math.PI / 2) + 0.15;
      ctx.beginPath(); ctx.arc(0, 0, 114, a0, a0 + 0.95); ctx.stroke();
    }
    ctx.restore();

    ctx.save(); ctx.translate(cx, cy); ctx.rotate(t * 1.1 * speed);
    ctx.strokeStyle = color + "aa"; ctx.lineWidth = 2;
    for (let i = 0; i < 24; i++) {
      const a = (i / 24) * Math.PI * 2;
      const r1 = (i % 3 === 0) ? 74 : 82;
      ctx.beginPath(); ctx.moveTo(Math.cos(a) * r1, Math.sin(a) * r1); ctx.lineTo(Math.cos(a) * 90, Math.sin(a) * 90); ctx.stroke();
    }
    ctx.restore();

    const pulse = 44 + Math.sin(t * 3 * speed) * 5;
    ctx.fillStyle = color + "28"; ctx.strokeStyle = color; ctx.lineWidth = 2.5;
    ctx.beginPath(); ctx.arc(cx, cy, pulse, 0, Math.PI * 2); ctx.fill(); ctx.stroke();

    ctx.fillStyle = "#ffffff"; ctx.font = "800 22px Segoe UI, sans-serif";
    ctx.textAlign = "center"; ctx.textBaseline = "middle";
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
  btn.textContent = on ? "QUICK: ON" : "FULL MODE";
  btn.classList.toggle("btn-active", !!on);
};
window.novaShowLiveSpeech = function(show, text) {
  const el = document.getElementById("liveSpeechPill");
  if (!el) return;
  if (text) el.textContent = text;
  el.classList.toggle("show", !!show);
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
  cachedTelemetry = d;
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
  // Update Sensor Mini Widgets
  document.querySelectorAll("[data-sensor-mini]").forEach(el => {
    el.innerHTML = `CPU <b>${Math.round(d.cpu_percent || 0)}%</b> • RAM <b>${Math.round(d.ram_percent || 0)}%</b><br/>TEMP <b>${escapeHtml(d.temp_text || "N/A")}</b> • ↓${(d.net_down_mbps || 0).toFixed(1)} Mbps`;
  });
};

// --- Custom Widgets Renderer (All 9 Widget Templates) ---
function buildWidgetCardHtml(w) {
  const cfg = w.config || {};
  let body = "";
  if (w.type === "countdown_timer") {
    const mins = Number(cfg.minutes || 25);
    const st = activeTimers[w.id] || { rem: mins * 60, running: false };
    activeTimers[w.id] = st;
    const mm = String(Math.floor(st.rem / 60)).padStart(2, "0");
    const ss = String(st.rem % 60).padStart(2, "0");
    body = `
      <div class="widget-timer-readout" id="wt_${w.id}">${mm}:${ss}</div>
      <div style="display:flex;gap:5px;justify-content:center;">
        <button class="btn btn-active" onclick="toggleWidgetTimer('${w.id}')">${st.running ? "Pause" : "Start"}</button>
        <button class="btn" onclick="resetWidgetTimer('${w.id}', ${mins})">Reset</button>
      </div>`;
  } else if (w.type === "quick_launcher") {
    const items = Array.isArray(cfg.items) ? cfg.items : [];
    body = `<div class="a11y-grid">${items.map(it =>
      `<button class="a11y-btn" onclick="quickSlash(${JSON.stringify(it.action || "").replace(/"/g, "&quot;")})">${escapeHtml(it.label || "Open")}</button>`
    ).join("")}</div>`;
  } else if (w.type === "ai_prompt_button") {
    const prompts = Array.isArray(cfg.prompts) ? cfg.prompts : [];
    body = `<div class="a11y-grid">${prompts.map(p =>
      `<button class="a11y-btn" onclick="quickSlash(${JSON.stringify(p.prompt || "").replace(/"/g, "&quot;")})">${escapeHtml(p.label || "Run")}</button>`
    ).join("")}</div>`;
  } else if (w.type === "sticky_note") {
    body = `<textarea class="widget-note-area" onchange="saveWidgetNote('${w.id}', this.value)">${escapeHtml(cfg.text || "")}</textarea>`;
  } else if (w.type === "sensor_mini") {
    body = `<div data-sensor-mini="1" style="font-size:11px;color:var(--text);line-height:1.5;">CPU <b>${Math.round(cachedTelemetry.cpu_percent || 0)}%</b> • RAM <b>${Math.round(cachedTelemetry.ram_percent || 0)}%</b><br/>TEMP <b>${escapeHtml(cachedTelemetry.temp_text || "N/A")}</b></div>`;
  } else if (w.type === "world_clock") {
    const zones = Array.isArray(cfg.zones) ? cfg.zones : [];
    body = zones.map(z =>
      `<div class="metric-lbl"><span>${escapeHtml(z.label)}</span><span class="metric-val" data-world-offset="${Number(z.offset_min || 0)}">--:--</span></div>`
    ).join("");
  } else if (w.type === "daily_quote") {
    const quotes = Array.isArray(cfg.quotes) && cfg.quotes.length ? cfg.quotes : ["Stay focused and consistent."];
    const idx = Number(cfg.index || 0) % quotes.length;
    body = `<div class="widget-quote-txt" id="wq_${w.id}">"${escapeHtml(quotes[idx])}"</div>
      <button class="btn" style="align-self:flex-end;margin-top:4px;" onclick="nextWidgetQuote('${w.id}')">Next Quote</button>`;
  } else if (w.type === "system_toggles") {
    const btns = Array.isArray(cfg.buttons) ? cfg.buttons : [];
    body = `<div class="a11y-grid">${btns.map(b =>
      `<button class="a11y-btn" onclick="quickSlash(${JSON.stringify(b.cmd || "").replace(/"/g, "&quot;")})">${escapeHtml(b.label || "Cmd")}</button>`
    ).join("")}</div>`;
  } else if (w.type === "custom_html") {
    body = `<div>${cfg.html || ""}</div>`;
  }
  return `<div class="hud-card"><div class="card-hdr"><span>${escapeHtml(w.title)}</span><span class="card-tag">${escapeHtml(w.dock.toUpperCase())}</span></div>${body}</div>`;
}

window.novaRenderWidgets = function(widgets) {
  cachedWidgets = Array.isArray(widgets) ? widgets : [];
  const leftSlot = document.getElementById("leftWidgetSlot");
  const rightSlot = document.getElementById("rightWidgetSlot");
  if (leftSlot) {
    leftSlot.innerHTML = cachedWidgets.filter(w => w.enabled && w.dock === "left").map(buildWidgetCardHtml).join("");
  }
  if (rightSlot) {
    rightSlot.innerHTML = cachedWidgets.filter(w => w.enabled && w.dock === "right").map(buildWidgetCardHtml).join("");
  }
  renderWidgetStudioList();
  updateClock();
};

function toggleWidgetTimer(id) {
  const st = activeTimers[id];
  if (!st) return;
  st.running = !st.running;
  window.novaRenderWidgets(cachedWidgets);
}
function resetWidgetTimer(id, mins) {
  activeTimers[id] = { rem: mins * 60, running: false };
  window.novaRenderWidgets(cachedWidgets);
}
setInterval(() => {
  Object.keys(activeTimers).forEach(id => {
    const st = activeTimers[id];
    if (st && st.running) {
      st.rem = Math.max(0, st.rem - 1);
      const el = document.getElementById("wt_" + id);
      if (el) {
        const mm = String(Math.floor(st.rem / 60)).padStart(2, "0");
        const ss = String(st.rem % 60).padStart(2, "0");
        el.textContent = `${mm}:${ss}`;
      }
      if (st.rem === 0) {
        st.running = false;
        const w = cachedWidgets.find(x => x.id === id);
        if (api() && w) api().notify_timer_done((w.config || {}).alert_text || `${w.title} completed!`);
      }
    }
  });
}, 1000);

function saveWidgetNote(id, text) {
  if (api()) api().update_widget(id, { config: { text } });
}
function nextWidgetQuote(id) {
  const w = cachedWidgets.find(x => x.id === id);
  if (!w) return;
  const quotes = (w.config || {}).quotes || [];
  if (!quotes.length) return;
  const nextIdx = (Number((w.config || {}).index || 0) + 1) % quotes.length;
  w.config.index = nextIdx;
  const el = document.getElementById("wq_" + id);
  if (el) el.textContent = `"${quotes[nextIdx]}"`;
  if (api()) api().update_widget(id, { config: { index: nextIdx } });
}

// --- Widget Studio Modal ---
async function openWidgetStudio() {
  document.getElementById("widgetStudioModal").classList.add("open");
  if (api()) {
    const data = await api().get_widget_studio_data();
    cachedTemplates = data.templates || [];
    cachedWidgets = data.widgets || [];
  } else if (!cachedTemplates.length) {
    cachedTemplates = [
      { type: "countdown_timer", label: "Focus Countdown Timer", description: "Live timer with voice alert.", default_title: "Focus Timer", default_dock: "right" },
      { type: "sticky_note", label: "Glass Sticky Note", description: "Editable persistent note.", default_title: "Quick Note", default_dock: "right" },
      { type: "custom_html", label: "Custom HTML / CSS Widget", description: "Write custom HUD card HTML.", default_title: "Custom Card", default_dock: "float" },
    ];
  }
  const sel = document.getElementById("wsTemplate");
  sel.innerHTML = cachedTemplates.map(t => `<option value="${escapeHtml(t.type)}">${escapeHtml(t.label)}</option>`).join("");
  onWidgetTemplateChange();
  renderWidgetStudioList();
}
function onWidgetTemplateChange() {
  const type = document.getElementById("wsTemplate").value;
  const tpl = cachedTemplates.find(t => t.type === type) || {};
  document.getElementById("wsTitle").value = tpl.default_title || "";
  document.getElementById("wsDock").value = tpl.default_dock || "right";
  document.getElementById("wsDesc").textContent = tpl.description || "";
  const isHtml = type === "custom_html";
  document.getElementById("wsHtmlField").style.display = isHtml ? "flex" : "none";
  document.getElementById("wsExtraField").style.display = (type === "countdown_timer" || type === "sticky_note") ? "flex" : "none";
  if (type === "countdown_timer") {
    document.getElementById("wsExtraLabel").textContent = "Duration (Minutes)";
    document.getElementById("wsExtraInput").value = "25";
  } else if (type === "sticky_note") {
    document.getElementById("wsExtraLabel").textContent = "Initial Note Text";
    document.getElementById("wsExtraInput").value = "";
  }
}
async function createWidgetUI() {
  const type = document.getElementById("wsTemplate").value;
  const title = document.getElementById("wsTitle").value.trim();
  const dock = document.getElementById("wsDock").value;
  const cfg = {};
  if (type === "countdown_timer") cfg.minutes = Math.max(1, Number(document.getElementById("wsExtraInput").value || 25));
  if (type === "sticky_note") cfg.text = document.getElementById("wsExtraInput").value || "New note...";
  if (type === "custom_html") cfg.html = document.getElementById("wsHtmlInput").value || "<div style='color:#00e5ff'>Custom Widget</div>";
  if (api()) {
    const list = await api().add_widget(type, title, dock, cfg);
    window.novaRenderWidgets(list);
  }
}
async function toggleWidgetEnabledUI(id, enabled) {
  if (api()) window.novaRenderWidgets(await api().update_widget(id, { enabled: !enabled }));
}
async function changeWidgetDockUI(id, dock) {
  if (api()) window.novaRenderWidgets(await api().update_widget(id, { dock }));
}
async function deleteWidgetUI(id) {
  if (api()) window.novaRenderWidgets(await api().delete_widget(id));
}
async function resetWidgetsUI() {
  if (api()) window.novaRenderWidgets(await api().reset_widgets());
}
function renderWidgetStudioList() {
  const box = document.getElementById("wsList");
  if (!box) return;
  if (!cachedWidgets.length) {
    box.innerHTML = `<div style="color:var(--muted);font-size:12px;">No custom widgets added yet.</div>`;
    return;
  }
  box.innerHTML = cachedWidgets.map(w => `
    <div class="task-item" style="align-items:center;">
      <input type="checkbox" ${w.enabled ? "checked" : ""} onchange="toggleWidgetEnabledUI('${w.id}', ${!!w.enabled})" />
      <div class="task-title"><b>${escapeHtml(w.title)}</b> <span style="color:var(--muted);font-size:10px;">(${escapeHtml(w.type)})</span></div>
      <select style="background:#030b15;color:var(--text);border:1px solid var(--border);border-radius:5px;padding:3px 5px;font-size:10.5px;" onchange="changeWidgetDockUI('${w.id}', this.value)">
        <option value="left" ${w.dock === "left" ? "selected" : ""}>Left HUD</option>
        <option value="right" ${w.dock === "right" ? "selected" : ""}>Right HUD</option>
        <option value="float" ${w.dock === "float" ? "selected" : ""}>Floating Pop-Up</option>
      </select>
      <button class="task-del" onclick="deleteWidgetUI('${w.id}')" title="Delete">✕</button>
    </div>
  `).join("");
}

// --- Thinking Tracker & Streaming ---
let thinkTimerHandle = null, thinkStartMs = 0, thinkEtaSec = 10, thinkTokens = 0, thinkTps = 0, streamMsgEl = null;
function fmtMMSS(sec) { const s = Math.max(0, Math.floor(sec)); return String(Math.floor(s / 60)).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0"); }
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
    streamMsgEl.innerHTML = `<div class="msg-meta">NOVA PC • LIVE PHRASE STREAM</div><div class="stream-body"></div>`;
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

// --- Banners & Select-Text & Captions ---
window.novaShowPermission = function(show, desc) { document.getElementById("permText").textContent = desc || ""; document.getElementById("permBanner").classList.toggle("show", !!show); };
window.novaShowCallBanner = function(show, text) { document.getElementById("callText").textContent = text || "Incoming call!"; document.getElementById("callBanner").classList.toggle("show", !!show); };
window.novaShowDictation = function(active, text) { if (text) document.getElementById("dictateText").textContent = text; document.getElementById("dictateBanner").classList.toggle("show", !!active); };
window.novaShowCaption = function(active, text) { if (text) document.getElementById("captionText").textContent = text; document.getElementById("captionBanner").classList.toggle("show", !!active); };
window.novaShowPause = function(show) { document.getElementById("pauseBanner").classList.toggle("show", !!show); };
window.novaFocusInput = function() { const inp = document.getElementById("chatInput"); if (inp) inp.focus(); };
window.novaShowVisual = function(title, svgMarkup) {
  document.getElementById("visualTitle").textContent = (title || "VISUAL EXPLANATION").toUpperCase();
  document.getElementById("visualCanvasBox").innerHTML = svgMarkup;
  document.getElementById("visualModal").classList.add("open");
};
window.novaOpenSelectText = function(captured) {
  document.getElementById("selTextInput").value = captured || "";
  document.getElementById("selTextResult").textContent = "Pick an action above (Explain, Summarize, Translate, or Fix Grammar).";
  document.getElementById("selectTextModal").classList.add("open");
};
window.novaSetSelectResult = function(res) { document.getElementById("selTextResult").textContent = res || ""; };
async function runSelectAction(action) {
  const txt = document.getElementById("selTextInput").value.trim();
  if (!txt) return;
  document.getElementById("selTextResult").textContent = "Working on it...";
  if (api()) api().run_select_text_action(action, txt);
}
function pasteSelectResultBack() {
  const res = document.getElementById("selTextResult").textContent.trim();
  if (!res) return;
  closeModal("selectTextModal");
  if (api()) api().paste_text_in_place(res);
}

// --- Planner & Memory ---
window.novaRenderTasks = function(tasks) {
  const list = document.getElementById("plannerList");
  const tag = document.getElementById("taskCountTag");
  if (!list) return;
  const arr = Array.isArray(tasks) ? tasks : [];
  if (tag) tag.textContent = `${arr.filter(t => !t.completed).length} PENDING`;
  if (!arr.length) { list.innerHTML = `<div style="font-size:11px;color:var(--muted);padding:6px 4px;">No tasks yet.</div>`; return; }
  list.innerHTML = arr.map(t => `
    <div class="task-item ${t.completed ? "done" : ""}">
      <input type="checkbox" ${t.completed ? "checked" : ""} onchange="togglePlannerTaskUI(${t.id})" />
      <div class="task-title">${escapeHtml(t.title)}${t.due_time ? `<span class="task-time">⏰ ${escapeHtml(t.due_time)}</span>` : ""}</div>
      <button class="task-del" onclick="deletePlannerTaskUI(${t.id})">✕</button>
    </div>`).join("");
};
window.novaRenderMemories = function(mems) {
  const arr = Array.isArray(mems) ? mems : [];
  const tag = document.getElementById("memCountTag");
  if (tag) tag.textContent = `${arr.length} FACT${arr.length === 1 ? "" : "S"}`;
  const box = document.getElementById("memoryList");
  if (!box) return;
  box.innerHTML = arr.length ? arr.map(m => `<div class="task-item"><div class="task-title">#${m.id} — ${escapeHtml(m.fact)}</div><button class="task-del" onclick="deleteMemoryUI(${m.id})">✕</button></div>`).join("") : `<div style="color:var(--muted);font-size:12px;padding:8px;">No memories saved yet.</div>`;
};
async function addPlannerTaskUI() {
  const t = document.getElementById("taskTitleIn"), tm = document.getElementById("taskTimeIn");
  if (!t.value.trim()) return;
  const title = t.value.trim(), due = tm.value.trim();
  t.value = ""; tm.value = "";
  if (api()) window.novaRenderTasks(await api().add_planner_task(title, due));
}
async function togglePlannerTaskUI(id) { if (api()) window.novaRenderTasks(await api().toggle_planner_task(id)); }
async function deletePlannerTaskUI(id) { if (api()) window.novaRenderTasks(await api().delete_planner_task(id)); }
async function addMemoryUI() {
  const inp = document.getElementById("memInput");
  if (!inp.value.trim()) return;
  const txt = inp.value.trim(); inp.value = "";
  if (api()) window.novaRenderMemories(await api().add_memory(txt));
}
async function deleteMemoryUI(id) { if (api()) window.novaRenderMemories(await api().delete_memory(id)); }

// --- Knowledge Vault ---
async function openKnowledgeModal() {
  document.getElementById("knowledgeModal").classList.add("open");
  syncKnowledgeUI();
}
async function syncKnowledgeUI() {
  if (!api()) { document.getElementById("kbListBox").textContent = "Preview Mode: Drop PDF/DOCX/TXT into NovaPC/knowledge/."; return; }
  const info = await api().sync_knowledge_base();
  const docs = info.docs || [];
  document.getElementById("kbListBox").textContent = docs.length
    ? `Folder: ${info.folder}\nIndexed ${docs.length} document(s):\n` + docs.map(d => `  • ${d.filename} (${d.chunks} sections)`).join("\n")
    : `Folder: ${info.folder}\nNo files yet. Drop PDF, DOCX, or TXT files there to ask offline questions!`;
}
function askKnowledgeUI() {
  const inp = document.getElementById("kbQueryIn");
  const q = inp.value.trim();
  if (!q) return;
  inp.value = "";
  closeModal("knowledgeModal");
  if (api()) api().send_message("/askdoc " + q);
}

// --- Settings Studio (4 Tabs, 10 Fonts, HUD Placement) ---
function switchSettingsTab(tab) {
  ["appearance", "hud", "ai", "voice"].forEach(k => {
    document.getElementById("tab_" + k).classList.toggle("active", k === tab);
    document.getElementById("tabBtn_" + k).classList.toggle("btn-active", k === tab);
  });
}
function fillAnchorSelect(id, val) {
  const el = document.getElementById(id);
  if (!el) return;
  el.innerHTML = ANCHOR_LIST.map(([v, l]) => `<option value="${v}" ${v === val ? "selected" : ""}>${l}</option>`).join("");
}
function previewSelectedFont() {
  const fid = document.getElementById("sFontId").value;
  const custom = document.getElementById("sCustomFont").value.trim();
  const scale = document.getElementById("sFontScale").value;
  const f = cachedFonts.find(x => x.id === fid) || {};
  const css = custom ? `'${custom}', 'Segoe UI', sans-serif` : (f.css || "'Bahnschrift', 'Segoe UI', sans-serif");
  const box = document.getElementById("fontPreviewBox");
  if (box) {
    box.style.fontFamily = css;
    box.style.transform = `scale(${SCALE_MAP[scale] || 1})`;
  }
}

async function openSettingsModal(initialTab) {
  document.getElementById("settingsModal").classList.add("open");
  switchSettingsTab(initialTab || "appearance");
  if (!api()) return;
  const payload = await api().get_settings_payload();
  const s = payload.settings || {};
  const app = s.app || {}, ai = s.ai || {}, loc = ai.local || {}, prov = ai.providers || {};
  const v = s.voice || {}, acc = s.accessibility || {}, sys = s.system || {}, perms = sys.permissions || {};
  const panels = app.hud_panels || {};
  cachedFonts = payload.fonts || [];

  const fSel = document.getElementById("sFontId");
  fSel.innerHTML = cachedFonts.map(f => `<option value="${escapeHtml(f.id)}" ${f.id === app.font_id ? "selected" : ""}>${escapeHtml(f.name)}</option>`).join("");
  document.getElementById("sFontScale").value = app.font_scale || "normal";
  document.getElementById("sCustomFont").value = app.custom_font_family || "";
  const opPct = Math.round((app.glass_opacity || 0.92) * 100);
  document.getElementById("sGlassOpacity").value = opPct;
  document.getElementById("sOpacityLbl").textContent = opPct + "%";
  previewSelectedFont();

  document.getElementById("sHudMode").value = app.hud_layout_mode || "floating_4panel";
  document.getElementById("sHudMargin").value = app.hud_margin != null ? app.hud_margin : 16;
  document.getElementById("sHudDrag").checked = app.hud_drag_unlocked !== false;

  const pTop = panels.top_clock || {}, pLeft = panels.left_stats || {}, pRight = panels.right_planner || {}, pBot = panels.bottom_orb || {};
  document.getElementById("pTopEn").checked = pTop.enabled !== false;
  document.getElementById("pLeftEn").checked = pLeft.enabled !== false;
  document.getElementById("pRightEn").checked = pRight.enabled !== false;
  document.getElementById("pBottomEn").checked = pBot.enabled !== false;
  fillAnchorSelect("pTopAnchor", pTop.anchor || "top-center");
  fillAnchorSelect("pLeftAnchor", pLeft.anchor || "left-middle");
  fillAnchorSelect("pRightAnchor", pRight.anchor || "right-middle");
  fillAnchorSelect("pBottomAnchor", pBot.anchor || "bottom-center");

  document.getElementById("sBackendMode").value = ai.backend_mode || "local_first";
  const mSel = document.getElementById("sLocalModel");
  mSel.innerHTML = (payload.catalog || []).map(m => `<option value="${escapeHtml(m.tag)}" ${m.tag === loc.model ? "selected" : ""}>${escapeHtml(m.name)}</option>`).join("");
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
  document.getElementById("sInstantAck").checked = v.instant_ack_enabled !== false;
  document.getElementById("sPhraseStream").checked = v.phrase_streaming_tts !== false;
  document.getElementById("sBargeIn").checked = !!v.barge_in_enabled;
  document.getElementById("sContinuous").checked = !!v.continuous_conversation;
  document.getElementById("sWake").checked = !!v.wake_word_enabled;
  document.getElementById("sLidGreet").checked = v.greet_on_lid_open !== false;
  document.getElementById("sBlindMode").checked = acc.blind_mode_enabled !== false;
  document.getElementById("sAnnounceWin").checked = !!acc.announce_window_switches;
  document.getElementById("sCallWatch").checked = acc.incoming_call_watcher !== false;
  document.getElementById("sThinkPulse").checked = acc.thinking_audio_pulse !== false;
  document.getElementById("sAutoStart").checked = sys.auto_start_with_windows !== false;
  document.getElementById("sGuard").checked = sys.require_approval_for_guarded_tools !== false;
  document.getElementById("sGuiPerm").checked = perms.gui_navigation !== false;
  document.getElementById("sMaxSteps").value = ai.max_agent_steps || 8;
}

async function saveSettings() {
  if (!api()) return;
  const d = {
    app: {
      font_id: document.getElementById("sFontId").value,
      font_scale: document.getElementById("sFontScale").value,
      custom_font_family: document.getElementById("sCustomFont").value.trim(),
      glass_opacity: Number(document.getElementById("sGlassOpacity").value || 92) / 100.0,
      hud_layout_mode: document.getElementById("sHudMode").value,
      hud_margin: Number(document.getElementById("sHudMargin").value || 16),
      hud_drag_unlocked: document.getElementById("sHudDrag").checked,
      hud_panels: {
        top_clock: { enabled: document.getElementById("pTopEn").checked, anchor: document.getElementById("pTopAnchor").value },
        left_stats: { enabled: document.getElementById("pLeftEn").checked, anchor: document.getElementById("pLeftAnchor").value },
        right_planner: { enabled: document.getElementById("pRightEn").checked, anchor: document.getElementById("pRightAnchor").value },
        bottom_orb: { enabled: document.getElementById("pBottomEn").checked, anchor: document.getElementById("pBottomAnchor").value },
      },
    },
    backend_mode: document.getElementById("sBackendMode").value,
    local_model: document.getElementById("sLocalModel").value,
    local_url: document.getElementById("sLocalUrl").value,
    local_timeout: Number(document.getElementById("sLocalTimeout").value || 300),
    disable_thinking: document.getElementById("sDisableThink").checked,
    quick_answer_mode: document.getElementById("sQuickMode").checked,
    flash_attention: document.getElementById("sFlashAttn").checked,
    max_agent_steps: Number(document.getElementById("sMaxSteps").value || 8),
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
      instant_ack_enabled: document.getElementById("sInstantAck").checked,
      phrase_streaming_tts: document.getElementById("sPhraseStream").checked,
      barge_in_enabled: document.getElementById("sBargeIn").checked,
      continuous_conversation: document.getElementById("sContinuous").checked,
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

async function resetHudLayoutUI() {
  if (api()) {
    await api().reset_hud_layout();
    openSettingsModal("hud");
  }
}
async function cycleLayoutMode() {
  if (api()) await api().cycle_hud_layout_mode();
}

// --- Core Actions ---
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
function toggleCaptions() { if (api()) api().toggle_captions(); }
function answerCall() { if (api()) api().answer_call(); }
function declineCall() { if (api()) api().decline_call(); }
function resolveApproval(ok) { if (api()) api().resolve_approval(ok); }
function hideToTray() { if (api()) api().hide_to_tray(); }
function testGreeting() { if (api()) api().test_hindi_greeting(); }
function openPdfGuide() { if (api()) api().open_pdf_guide(); }
function stopNovaPC() { if (api() && confirm("Stop Nova PC and 24/7 Watchdog completely?")) api().stop_nova_pc(); }
async function togglePin() { if (api()) document.getElementById("pinBtn").classList.toggle("btn-active", !!(await api().toggle_pin())); }
async function toggleQuickMode() { if (api()) window.novaSetQuickBadge(await api().toggle_quick_mode()); }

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
  sel.innerHTML = (info.catalog || []).map(m => `<option value="${escapeHtml(m.tag)}" ${m.tag === info.recommended_tag ? "selected" : ""}>${escapeHtml(m.name)} (${escapeHtml(m.size)})</option>`).join("");

  const vsel = document.getElementById("wizVoskSelect");
  if (vsel) {
    vsel.innerHTML = (info.vosk_catalog || []).map(v => `<option value="${escapeHtml(v.id)}" ${v.id === info.selected_vosk ? "selected" : ""}>${escapeHtml(v.name)}</option>`).join("");
  }
  const msel = document.getElementById("wizMicSelect");
  if (msel) {
    const curMic = info.selected_mic == null ? "default" : String(info.selected_mic);
    msel.innerHTML = (info.microphones || []).map(m => {
      const val = m.index == null ? "default" : String(m.index);
      return `<option value="${escapeHtml(val)}" ${val === curMic ? "selected" : ""}>${escapeHtml(m.name)}</option>`;
    }).join("");
  }
  const vst = document.getElementById("wizVoskStatus");
  if (vst) {
    const permTxt = (info.mic_permission && info.mic_permission.detail) ? info.mic_permission.detail : "Mic ready";
    vst.textContent = info.vosk_installed
      ? `Installed Offline Vosk Model: ${info.vosk_installed} | ${permTxt}`
      : `No offline Vosk model installed yet (Online sounddevice mic still works). Click 'One-Click Install Vosk Audio' for 100% offline voice! | ${permTxt}`;
  }
}
function runZeroClickSetup() { if (api()) api().run_zero_click_setup(document.getElementById("wizModelSelect").value); }
function runVoskSetupUI() { if (api()) api().run_vosk_setup(document.getElementById("wizVoskSelect").value); }
function saveMicSelection() { if (api()) api().set_mic_device(document.getElementById("wizMicSelect").value); }
function testMicUI() { if (api()) api().test_and_register_mic(); }
function openWinMicPrivacyUI() { if (api()) api().open_windows_mic_privacy(); }
window.novaSetWizStatus = function(s) { document.getElementById("wizStatus").textContent = s; };
window.novaSetVoskStatus = function(s) { const el = document.getElementById("wizVoskStatus"); if (el) el.textContent = s; };
window.novaSetAiStatus = function(s) { document.getElementById("aiTestStatus").textContent = s; };
function testProvider(name) { if (api()) api().test_provider(name); }
function pullSelectedModel() { if (api()) api().pull_local_model(document.getElementById("sLocalModel").value); }
function escapeHtml(str) { return String(str || "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }

window.addEventListener("pywebviewready", () => { if (api()) api().on_hud_ready(); });
window.addEventListener("DOMContentLoaded", () => {
  setTimeout(() => {
    if (!api()) {
      window.novaUpdateTelemetry({
        cpu_percent: 26, ram_percent: 47, ram_free_gb: 8.4, ram_total_gb: 16,
        net_down_mbps: 14.2, net_up_mbps: 3.1, battery_text: "94% ⚡", temp_text: "53°C",
        disks: [{ mount: "C:", percent: 60 }, { mount: "D:", percent: 38 }, { mount: "E:", percent: 22 }],
      });
      window.novaRenderTasks([{ id: 1, title: "Test Nova PC v1.0 4-Pop-Up HUD", due_time: "18:00", completed: false }]);
      window.novaRenderMemories([{ id: 1, fact: "GTX 1650 (4GB VRAM) + 16GB RAM (8GB free)" }]);
      window.novaRenderWidgets([
        { id: "w_focus_timer", type: "countdown_timer", title: "50-Min Focus Timer", dock: "right", enabled: true, config: { minutes: 50 } },
        { id: "w_quick_ai", type: "ai_prompt_button", title: "Quick Routines", dock: "left", enabled: true, config: { prompts: [{ label: "Study Mode", prompt: "/routine study" }, { label: "Gaming Mode", prompt: "/routine gaming" }] } },
      ]);
      window.novaAppendMessage("assistant", "Nova PC v1.0 Preview! Includes 4-Pop-Up See-Through Desktop HUD, 10 Fonts, Custom Widget Studio, Instant Phrase Voice & Multi-Step Agent.", "v1.0 Preview", "LIVE");
    }
  }, 450);
});

async function toggleMaximize() {
  if (api()) {
    const isMax = await api().toggle_maximize();
    const btn = document.getElementById('maxBtn');
    if (btn) btn.classList.toggle('btn-active', !!isMax);
  }
}
