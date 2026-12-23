from __future__ import annotations

import logging
import os
import platform
import subprocess
import threading
from datetime import datetime
from tkinter import messagebox
from typing import Any, Callable, Dict, Optional

import customtkinter as ctk
from PIL import Image

from src.ai.router import AIRouter
from src.ai.tools import PCToolExecutor, TOOLS_SYSTEM_INSTRUCTIONS
from src.config_manager import ConfigManager
from src.paths import get_asset_path, get_guide_pdf_path
from src.system.hotkeys import GlobalHotkeyManager
from src.system.monitor import SystemMonitor
from src.system.optimizer import run_startup_optimization
from src.ui import theme as T
from src.ui.help_guide import HelpGuideWindow
from src.ui.settings_window import SettingsWindow
from src.ui.setup_wizard import SetupWizardWindow
from src.voice.stt import VoiceListener
from src.voice.tts import VoiceSpeaker

logger = logging.getLogger("NovaPC.UI")

GUARDED_TOOLS = {"run_terminal", "write_file", "download_file", "gui_action"}


class NovaChatWindow(ctk.CTk):
    """
    Nova PC v1.0 — ITACHI-Style Floating AMOLED Dark + Cyan Cockpit HUD.
    - Always-on-top toggleable cockpit with global hotkeys (Ctrl+Alt+V/Space/H/X/Y/N/End)
    - Y/N permission approval card before guarded PC actions
    - Emergency Stop pause lock (unlocked by typing 'resume')
    - Closing window hides to system tray (24/7); only 'STOP NOVA PC' exits completely.
    """

    def __init__(
        self,
        config: ConfigManager,
        router: AIRouter,
        monitor: SystemMonitor,
        speaker: VoiceSpeaker,
        on_explicit_stop: Callable[[], None],
    ) -> None:
        super().__init__()
        ctk.set_appearance_mode("dark")
        self.config = config
        self.router = router
        self.monitor = monitor
        self.speaker = speaker
        self.on_explicit_stop = on_explicit_stop

        self._tray_icon = None
        self._busy = False
        self._paused = False
        self._pinned = bool(self.config.get("app", "always_on_top", default=True))

        # Pending Y/N approval synchronization
        self._approval_event = threading.Event()
        self._approval_result: Optional[bool] = None
        self._pending_action_desc: str = ""

        self.tools = PCToolExecutor(
            config=self.config,
            monitor=self.monitor,
            screen_vision_callback=self._vision_screen_narrate,
        )
        self.listener = VoiceListener(
            config=self.config,
            on_transcript=lambda txt: self.after(0, lambda t=txt: self._handle_user_message(t, from_voice=True)),
            on_status=lambda st: self.after(0, lambda s=st: self._set_status(s)),
        )

        self.title("Nova PC v1.0 — Local-First AI Cockpit")
        self.geometry("1080x720")
        self.minsize(840, 580)
        self.configure(fg_color=T.BG_AMOLED)
        self.attributes("-topmost", self._pinned)

        ico = get_asset_path("icon.ico")
        if ico.exists():
            try:
                self.iconbitmap(str(ico))
            except Exception:
                pass

        self.protocol("WM_DELETE_WINDOW", self.hide_to_tray)

        self._build_layout()
        self._load_history()
        self._start_telemetry_loop()
        self._start_tray_icon()
        self.listener.start_wake_listener()

        # Global ITACHI-style Windows Hotkeys
        self.hotkeys = GlobalHotkeyManager(
            callbacks={
                "voice_toggle": lambda: self.after(0, self._hotkey_voice),
                "quick_type": lambda: self.after(0, self._hotkey_quick_type),
                "toggle_cockpit": lambda: self.after(0, self._hotkey_toggle_cockpit),
                "dismiss_mute": lambda: self.after(0, self._hotkey_dismiss_mute),
                "approve_action": lambda: self.after(0, lambda: self._resolve_approval(True)),
                "deny_action": lambda: self.after(0, lambda: self._resolve_approval(False)),
                "emergency_stop": lambda: self.after(0, self._trigger_emergency_stop),
            }
        )
        if self.config.get("system", "global_hotkeys_enabled", default=True):
            self.hotkeys.start()

        self.bind("<Control-space>", lambda _e: self._on_mic_click())

    def _build_layout(self) -> None:
        # 1. Top Cockpit Header Bar
        top = ctk.CTkFrame(self, fg_color=T.BG_SURFACE, height=62, corner_radius=0)
        top.pack(fill="x")
        top.pack_propagate(False)

        brand_frame = ctk.CTkFrame(top, fg_color="transparent")
        brand_frame.pack(side="left", padx=14)

        png = get_asset_path("icon.png")
        if png.exists():
            try:
                logo_img = ctk.CTkImage(Image.open(png), size=(34, 34))
                ctk.CTkLabel(brand_frame, image=logo_img, text="").pack(side="left", padx=(0, 10))
            except Exception:
                pass

        title_col = ctk.CTkFrame(brand_frame, fg_color="transparent")
        title_col.pack(side="left")
        ctk.CTkLabel(title_col, text="NOVA PC v2", font=("Segoe UI", 17, "bold"), text_color=T.CYAN).pack(anchor="w")
        self.backend_badge = ctk.CTkLabel(
            title_col, text=self._backend_label_text(), font=("Segoe UI", 10), text_color=T.TEXT_SECONDARY
        )
        self.backend_badge.pack(anchor="w")

        actions = ctk.CTkFrame(top, fg_color="transparent")
        actions.pack(side="right", padx=12)

        self.pin_btn = ctk.CTkButton(
            actions, text=("PINNED" if self._pinned else "PIN HUD"), width=74, height=32,
            fg_color=(T.CYAN_DARK if self._pinned else T.BG_CARD), hover_color=T.BG_HOVER,
            border_width=1, border_color=T.BORDER_CYAN, text_color=T.CYAN, command=self._toggle_pin
        )
        self.pin_btn.pack(side="left", padx=3)

        ctk.CTkButton(
            actions, text="Optimize", width=78, height=32, fg_color=T.BG_CARD, hover_color=T.BG_HOVER,
            border_width=1, border_color=T.BORDER_SUBTLE, text_color=T.SUCCESS, command=self._optimize_btn
        ).pack(side="left", padx=3)

        ctk.CTkButton(
            actions, text="Help ?", width=68, height=32, fg_color=T.BG_CARD, hover_color=T.BG_HOVER,
            border_width=1, border_color=T.BORDER_SUBTLE, text_color=T.WARNING, command=self.open_help_guide
        ).pack(side="left", padx=3)

        ctk.CTkButton(
            actions, text="Setup", width=66, height=32, fg_color=T.BG_CARD, hover_color=T.BG_HOVER,
            border_width=1, border_color=T.BORDER_SUBTLE, text_color=T.CYAN, command=self.open_setup_wizard
        ).pack(side="left", padx=3)

        ctk.CTkButton(
            actions, text="Settings", width=74, height=32, fg_color=T.BG_CARD, hover_color=T.BG_HOVER,
            border_width=1, border_color=T.BORDER_CYAN, text_color=T.CYAN, command=self.open_settings
        ).pack(side="left", padx=3)

        ctk.CTkButton(
            actions, text="STOP NOVA PC", width=112, height=32, fg_color=T.DANGER, hover_color=T.DANGER_HOVER,
            text_color="#FFFFFF", font=("Segoe UI", 11, "bold"), command=self._confirm_stop_app
        ).pack(side="left", padx=(8, 0))

        # 2. Live PC Sensor Telemetry Strip
        telem = ctk.CTkFrame(self, fg_color=T.BG_CARD, height=32, corner_radius=0)
        telem.pack(fill="x")
        telem.pack_propagate(False)

        self.telemetry_lbl = ctk.CTkLabel(
            telem, text="Sensors initializing...", font=("Consolas", 11), text_color=T.TEXT_SECONDARY
        )
        self.telemetry_lbl.pack(side="left", padx=14)

        self.status_lbl = ctk.CTkLabel(
            telem, text="● 24/7 ONLINE  |  Ctrl+Alt+H HUD  |  Ctrl+Alt+V Voice",
            font=("Segoe UI", 10.5, "bold"), text_color=T.SUCCESS
        )
        self.status_lbl.pack(side="right", padx=14)

        # 3. Hidden Emergency Pause Banner (shown when Ctrl+Alt+End is pressed)
        self.pause_banner = ctk.CTkFrame(self, fg_color="#3B0A16", border_width=1, border_color=T.DANGER, corner_radius=8)
        ctk.CTkLabel(
            self.pause_banner,
            text="EMERGENCY STOP ACTIVE — All voice & PC automation paused. Type 'resume' below to unlock.",
            font=("Segoe UI", 12, "bold"), text_color="#FFD1DC"
        ).pack(side="left", padx=14, pady=8)

        # 4. Hidden Floating Y/N Permission Card (shown before guarded PC actions)
        self.perm_card = ctk.CTkFrame(self, fg_color="#0D1F29", border_width=2, border_color=T.WARNING, corner_radius=10)
        self.perm_lbl = ctk.CTkLabel(
            self.perm_card, text="", font=("Consolas", 11.5), text_color=T.TEXT_PRIMARY, justify="left", wraplength=660
        )
        self.perm_lbl.pack(side="left", padx=14, pady=10, fill="x", expand=True)
        perm_btns = ctk.CTkFrame(self.perm_card, fg_color="transparent")
        perm_btns.pack(side="right", padx=12, pady=8)
        ctk.CTkButton(
            perm_btns, text="Approve (Ctrl+Alt+Y)", width=148, height=32, fg_color=T.SUCCESS,
            text_color="#000000", font=("Segoe UI", 11, "bold"), command=lambda: self._resolve_approval(True)
        ).pack(side="left", padx=4)
        ctk.CTkButton(
            perm_btns, text="Deny (Ctrl+Alt+N)", width=132, height=32, fg_color=T.DANGER,
            text_color="#FFFFFF", font=("Segoe UI", 11, "bold"), command=lambda: self._resolve_approval(False)
        ).pack(side="left", padx=4)

        # 5. Single Clean Chat Interface
        self.chat_scroll = ctk.CTkScrollableFrame(self, fg_color=T.BG_AMOLED, corner_radius=0)
        self.chat_scroll.pack(fill="both", expand=True, padx=14, pady=(8, 6))

        # 6. Bottom Input & Voice Control Dock
        dock = ctk.CTkFrame(self, fg_color=T.BG_SURFACE, height=74, corner_radius=12, border_width=1, border_color=T.BORDER_SUBTLE)
        dock.pack(fill="x", padx=14, pady=(4, 12))
        dock.pack_propagate(False)

        self.mic_btn = ctk.CTkButton(
            dock, text="MIC", width=56, height=44, fg_color=T.BG_CARD, hover_color=T.CYAN_DARK,
            border_width=1, border_color=T.CYAN, text_color=T.CYAN, font=("Segoe UI", 12, "bold"),
            command=self._on_mic_click
        )
        self.mic_btn.pack(side="left", padx=(12, 6), pady=14)

        self.mute_btn = ctk.CTkButton(
            dock, text="MUTE", width=56, height=44, fg_color=T.BG_CARD, hover_color=T.BG_HOVER,
            border_width=1, border_color=T.BORDER_SUBTLE, text_color=T.TEXT_SECONDARY, font=("Segoe UI", 11, "bold"),
            command=self.speaker.stop_speaking
        )
        self.mute_btn.pack(side="left", padx=(0, 8), pady=14)

        self.input_entry = ctk.CTkEntry(
            dock,
            height=44,
            fg_color=T.BG_INPUT,
            border_color=T.BORDER_SUBTLE,
            text_color=T.TEXT_PRIMARY,
            placeholder_text="Ask Nova PC in Hindi, Hinglish, or English... (Ctrl+Alt+V Voice | Ctrl+Alt+H HUD | /status | /screen)",
            font=("Segoe UI", 13),
        )
        self.input_entry.pack(side="left", fill="x", expand=True, padx=6, pady=14)
        self.input_entry.bind("<Return>", lambda _e: self._on_send_click())

        self.send_btn = ctk.CTkButton(
            dock, text="SEND", width=86, height=44, fg_color=T.CYAN, hover_color=T.CYAN_DIM,
            text_color="#000000", font=("Segoe UI", 12, "bold"), command=self._on_send_click
        )
        self.send_btn.pack(side="right", padx=(6, 12), pady=14)

    def _toggle_pin(self) -> None:
        self._pinned = not self._pinned
        self.attributes("-topmost", self._pinned)
        self.config.set("app", "always_on_top", self._pinned)
        self.pin_btn.configure(
            text=("PINNED" if self._pinned else "PIN HUD"),
            fg_color=(T.CYAN_DARK if self._pinned else T.BG_CARD),
        )

    def _backend_label_text(self) -> str:
        mode = self.config.get("ai", "backend_mode", default="local_first")
        local_m = self.config.get("ai", "local", "model", default="qwen3.5:4b")
        vmode = self.config.get("voice", "voice_mode", default="multi_voice")
        return f"Mode: {mode} (Local Priority) | Model: {local_m} | Voice: {vmode}"

    def _set_status(self, text: str) -> None:
        if self._paused:
            self.status_lbl.configure(text="● EMERGENCY PAUSED (type 'resume')", text_color=T.DANGER)
        else:
            self.status_lbl.configure(text=f"● {text.upper()}", text_color=T.SUCCESS)

    # --- ITACHI Global Hotkey Handlers ---
    def _hotkey_voice(self) -> None:
        if self._paused:
            return
        self._restore_window()
        self._on_mic_click()

    def _hotkey_quick_type(self) -> None:
        self._restore_window()
        self.input_entry.focus_force()

    def _hotkey_toggle_cockpit(self) -> None:
        if self.state() == "withdrawn":
            self._restore_window()
        else:
            self.hide_to_tray()

    def _hotkey_dismiss_mute(self) -> None:
        self.speaker.stop_speaking()
        self.hide_to_tray()

    def _trigger_emergency_stop(self) -> None:
        self._paused = True
        self.speaker.stop_speaking()
        self._resolve_approval(False)
        logger.warning("EMERGENCY STOP triggered via Ctrl+Alt+End.")
        self.pause_banner.pack(fill="x", padx=14, pady=(6, 0), before=self.chat_scroll)
        self._set_status("PAUSED")
        self._restore_window()

    def _resume_from_emergency(self) -> None:
        self._paused = False
        self.pause_banner.pack_forget()
        logger.info("Nova PC resumed by owner.")
        self._set_status("24/7 ONLINE")
        self.append_bubble("system", "Emergency Stop cleared. Nova PC is back online!")
        self.speaker.speak("नमस्ते मालिक, नोवा पीसी फिर से चालू है।", force_hindi=True)

    # --- Guarded Action Permission Prompt (Ctrl+Alt+Y / Ctrl+Alt+N) ---
    def _request_owner_approval(self, tool_name: str, tool_args: Dict[str, Any]) -> bool:
        if not self.config.get("system", "require_approval_for_guarded_tools", default=True):
            return True
        self._approval_event.clear()
        self._approval_result = None
        desc = f"PERMISSION REQUEST: Execute '{tool_name}'\nArgs: {tool_args}"
        self._pending_action_desc = desc
        logger.info("Awaiting owner approval for %s", desc)

        def _show():
            self._restore_window()
            self.perm_lbl.configure(text=desc)
            self.perm_card.pack(fill="x", padx=14, pady=(6, 0), before=self.chat_scroll)
            self._set_status("AWAITING Y/N APPROVAL")

        self.after(0, _show)
        self._approval_event.wait(timeout=60.0)
        self.after(0, self.perm_card.pack_forget)
        approved = bool(self._approval_result)
        logger.info("Owner %s action '%s'", "APPROVED" if approved else "DENIED", tool_name)
        return approved

    def _resolve_approval(self, approved: bool) -> None:
        if not self._approval_event.is_set() and self._pending_action_desc:
            self._approval_result = approved
            self._approval_event.set()
            self._pending_action_desc = ""
            self.perm_card.pack_forget()

    def _start_telemetry_loop(self) -> None:
        def _tick():
            try:
                s = self.monitor.get_snapshot()
                d0 = s["disks"][0] if s.get("disks") else {"mount": "C:", "free_gb": 0}
                batt = s["battery"]
                btxt = f" | BATT {int(batt['percent'])}%" if batt["present"] and batt["percent"] is not None else ""
                temps = s.get("temperatures") or {}
                ttxt = f" | TEMP {next(iter(temps.values()))}C" if temps else ""
                line = (
                    f"CPU {s['cpu_percent']}%  |  RAM {s['ram_used_gb']}/{s['ram_total_gb']} GB ({s['ram_percent']}%)  |  "
                    f"DISK {d0['mount']} {d0['free_gb']} GB free  |  "
                    f"Wi-Fi ↓{s['net_down_mbps']} ↑{s['net_up_mbps']} Mbps{btxt}{ttxt}"
                )
                self.telemetry_lbl.configure(text=line)
            except Exception:
                pass
            self.after(3000, _tick)

        self.after(600, _tick)

    def append_bubble(self, role: str, text: str, meta: str = "") -> None:
        is_user = role == "user"
        is_sys = role == "system"
        bg = T.USER_BUBBLE if is_user else (T.SYSTEM_BUBBLE if is_sys else T.AI_BUBBLE)
        border = T.CYAN_DARK if is_user else T.BORDER_SUBTLE
        label = "YOU (MALIK)" if is_user else ("SYSTEM" if is_sys else f"NOVA PC  {meta}".strip())
        lbl_col = T.CYAN if not is_sys else T.SUCCESS

        wrap = ctk.CTkFrame(self.chat_scroll, fg_color="transparent")
        wrap.pack(fill="x", pady=5, padx=6)

        card = ctk.CTkFrame(wrap, fg_color=bg, border_width=1, border_color=border, corner_radius=12)
        card.pack(side="right" if is_user else "left", fill="x", expand=False, padx=(80 if is_user else 0, 0 if is_user else 60))

        ts = datetime.now().strftime("%H:%M")
        ctk.CTkLabel(card, text=f"{label}  •  {ts}", font=("Segoe UI", 10, "bold"), text_color=lbl_col).pack(
            anchor="w", padx=12, pady=(8, 2)
        )
        ctk.CTkLabel(
            card, text=text, font=("Segoe UI", 13), text_color=T.TEXT_PRIMARY,
            justify="left", anchor="w", wraplength=700
        ).pack(anchor="w", padx=12, pady=(0, 10))

        self.update_idletasks()
        try:
            self.chat_scroll._parent_canvas.yview_moveto(1.0)
        except Exception:
            pass

    def _load_history(self) -> None:
        recent = self.config.get_recent_messages(limit=20)
        if not recent:
            self.append_bubble(
                "assistant",
                "नमस्ते मालिक! Nova PC v1.0 (Local-First Cockpit) 24/7 तैयार है।\n"
                "Hotkeys: Ctrl+Alt+V (Voice) | Ctrl+Alt+Space (Type) | Ctrl+Alt+H (HUD) | Ctrl+Alt+X (Mute) | Ctrl+Alt+End (Stop)\n"
                "Click 'Help ?' anytime for the full manual, hotkeys, and offline PDF guide.",
                meta="Ready",
            )
            return
        for m in recent:
            self.append_bubble(m["role"], m["content"], meta=m.get("provider", ""))

    def _on_send_click(self) -> None:
        txt = self.input_entry.get().strip()
        if not txt:
            return
        self.input_entry.delete(0, "end")
        if self._paused:
            if txt.lower() == "resume":
                self._resume_from_emergency()
            else:
                self.append_bubble("system", "Nova PC is in Emergency Stop mode. Type 'resume' to unlock.")
            return
        if self._busy:
            return
        self._handle_user_message(txt, from_voice=False)

    def _on_mic_click(self) -> None:
        if self._paused:
            return
        self.listener.listen_once_async()

    def _handle_user_message(self, user_text: str, from_voice: bool = False) -> None:
        if self._paused or self._busy:
            return
        self._busy = True
        self.append_bubble("user", user_text)
        self.config.add_message("user", user_text)
        self._set_status("Thinking...")

        def _worker():
            try:
                slash = self.tools.try_slash_command(user_text)
                if slash:
                    tname, tout = slash
                    self.config.add_message("assistant", tout, provider=f"Tool:{tname}")
                    self.after(0, lambda: self.append_bubble("assistant", tout, meta=f"Tool: {tname}"))
                    self.speaker.speak(tout[:300])
                    return

                base_sys = self.config.get("ai", "system_prompt", default="")
                vmode = self.config.get("voice", "voice_mode", default="multi_voice")
                lang_rule = {
                    "hindi_native": "Reply primarily in natural Devanagari Hindi (हिन्दी) addressing the owner as मालिक.",
                    "hinglish": "Reply in natural Indian Hinglish or Devanagari Hindi addressing the owner as Malik.",
                    "english_in": "Reply in crisp Indian English.",
                    "multi_voice": "Match the user's language naturally (Devanagari Hindi, Hinglish, or English).",
                }.get(vmode, "")
                full_sys = f"{base_sys}\n{lang_rule}\n\n{self.monitor.format_ai_context()}\n{TOOLS_SYSTEM_INSTRUCTIONS}"

                history = self.config.get_recent_messages(limit=14)
                reply, provider = self.router.chat(user_text=user_text, history=history[:-1], system_prompt=full_sys)

                tool_call = self.tools.parse_tool_call(reply)
                if tool_call:
                    tname = str(tool_call.get("name", ""))
                    targs = tool_call.get("args") or {}
                    if tname in GUARDED_TOOLS:
                        if not self._request_owner_approval(tname, targs):
                            denied_msg = f"Action '{tname}' was denied by owner."
                            self.after(0, lambda: self.append_bubble("system", denied_msg))
                            self.speaker.speak("ठीक है मालिक, एक्शन रद्द कर दिया गया।", force_hindi=True)
                            return

                    self.after(0, lambda: self._set_status(f"Running {tname}..."))
                    tool_out = self.tools.execute(tname, targs)
                    self.after(0, lambda: self.append_bubble("system", f"[{tname}]\n{tool_out}"))

                    followup_prompt = f"Tool '{tname}' returned:\n{tool_out}\n\nGive a short, helpful reply to the owner."
                    reply, provider = self.router.chat(
                        user_text=followup_prompt, history=history, system_prompt=full_sys
                    )

                self.config.add_message("assistant", reply, provider=provider)
                self.after(0, lambda: self.append_bubble("assistant", reply, meta=provider))
                self.speaker.speak(reply)
            except Exception as exc:
                err = f"Error processing request: {exc}"
                logger.exception(err)
                self.after(0, lambda: self.append_bubble("system", err))
            finally:
                self._busy = False
                self.after(0, lambda: self._set_status("24/7 ONLINE"))

        threading.Thread(target=_worker, daemon=True).start()

    def _vision_screen_narrate(self, image_bytes: bytes, question: str) -> str:
        sys_p = "You are Nova PC narrating the user's Windows screen clearly and concisely."
        reply, _prov = self.router.chat(user_text=question, history=[], system_prompt=sys_p, image_bytes=image_bytes)
        return reply

    def _optimize_btn(self) -> None:
        self._set_status("Optimizing PC...")

        def _work():
            flush = bool(self.config.get("system", "flush_dns_on_optimize", default=False))
            res = run_startup_optimization(flush_dns=flush)
            self.after(0, lambda: self.append_bubble("system", res["summary"]))
            self.after(0, lambda: self._set_status("24/7 ONLINE"))
            self.speaker.speak("मालिक, पीसी ऑप्टिमाइज़ हो गया है।", force_hindi=True)

        threading.Thread(target=_work, daemon=True).start()

    def open_settings(self) -> None:
        SettingsWindow(
            self,
            config=self.config,
            router=self.router,
            speaker=self.speaker,
            monitor=self.monitor,
            on_settings_saved=self._refresh_header_badge,
        )

    def open_setup_wizard(self) -> None:
        SetupWizardWindow(
            self,
            config=self.config,
            router=self.router,
            speaker=self.speaker,
            monitor=self.monitor,
            on_complete=self._refresh_header_badge,
        )

    def open_help_guide(self) -> None:
        HelpGuideWindow(self, router=self.router, on_open_settings=self.open_settings)

    def _open_pdf_guide(self) -> None:
        pdf = get_guide_pdf_path()
        if pdf.exists():
            if platform.system() == "Windows":
                os.startfile(str(pdf))  # type: ignore[attr-defined]
            else:
                subprocess.Popen(["xdg-open", str(pdf)])

    def _refresh_header_badge(self) -> None:
        self.backend_badge.configure(text=self._backend_label_text())

    def hide_to_tray(self) -> None:
        self.withdraw()
        logger.info("Cockpit hidden to System Tray — Nova PC continues running 24/7.")

    def show_from_tray(self) -> None:
        self.after(0, self._restore_window)

    def _restore_window(self) -> None:
        self.deiconify()
        self.lift()
        self.focus_force()

    def _start_tray_icon(self) -> None:
        def _run_tray():
            try:
                import pystray

                png = get_asset_path("icon.png")
                img = Image.open(png) if png.exists() else Image.new("RGB", (64, 64), color=(0, 229, 255))
                menu = pystray.Menu(
                    pystray.MenuItem("Open Nova PC Cockpit (Ctrl+Alt+H)", lambda _i, _m: self.show_from_tray(), default=True),
                    pystray.MenuItem("Greet ('नमस्ते मालिक')", lambda _i, _m: self.speaker.speak_greeting()),
                    pystray.MenuItem("Help & Hotkeys Guide", lambda _i, _m: self.after(0, self.open_help_guide)),
                    pystray.MenuItem("Open Offline PDF Manual", lambda _i, _m: self.after(0, self._open_pdf_guide)),
                    pystray.MenuItem("Optimize PC", lambda _i, _m: self.after(0, self._optimize_btn)),
                    pystray.MenuItem("Settings", lambda _i, _m: self.after(0, self.open_settings)),
                )
                self._tray_icon = pystray.Icon("NovaPC", img, "Nova PC v1.0 (24/7 Local-First)", menu)
                self._tray_icon.run()
            except Exception as exc:
                logger.debug("System tray unavailable: %s", exc)

        threading.Thread(target=_run_tray, name="SystemTray", daemon=True).start()

    def _confirm_stop_app(self) -> None:
        ok = messagebox.askyesno(
            "Stop Nova PC",
            "Are you sure you want to stop Nova PC and its 24/7 Watchdog completely?",
        )
        if not ok:
            return
        self.speaker.speak("अलविदा मालिक, नोवा पीसी बंद हो रहा है।", force_hindi=True, priority=True)
        self.listener.stop_wake_listener()
        self.hotkeys.stop()
        if self._tray_icon:
            try:
                self._tray_icon.stop()
            except Exception:
                pass
        self.on_explicit_stop()
        self.after(1200, self.destroy)
