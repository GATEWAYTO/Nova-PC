from __future__ import annotations

"""
Nova PC v4.0 — Quick-Answer Futuristic Spatial Cockpit (Windows 10 & 11).
Integrates:
  - Live Thinking Phase Tracker, Progress Bar, Elapsed Timer & Dynamic ETA
  - Word-by-word SSE Token Streaming + Quick-Answer Mode (fast concise replies)
  - Incoming Call Watcher (Phone Link / WhatsApp / Teams / Zoom / Meet) + Voice Answer/Decline
  - Live Hands-Free Dictation Mode (Ctrl+Alt+D / 'start typing' -> types in any app until 'stop typing')
  - 10 Global Hotkeys + Full Blind Accessibility Engine + 24/7 Watchdog
"""

import json
import logging
import os
import platform
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from PIL import Image

from src.ai.router import AIRouter
from src.ai.tools import PCToolExecutor, TOOLS_SYSTEM_INSTRUCTIONS
from src.config_manager import ConfigManager, LOCAL_MODEL_CATALOG
from src.paths import get_asset_path, get_bundle_dir, get_guide_pdf_path
from src.system.accessibility import AudioEarcons, BlindControlEngine, WindowFocusAnnouncer
from src.system.bootstrap import LocalBootstrapManager
from src.system.call_watcher import IncomingCallWatcher
from src.system.dictation import LiveDictationManager
from src.system.hotkeys import GlobalHotkeyManager
from src.system.monitor import SystemMonitor
from src.system.optimizer import run_startup_optimization
from src.system.persistence import set_prevent_sleep, set_windows_autostart
from src.voice.stt import VoiceListener
from src.voice.tts import VoiceSpeaker

logger = logging.getLogger("NovaPC.Cockpit")

GUARDED_TOOLS = {"run_terminal", "write_file", "download_file", "gui_action"}

ACTION_KEYWORDS = (
    "open ", "launch ", "play ", "youtube", "volume", "brightness", "click ", "button",
    "screen", "read ", "window", "switch ", "minimize", "maximize", "close ", "type ",
    "clipboard", "terminal", "cmd", "download", "optimize", "status", "battery", "file",
    "folder", "create ", "write ", "call", "answer", "decline", "hang up", "dictat",
    "खोलो", "चलाओ", "क्लिक", "पढ़ो", "आवाज़", "कॉल", "बंद करो",
)


def _get_hud_index_path() -> Path:
    bundle = get_bundle_dir() / "src" / "ui" / "hud" / "index.html"
    if bundle.exists():
        return bundle
    return Path(__file__).resolve().parent / "hud" / "index.html"


class NovaCockpitApp:
    def __init__(
        self,
        config: ConfigManager,
        router: AIRouter,
        monitor: SystemMonitor,
        speaker: VoiceSpeaker,
        on_explicit_stop: Callable[[], None],
    ) -> None:
        self.config = config
        self.router = router
        self.monitor = monitor
        self.speaker = speaker
        self.on_explicit_stop = on_explicit_stop

        self._window = None
        self._tray_icon = None
        self._busy = False
        self._paused = False
        self._running = True
        self._hidden = False
        self._pinned = bool(self.config.get("app", "always_on_top", default=True))

        self._approval_event = threading.Event()
        self._approval_result: Optional[bool] = None
        self._pending_desc = ""

        self.accessibility = BlindControlEngine()
        self.bootstrap = LocalBootstrapManager(config=self.config, router=self.router, monitor=self.monitor)
        self.tools = PCToolExecutor(
            config=self.config,
            monitor=self.monitor,
            accessibility=self.accessibility,
            screen_vision_callback=self._vision_screen_narrate,
        )
        self.listener = VoiceListener(
            config=self.config,
            on_transcript=self._on_voice_transcript,
            on_status=self._on_voice_status,
        )
        self.dictation = LiveDictationManager(
            config=self.config,
            on_state_change=self._on_dictation_state,
            on_typed_text=self._on_dictation_typed,
        )
        self.call_watcher = IncomingCallWatcher(
            is_enabled_cb=lambda: bool(self.config.get("accessibility", "incoming_call_watcher", default=True)) and not self._paused,
            on_incoming_call=self._on_incoming_call,
            on_call_cleared=self._on_call_cleared,
        )
        self.focus_announcer = WindowFocusAnnouncer(
            engine=self.accessibility,
            is_enabled_cb=lambda: bool(self.config.get("accessibility", "announce_window_switches", default=False)) and not self._paused,
            speak_cb=lambda msg: self.speaker.speak(msg),
        )
        self.hotkeys = GlobalHotkeyManager(
            callbacks={
                "voice_toggle": self._hotkey_voice,
                "quick_type": self._hotkey_quick_type,
                "toggle_cockpit": self._hotkey_toggle_cockpit,
                "dismiss_mute": self._hotkey_dismiss_mute,
                "approve_action": self._hotkey_yes,
                "deny_action": self._hotkey_no,
                "emergency_stop": self._trigger_emergency_stop,
                "read_screen": lambda: self.send_message("/read"),
                "list_buttons": lambda: self.send_message("/buttons"),
                "toggle_dictation": self.toggle_dictation,
            }
        )

    # ------------------------------------------------------------------
    # Safe JS Dispatch
    # ------------------------------------------------------------------
    def _eval_js(self, code: str) -> None:
        win = self._window
        if win is None:
            return
        try:
            win.evaluate_js(code)
        except Exception as exc:
            logger.debug("evaluate_js skipped: %s", exc)

    def _earcon(self, kind: str) -> None:
        if not self.config.get("accessibility", "audio_earcons", default=True):
            return
        fn = getattr(AudioEarcons, kind, None)
        if fn:
            fn()

    def _ui_append(self, role: str, text: str, meta: str = "") -> None:
        ts = datetime.now().strftime("%H:%M")
        js = f"window.novaAppendMessage({json.dumps(role)}, {json.dumps(text)}, {json.dumps(meta)}, {json.dumps(ts)});"
        self._eval_js(js)

    def _ui_state(self, label: str) -> None:
        if self._paused:
            self._eval_js('window.novaSetState("PAUSED");')
        else:
            self._eval_js(f"window.novaSetState({json.dumps(label)});")

    def _ui_backend_sub(self) -> str:
        mode = self.config.get("ai", "backend_mode", default="local_first")
        local_m = self.config.get("ai", "local", "model", default="qwen3.5:4b")
        qm = "Quick Q&A" if self.config.get("ai", "quick_answer_mode", default=True) else "Full Mode"
        sub = f"Mode: {mode} | Model: {local_m} | {qm} | Blind & Call Control Ready"
        self._eval_js(f"window.novaSetBackendSub({json.dumps(sub)});")
        self._eval_js(f"window.novaSetQuickBadge({json.dumps(bool(self.config.get('ai', 'quick_answer_mode', default=True)))});")
        return sub

    # ------------------------------------------------------------------
    # JS API Bridge Methods (window.pywebview.api.*)
    # ------------------------------------------------------------------
    def on_hud_ready(self) -> None:
        self._ui_backend_sub()
        recent = self.config.get_recent_messages(limit=20)
        if not recent:
            self._ui_append(
                "assistant",
                "नमस्ते मालिक! Nova PC v4.0 (Quick-Answer Futuristic Cockpit) 24/7 तैयार है।\n"
                "• Quick Answers + Live Thinking Phases & ETA built-in!\n"
                "• Hotkeys: Ctrl+Alt+V (Voice) | Ctrl+Alt+D (Live Dictation) | Ctrl+Alt+R (Read Screen) | Ctrl+Alt+L (Buttons)\n"
                "• Incoming Call Watcher active for Phone Link, WhatsApp & Teams (Ctrl+Alt+Y Answer / Ctrl+Alt+N Decline).",
                meta="Ready",
            )
        else:
            for m in recent:
                self._ui_append(m["role"], m["content"], meta=m.get("provider", ""))

        if not self.config.get("app", "first_run_completed", default=False):
            self._eval_js("window.novaOpenSetup();")

    def toggle_quick_mode(self) -> bool:
        cur = bool(self.config.get("ai", "quick_answer_mode", default=True))
        nxt = not cur
        self.config.set("ai", "quick_answer_mode", nxt)
        self._ui_backend_sub()
        return nxt

    def toggle_dictation(self) -> bool:
        if self._paused:
            return False
        return self.dictation.toggle()

    def answer_call(self) -> None:
        res = self.call_watcher.answer_call()
        self._ui_append("system", res)
        self._earcon("success")

    def decline_call(self) -> None:
        res = self.call_watcher.decline_call()
        self._ui_append("system", res)

    def send_message(self, user_text: str) -> None:
        txt = (user_text or "").strip()
        if not txt:
            return
        low = txt.lower()

        if self._paused:
            if low == "resume":
                self._resume_from_emergency()
            else:
                self._ui_append("system", "Emergency Stop active. Type 'resume' to unlock.")
            return

        # Fast voice/slash intercepts for Calls & Live Dictation (instant — 0s wait)
        if low in ("/dictate", "start dictation", "start typing", "टाइपिंग शुरू करो"):
            self.dictation.toggle()
            return
        if low in ("stop dictation", "stop typing", "टाइपिंग बंद करो"):
            self.dictation.stop()
            return
        if low in ("/answer", "answer call", "pick up call", "answer", "कॉल उठाओ"):
            self.answer_call()
            return
        if low in ("/decline", "decline call", "reject call", "decline", "कॉल काटो"):
            self.decline_call()
            return
        if low in ("/hangup", "hang up", "end call", "कॉल बंद करो"):
            res = self.call_watcher.hang_up_call()
            self._ui_append("system", res)
            self.speaker.speak(res)
            return

        if self._busy:
            return
        self._busy = True
        self._ui_append("user", txt)
        self.config.add_message("user", txt)
        self._ui_state("THINKING")

        threading.Thread(target=self._process_turn, args=(txt,), daemon=True).start()

    def start_voice(self) -> None:
        if self._paused:
            return
        self._earcon("listening")
        self._ui_state("LISTENING")
        self.listener.listen_once_async()

    def stop_speaking(self) -> None:
        self.speaker.stop_speaking()
        self.dictation.stop()
        self._ui_state("24/7 ONLINE")

    def toggle_pin(self) -> bool:
        self._pinned = not self._pinned
        self.config.set("app", "always_on_top", self._pinned)
        if self._window:
            try:
                self._window.on_top = self._pinned
            except Exception:
                pass
        return self._pinned

    def hide_to_tray(self) -> None:
        self._hidden = True
        if self._window:
            try:
                self._window.hide()
            except Exception:
                pass

    def show_from_tray(self) -> None:
        self._hidden = False
        if self._window:
            try:
                self._window.show()
                self._window.restore()
            except Exception:
                pass

    def optimize_pc(self) -> None:
        self._ui_state("OPTIMIZING")

        def _work():
            flush = bool(self.config.get("system", "flush_dns_on_optimize", default=False))
            res = run_startup_optimization(flush_dns=flush)
            self._ui_append("system", res["summary"])
            self._earcon("success")
            self._ui_state("24/7 ONLINE")
            self.speaker.speak("मालिक, पीसी ऑप्टिमाइज़ हो गया है।", force_hindi=True)

        threading.Thread(target=_work, daemon=True).start()

    def test_hindi_greeting(self) -> None:
        self.speaker.speak_greeting()

    def open_pdf_guide(self) -> None:
        pdf = get_guide_pdf_path()
        if pdf.exists():
            if platform.system() == "Windows":
                os.startfile(str(pdf))  # type: ignore[attr-defined]
            else:
                subprocess.Popen(["xdg-open", str(pdf)])

    def get_bootstrap_info(self) -> Dict[str, Any]:
        info = self.monitor.get_static_pc_info()
        pdf_ok = "Bundled & Ready" if get_guide_pdf_path().exists() else "Auto-extracts on launch"
        summary = (
            f"PC Name         : {info['hostname']}\n"
            f"OS              : {info['os']}\n"
            f"CPU             : {info['processor']} ({info['cpu_cores_logical']} threads)\n"
            f"Detected RAM    : {info['ram_total_gb']} GB\n"
            f"Recommended LLM : {info['recommended_local_model']}\n"
            f"Offline PDF     : {pdf_ok} (docs/NovaPC_Complete_Guide.pdf)"
        )
        return {
            "summary": summary,
            "catalog": LOCAL_MODEL_CATALOG,
            "recommended_tag": self.config.get("ai", "local", "model", default=self.bootstrap.choose_best_model_for_pc()),
        }

    def run_zero_click_setup(self, model_tag: str) -> None:
        def _work():
            ok, msg = self.bootstrap.run_zero_click_setup(
                target_model=model_tag,
                progress_cb=lambda s: self._eval_js(f"window.novaSetWizStatus({json.dumps(s)});"),
            )
            self._eval_js(f"window.novaSetWizStatus({json.dumps(msg)});")
            self._ui_backend_sub()
            self._earcon("success" if ok else "error")
            if ok:
                self.speaker.speak("नमस्ते मालिक! लोकल एआई सर्वर पूरी तरह तैयार है।", force_hindi=True)

        threading.Thread(target=_work, daemon=True).start()

    def get_settings_payload(self) -> Dict[str, Any]:
        return {"settings": self.config.data, "catalog": LOCAL_MODEL_CATALOG}

    def save_settings_payload(self, d: Dict[str, Any]) -> bool:
        self.config.set("ai", "backend_mode", d.get("backend_mode", "local_first"))
        self.config.set("ai", "local", "base_url", d.get("local_url", "http://127.0.0.1:11434/v1/chat/completions"))
        self.config.set("ai", "local", "model", d.get("local_model", "qwen3.5:4b"))
        self.config.set("ai", "local", "read_timeout_seconds", int(d.get("local_timeout", 300)))
        self.config.set("ai", "local", "disable_thinking", bool(d.get("disable_thinking", True)))
        if "quick_answer_mode" in d:
            self.config.set("ai", "quick_answer_mode", bool(d["quick_answer_mode"]))

        keys = d.get("keys") or {}
        for k in ("gemini", "groq", "openrouter", "grok", "cloudflare"):
            self.config.set("ai", "providers", k, "api_key", keys.get(k, ""))
        self.config.set("ai", "providers", "cloudflare", "account_id", keys.get("cloudflare_account", ""))

        v = d.get("voice") or {}
        for vk in ("tts_enabled", "voice_mode", "hindi_voice", "english_voice", "wake_word_enabled", "greet_on_lid_open"):
            if vk in v:
                self.config.set("voice", vk, v[vk])

        acc = d.get("accessibility") or {}
        for ak in ("blind_mode_enabled", "audio_earcons", "announce_window_switches", "incoming_call_watcher", "thinking_audio_pulse"):
            if ak in acc:
                self.config.set("accessibility", ak, bool(acc[ak]))

        sy = d.get("system") or {}
        for sk in ("auto_start_with_windows", "run_24_7_watchdog", "auto_optimize_on_startup", "require_approval_for_guarded_tools"):
            if sk in sy:
                self.config.set("system", sk, bool(sy[sk]))
        perms = sy.get("permissions") or {}
        for pk, pv in perms.items():
            self.config.set("system", "permissions", pk, bool(pv))

        set_windows_autostart(bool(self.config.get("system", "auto_start_with_windows", default=True)))
        set_prevent_sleep(bool(self.config.get("system", "prevent_sleep_on_ac", default=False)))
        self._ui_backend_sub()
        self._ui_append("system", "Settings saved & applied.")
        return True

    def test_provider(self, name: str) -> None:
        def _work():
            ok, msg = self.router.test_provider(name)
            self._eval_js(f"window.novaSetAiStatus({json.dumps(msg)});")
            self._earcon("success" if ok else "error")

        threading.Thread(target=_work, daemon=True).start()

    def pull_local_model(self, tag: str) -> None:
        def _work():
            ok, msg = self.router.pull_ollama_model(
                tag,
                progress_cb=lambda s: self._eval_js(f"window.novaSetAiStatus({json.dumps(f'{tag}: {s}')});"),
            )
            self._eval_js(f"window.novaSetAiStatus({json.dumps(msg)});")
            self._earcon("success" if ok else "error")

        threading.Thread(target=_work, daemon=True).start()

    def resolve_approval(self, approved: bool) -> None:
        if not self._approval_event.is_set() and self._pending_desc:
            self._approval_result = bool(approved)
            self._approval_event.set()
            self._pending_desc = ""
            self._eval_js("window.novaShowPermission(false, '');")

    def stop_nova_pc(self) -> None:
        self._running = False
        self.speaker.speak("अलविदा मालिक, नोवा पीसी बंद हो रहा है।", force_hindi=True, priority=True)
        self.listener.stop_wake_listener()
        self.dictation.stop()
        self.call_watcher.stop()
        self.hotkeys.stop()
        self.focus_announcer.stop()
        if self._tray_icon:
            try:
                self._tray_icon.stop()
            except Exception:
                pass
        self.on_explicit_stop()
        time.sleep(0.8)
        if self._window:
            try:
                self._window.destroy()
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Call Watcher, Dictation & Hotkey Callbacks
    # ------------------------------------------------------------------
    def _on_incoming_call(self, source: str, title: str) -> None:
        self._earcon("incoming_call")
        self.show_from_tray()
        msg = f"INCOMING CALL ({source}): {title}"
        self._eval_js(f"window.novaShowCallBanner(true, {json.dumps(msg)});")
        self.speaker.speak(
            f"मालिक, {source} पर इनकमिंग कॉल आ रही है। उठाने के लिए Control Alt Y दबाएं, या काटने के लिए Control Alt N दबाएं।",
            force_hindi=True,
            priority=True,
        )

    def _on_call_cleared(self) -> None:
        self._eval_js("window.novaShowCallBanner(false, '');")

    def _on_dictation_state(self, active: bool, msg: str) -> None:
        self._eval_js(f"window.novaShowDictation({json.dumps(active)}, {json.dumps(msg)});")
        self._ui_state("DICTATING" if active else "24/7 ONLINE")
        self._earcon("listening" if active else "success")
        if active:
            self.speaker.speak("लाइव टाइपिंग शुरू हो गई है मालिक। बंद करने के लिए stop typing बोलें।", force_hindi=True)
        else:
            self.speaker.speak("टाइपिंग बंद हो गई है मालिक।", force_hindi=True)

    def _on_dictation_typed(self, text: str) -> None:
        self._eval_js(f"window.novaShowDictation(true, {json.dumps('DICTATING — Last typed: ' + text)});")

    def _on_voice_status(self, st: str) -> None:
        if "captured" in st.lower():
            self._earcon("heard")
        self._ui_state(st)

    def _on_voice_transcript(self, txt: str) -> None:
        self.send_message(txt)

    def _hotkey_voice(self) -> None:
        if self._paused:
            return
        self.show_from_tray()
        self.start_voice()

    def _hotkey_quick_type(self) -> None:
        self.show_from_tray()
        self._eval_js("window.novaFocusInput();")

    def _hotkey_toggle_cockpit(self) -> None:
        if self._hidden:
            self.show_from_tray()
        else:
            self.hide_to_tray()

    def _hotkey_dismiss_mute(self) -> None:
        self.speaker.stop_speaking()
        self.dictation.stop()
        self.hide_to_tray()

    def _hotkey_yes(self) -> None:
        if self.call_watcher.has_incoming_call:
            self.answer_call()
        else:
            self.resolve_approval(True)

    def _hotkey_no(self) -> None:
        if self.call_watcher.has_incoming_call:
            self.decline_call()
        else:
            self.resolve_approval(False)

    def _trigger_emergency_stop(self) -> None:
        self._paused = True
        self.speaker.stop_speaking()
        self.dictation.stop()
        self.resolve_approval(False)
        self._earcon("emergency_stop")
        self.show_from_tray()
        self._eval_js("window.novaShowPause(true);")
        self._ui_state("PAUSED")

    def _resume_from_emergency(self) -> None:
        self._paused = False
        self._eval_js("window.novaShowPause(false);")
        self._ui_state("24/7 ONLINE")
        self._ui_append("system", "Emergency Stop cleared. Nova PC is back online!")
        self._earcon("success")
        self.speaker.speak("नमस्ते मालिक, नोवा पीसी फिर से चालू है।", force_hindi=True)

    def _request_approval(self, tname: str, targs: Dict[str, Any]) -> bool:
        if not self.config.get("system", "require_approval_for_guarded_tools", default=True):
            return True
        self._approval_event.clear()
        self._approval_result = None
        desc = f"Approve '{tname}'? Args: {targs}"
        self._pending_desc = desc
        self.show_from_tray()
        self._earcon("approval_needed")
        self._ui_state("AWAITING APPROVAL")
        self._eval_js(f"window.novaShowPermission(true, {json.dumps(desc)});")
        self.speaker.speak(f"मालिक, क्या मैं {tname} चलाऊँ? अनुमति के लिए Control Alt Y दबाएं।", force_hindi=True)
        self._approval_event.wait(timeout=60.0)
        self._eval_js("window.novaShowPermission(false, '');")
        return bool(self._approval_result)

    # ------------------------------------------------------------------
    # Main AI Turn with Live Thinking Phases, ETA, Audio Pulse & Streaming
    # ------------------------------------------------------------------
    def _needs_pc_tools(self, user_text: str) -> bool:
        low = user_text.lower()
        return any(k in low for k in ACTION_KEYWORDS)

    def _process_turn(self, user_text: str) -> None:
        pulse_stop = threading.Event()
        try:
            slash = self.tools.try_slash_command(user_text)
            if slash:
                tname, tout = slash
                self.config.add_message("assistant", tout, provider=f"Tool:{tname}")
                self._ui_append("assistant", tout, meta=f"Tool: {tname}")
                self._earcon("success")
                self._ui_state("SPEAKING")
                self.speaker.speak(tout[:450])
                return

            # Start Live Thinking Phase Tracker (Phase 1/4)
            quick_mode = bool(self.config.get("ai", "quick_answer_mode", default=True))
            needs_tools = self._needs_pc_tools(user_text)
            self._eval_js(
                'window.novaStartThinking("Phase 1/4: Analyzing Question", "Preparing compact fast context...", 15, 10);'
            )

            # Soft background audio pulse every 12s while thinking (helps blind users know AI is still working)
            def _pulse_loop():
                while not pulse_stop.wait(12.0):
                    if self.config.get("accessibility", "thinking_audio_pulse", default=True):
                        self._earcon("thinking_pulse")

            threading.Thread(target=_pulse_loop, daemon=True).start()

            vmode = self.config.get("voice", "voice_mode", default="multi_voice")
            lang_rule = {
                "hindi_native": "Reply concisely in natural Devanagari Hindi addressing the owner as मालिक.",
                "hinglish": "Reply concisely in natural Indian Hinglish or Hindi addressing the owner as Malik.",
                "english_in": "Reply concisely in clear Indian English.",
                "multi_voice": "Match the user's language (Hindi, Hinglish, or English) and answer quickly and directly.",
            }.get(vmode, "")

            if quick_mode and not needs_tools:
                # Ultra-fast compact prompt for quick general Q&A (dramatically faster on CPU!)
                full_sys = (
                    "You are Nova PC, a fast, helpful personal AI assistant. "
                    "Give direct, clear, concise answers in 2-5 sentences unless asked for more. "
                    f"{lang_rule}"
                )
            else:
                base_sys = self.config.get("ai", "system_prompt", default="")
                full_sys = f"{base_sys}\n{lang_rule}\n\n{self.monitor.format_ai_context()}\n{TOOLS_SYSTEM_INSTRUCTIONS}"

            def _on_phase(phase: str, detail: str, pct: int, eta: int) -> None:
                self._eval_js(
                    f"window.novaUpdateThinking({json.dumps(phase)}, {json.dumps(detail)}, {int(pct)}, {int(eta)});"
                )

            def _on_token(_piece: str, full_so_far: str, tok_count: int, tps: float) -> None:
                # Don't flash raw <tool> JSON during streaming
                if "<tool>" not in full_so_far:
                    self._eval_js(
                        f"window.novaStreamToken({json.dumps(full_so_far)}, {int(tok_count)}, {float(tps):.2f});"
                    )

            history = self.config.get_recent_messages(limit=12)
            reply, provider = self.router.chat(
                user_text=user_text,
                history=history[:-1],
                system_prompt=full_sys,
                quick_mode=(quick_mode and not needs_tools),
                on_phase=_on_phase,
                on_token=_on_token,
            )

            tool_call = self.tools.parse_tool_call(reply)
            if tool_call:
                tname = str(tool_call.get("name", ""))
                targs = tool_call.get("args") or {}
                if tname in GUARDED_TOOLS:
                    if not self._request_approval(tname, targs):
                        self._eval_js('window.novaFinishThinking("system", "", "", "");')
                        self._ui_append("system", f"Action '{tname}' denied by owner.")
                        self.speaker.speak("ठीक है मालिक, एक्शन रद्द कर दिया गया।", force_hindi=True)
                        return

                _on_phase(f"Phase 3/4: Running {tname}", "Executing Windows PC action...", 82, 4)
                self._ui_state(f"RUNNING {tname}")
                tool_out = self.tools.execute(tname, targs)
                self._ui_append("system", f"[{tname}]\n{tool_out}")

                _on_phase("Phase 4/4: Summarizing Result", "Preparing short spoken answer...", 92, 4)
                followup_prompt = f"Tool '{tname}' returned:\n{tool_out}\n\nGive a short, clear spoken summary for the owner."
                reply, provider = self.router.chat(
                    user_text=followup_prompt,
                    history=history,
                    system_prompt=full_sys,
                    quick_mode=True,
                )

            _on_phase("Phase 4/4: Voice Ready", "Finishing response...", 100, 1)
            self.config.add_message("assistant", reply, provider=provider)
            ts = datetime.now().strftime("%H:%M")
            self._eval_js(
                f"window.novaFinishThinking('assistant', {json.dumps(reply)}, {json.dumps(provider)}, {json.dumps(ts)});"
            )
            self._earcon("success")
            self._ui_state("SPEAKING")
            self.speaker.speak(reply)
        except Exception as exc:
            logger.exception("Turn failed: %s", exc)
            self._earcon("error")
            self._eval_js('window.novaFinishThinking("system", "", "", "");')
            self._ui_append("system", f"Error: {exc}")
        finally:
            pulse_stop.set()
            self._busy = False
            self._ui_state("24/7 ONLINE")

    def _vision_screen_narrate(self, image_bytes: bytes, question: str) -> str:
        sys_p = "You are Nova PC narrating the Windows screen clearly for a user (including blind users)."
        reply, _ = self.router.chat(user_text=question, history=[], system_prompt=sys_p, image_bytes=image_bytes, quick_mode=True)
        return reply

    def _telemetry_loop(self) -> None:
        while self._running:
            try:
                s = self.monitor.get_snapshot()
                d0 = s["disks"][0] if s.get("disks") else {"percent": 0}
                batt = s["battery"]
                btxt = f"{int(batt['percent'])}% {'⚡' if batt['plugged'] else 'BAT'}" if batt["present"] and batt["percent"] is not None else "AC Power"
                temps = s.get("temperatures") or {}
                ttxt = f"{next(iter(temps.values()))}°C" if temps else "N/A"
                payload = {
                    "cpu_percent": s["cpu_percent"],
                    "ram_percent": s["ram_percent"],
                    "disk_percent": d0["percent"],
                    "net_down_mbps": s["net_down_mbps"],
                    "net_up_mbps": s["net_up_mbps"],
                    "ram_free_gb": s["ram_free_gb"],
                    "ram_total_gb": s["ram_total_gb"],
                    "battery_text": btxt,
                    "temp_text": ttxt,
                }
                self._eval_js(f"window.novaUpdateTelemetry({json.dumps(payload)});")
            except Exception:
                pass
            time.sleep(2.5)

    def _start_tray_icon(self) -> None:
        def _run():
            try:
                import pystray

                png = get_asset_path("icon.png")
                img = Image.open(png) if png.exists() else Image.new("RGB", (64, 64), color=(0, 229, 255))
                menu = pystray.Menu(
                    pystray.MenuItem("Open Futuristic Cockpit (Ctrl+Alt+H)", lambda _i, _m: self.show_from_tray(), default=True),
                    pystray.MenuItem("Toggle Live Dictation (Ctrl+Alt+D)", lambda _i, _m: self.toggle_dictation()),
                    pystray.MenuItem("Read Screen Aloud (Ctrl+Alt+R)", lambda _i, _m: self.send_message("/read")),
                    pystray.MenuItem("List Buttons Aloud (Ctrl+Alt+L)", lambda _i, _m: self.send_message("/buttons")),
                    pystray.MenuItem("Greet ('नमस्ते मालिक')", lambda _i, _m: self.speaker.speak_greeting()),
                    pystray.MenuItem("Open Offline PDF Manual", lambda _i, _m: self.open_pdf_guide()),
                    pystray.MenuItem("Optimize PC", lambda _i, _m: self.optimize_pc()),
                )
                self._tray_icon = pystray.Icon("NovaPC", img, "Nova PC v4.0 (24/7 Local-First)", menu)
                self._tray_icon.run()
            except Exception as exc:
                logger.debug("Tray icon unavailable: %s", exc)

        threading.Thread(target=_run, name="SystemTray", daemon=True).start()

    def run(self) -> None:
        import webview

        hud_file = _get_hud_index_path()
        self._window = webview.create_window(
            title="Nova PC v4.0 — Quick-Answer Futuristic Cockpit",
            url=hud_file.as_uri(),
            js_api=self,
            width=1150,
            height=750,
            min_size=(880, 600),
            background_color="#000000",
            on_top=self._pinned,
            frameless=False,
        )

        def _on_closing():
            if self._running:
                self.hide_to_tray()
                return False
            return True

        self._window.events.closing += _on_closing

        self.listener.start_wake_listener()
        self.focus_announcer.start()
        self.call_watcher.start()
        if self.config.get("system", "global_hotkeys_enabled", default=True):
            self.hotkeys.start()
        self._start_tray_icon()
        threading.Thread(target=self._telemetry_loop, name="TelemetryPush", daemon=True).start()

        if self.config.get("voice", "greet_on_startup", default=True):
            def _greet():
                time.sleep(1.0)
                if self.config.get("voice", "speak_system_brief_on_wake", default=False):
                    self.speaker.speak_greeting(with_brief=self.monitor.format_hindi_brief())
                else:
                    self.speaker.speak_greeting()

            threading.Thread(target=_greet, daemon=True).start()

        webview.start(gui="edgechromium" if platform.system() == "Windows" else None, debug=False)
