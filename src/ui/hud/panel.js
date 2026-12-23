/* Nova PC v1.0 — Floating Desktop Pop-Up Panel Controller */
const api = () => (window.pywebview && window.pywebview.api) ? window.pywebview.api : null;
const params = new URLSearchParams(window.location.search);
let panelType = params.get("panel") || "bottom_orb";
let widgetId = params.get("id") || "";

const SCALE_MAP = { small: 0.9, normal: 1.0, large: 1.15, xl: 1.3 };
let orbState = "24/7 ONLINE";
let focusTimerSec = 50 * 60;
let focusTimerRun = false;
let lastTelemetry = {};

function esc(s) { return String(s || "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }

window.novaApplyAppearance = function(cfg) {
  if (!cfg) return;
  const root = document.documentElement;
  if (cfg.font_face_css) {
    const st = document.getElementById("customFontFaceStyle");
    if (st) st.textContent = cfg.font_face_css;
  }
  if (cfg.font_css) root.style.setProperty("--nova-font", cfg.font_css);
  root.style.setProperty("--nova-scale", String(SCALE_MAP[cfg.font_scale] || 1.0));
};

function renderShell() {
  const root = document.getElementById("popupRoot");
  if (panelType === "top_clock") {
    root.innerHTML = `
      <div class="top-pill-row pywebview-drag-region">
        <div>
          <div class="top-clock-big" id="pClockTime">12:00 PM</div>
          <div style="font-size:10.5px;color:var(--cyan);margin-top:2px;" id="pClockDate">Loading...</div>
        </div>
        <div style="text-align:right;display:flex;flex-direction:column;align-items:flex-end;gap:4px;">
          <div class="top-timer-chip" id="pTopTimer" onclick="toggleTopTimer()" title="Click to Start/Pause Focus Timer">⏱ 50:00</div>
          <div style="font-size:9.5px;font-weight:800;letter-spacing:1.3px;color:var(--cyan);" id="pTopState">NOVA v1.0 • ONLINE</div>
        </div>
      </div>`;
  } else if (panelType === "left_stats") {
    root.innerHTML = `
      <div class="popup-hdr pywebview-drag-region"><span>SYSTEM TELEMETRY</span><span id="pTemp">TEMP N/A</span></div>
      <div class="popup-body">
        <div class="metric-row"><div class="metric-lbl"><span>CPU</span><span class="metric-val" id="pCpu">0%</span></div><div class="bar-bg"><div class="bar-fg" id="pCpuBar" style="width:8%"></div></div></div>
        <div class="metric-row"><div class="metric-lbl"><span>RAM</span><span class="metric-val" id="pRam">0%</span></div><div class="bar-bg"><div class="bar-fg bar-amber" id="pRamBar" style="width:20%"></div></div></div>
        <div class="metric-row"><div class="metric-lbl"><span>Power</span><span class="metric-val" id="pBatt">AC</span></div><div class="bar-bg"><div class="bar-fg bar-green" style="width:100%"></div></div></div>
        <div class="metric-lbl" style="font-size:10px;color:var(--muted);"><span id="pNet">NET ↓0.0 ↑0.0</span><span id="pFree">Free --</span></div>
        <div class="spectrum-box" id="pSpec"></div>
        <div class="widget-slot" id="pLeftWidgets"></div>
      </div>`;
    const sp = document.getElementById("pSpec");
    for (let i = 0; i < 10; i++) { const d = document.createElement("div"); d.className = "spec-bar"; d.style.height = (20 + i * 5) + "%"; sp.appendChild(d); }
  } else if (panelType === "right_planner") {
    root.innerHTML = `
      <div class="popup-hdr pywebview-drag-region"><span>DAY PLANNER &amp; DRIVES</span><span id="pTaskCnt">0 TASKS</span></div>
      <div class="popup-body">
        <div class="planner-list" id="pPlannerList"></div>
        <div class="planner-add">
          <input id="pTaskIn" type="text" placeholder="Add task..." onkeydown="if(event.key==='Enter') addTaskPop();" />
          <button class="btn btn-active" onclick="addTaskPop()">+</button>
        </div>
        <div class="storage-bars" id="pDisks"></div>
        <div class="widget-slot" id="pRightWidgets"></div>
      </div>`;
  } else if (panelType === "bottom_orb") {
    root.innerHTML = `
      <div class="bottom-orb-row">
        <canvas id="miniOrb" width="152" height="152" onclick="if(api()) api().start_voice();" title="Click to Speak (Ctrl+Alt+V)"></canvas>
        <div class="speech-main">
          <div class="popup-hdr pywebview-drag-region" style="border:none;padding:0;">
            <span id="pBotState">NOVA PC v1.0 • 24/7 ONLINE</span>
            <div style="display:flex;gap:4px;">
              <button class="btn" style="padding:2px 7px;font-size:10px;" onclick="if(api()) api().open_full_cockpit();">Full Cockpit</button>
              <button class="btn" style="padding:2px 7px;font-size:10px;" onclick="if(api()) api().open_settings_from_popup();">⚙</button>
              <button class="btn" style="padding:2px 7px;font-size:10px;" onclick="if(api()) api().open_widget_studio_from_popup();">🧩</button>
            </div>
          </div>
          <div class="speech-live-txt" id="pSpeechText">Say "Nova" or press Ctrl+Alt+V — real desktop stays visible in the middle.</div>
          <div class="composer">
            <input id="pQuickIn" type="text" placeholder="Type command, /diagram, /routine study..." onkeydown="if(event.key==='Enter') sendPopInput();" />
            <button class="btn btn-active" onclick="if(api()) api().start_voice();">🎙</button>
            <button class="btn btn-active" onclick="sendPopInput();">Send</button>
          </div>
        </div>
      </div>`;
    initMiniOrb();
  } else if (panelType === "widget") {
    root.innerHTML = `
      <div class="popup-hdr pywebview-drag-region"><span id="pWidTitle">CUSTOM WIDGET</span><span style="cursor:pointer;" onclick="if(api()) api().close_floating_widget('${esc(widgetId)}');">✕</span></div>
      <div class="popup-body" id="pWidBody">Loading widget...</div>`;
  }
}

function initMiniOrb() {
  const c = document.getElementById("miniOrb");
  if (!c) return;
  const ctx = c.getContext("2d");
  let t = 0;
  function draw() {
    t += 0.03;
    ctx.clearRect(0, 0, 152, 152);
    let col = "#00e5ff", sp = 1.0;
    if (/THINK|WORK|RUN/i.test(orbState)) { col = "#ffca28"; sp = 2.5; }
    else if (/LISTEN|DICTAT/i.test(orbState)) { col = "#00e676"; sp = 2.0; }
    else if (/SPEAK/i.test(orbState)) { col = "#66f0ff"; sp = 1.8; }
    ctx.save(); ctx.translate(76, 76); ctx.rotate(t * sp);
    ctx.strokeStyle = col; ctx.lineWidth = 3.5; ctx.setLineDash([18, 10]);
    ctx.beginPath(); ctx.arc(0, 0, 62, 0, Math.PI * 2); ctx.stroke();
    ctx.restore();
    ctx.save(); ctx.translate(76, 76); ctx.rotate(-t * 1.3 * sp);
    ctx.strokeStyle = col + "aa"; ctx.lineWidth = 2.5;
    ctx.beginPath(); ctx.arc(0, 0, 44, 0, Math.PI * 1.4); ctx.stroke();
    ctx.restore();
    ctx.fillStyle = col + "28"; ctx.strokeStyle = col; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.arc(76, 76, 26 + Math.sin(t * 3) * 3, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
    ctx.fillStyle = "#fff"; ctx.font = "800 13px Segoe UI, sans-serif"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.fillText("NOVA", 76, 76);
    requestAnimationFrame(draw);
  }
  draw();
}

function toggleTopTimer() { focusTimerRun = !focusTimerRun; }
function sendPopInput() {
  const inp = document.getElementById("pQuickIn");
  if (!inp || !inp.value.trim()) return;
  const v = inp.value.trim(); inp.value = "";
  if (api()) api().send_message(v);
}
async function addTaskPop() {
  const inp = document.getElementById("pTaskIn");
  if (!inp || !inp.value.trim()) return;
  const v = inp.value.trim(); inp.value = "";
  if (api()) window.novaRenderTasks(await api().add_planner_task(v, ""));
}

setInterval(() => {
  const now = new Date();
  const ct = document.getElementById("pClockTime"), cd = document.getElementById("pClockDate");
  if (ct) ct.textContent = now.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  if (cd) cd.textContent = now.toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" });
  if (focusTimerRun) {
    focusTimerSec = Math.max(0, focusTimerSec - 1);
    if (focusTimerSec === 0) { focusTimerRun = false; if (api()) api().notify_timer_done("Focus timer complete, Malik!"); }
  }
  const tm = document.getElementById("pTopTimer");
  if (tm) tm.textContent = `⏱ ${String(Math.floor(focusTimerSec / 60)).padStart(2, "0")}:${String(focusTimerSec % 60).padStart(2, "0")}`;
  document.querySelectorAll("#pSpec .spec-bar").forEach(b => {
    b.style.height = Math.round(18 + Math.random() * 72) + "%";
  });
}, 1000);

window.novaSetState = function(st) {
  orbState = st || "24/7 ONLINE";
  const a = document.getElementById("pTopState"), b = document.getElementById("pBotState");
  if (a) a.textContent = "NOVA v1.0 • " + orbState.toUpperCase();
  if (b) b.textContent = "NOVA PC v1.0 • " + orbState.toUpperCase();
};
window.novaShowLiveSpeech = function(_show, txt) {
  const el = document.getElementById("pSpeechText");
  if (el && txt) el.textContent = txt;
};
window.novaUpdateTelemetry = function(d) {
  if (!d) return;
  lastTelemetry = d;
  const set = (id, v) => { const e = document.getElementById(id); if (e) e.textContent = v; };
  const w = (id, p) => { const e = document.getElementById(id); if (e) e.style.width = Math.min(100, Math.max(3, p)) + "%"; };
  set("pCpu", Math.round(d.cpu_percent || 0) + "%"); w("pCpuBar", d.cpu_percent || 0);
  set("pRam", Math.round(d.ram_percent || 0) + "%"); w("pRamBar", d.ram_percent || 0);
  set("pBatt", d.battery_text || "AC"); set("pTemp", "TEMP " + (d.temp_text || "N/A"));
  set("pNet", `NET ↓${(d.net_down_mbps || 0).toFixed(1)} ↑${(d.net_up_mbps || 0).toFixed(1)}`);
  set("pFree", `Free ${(d.ram_free_gb || 0).toFixed(1)}G`);
  const dk = document.getElementById("pDisks");
  if (dk && Array.isArray(d.disks)) {
    dk.innerHTML = d.disks.slice(0, 5).map((x, i) => `
      <div class="drive-col"><div class="drive-pillar-bg"><div class="drive-pillar-fg ${i % 2 ? "cyan" : ""}" style="height:${Math.round(x.percent || 10)}%"></div></div><div class="drive-lbl">${esc((x.mount || "C:").slice(0, 3))}</div></div>`).join("");
  }
};
window.novaRenderTasks = function(tasks) {
  const el = document.getElementById("pPlannerList"), cnt = document.getElementById("pTaskCnt");
  if (!el) return;
  const arr = Array.isArray(tasks) ? tasks : [];
  if (cnt) cnt.textContent = `${arr.filter(t => !t.completed).length} PENDING`;
  el.innerHTML = arr.slice(0, 6).map(t => `<div class="task-item ${t.completed ? "done" : ""}"><div class="task-title">${esc(t.title)}</div></div>`).join("") || `<div style="font-size:11px;color:var(--muted);">No tasks.</div>`;
};
window.novaRenderWidgets = function(widgets) {
  const arr = Array.isArray(widgets) ? widgets : [];
  const renderMini = (w) => {
    const cfg = w.config || {};
    if (w.type === "sticky_note") return `<div class="hud-card"><div class="card-hdr"><span>${esc(w.title)}</span></div><div style="font-size:11px;color:var(--text);">${esc(cfg.text || "")}</div></div>`;
    if (w.type === "ai_prompt_button") return `<div class="hud-card"><div class="card-hdr"><span>${esc(w.title)}</span></div><div class="a11y-grid">${(cfg.prompts || []).map(p => `<button class="a11y-btn" onclick="if(api()) api().send_message(${JSON.stringify(p.prompt || "").replace(/"/g, "&quot;")})">${esc(p.label)}</button>`).join("")}</div></div>`;
    if (w.type === "quick_launcher") return `<div class="hud-card"><div class="card-hdr"><span>${esc(w.title)}</span></div><div class="a11y-grid">${(cfg.items || []).map(it => `<button class="a11y-btn" onclick="if(api()) api().send_message(${JSON.stringify(it.action || "").replace(/"/g, "&quot;")})">${esc(it.label)}</button>`).join("")}</div></div>`;
    if (w.type === "custom_html") return `<div class="hud-card"><div class="card-hdr"><span>${esc(w.title)}</span></div><div>${cfg.html || ""}</div></div>`;
    return `<div class="hud-card"><div class="card-hdr"><span>${esc(w.title)}</span></div><div style="font-size:11px;color:var(--muted);">${esc(w.type)}</div></div>`;
  };
  const lw = document.getElementById("pLeftWidgets"), rw = document.getElementById("pRightWidgets");
  if (lw) lw.innerHTML = arr.filter(w => w.enabled && w.dock === "left").map(renderMini).join("");
  if (rw) rw.innerHTML = arr.filter(w => w.enabled && w.dock === "right").map(renderMini).join("");
  if (panelType === "widget" && widgetId) {
    const w = arr.find(x => x.id === widgetId);
    if (w) {
      const t = document.getElementById("pWidTitle"), b = document.getElementById("pWidBody");
      if (t) t.textContent = w.title.toUpperCase();
      if (b) b.innerHTML = renderMini(w);
    }
  }
};

renderShell();
window.addEventListener("pywebviewready", () => { if (api()) api().on_popup_ready(panelType, widgetId); });

window.novaInitPanel = function(pType, wId) {
  panelType = pType || 'bottom_orb';
  widgetId = wId || '';
  renderShell();
};
