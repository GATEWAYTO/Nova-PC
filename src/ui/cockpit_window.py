from __future__ import annotations

"""
Nova PC v1.0.3 — Modular 4-Pop-Up Glass HUD, Custom Widget Studio, 10 Fonts,
Instant Phrase-by-Phrase Voice, Multi-Step Autonomous Agent & Dual-Mode Desktop AI.
"""

import ctypes
import json
import logging
import os
import platform
import re
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from PIL import Image

from src.ai.router import AIRouter
from src.ai.tools import PCToolExecutor, TOOLS_SYSTEM_INSTRUCTIONS
from src.config_manager import (
    ConfigManager,
    DEFAULT_SETTINGS,
    LOCAL_MODEL_CATALOG,
    list_available_fonts,
)
from src.paths import get_asset_path, get_bundle_dir, get_guide_pdf_path
from src.system.accessibility import AudioEarcons, BlindControlEngine, WindowFocusAnnouncer
from src.system.bootstrap import LocalBootstrapManager, VOSK_MODEL_CATALOG, check_windows_mic_permission, enable_windows_mic_permission_user
from src.system.call_watcher import IncomingCallWatcher
from src.system.dictation import LiveDictationManager
from src.system.hotkeys import GlobalHotkeyManager
from src.system.knowledge_base import LocalKnowledgeBase
from src.system.monitor import SystemMonitor
from src.system.optimizer import run_startup_optimization
from src.system.persistence import set_prevent_sleep, set_windows_autostart
from src.system.planner_memory import PlannerMemoryManager, PlannerReminderWatcher
from src.system.routines import RoutineManager
from src.system.widgets import WidgetManager
from src.voice.captions import LiveSpeakerCaptions
from src.voice.stt import VoiceListener, find_vosk_model_dir, list_microphones, probe_microphone
from src.voice.tts import BargeInMonitor, PhraseStreamSpeaker, VoiceSpeaker

logger = logging.getLogger("NovaPC.Cockpit")

GUARDED_TOOLS = {"run_terminal", "write_file", "download_file", "gui_action"}
VISUAL_BLOCK_RE = re.compile(
    r'<visual(?:\s+title="([^"]*)")?\s*>(.*?)</visual>', re.DOTALL | re.IGNORECASE
)
RAW_SVG_RE = re.compile(r"(<svg[\s\S]*?</svg>)", re.IGNORECASE)

ACTION_KEYWORDS = (
    "open ", "launch ", "play ", "pause", "next track", "previous track", "youtube", "subscribe",
    "like ", "comment", "volume", "brightness", "click ", "button", "screen", "read ", "window",
    "switch ", "minimize", "maximize", "close ", "type ", "clipboard", "terminal", "cmd",
    "download", "optimize", "organize", "sort ", "clean ", "status", "battery", "file", "folder",
    "find ", "search ", "create ", "write ", "call", "answer", "decline", "hang up", "dictat",
    "task", "planner", "remind", "schedule", "remember", "memory", "picture", "diagram",
    "flowchart", "draw ", "chart", "visual", "study mode", "gaming mode", "focus mode", "routine",
    "खोलो", "चलाओ", "क्लिक", "पढ़ो", "आवाज़", "कॉल", "बंद करो", "याद रखो", "चित्र",
)


def _get_hud_dir() -> Path:
    bundle = get_bundle_dir() / "src" / "ui" / "hud"
    if (bundle / "index.html").exists():
        return bundle
    return Path(__file__).resolve().parent / "hud"


def _get_screen_size() -> Tuple[int, int]:
    try:
        import webview

        if getattr(webview, "screens", None):
            sc = webview.screens[0]
            return int(sc.width), int(sc.height)
    except Exception:
        pass
    if platform.system() == "Windows":
        try:
            u32 = ctypes.windll.user32
            return int(u32.GetSystemMetrics(0)), int(u32.GetSystemMetrics(1))
        except Exception:
            pass
    return 1920, 1080


def compute_anchor_xy(
    anchor: str,
    width: int,
    height: int,
    screen_w: int,
    screen_h: int,
    margin: int = 16,
    custom_x: Optional[int] = None,
    custom_y: Optional[int] = None,
) -> Tuple[int, int]:
    """Compute exact desktop (x, y) for any of the 9 HUD panel placement anchors."""
    m = max(0, int(margin))
    usable_h = max(400, screen_h - 48)  # leave space for Windows taskbar
    if anchor == "custom" and custom_x is not None and custom_y is not None:
        return max(0, min(screen_w - 80, int(custom_x))), max(0, min(usable_h - 60, int(custom_y)))

    cx = max(m, (screen_w - width) // 2)
    cy = max(m, (usable_h - height) // 2)
    rx = max(m, screen_w - width - m)
    by = max(m, usable_h - height - m)

    mapping = {
        "top-left": (m, m),
        "top-center": (cx, m),
        "top-right": (rx, m),
        "left-middle": (m, cy),
        "right-middle": (rx, cy),
        "bottom-left": (m, by),
        "bottom-center": (cx, by),
        "bottom-right": (rx, by),
    }
    return mapping.get(anchor, (cx, by))


def _apply_win32_glass_opacity(window_title: str, opacity: float = 0.92) -> None:
    if platform.system() != "Windows":
        return
    try:
        alpha = max(165, min(255, int(opacity * 255)))
        user32 = ctypes.windll.user32
        hwnd = user32.FindWindowW(None, window_title)
        if not hwnd:
            return
        GWL_EXSTYLE = -20
        WS_EX_LAYERED = 0x00080000
        LWA_ALPHA = 0x02
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_LAYERED)
        user32.SetLayeredWindowAttributes(hwnd, 0, alpha, LWA_ALPHA)
    except Exception:
        pass


def _extract_visual_svg(text: str) -> Tuple[str, Optional[Tuple[str, str]]]:
    m = VISUAL_BLOCK_RE.search(text)
    if m:
        title = (m.group(1) or "Visual Diagram").strip()
        inner = m.group(2).strip()
        svg_m = RAW_SVG_RE.search(inner)
        svg = svg_m.group(1) if svg_m else inner
        clean = (text[: m.start()] + text[m.end() :]).strip()
        return clean or f"Here is the visual diagram for {title}.", (title, svg)
    svg_m = RAW_SVG_RE.search(text)
    if svg_m:
        svg = svg_m.group(1)
        clean = (text[: svg_m.start()] + text[svg_m.end() :]).strip()
        return clean or "Visual diagram displayed on the Visual Board.", ("Visual Diagram", svg)
    return text, None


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
        self._panel_windows: Dict[str, Any] = {}
        self._panel_titles: Dict[str, str] = {}
        self._widget_windows: Dict[str, Any] = {}
        self._tray_icon = None
        self._busy = False
        self._paused = False
        self._running = True
        self._hud_visible = True
        self._pinned = bool(self.config.get("app", "always_on_top", default=True))
        self._minimal_auto_hide_timer: Optional[threading.Timer] = None
        self._turn_cancel = threading.Event()

        self._approval_event = threading.Event()
        self._approval_result: Optional[bool] = None
        self._pending_desc = ""

        self.accessibility = BlindControlEngine()
        self.planner_memory = PlannerMemoryManager()
        self.widgets = WidgetManager()
        self.routines = RoutineManager()
        self.knowledge = LocalKnowledgeBase()
        self.bootstrap = LocalBootstrapManager(config=self.config, router=self.router, monitor=self.monitor)
        self.tools = PCToolExecutor(
            config=self.config,
            monitor=self.monitor,
            accessibility=self.accessibility,
            planner_memory=self.planner_memory,
            routines=self.routines,
            knowledge_base=self.knowledge,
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
        self.captions = LiveSpeakerCaptions(
            on_caption=self._on_live_caption,
            on_state=self._on_caption_state,
        )
        self.call_watcher = IncomingCallWatcher(
            is_enabled_cb=lambda: bool(self.config.get("accessibility", "incoming_call_watcher", default=True)) and not self._paused,
            on_incoming_call=self._on_incoming_call,
            on_call_cleared=self._on_call_cleared,
        )
        self.reminder_watcher = PlannerReminderWatcher(
            manager=self.planner_memory,
            on_due=self._on_task_due,
        )
        self.focus_announcer = WindowFocusAnnouncer(
            engine=self.accessibility,
            is_enabled_cb=lambda: bool(self.config.get("accessibility", "announce_window_switches", default=False)) and not self._paused,
            speak_cb=lambda msg: self.speaker.speak(msg),
        )
        self.barge_in = BargeInMonitor(
            config=self.config,
            speaker=self.speaker,
            on_barge_in=self._on_barge_in,
        )
        self.speaker.on_phrase_spoken = self._on_phrase_spoken
        self.speaker.on_queue_drained = self._on_speech_finished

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
                "select_text_action": self._hotkey_select_text,
            }
        )

    # ------------------------------------------------------------------
    # Multi-Window Broadcast & Appearance Helpers
    # ------------------------------------------------------------------
    def _eval_js(self, code: str) -> None:
        if self._window is not None:
            try:
                self._window.evaluate_js(code)
            except Exception:
                pass

    def _broadcast_js(self, code: str) -> None:
        self._eval_js(code)
        for win in list(self._panel_windows.values()) + list(self._widget_windows.values()):
            if win is not None:
                try:
                    win.evaluate_js(code)
                except Exception:
                    pass

    def _earcon(self, kind: str) -> None:
        if not self.config.get("accessibility", "audio_earcons", default=True):
            return
        fn = getattr(AudioEarcons, kind, None)
        if fn:
            fn()

    def _get_appearance_payload(self) -> Dict[str, Any]:
        fonts = list_available_fonts()
        fid = str(self.config.get("app", "font_id", default="scifi_cockpit"))
        custom_fam = str(self.config.get("app", "custom_font_family", default="") or "").strip()
        chosen = next((f for f in fonts if f["id"] == fid), fonts[0])
        font_face_css = ""
        if chosen.get("file_uri") and chosen.get("family"):
            font_face_css = f"@font-face {{ font-family: '{chosen['family']}'; src: url('{chosen['file_uri']}'); }}"
        font_css = f"'{custom_fam}', 'Segoe UI', sans-serif" if custom_fam else chosen["css"]
        return {
            "font_id": fid,
            "font_css": font_css,
            "font_face_css": font_face_css,
            "font_scale": str(self.config.get("app", "font_scale", default="normal")),
            "glass_opacity": float(self.config.get("app", "glass_opacity", default=0.92)),
            "hud_layout_mode": str(self.config.get("app", "hud_layout_mode", default="floating_4panel")),
        }

    def _apply_appearance_all(self) -> None:
        payload = self._get_appearance_payload()
        self._broadcast_js(f"window.novaApplyAppearance({json.dumps(payload)});")
        op = payload["glass_opacity"]
        _apply_win32_glass_opacity("Nova PC v1.0.3 — Modular Glass Cockpit", op)
        for title in self._panel_titles.values():
            _apply_win32_glass_opacity(title, op)

    def _ui_append(self, role: str, text: str, meta: str = "") -> None:
        ts = datetime.now().strftime("%H:%M")
        self._eval_js(
            f"window.novaAppendMessage({json.dumps(role)}, {json.dumps(text)}, {json.dumps(meta)}, {json.dumps(ts)});"
        )

    def _ui_state(self, label: str) -> None:
        st = "PAUSED" if self._paused else label
        self._broadcast_js(f"window.novaSetState({json.dumps(st)});")

    def _ui_live_speech(self, show: bool, text: str = "") -> None:
        self._broadcast_js(f"window.novaShowLiveSpeech({json.dumps(show)}, {json.dumps(text)});")

    def _ui_backend_sub(self) -> str:
        mode = self.config.get("ai", "backend_mode", default="local_first")
        local_m = self.config.get("ai", "local", "model", default="qwen3.5:2b")
        qm = "Quick Q&A" if self.config.get("ai", "quick_answer_mode", default=True) else "Full"
        sub = f"v1.0 • {mode} • {local_m} • {qm}"
        self._eval_js(f"window.novaSetBackendSub({json.dumps(sub)});")
        self._eval_js(f"window.novaSetQuickBadge({json.dumps(bool(self.config.get('ai', 'quick_answer_mode', default=True)))});")
        return sub

    def _sync_planner_memory_widgets(self) -> None:
        self._broadcast_js(f"window.novaRenderTasks({json.dumps(self.planner_memory.list_tasks())});")
        self._eval_js(f"window.novaRenderMemories({json.dumps(self.planner_memory.list_memories())});")
        self._broadcast_js(f"window.novaRenderWidgets({json.dumps(self.widgets.list_widgets())});")

    # ------------------------------------------------------------------
    # 4-Pop-Up Floating Desktop HUD Placement & Mode Manager
    # ------------------------------------------------------------------
    def _apply_hud_layout_mode(self) -> None:
        mode = str(self.config.get("app", "hud_layout_mode", default="floating_4panel"))
        panels_cfg = self.config.get("app", "hud_panels", default=DEFAULT_SETTINGS["app"]["hud_panels"])
        margin = int(self.config.get("app", "hud_margin", default=16))
        sw, sh = _get_screen_size()

        for pid, win in self._panel_windows.items():
            pc = (panels_cfg or {}).get(pid) or {}
            w = int(pc.get("width", 300))
            h = int(pc.get("height", 200))
            x, y = compute_anchor_xy(
                anchor=str(pc.get("anchor", "bottom-center")),
                width=w,
                height=h,
                screen_w=sw,
                screen_h=sh,
                margin=margin,
                custom_x=pc.get("x"),
                custom_y=pc.get("y"),
            )
            try:
                win.move(x, y)
            except Exception:
                pass
            try:
                if not self._hud_visible:
                    win.hide()
                elif mode == "floating_4panel" and pc.get("enabled", True):
                    win.show()
                elif mode == "minimal_popup":
                    win.hide()
                else:
                    win.hide()
            except Exception:
                pass

        if self._window is not None:
            try:
                if mode == "full_cockpit" and self._hud_visible:
                    self._window.show()
                    self._window.restore()
                elif mode in ("floating_4panel", "minimal_popup"):
                    self._window.hide()
            except Exception:
                pass

        self._sync_floating_widgets()
        self._apply_appearance_all()

    def _sync_floating_widgets(self) -> None:
        """Open or hide standalone floating custom widget pop-ups."""
        try:
            import webview
        except Exception:
            return
        mode = str(self.config.get("app", "hud_layout_mode", default="floating_4panel"))
        active_float_ids = set()
        hud_panel_uri = (_get_hud_dir() / "panel.html").as_uri()
        for w in self.widgets.list_widgets():
            if w.get("enabled") and w.get("dock") == "float":
                wid = str(w["id"])
                active_float_ids.add(wid)
                if wid not in self._widget_windows:
                    try:
                        title = f"Nova Widget - {w.get('title', wid)}"
                        win = webview.create_window(
                            title=title,
                            url=hud_panel_uri,
                            js_api=self,
                            width=int(w.get("width", 280)),
                            height=int(w.get("height", 190)),
                            x=int(w.get("x", 120)),
                            y=int(w.get("y", 140)),
                            background_color="#040c16",
                            on_top=self._pinned,
                            frameless=True,
                            easy_drag=False,
                        )
                        self._attach_drag_saver(win, widget_id=wid)
                        self._widget_windows[wid] = win
                    except Exception as exc:
                        logger.debug("Floating widget creation skipped: %s", exc)
                else:
                    try:
                        if self._hud_visible and mode != "minimal_popup":
                            self._widget_windows[wid].show()
                        else:
                            self._widget_windows[wid].hide()
                    except Exception:
                        pass

        for wid in list(self._widget_windows.keys()):
            if wid not in active_float_ids:
                try:
                    self._widget_windows[wid].destroy()
                except Exception:
                    pass
                self._widget_windows.pop(wid, None)

    def _attach_drag_saver(self, win: Any, panel_id: Optional[str] = None, widget_id: Optional[str] = None) -> None:
        def _on_moved(x: int, y: int) -> None:
            if not self.config.get("app", "hud_drag_unlocked", default=True):
                return
            if panel_id:
                self.config.set("app", "hud_panels", panel_id, "x", int(x))
                self.config.set("app", "hud_panels", panel_id, "y", int(y))
                self.config.set("app", "hud_panels", panel_id, "anchor", "custom")
            elif widget_id:
                self.widgets.update_widget(widget_id, {"x": int(x), "y": int(y)})

        try:
            win.events.moved += _on_moved
        except Exception:
            pass

    def _show_minimal_speech_popup(self, text: str) -> None:
        if self._minimal_auto_hide_timer:
            self._minimal_auto_hide_timer.cancel()
            self._minimal_auto_hide_timer = None
        self._ui_live_speech(True, text)
        mode = str(self.config.get("app", "hud_layout_mode", default="floating_4panel"))
        if mode == "minimal_popup" and "bottom_orb" in self._panel_windows:
            try:
                self._panel_windows["bottom_orb"].show()
            except Exception:
                pass

    def _schedule_minimal_popup_hide(self, delay: float = 5.0) -> None:
        if self._minimal_auto_hide_timer:
            self._minimal_auto_hide_timer.cancel()

        def _hide():
            self._ui_live_speech(False, "")
            if str(self.config.get("app", "hud_layout_mode", default="floating_4panel")) == "minimal_popup":
                if "bottom_orb" in self._panel_windows:
                    try:
                        self._panel_windows["bottom_orb"].hide()
                    except Exception:
                        pass

        self._minimal_auto_hide_timer = threading.Timer(delay, _hide)
        self._minimal_auto_hide_timer.daemon = True
        self._minimal_auto_hide_timer.start()

    # ------------------------------------------------------------------
    # JS API Bridge Methods (window.pywebview.api.*)
    # ------------------------------------------------------------------
    def on_hud_ready(self) -> None:
        self._ui_backend_sub()
        self._apply_appearance_all()
        self._sync_planner_memory_widgets()
        recent = self.config.get_recent_messages(limit=18)
        if not recent:
            self._ui_append(
                "assistant",
                "नमस्ते मालिक! Nova PC v1.0.3 तैयार है।\n"
                "• 4-Pop-Up See-Through Desktop HUD (real desktop visible in the middle!)\n"
                "• 10 Built-In Fonts + Custom Widget Studio (add/dock/float widgets anytime)\n"
                "• Instant 'Working on it' + Phrase-by-Phrase Streaming Voice + Multi-Step Agent Loop\n"
                "• 11 Global Hotkeys: Ctrl+Alt+V (Voice) | Ctrl+Alt+H (Toggle HUD) | Ctrl+Alt+A (Select-Text AI)",
                meta="v1.0 Ready",
            )
        else:
            for m in recent:
                self._ui_append(m["role"], m["content"], meta=m.get("provider", ""))

        if not self.config.get("app", "first_run_completed", default=False):
            self.open_full_cockpit()
            self._eval_js("window.novaOpenSetup();")
        else:
            self._apply_hud_layout_mode()

    def on_popup_ready(self, panel_type: str = "", widget_id: str = "") -> None:
        self._apply_appearance_all()
        self._sync_planner_memory_widgets()
        return
        self._apply_appearance_all()
        self._sync_planner_memory_widgets()

    def open_full_cockpit(self) -> None:
        if self._window is not None:
            try:
                self._window.show()
                self._window.restore()
            except Exception:
                pass

    def open_settings_from_popup(self) -> None:
        self.open_full_cockpit()
        self._eval_js("openSettingsModal('appearance');")

    def open_widget_studio_from_popup(self) -> None:
        self.open_full_cockpit()
        self._eval_js("openWidgetStudio();")

    def close_floating_widget(self, widget_id: str) -> None:
        self.widgets.update_widget(widget_id, {"enabled": False})
        self._sync_floating_widgets()
        self._sync_planner_memory_widgets()

    def cycle_hud_layout_mode(self) -> str:
        order = ["floating_4panel", "minimal_popup", "full_cockpit"]
        cur = str(self.config.get("app", "hud_layout_mode", default="floating_4panel"))
        nxt = order[(order.index(cur) + 1) % len(order)] if cur in order else "floating_4panel"
        self.config.set("app", "hud_layout_mode", nxt)
        self._hud_visible = True
        self._apply_hud_layout_mode()
        self._ui_append("system", f"HUD Layout switched to: {nxt}")
        return nxt

    def reset_hud_layout(self) -> bool:
        self.config.set("app", "hud_panels", DEFAULT_SETTINGS["app"]["hud_panels"])
        self.config.set("app", "hud_margin", 16)
        self._apply_hud_layout_mode()
        return True

    # Widget Studio API
    def get_widget_studio_data(self) -> Dict[str, Any]:
        return {"templates": self.widgets.get_templates(), "widgets": self.widgets.list_widgets()}

    def add_widget(self, wtype: str, title: str, dock: str, cfg: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        self.widgets.add_widget(wtype, title, dock, cfg)
        self._sync_floating_widgets()
        self._sync_planner_memory_widgets()
        self._earcon("success")
        return self.widgets.list_widgets()

    def update_widget(self, widget_id: str, patch: Dict[str, Any]) -> List[Dict[str, Any]]:
        self.widgets.update_widget(widget_id, patch)
        self._sync_floating_widgets()
        self._sync_planner_memory_widgets()
        return self.widgets.list_widgets()

    def delete_widget(self, widget_id: str) -> List[Dict[str, Any]]:
        self.widgets.delete_widget(widget_id)
        self._sync_floating_widgets()
        self._sync_planner_memory_widgets()
        return self.widgets.list_widgets()

    def reset_widgets(self) -> List[Dict[str, Any]]:
        self.widgets.reset_defaults()
        self._sync_floating_widgets()
        self._sync_planner_memory_widgets()
        return self.widgets.list_widgets()

    def notify_timer_done(self, msg: str) -> None:
        self._earcon("approval_needed")
        self._show_minimal_speech_popup(msg)
        self._ui_append("system", f"⏱ {msg}")
        self.speaker.speak(msg, priority=True)

    # Knowledge Base API
    def sync_knowledge_base(self) -> Dict[str, Any]:
        res = self.knowledge.sync_folder()
        res["docs"] = self.knowledge.list_documents()
        return res

    # Select-Text In-Place AI API
    def run_select_text_action(self, action: str, text: str) -> None:
        prompts = {
            "explain": f"Explain this clearly and concisely:\n\n{text}",
            "summarize": f"Summarize this in 3 short bullet points:\n\n{text}",
            "translate_hi": f"Translate this into natural, clear Hindi (return only the translation):\n\n{text}",
            "translate_en": f"Translate this into clear, natural English (return only the translation):\n\n{text}",
            "fix_grammar": f"Fix grammar, spelling, and clarity while keeping the exact meaning (return only the corrected text):\n\n{text}",
        }
        p = prompts.get(action, prompts["explain"])

        def _work():
            try:
                reply, _ = self.router.chat(
                    user_text=p,
                    history=[],
                    system_prompt="You are Nova PC v1.0.3 In-Place Text Assistant. Be fast, clean, and direct.",
                    quick_mode=True,
                )
                self._eval_js(f"window.novaSetSelectResult({json.dumps(reply)});")
            except Exception as exc:
                self._eval_js(f"window.novaSetSelectResult({json.dumps(f'Error: {exc}')});")

        threading.Thread(target=_work, daemon=True).start()

    def paste_text_in_place(self, text: str) -> None:
        def _paste():
            try:
                import pyperclip
                import pyautogui

                pyperclip.copy(text)
                self.hide_to_tray()
                time.sleep(0.35)
                pyautogui.hotkey("ctrl", "v")
            except Exception as exc:
                logger.warning("In-place paste failed: %s", exc)

        threading.Thread(target=_paste, daemon=True).start()

    # Planner & Memory API
    def get_planner_tasks(self) -> List[Dict[str, Any]]:
        return self.planner_memory.list_tasks()

    def add_planner_task(self, title: str, due_time: str = "") -> List[Dict[str, Any]]:
        if (title or "").strip():
            self.planner_memory.add_task(title, due_time)
            self._earcon("success")
        self._sync_planner_memory_widgets()
        return self.planner_memory.list_tasks()

    def toggle_planner_task(self, task_id: int) -> List[Dict[str, Any]]:
        self.planner_memory.toggle_task(int(task_id))
        self._sync_planner_memory_widgets()
        return self.planner_memory.list_tasks()

    def delete_planner_task(self, task_id: int) -> List[Dict[str, Any]]:
        self.planner_memory.delete_task(int(task_id))
        self._sync_planner_memory_widgets()
        return self.planner_memory.list_tasks()

    def get_memories(self) -> List[Dict[str, Any]]:
        return self.planner_memory.list_memories()

    def add_memory(self, fact: str) -> List[Dict[str, Any]]:
        if (fact or "").strip():
            self.planner_memory.add_memory(fact)
            self._earcon("success")
        self._sync_planner_memory_widgets()
        return self.planner_memory.list_memories()

    def delete_memory(self, memory_id: int) -> List[Dict[str, Any]]:
        self.planner_memory.delete_memory(int(memory_id))
        self._sync_planner_memory_widgets()
        return self.planner_memory.list_memories()

    def toggle_quick_mode(self) -> bool:
        nxt = not bool(self.config.get("ai", "quick_answer_mode", default=True))
        self.config.set("ai", "quick_answer_mode", nxt)
        self._ui_backend_sub()
        return nxt

    def toggle_dictation(self) -> bool:
        if self._paused:
            return False
        return self.dictation.toggle()

    def toggle_captions(self) -> bool:
        if self._paused:
            return False
        return self.captions.toggle()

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

        if low in ("/dictate", "start dictation", "start typing", "टाइपिंग शुरू करो"):
            self.dictation.toggle()
            return
        if low in ("stop dictation", "stop typing", "टाइपिंग बंद करो"):
            self.dictation.stop()
            return
        if low in ("/captions", "start captions", "stop captions", "live captions"):
            self.captions.toggle()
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

        # Direct voice routine match ("Study Mode", "Gaming Mode", etc.)
        matched_routine = self.routines.match_voice_trigger(txt)
        if matched_routine and not txt.startswith("/"):
            txt = f"/routine {matched_routine}"

        if self._busy:
            return
        self._busy = True
        self._turn_cancel.clear()
        self._ui_append("user", txt)
        self.config.add_message("user", txt)
        self._ui_state("THINKING")

        threading.Thread(target=self._process_turn, args=(txt,), daemon=True).start()

    def start_voice(self) -> None:
        if self._paused:
            return
        self._earcon("listening")
        self._ui_state("LISTENING")
        self._show_minimal_speech_popup("Listening, Malik...")
        self.listener.listen_once_async()

    def stop_speaking(self) -> None:
        self._turn_cancel.set()
        self.speaker.stop_speaking()
        self.dictation.stop()
        self._ui_state("24/7 ONLINE")

    def toggle_maximize(self) -> bool:
        if self._window is None:
            return False
        self._maximized = not getattr(self, '_maximized', False)
        try:
            if self._maximized:
                self._window.maximize()
            else:
                self._window.restore()
        except Exception:
            pass
        return self._maximized

    def toggle_pin(self) -> bool:
        self._pinned = not self._pinned
        self.config.set("app", "always_on_top", self._pinned)
        for win in [self._window] + list(self._panel_windows.values()) + list(self._widget_windows.values()):
            if win is not None:
                try:
                    win.on_top = self._pinned
                except Exception:
                    pass
        return self._pinned

    def hide_to_tray(self) -> None:
        self._hud_visible = False
        for win in [self._window] + list(self._panel_windows.values()) + list(self._widget_windows.values()):
            if win is not None:
                try:
                    win.hide()
                except Exception:
                    pass

    def show_from_tray(self) -> None:
        self._hud_visible = True
        mode = str(self.config.get("app", "hud_layout_mode", default="floating_4panel"))
        if mode == "minimal_popup":
            self._show_minimal_speech_popup("Nova PC v1.0.3 Ready — speak or type below.")
        else:
            self._apply_hud_layout_mode()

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
        vram = self.bootstrap.detect_nvidia_vram_gb()
        best = self.bootstrap.choose_best_model_for_pc()
        gpu_line = f"NVIDIA {vram} GB VRAM (Safe f16 KV Cache — Zero Gibberish)" if vram > 0 else "CPU-Only Mode (Zero-GPU Ready)"
        pdf_ok = "Bundled & Ready" if get_guide_pdf_path().exists() else "Auto-extracts on launch"
        summary = (
            f"Version         : Nova PC v1.0.3\n"
            f"PC Name         : {info['hostname']}\n"
            f"OS              : {info['os']}\n"
            f"CPU             : {info['processor']} ({info['cpu_cores_logical']} threads)\n"
            f"Detected RAM    : {info['ram_total_gb']} GB\n"
            f"GPU Detection   : {gpu_line}\n"
            f"Recommended LLM : {best}\n"
            f"Offline PDF     : {pdf_ok} (docs/NovaPC_Complete_Guide.pdf)"
        )
        vosk_dir = find_vosk_model_dir(preferred_name=str(self.config.get("voice", "vosk_model", default="") or "") or None)
        mic_perm = check_windows_mic_permission()
        mics = [{"index": idx, "name": name} for idx, name in list_microphones()]
        return {
            "summary": summary,
            "catalog": LOCAL_MODEL_CATALOG,
            "recommended_tag": best,
            "vosk_catalog": VOSK_MODEL_CATALOG,
            "vosk_installed": vosk_dir.name if vosk_dir else "",
            "selected_vosk": str(self.config.get("voice", "vosk_model", default="vosk-model-small-en-in-0.4") or "vosk-model-small-en-in-0.4"),
            "microphones": mics,
            "selected_mic": self.config.get("voice", "mic_device_index", default=None),
            "mic_permission": mic_perm,
        }

    def run_vosk_setup(self, model_id: str) -> None:
        def _work():
            ok, msg = self.bootstrap.run_vosk_setup(
                model_id=model_id,
                progress_cb=lambda s: self._eval_js(f"window.novaSetVoskStatus({json.dumps(s)});"),
            )
            self.listener.reset_vosk_model()
            self._eval_js(f"window.novaSetVoskStatus({json.dumps(msg)});")
            self._earcon("success" if ok else "error")
            if ok:
                self.speaker.speak("मालिक, ऑफलाइन वॉइस इनपुट तैयार है! अब आप बिना रुकावट मुझसे बात कर सकते हैं।", force_hindi=True)

        threading.Thread(target=_work, daemon=True).start()

    def set_mic_device(self, mic_index: Any) -> bool:
        val = None if mic_index in (None, "", "default") else int(mic_index)
        self.config.set("voice", "mic_device_index", val)
        return True

    def test_and_register_mic(self) -> None:
        def _work():
            self._eval_js('window.novaSetVoskStatus("Enabling Windows Desktop Mic permission & listening for 1.2s... Speak now!");')
            enable_windows_mic_permission_user()
            dev_idx = self.config.get("voice", "mic_device_index", default=None)
            res = probe_microphone(device_index=dev_idx, duration=1.2)
            perm = check_windows_mic_permission()
            status_txt = f"{res['message']} | {perm['detail']}"
            self._eval_js(f"window.novaSetVoskStatus({json.dumps(status_txt)});")
            self._earcon("success" if res.get("ok") else "error")

        threading.Thread(target=_work, daemon=True).start()

    def open_windows_mic_privacy(self) -> None:
        if platform.system() == "Windows":
            try:
                os.startfile("ms-settings:privacy-microphone")  # type: ignore[attr-defined]
            except Exception:
                subprocess.Popen(["cmd", "/c", "start", "ms-settings:privacy-microphone"])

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
                self.speaker.speak("नमस्ते मालिक! नोवा पीसी वर्जन 1 लोकल एआई सर्वर तैयार है।", force_hindi=True)

        threading.Thread(target=_work, daemon=True).start()

    def get_settings_payload(self) -> Dict[str, Any]:
        return {
            "settings": self.config.data,
            "catalog": LOCAL_MODEL_CATALOG,
            "fonts": list_available_fonts(),
        }

    def save_settings_payload(self, d: Dict[str, Any]) -> bool:
        app_d = d.get("app") or {}
        for ak in ("font_id", "font_scale", "custom_font_family", "glass_opacity", "hud_layout_mode", "hud_margin", "hud_drag_unlocked"):
            if ak in app_d:
                self.config.set("app", ak, app_d[ak])
        if isinstance(app_d.get("hud_panels"), dict):
            for pid, pcfg in app_d["hud_panels"].items():
                if isinstance(pcfg, dict):
                    if "enabled" in pcfg:
                        self.config.set("app", "hud_panels", pid, "enabled", bool(pcfg["enabled"]))
                    if "anchor" in pcfg:
                        self.config.set("app", "hud_panels", pid, "anchor", str(pcfg["anchor"]))

        self.config.set("ai", "backend_mode", d.get("backend_mode", "local_first"))
        self.config.set("ai", "local", "base_url", d.get("local_url", "http://127.0.0.1:11434/v1/chat/completions"))
        self.config.set("ai", "local", "model", d.get("local_model", "qwen3.5:2b"))
        self.config.set("ai", "local", "read_timeout_seconds", int(d.get("local_timeout", 300)))
        self.config.set("ai", "local", "disable_thinking", bool(d.get("disable_thinking", True)))
        if "flash_attention" in d:
            self.config.set("ai", "local", "flash_attention", bool(d["flash_attention"]))
        if "quick_answer_mode" in d:
            self.config.set("ai", "quick_answer_mode", bool(d["quick_answer_mode"]))
        if "max_agent_steps" in d:
            self.config.set("ai", "max_agent_steps", max(1, min(10, int(d["max_agent_steps"]))))

        keys = d.get("keys") or {}
        for k in ("gemini", "groq", "openai", "anthropic", "openrouter", "grok", "cloudflare"):
            if k in keys:
                self.config.set("ai", "providers", k, "api_key", keys.get(k, ""))
        if "cloudflare_account" in keys:
            self.config.set("ai", "providers", "cloudflare", "account_id", keys.get("cloudflare_account", ""))

        v = d.get("voice") or {}
        for vk in (
            "tts_enabled", "instant_ack_enabled", "phrase_streaming_tts", "barge_in_enabled",
            "continuous_conversation", "voice_mode", "hindi_voice", "english_voice",
            "wake_word_enabled", "greet_on_lid_open",
        ):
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
        self._apply_hud_layout_mode()
        self._ui_append("system", "Settings, Font & HUD Placement saved and applied.")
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
        self.captions.stop()
        self.barge_in.stop()
        self.call_watcher.stop()
        self.reminder_watcher.stop()
        self.hotkeys.stop()
        self.focus_announcer.stop()
        if self._tray_icon:
            try:
                self._tray_icon.stop()
            except Exception:
                pass
        self.on_explicit_stop()
        time.sleep(0.7)
        for win in list(self._panel_windows.values()) + list(self._widget_windows.values()) + [self._window]:
            if win is not None:
                try:
                    win.destroy()
                except Exception:
                    pass

    # ------------------------------------------------------------------
    # Event Callbacks
    # ------------------------------------------------------------------
    def _on_phrase_spoken(self, phrase: str) -> None:
        self._show_minimal_speech_popup(phrase)

    def _on_speech_finished(self) -> None:
        self._schedule_minimal_popup_hide(delay=5.0)
        if (
            self._running
            and not self._paused
            and not self._busy
            and self.config.get("voice", "continuous_conversation", default=False)
        ):
            time.sleep(0.4)
            self.start_voice()

    def _on_barge_in(self) -> None:
        self._turn_cancel.set()
        self._ui_state("INTERRUPTED — LISTENING")
        self.start_voice()

    def _on_live_caption(self, text: str) -> None:
        self._eval_js(f"window.novaShowCaption(true, {json.dumps('LIVE CAPTIONS: ' + text)});")
        self._show_minimal_speech_popup("💬 " + text)

    def _on_caption_state(self, active: bool, msg: str) -> None:
        self._eval_js(f"window.novaShowCaption({json.dumps(active)}, {json.dumps(msg)});")
        if not active:
            self._ui_append("system", msg)

    def _on_task_due(self, task: Dict[str, Any]) -> None:
        self._earcon("approval_needed")
        msg = f"⏰ REMINDER: {task['title']} ({task['due_time']})"
        self._show_minimal_speech_popup(msg)
        self._ui_append("system", msg)
        self.speaker.speak(f"मालिक, रिमाइंडर है: {task['title']}", force_hindi=True, priority=True)

    def _on_incoming_call(self, source: str, title: str) -> None:
        self._earcon("incoming_call")
        self.open_full_cockpit()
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
        self.start_voice()

    def _hotkey_quick_type(self) -> None:
        self.open_full_cockpit()
        self._eval_js("window.novaFocusInput();")

    def _hotkey_toggle_cockpit(self) -> None:
        if self._hud_visible:
            self.hide_to_tray()
        else:
            self.show_from_tray()

    def _hotkey_dismiss_mute(self) -> None:
        self.stop_speaking()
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

    def _hotkey_select_text(self) -> None:
        """Ctrl+Alt+A: Copy currently selected text in any Windows app & open In-Place AI bar."""
        def _capture():
            captured = ""
            try:
                import pyautogui
                import pyperclip

                pyautogui.hotkey("ctrl", "c")
                time.sleep(0.18)
                captured = str(pyperclip.paste() or "").strip()
            except Exception as exc:
                logger.debug("Select-text capture fallback: %s", exc)
            self.open_full_cockpit()
            self._eval_js(f"window.novaOpenSelectText({json.dumps(captured)});")

        threading.Thread(target=_capture, daemon=True).start()

    def _trigger_emergency_stop(self) -> None:
        self._paused = True
        self.stop_speaking()
        self.resolve_approval(False)
        self._earcon("emergency_stop")
        self.open_full_cockpit()
        self._eval_js("window.novaShowPause(true);")
        self._ui_state("PAUSED")

    def _resume_from_emergency(self) -> None:
        self._paused = False
        self._eval_js("window.novaShowPause(false);")
        self._ui_state("24/7 ONLINE")
        self._ui_append("system", "Emergency Stop cleared. Nova PC v1.0.3 is back online!")
        self._earcon("success")
        self.speaker.speak("नमस्ते मालिक, नोवा पीसी फिर से चालू है।", force_hindi=True)

    def _request_approval(self, tname: str, targs: Dict[str, Any]) -> bool:
        if not self.config.get("system", "require_approval_for_guarded_tools", default=True):
            return True
        self._approval_event.clear()
        self._approval_result = None
        desc = f"Approve '{tname}'? Args: {targs}"
        self._pending_desc = desc
        self.open_full_cockpit()
        self._earcon("approval_needed")
        self._ui_state("AWAITING APPROVAL")
        self._eval_js(f"window.novaShowPermission(true, {json.dumps(desc)});")
        self.speaker.speak(f"मालिक, क्या मैं {tname} चलाऊँ? अनुमति के लिए Control Alt Y दबाएं।", force_hindi=True)
        self._approval_event.wait(timeout=60.0)
        self._eval_js("window.novaShowPermission(false, '');")
        return bool(self._approval_result)

    # ------------------------------------------------------------------
    # Main AI Turn: Instant "Working on it", Phrase-by-Phrase Voice & Multi-Step Agent Loop
    # ------------------------------------------------------------------
    def _needs_pc_tools(self, user_text: str) -> bool:
        low = user_text.lower()
        return any(k in low for k in ACTION_KEYWORDS)

    def _process_turn(self, user_text: str) -> None:
        pulse_stop = threading.Event()
        try:
            low = user_text.lower()
            is_diagram_cmd = low.startswith("/diagram ")
            is_askdoc_cmd = low.startswith("/askdoc ")
            is_clipai_cmd = low.startswith("/clipai") or "what i copied" in low or "my clipboard" in low

            prompt_text = user_text
            extra_kb_ctx = ""

            if is_diagram_cmd:
                topic = user_text[9:].strip()
                ack = self.speaker.speak_instant_ack(user_text)
                self._show_minimal_speech_popup(ack)
                prompt_text = (
                    f"Explain '{topic}' clearly in 3 short sentences AND draw a clean dark-theme SVG diagram "
                    f'(viewBox="0 0 640 360", background #040d17, cyan #00e5ff shapes & white labels) '
                    f'inside <visual title="{topic}"><svg viewBox="0 0 640 360" xmlns="http://www.w3.org/2000/svg">...</svg></visual>.'
                )
            elif is_askdoc_cmd:
                q = user_text[8:].strip()
                extra_kb_ctx = self.knowledge.format_context_for_query(q)
                if not extra_kb_ctx:
                    msg = "No matching offline documents found in NovaPC/knowledge/. Drop PDF, DOCX, or TXT files there first."
                    self._ui_append("assistant", msg, meta="Knowledge Vault")
                    self.speaker.speak(msg, notify_done=True)
                    return
                prompt_text = f"Answer using the offline local document excerpts:\n{q}"
            elif is_clipai_cmd:
                clip = self.accessibility.read_clipboard()
                prompt_text = f"The owner copied this text to their clipboard:\n{clip}\n\nExplain or summarize it clearly and concisely."
            else:
                slash = self.tools.try_slash_command(user_text)
                if slash:
                    tname, tout = slash
                    self.config.add_message("assistant", tout, provider=f"Tool:{tname}")
                    self._ui_append("assistant", tout, meta=f"Tool: {tname}")
                    self._sync_planner_memory_widgets()
                    self._earcon("success")
                    self._ui_state("SPEAKING")
                    self.speaker.speak(tout[:450], notify_done=True)
                    return

            needs_tools = self._needs_pc_tools(user_text) or is_diagram_cmd
            if needs_tools and not is_diagram_cmd:
                # Instant spoken acknowledgment BEFORE planning!
                ack = self.speaker.speak_instant_ack(user_text)
                self._ui_state("WORKING ON IT")
                self._show_minimal_speech_popup(ack)

            quick_mode = bool(self.config.get("ai", "quick_answer_mode", default=True)) and not is_diagram_cmd
            self._eval_js(
                'window.novaStartThinking("Phase 1/4: Analyzing Request", "Preparing local context & memory vault...", 15, 8);'
            )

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
            mem_block = self.planner_memory.format_memory_prompt()

            if quick_mode and not needs_tools:
                full_sys = (
                    "You are Nova PC v1.0.3, a fast personal AI assistant. Give direct, natural spoken answers in 2-5 short sentences. "
                    f"{lang_rule}\n{mem_block}\n{extra_kb_ctx}"
                )
            else:
                base_sys = self.config.get("ai", "system_prompt", default="")
                plan_block = self.planner_memory.format_planner_prompt()
                full_sys = f"{base_sys}\n{lang_rule}\n{mem_block}\n{plan_block}\n{extra_kb_ctx}\n\n{self.monitor.format_ai_context()}\n{TOOLS_SYSTEM_INSTRUCTIONS}"

            def _on_phase(phase: str, detail: str, pct: int, eta: int) -> None:
                self._eval_js(
                    f"window.novaUpdateThinking({json.dumps(phase)}, {json.dumps(detail)}, {int(pct)}, {int(eta)});"
                )

            phrase_enabled = bool(self.config.get("voice", "phrase_streaming_tts", default=True)) and not needs_tools
            phrase_speaker = PhraseStreamSpeaker(self.speaker, enabled=phrase_enabled)

            def _on_token(piece: str, full_so_far: str, tok_count: int, tps: float) -> None:
                if self._turn_cancel.is_set():
                    return
                if "<tool>" not in full_so_far and "<visual" not in full_so_far and "<svg" not in full_so_far:
                    self._eval_js(
                        f"window.novaStreamToken({json.dumps(full_so_far)}, {int(tok_count)}, {float(tps):.2f});"
                    )
                    self._show_minimal_speech_popup(full_so_far[-220:])
                    phrase_speaker.feed(piece)

            history = list(self.config.get_recent_messages(limit=12)[:-1])
            reply, provider = self.router.chat(
                user_text=prompt_text,
                history=history,
                system_prompt=full_sys,
                quick_mode=(quick_mode and not needs_tools),
                on_phase=_on_phase,
                on_token=_on_token,
            )

            # Autonomous Multi-Step Agent Loop (up to max_agent_steps chained actions!)
            max_steps = int(self.config.get("ai", "max_agent_steps", default=8))
            step_num = 0
            agent_history = list(history)
            agent_history.append({"role": "user", "content": prompt_text})

            while step_num < max_steps and not self._turn_cancel.is_set():
                tool_call = self.tools.parse_tool_call(reply)
                if not tool_call:
                    break
                step_num += 1
                tname = str(tool_call.get("name", ""))
                targs = tool_call.get("args") or {}
                if tname in GUARDED_TOOLS:
                    if not self._request_approval(tname, targs):
                        self._eval_js('window.novaFinishThinking("system", "", "", "");')
                        self._ui_append("system", f"Step {step_num} ('{tname}') denied by owner.")
                        self.speaker.speak("ठीक है मालिक, एक्शन रद्द कर दिया गया।", force_hindi=True, notify_done=True)
                        return

                pct = min(90, 55 + step_num * 5)
                _on_phase(f"Agent Step {step_num}/{max_steps}: {tname}", f"Executing {tname}...", pct, 4)
                self._ui_state(f"STEP {step_num}: {tname}")
                self._show_minimal_speech_popup(f"Step {step_num}: Running {tname}...")
                tool_out = self.tools.execute(tname, targs)
                self._ui_append("system", f"[Step {step_num}: {tname}]\n{tool_out}")
                self._sync_planner_memory_widgets()

                agent_history.append({"role": "assistant", "content": reply})
                next_prompt = (
                    f"Tool '{tname}' (Step {step_num}) returned:\n{tool_out}\n\n"
                    "If more steps are required to finish the owner's request (like waiting for a page to load, clicking Subscribe/Like/Comment, or typing), "
                    "emit the next <tool>{...}</tool> block now. Otherwise, give a short, natural spoken final summary."
                )
                agent_history.append({"role": "user", "content": next_prompt})
                reply, provider = self.router.chat(
                    user_text=next_prompt,
                    history=agent_history[:-1],
                    system_prompt=full_sys,
                    quick_mode=False,
                )

            if self._turn_cancel.is_set():
                self._eval_js('window.novaFinishThinking("system", "", "", "");')
                return

            clean_reply, visual_data = _extract_visual_svg(reply)
            if visual_data:
                v_title, v_svg = visual_data
                self.open_full_cockpit()
                self._eval_js(f"window.novaShowVisual({json.dumps(v_title)}, {json.dumps(v_svg)});")

            _on_phase("Phase 4/4: Voice Ready", "Finishing response...", 100, 1)
            self.config.add_message("assistant", clean_reply, provider=provider)
            ts = datetime.now().strftime("%H:%M")
            self._eval_js(
                f"window.novaFinishThinking('assistant', {json.dumps(clean_reply)}, {json.dumps(provider)}, {json.dumps(ts)});"
            )
            self._earcon("success")
            self._ui_state("SPEAKING")

            if phrase_speaker.spoken_any:
                phrase_speaker.flush()
            else:
                self.speaker.speak(clean_reply, notify_done=True)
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
        sys_p = "You are Nova PC v1.0.3 narrating the Windows screen clearly for a user (including blind users)."
        reply, _ = self.router.chat(user_text=question, history=[], system_prompt=sys_p, image_bytes=image_bytes, quick_mode=True)
        return reply

    def _telemetry_loop(self) -> None:
        while self._running:
            try:
                s = self.monitor.get_snapshot()
                disks = s.get("disks") or []
                d0 = disks[0] if disks else {"percent": 0}
                batt = s["battery"]
                btxt = f"{int(batt['percent'])}% {'⚡' if batt['plugged'] else 'BAT'}" if batt["present"] and batt["percent"] is not None else "AC Power"
                temps = s.get("temperatures") or {}
                ttxt = f"{next(iter(temps.values()))}°C" if temps else "N/A"
                payload = {
                    "cpu_percent": s["cpu_percent"],
                    "ram_percent": s["ram_percent"],
                    "disk_percent": d0["percent"],
                    "disks": [{"mount": d.get("mount", "C:"), "percent": d.get("percent", 0)} for d in disks[:6]],
                    "net_down_mbps": s["net_down_mbps"],
                    "net_up_mbps": s["net_up_mbps"],
                    "ram_free_gb": s["ram_free_gb"],
                    "ram_total_gb": s["ram_total_gb"],
                    "battery_text": btxt,
                    "temp_text": ttxt,
                }
                self._broadcast_js(f"window.novaUpdateTelemetry({json.dumps(payload)});")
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
                    pystray.MenuItem("Toggle Floating HUD (Ctrl+Alt+H)", lambda _i, _m: self._hotkey_toggle_cockpit(), default=True),
                    pystray.MenuItem("Open Full Glass Cockpit", lambda _i, _m: self.open_full_cockpit()),
                    pystray.MenuItem("Switch HUD Layout Mode", lambda _i, _m: self.cycle_hud_layout_mode()),
                    pystray.MenuItem("Open Custom Widget Studio", lambda _i, _m: self.open_widget_studio_from_popup()),
                    pystray.MenuItem("Toggle Live Dictation (Ctrl+Alt+D)", lambda _i, _m: self.toggle_dictation()),
                    pystray.MenuItem("Toggle Live Speaker Captions", lambda _i, _m: self.toggle_captions()),
                    pystray.MenuItem("Read Screen Aloud (Ctrl+Alt+R)", lambda _i, _m: self.send_message("/read")),
                    pystray.MenuItem("Greet ('नमस्ते मालिक')", lambda _i, _m: self.speaker.speak_greeting()),
                    pystray.MenuItem("Open Offline PDF Manual", lambda _i, _m: self.open_pdf_guide()),
                )
                self._tray_icon = pystray.Icon("NovaPC", img, "Nova PC v1.0.3 (Modular Glass HUD)", menu)
                self._tray_icon.run()
            except Exception as exc:
                logger.debug("Tray icon unavailable: %s", exc)

        threading.Thread(target=_run, name="SystemTray", daemon=True).start()

    def run(self) -> None:
        import webview

        hud_dir = _get_hud_dir()
        title = "Nova PC v1.0.3 — Modular Glass Cockpit"
        mode = str(self.config.get("app", "hud_layout_mode", default="floating_4panel"))

        self._window = webview.create_window(
            title=title,
            url=(hud_dir / "index.html").as_uri(),
            js_api=self,
            width=1240,
            height=780,
            min_size=(940, 640),
            background_color="#02060d",
            on_top=self._pinned,
            frameless=True,
            easy_drag=False,
            hidden=(mode != "full_cockpit"),
        )

        # Create the 4 Independent Floating Desktop Pop-Up Windows (Desktop visible in middle!)
        sw, sh = _get_screen_size()
        margin = int(self.config.get("app", "hud_margin", default=16))
        panels_cfg = self.config.get("app", "hud_panels", default=DEFAULT_SETTINGS["app"]["hud_panels"])
        panel_uri = (hud_dir / "panel.html").as_uri()
        for pid, default_meta in DEFAULT_SETTINGS["app"]["hud_panels"].items():
            pc = (panels_cfg or {}).get(pid) or default_meta
            w = int(pc.get("width", default_meta["width"]))
            h = int(pc.get("height", default_meta["height"]))
            x, y = compute_anchor_xy(
                anchor=str(pc.get("anchor", default_meta["anchor"])),
                width=w,
                height=h,
                screen_w=sw,
                screen_h=sh,
                margin=margin,
                custom_x=pc.get("x"),
                custom_y=pc.get("y"),
            )
            ptitle = f"Nova PC v1.0.3 HUD - {pid}"
            show_now = (mode == "floating_4panel" and pc.get("enabled", True))
            pwin = webview.create_window(
                title=ptitle,
                url=panel_uri,
                js_api=self,
                width=w,
                height=h,
                x=x,
                y=y,
                background_color="#040c16",
                on_top=self._pinned,
                frameless=True,
                easy_drag=False,
                hidden=(not show_now),
            )
            self._attach_drag_saver(pwin, panel_id=pid)
            self._panel_windows[pid] = pwin
            self._panel_titles[pid] = ptitle

        def _on_closing():
            if self._running:
                self.hide_to_tray()
                return False
            return True

        self._window.events.closing += _on_closing

        self.listener.start_wake_listener()
        self.focus_announcer.start()
        self.call_watcher.start()
        self.reminder_watcher.start()
        self.barge_in.start()
        if self.config.get("system", "global_hotkeys_enabled", default=True):
            self.hotkeys.start()
        self._start_tray_icon()
        threading.Thread(target=self._telemetry_loop, name="TelemetryPush", daemon=True).start()

        def _post_start():
            time.sleep(1.0)
            self._apply_appearance_all()
            self._sync_floating_widgets()
            for pid, pwin in self._panel_windows.items():
                try:
                    pwin.evaluate_js(f"if(window.novaInitPanel) window.novaInitPanel({json.dumps(pid)}, '');")
                except Exception:
                    pass

            if self.config.get("voice", "greet_on_startup", default=True):
                if self.config.get("voice", "speak_system_brief_on_wake", default=False):
                    self.speaker.speak_greeting(with_brief=self.monitor.format_hindi_brief())
                else:
                    self.speaker.speak_greeting()

        threading.Thread(target=_post_start, daemon=True).start()
        webview.start(gui="edgechromium" if platform.system() == "Windows" else None, debug=False)
