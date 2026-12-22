from __future__ import annotations

import os
import platform
import subprocess
import threading
import tkinter as tk
from tkinter import messagebox
from typing import Callable, Dict, Optional

import customtkinter as ctk

from src.ai.router import AIRouter
from src.config_manager import ConfigManager, LOCAL_MODEL_CATALOG
from src.paths import BASE_DIR, VOSK_MODELS_DIR
from src.system.monitor import SystemMonitor
from src.system.optimizer import run_startup_optimization
from src.system.persistence import AUTO_LOGIN_GUIDE, set_prevent_sleep, set_windows_autostart
from src.ui import theme as T
from src.voice.stt import find_vosk_model_dir, list_microphones
from src.voice.tts import VoiceSpeaker


class SettingsWindow(ctk.CTkToplevel):
    """Professional 4-tab Settings Studio for Nova PC (AI/Models, Voice Studio, PC Control/24x7, Diagnostics)."""

    def __init__(
        self,
        master,
        config: ConfigManager,
        router: AIRouter,
        speaker: VoiceSpeaker,
        monitor: SystemMonitor,
        on_settings_saved: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(master)
        self.config = config
        self.router = router
        self.speaker = speaker
        self.monitor = monitor
        self.on_settings_saved = on_settings_saved

        self.title("Nova PC — Settings Studio")
        self.geometry("880x670")
        self.minsize(780, 600)
        self.configure(fg_color=T.BG_AMOLED)
        self.transient(master)
        self.grab_set()

        self._provider_entries: Dict[str, Dict[str, ctk.CTkEntry]] = {}
        self._perm_vars: Dict[str, tk.BooleanVar] = {}

        self._build_ui()

    def _build_ui(self) -> None:
        header = ctk.CTkFrame(self, fg_color=T.BG_SURFACE, corner_radius=0, height=58)
        header.pack(fill="x")
        header.pack_propagate(False)

        ctk.CTkLabel(
            header,
            text="NOVA PC  |  PROFESSIONAL SETTINGS STUDIO",
            font=("Segoe UI", 16, "bold"),
            text_color=T.CYAN,
        ).pack(side="left", padx=20)

        ctk.CTkButton(
            header,
            text="Save & Apply",
            width=120,
            fg_color=T.CYAN,
            hover_color=T.CYAN_DIM,
            text_color="#000000",
            font=("Segoe UI", 12, "bold"),
            command=self._save_all,
        ).pack(side="right", padx=16, pady=12)

        self.tabs = ctk.CTkTabview(
            self,
            fg_color=T.BG_SURFACE,
            segmented_button_fg_color=T.BG_CARD,
            segmented_button_selected_color=T.CYAN,
            segmented_button_selected_hover_color=T.CYAN_DIM,
            segmented_button_unselected_color=T.BG_CARD,
            segmented_button_unselected_hover_color=T.BG_HOVER,
            text_color=T.TEXT_PRIMARY,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        self.tabs.pack(fill="both", expand=True, padx=14, pady=12)

        tab_ai = self.tabs.add("AI & Model Switcher")
        tab_voice = self.tabs.add("Voice Studio")
        tab_sys = self.tabs.add("PC Control & 24/7")
        tab_diag = self.tabs.add("Sensors & Diagnostics")

        self._build_ai_tab(tab_ai)
        self._build_voice_tab(tab_voice)
        self._build_system_tab(tab_sys)
        self._build_diagnostics_tab(tab_diag)

    def _build_ai_tab(self, parent) -> None:
        scroll = ctk.CTkScrollableFrame(parent, fg_color=T.BG_AMOLED)
        scroll.pack(fill="both", expand=True, padx=6, pady=6)

        mode_card = self._card(scroll, "Backend Routing Mode")
        row = ctk.CTkFrame(mode_card, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=6)

        ctk.CTkLabel(row, text="AI Mode:", text_color=T.TEXT_PRIMARY).pack(side="left", padx=(0, 8))
        self.backend_mode_var = tk.StringVar(value=self.config.get("ai", "backend_mode", default="local_first"))
        ctk.CTkOptionMenu(
            row,
            variable=self.backend_mode_var,
            values=["local_first", "local_server", "auto_fallback", "cloud_api"],
            fg_color=T.BG_INPUT,
            button_color=T.CYAN_DARK,
            button_hover_color=T.CYAN_DIM,
            width=165,
        ).pack(side="left", padx=(0, 18))

        ctk.CTkLabel(row, text="Primary Cloud Provider:", text_color=T.TEXT_PRIMARY).pack(side="left", padx=(0, 8))
        self.active_cloud_var = tk.StringVar(value=self.config.get("ai", "active_cloud_provider", default="gemini"))
        ctk.CTkOptionMenu(
            row,
            variable=self.active_cloud_var,
            values=["gemini", "groq", "openrouter", "grok", "cloudflare"],
            fg_color=T.BG_INPUT,
            button_color=T.CYAN_DARK,
            button_hover_color=T.CYAN_DIM,
            width=145,
        ).pack(side="left")

        cloud_card = self._card(scroll, "Cloud API Keys (Enter any or all for Auto-Fallback)")
        providers_meta = [
            ("gemini", "Google Gemini", False),
            ("groq", "Groq Cloud", False),
            ("openrouter", "OpenRouter", False),
            ("grok", "xAI Grok", False),
            ("cloudflare", "Cloudflare Workers AI", True),
        ]
        for pkey, plabel, has_acct in providers_meta:
            pcfg = self.config.get("ai", "providers", pkey, default={})
            pbox = ctk.CTkFrame(cloud_card, fg_color=T.BG_SURFACE, border_width=1, border_color=T.BORDER_SUBTLE)
            pbox.pack(fill="x", padx=10, pady=5)

            top = ctk.CTkFrame(pbox, fg_color="transparent")
            top.pack(fill="x", padx=10, pady=(6, 2))
            ctk.CTkLabel(top, text=plabel, font=("Segoe UI", 12, "bold"), text_color=T.CYAN).pack(side="left")
            ctk.CTkButton(
                top,
                text="Test Connection",
                width=110,
                height=24,
                fg_color=T.BG_HOVER,
                hover_color=T.CYAN_DARK,
                text_color=T.CYAN,
                command=lambda k=pkey: self._test_provider_async(k),
            ).pack(side="right")

            r1 = ctk.CTkFrame(pbox, fg_color="transparent")
            r1.pack(fill="x", padx=10, pady=4)
            key_ent = ctk.CTkEntry(r1, placeholder_text=f"{plabel} API Key", show="*", fg_color=T.BG_INPUT, width=320)
            key_ent.insert(0, pcfg.get("api_key", ""))
            key_ent.pack(side="left", padx=(0, 8), fill="x", expand=True)

            mod_ent = ctk.CTkEntry(r1, placeholder_text="Model ID", fg_color=T.BG_INPUT, width=220)
            mod_ent.insert(0, pcfg.get("model", ""))
            mod_ent.pack(side="left")

            entry_dict = {"api_key": key_ent, "model": mod_ent}
            if has_acct:
                r2 = ctk.CTkFrame(pbox, fg_color="transparent")
                r2.pack(fill="x", padx=10, pady=(0, 6))
                acct_ent = ctk.CTkEntry(r2, placeholder_text="Cloudflare Account ID", fg_color=T.BG_INPUT)
                acct_ent.insert(0, pcfg.get("account_id", ""))
                acct_ent.pack(fill="x", expand=True)
                entry_dict["account_id"] = acct_ent
            self._provider_entries[pkey] = entry_dict

        local_card = self._card(scroll, "Local AI Server & Open-Source Model Switcher (0.8B - 8B)")
        lcfg = self.config.get("ai", "local", default={})

        lrow1 = ctk.CTkFrame(local_card, fg_color="transparent")
        lrow1.pack(fill="x", padx=12, pady=4)
        ctk.CTkLabel(lrow1, text="Preset:", text_color=T.TEXT_PRIMARY).pack(side="left", padx=(0, 6))
        self.local_preset_var = tk.StringVar(value=lcfg.get("server_type", "ollama"))
        ctk.CTkOptionMenu(
            lrow1,
            variable=self.local_preset_var,
            values=["ollama", "openjarvis", "custom"],
            command=self._on_local_preset_change,
            fg_color=T.BG_INPUT,
            button_color=T.CYAN_DARK,
            width=125,
        ).pack(side="left", padx=(0, 10))

        self.local_url_ent = ctk.CTkEntry(lrow1, placeholder_text="OpenAI-compatible /v1/chat/completions URL", fg_color=T.BG_INPUT)
        self.local_url_ent.insert(0, lcfg.get("base_url", "http://127.0.0.1:11434/v1/chat/completions"))
        self.local_url_ent.pack(side="left", fill="x", expand=True)

        lrow2 = ctk.CTkFrame(local_card, fg_color="transparent")
        lrow2.pack(fill="x", padx=12, pady=6)
        ctk.CTkLabel(lrow2, text="Active Local Model:", text_color=T.TEXT_PRIMARY).pack(side="left", padx=(0, 8))
        catalog_tags = [m["tag"] for m in LOCAL_MODEL_CATALOG]
        cur_local = lcfg.get("model", "qwen2.5:3b")
        if cur_local not in catalog_tags:
            catalog_tags.insert(0, cur_local)
        self.local_model_var = tk.StringVar(value=cur_local)
        self.local_model_combo = ctk.CTkComboBox(
            lrow2,
            variable=self.local_model_var,
            values=catalog_tags,
            fg_color=T.BG_INPUT,
            button_color=T.CYAN_DARK,
            width=240,
        )
        self.local_model_combo.pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            lrow2, text="Download / Pull Model", width=150, fg_color=T.CYAN, text_color="#000000",
            hover_color=T.CYAN_DIM, font=("Segoe UI", 11, "bold"), command=self._pull_selected_model
        ).pack(side="left", padx=4)

        ctk.CTkButton(
            lrow2, text="Refresh Installed", width=120, fg_color=T.BG_HOVER, text_color=T.CYAN,
            command=self._refresh_ollama_models
        ).pack(side="left", padx=4)

        lrow3 = ctk.CTkFrame(local_card, fg_color="transparent")
        lrow3.pack(fill="x", padx=12, pady=4)
        self.portable_ollama_var = tk.BooleanVar(value=bool(lcfg.get("portable_models_dir", True)))
        ctk.CTkCheckBox(
            lrow3,
            text="Keep Ollama models inside portable NovaPC/models/ollama/ folder",
            variable=self.portable_ollama_var,
            fg_color=T.CYAN,
            text_color=T.TEXT_SECONDARY,
        ).pack(side="left")

        ctk.CTkButton(
            lrow3, text="Start Ollama", width=100, fg_color=T.BG_HOVER, text_color=T.SUCCESS,
            command=self._start_ollama_btn
        ).pack(side="right", padx=4)
        ctk.CTkButton(
            lrow3, text="Install Ollama", width=105, fg_color=T.BG_HOVER, text_color=T.WARNING,
            command=self._install_ollama_btn
        ).pack(side="right", padx=4)
        ctk.CTkButton(
            lrow3, text="Test Local", width=95, fg_color=T.BG_HOVER, text_color=T.CYAN,
            command=lambda: self._test_provider_async("local")
        ).pack(side="right", padx=4)

        self.local_status_lbl = ctk.CTkLabel(
            local_card, text="Status: Ready — Select any 0.8B-8B model above to switch or download.",
            text_color=T.TEXT_SECONDARY, anchor="w", justify="left"
        )
        self.local_status_lbl.pack(fill="x", padx=12, pady=(4, 8))

        guide_lines = ["RECOMMENDED OPEN-SOURCE MODELS & RAM GUIDE (approx. Q4 quantized):"]
        for m in LOCAL_MODEL_CATALOG:
            guide_lines.append(
                f"  • {m['tag']:<16} | {m['params']:<4} | {m['size']:<11} | {m['ram']:<12} | {m['best_for']}"
            )
        guide_box = ctk.CTkTextbox(local_card, height=175, fg_color=T.BG_AMOLED, text_color=T.TEXT_SECONDARY, font=("Consolas", 11))
        guide_box.pack(fill="x", padx=12, pady=(0, 10))
        guide_box.insert("1.0", "\n".join(guide_lines))
        guide_box.configure(state="disabled")

    def _build_voice_tab(self, parent) -> None:
        scroll = ctk.CTkScrollableFrame(parent, fg_color=T.BG_AMOLED)
        scroll.pack(fill="both", expand=True, padx=6, pady=6)

        vcfg = self.config.get("voice", default={})

        vcard = self._card(scroll, "Neural Voice Models (RAM-Streamed — Zero MP3 Files Saved to Disk)")
        self.tts_enabled_var = tk.BooleanVar(value=bool(vcfg.get("tts_enabled", True)))
        ctk.CTkSwitch(
            vcard, text="Enable AI Spoken Replies (RAM Stream + Offline SAPI5 Fallback)",
            variable=self.tts_enabled_var, progress_color=T.CYAN
        ).pack(anchor="w", padx=14, pady=6)

        r1 = ctk.CTkFrame(vcard, fg_color="transparent")
        r1.pack(fill="x", padx=14, pady=5)
        ctk.CTkLabel(r1, text="Voice Mode:", width=140, anchor="w").pack(side="left")
        self.voice_mode_var = tk.StringVar(value=vcfg.get("voice_mode", "multi_voice"))
        ctk.CTkOptionMenu(
            r1,
            variable=self.voice_mode_var,
            values=["multi_voice", "hindi_native", "hinglish", "english_in"],
            fg_color=T.BG_INPUT,
            button_color=T.CYAN_DARK,
            width=210,
        ).pack(side="left", padx=(0, 12))
        ctk.CTkLabel(r1, text="(multi_voice auto-switches Hindi/Hinglish/English)", text_color=T.TEXT_MUTED).pack(side="left")

        r2 = ctk.CTkFrame(vcard, fg_color="transparent")
        r2.pack(fill="x", padx=14, pady=5)
        ctk.CTkLabel(r2, text="Hindi / Hinglish Voice:", width=140, anchor="w").pack(side="left")
        self.hindi_voice_var = tk.StringVar(value=vcfg.get("hindi_voice", "hi-IN-MadhurNeural"))
        ctk.CTkOptionMenu(
            r2,
            variable=self.hindi_voice_var,
            values=["hi-IN-MadhurNeural", "hi-IN-SwaraNeural"],
            fg_color=T.BG_INPUT,
            button_color=T.CYAN_DARK,
            width=210,
        ).pack(side="left", padx=(0, 16))

        ctk.CTkLabel(r2, text="English Voice:", anchor="w").pack(side="left", padx=(0, 8))
        self.english_voice_var = tk.StringVar(value=vcfg.get("english_voice", "en-IN-PrabhatNeural"))
        ctk.CTkOptionMenu(
            r2,
            variable=self.english_voice_var,
            values=["en-IN-PrabhatNeural", "en-IN-NeerjaNeural"],
            fg_color=T.BG_INPUT,
            button_color=T.CYAN_DARK,
            width=200,
        ).pack(side="left")

        r3 = ctk.CTkFrame(vcard, fg_color="transparent")
        r3.pack(fill="x", padx=14, pady=6)
        cur_rate = int(str(vcfg.get("rate", "+0%")).replace("%", "").replace("+", "") or 0)
        self.rate_val_lbl = ctk.CTkLabel(r3, text=f"Speech Rate: {cur_rate:+d}%", width=155, anchor="w")
        self.rate_val_lbl.pack(side="left")
        self.rate_slider = ctk.CTkSlider(
            r3, from_=-30, to=30, number_of_steps=12, progress_color=T.CYAN, button_color=T.CYAN,
            command=lambda v: self.rate_val_lbl.configure(text=f"Speech Rate: {int(v):+d}%")
        )
        self.rate_slider.set(cur_rate)
        self.rate_slider.pack(side="left", fill="x", expand=True, padx=10)

        r4 = ctk.CTkFrame(vcard, fg_color="transparent")
        r4.pack(fill="x", padx=14, pady=6)
        cur_vol = int(float(vcfg.get("volume", 1.0)) * 100)
        self.vol_val_lbl = ctk.CTkLabel(r4, text=f"Volume: {cur_vol}%", width=155, anchor="w")
        self.vol_val_lbl.pack(side="left")
        self.vol_slider = ctk.CTkSlider(
            r4, from_=10, to=100, number_of_steps=18, progress_color=T.CYAN, button_color=T.CYAN,
            command=lambda v: self.vol_val_lbl.configure(text=f"Volume: {int(v)}%")
        )
        self.vol_slider.set(cur_vol)
        self.vol_slider.pack(side="left", fill="x", expand=True, padx=10)

        test_row = ctk.CTkFrame(vcard, fg_color="transparent")
        test_row.pack(fill="x", padx=14, pady=(6, 10))
        ctk.CTkButton(
            test_row, text="Test Hindi Greeting ('नमस्ते मालिक')", fg_color=T.CYAN, text_color="#000000",
            hover_color=T.CYAN_DIM, font=("Segoe UI", 12, "bold"), command=self._test_hindi_voice
        ).pack(side="left", padx=(0, 10))
        ctk.CTkButton(
            test_row, text="Test English Voice", fg_color=T.BG_HOVER, text_color=T.CYAN,
            command=self._test_english_voice
        ).pack(side="left")

        wcard = self._card(scroll, "Microphone, Wake Word & Laptop Hinge (Lid Open) Greeting")

        mics = list_microphones()
        self._mic_map = {name: idx for idx, name in mics}
        cur_mic_idx = vcfg.get("mic_device_index", None)
        cur_mic_label = next((n for i, n in mics if i == cur_mic_idx), mics[0][1])

        mr1 = ctk.CTkFrame(wcard, fg_color="transparent")
        mr1.pack(fill="x", padx=14, pady=5)
        ctk.CTkLabel(mr1, text="Microphone Device:", width=155, anchor="w").pack(side="left")
        self.mic_var = tk.StringVar(value=cur_mic_label)
        ctk.CTkOptionMenu(
            mr1, variable=self.mic_var, values=[n for _, n in mics],
            fg_color=T.BG_INPUT, button_color=T.CYAN_DARK, width=320
        ).pack(side="left")

        mr2 = ctk.CTkFrame(wcard, fg_color="transparent")
        mr2.pack(fill="x", padx=14, pady=5)
        ctk.CTkLabel(mr2, text="STT Engine & Lang:", width=155, anchor="w").pack(side="left")
        self.stt_engine_var = tk.StringVar(value=vcfg.get("stt_engine", "auto"))
        ctk.CTkOptionMenu(
            mr2, variable=self.stt_engine_var, values=["auto", "vosk", "google"],
            fg_color=T.BG_INPUT, button_color=T.CYAN_DARK, width=130
        ).pack(side="left", padx=(0, 10))
        self.stt_lang_var = tk.StringVar(value=vcfg.get("stt_language", "hi-IN"))
        ctk.CTkOptionMenu(
            mr2, variable=self.stt_lang_var, values=["hi-IN", "en-IN", "en-US"],
            fg_color=T.BG_INPUT, button_color=T.CYAN_DARK, width=110
        ).pack(side="left", padx=(0, 10))

        vosk_found = find_vosk_model_dir()
        vosk_txt = f"Offline Vosk: Found ({vosk_found.name})" if vosk_found else f"Offline Vosk: Place vosk-model-small-hi-0.22 in {VOSK_MODELS_DIR}"
        ctk.CTkLabel(wcard, text=vosk_txt, text_color=T.SUCCESS if vosk_found else T.TEXT_MUTED, anchor="w").pack(fill="x", padx=14, pady=2)

        self.wake_enabled_var = tk.BooleanVar(value=bool(vcfg.get("wake_word_enabled", False)))
        ctk.CTkSwitch(
            wcard, text="Enable Continuous Wake-Word Listening (Hands-Free)",
            variable=self.wake_enabled_var, progress_color=T.CYAN
        ).pack(anchor="w", padx=14, pady=5)

        wr = ctk.CTkFrame(wcard, fg_color="transparent")
        wr.pack(fill="x", padx=14, pady=4)
        ctk.CTkLabel(wr, text="Wake Phrases (comma):", width=155, anchor="w").pack(side="left")
        self.wake_words_ent = ctk.CTkEntry(wr, fg_color=T.BG_INPUT)
        self.wake_words_ent.insert(0, ", ".join(vcfg.get("wake_words", ["nova", "namaste nova", "hey nova"])))
        self.wake_words_ent.pack(side="left", fill="x", expand=True)

        self.greet_startup_var = tk.BooleanVar(value=bool(vcfg.get("greet_on_startup", True)))
        ctk.CTkSwitch(
            wcard, text="Greet 'नमस्ते मालिक' automatically when PC boots / Nova PC starts",
            variable=self.greet_startup_var, progress_color=T.CYAN
        ).pack(anchor="w", padx=14, pady=4)

        self.greet_lid_var = tk.BooleanVar(value=bool(vcfg.get("greet_on_lid_open", True)))
        ctk.CTkSwitch(
            wcard, text="Monitor Laptop Hinge (Lid Open) & Screen Wake -> Say 'नमस्ते मालिक'",
            variable=self.greet_lid_var, progress_color=T.CYAN
        ).pack(anchor="w", padx=14, pady=4)

        self.speak_brief_var = tk.BooleanVar(value=bool(vcfg.get("speak_system_brief_on_wake", False)))
        ctk.CTkSwitch(
            wcard, text="Also speak short CPU / RAM / Battery brief in Hindi after greeting",
            variable=self.speak_brief_var, progress_color=T.CYAN
        ).pack(anchor="w", padx=14, pady=(4, 10))

    def _build_system_tab(self, parent) -> None:
        scroll = ctk.CTkScrollableFrame(parent, fg_color=T.BG_AMOLED)
        scroll.pack(fill="both", expand=True, padx=6, pady=6)

        scfg = self.config.get("system", default={})
        perms = scfg.get("permissions", {})

        pcard = self._card(scroll, "24/7 Always-On Engine & Startup Automation")
        self.autostart_var = tk.BooleanVar(value=bool(scfg.get("auto_start_with_windows", True)))
        ctk.CTkSwitch(
            pcard, text="Auto-Start Nova PC when Windows turns on (Startup + Task Scheduler)",
            variable=self.autostart_var, progress_color=T.CYAN
        ).pack(anchor="w", padx=14, pady=5)

        self.watchdog_var = tk.BooleanVar(value=bool(scfg.get("run_24_7_watchdog", True)))
        ctk.CTkSwitch(
            pcard, text="24/7 Watchdog Guard (Auto-restarts Nova PC unless in-app STOP button is pressed)",
            variable=self.watchdog_var, progress_color=T.CYAN
        ).pack(anchor="w", padx=14, pady=5)

        self.auto_opt_var = tk.BooleanVar(value=bool(scfg.get("auto_optimize_on_startup", True)))
        ctk.CTkSwitch(
            pcard, text="Auto-Optimize PC at Startup (Clean stale %TEMP% + Trim idle RAM)",
            variable=self.auto_opt_var, progress_color=T.CYAN
        ).pack(anchor="w", padx=14, pady=5)

        self.flush_dns_var = tk.BooleanVar(value=bool(scfg.get("flush_dns_on_optimize", False)))
        ctk.CTkSwitch(
            pcard, text="Flush Windows DNS Cache during optimization",
            variable=self.flush_dns_var, progress_color=T.CYAN
        ).pack(anchor="w", padx=14, pady=5)

        self.prevent_sleep_var = tk.BooleanVar(value=bool(scfg.get("prevent_sleep_on_ac", False)))
        ctk.CTkSwitch(
            pcard, text="Prevent PC Sleep while Nova PC is running 24/7",
            variable=self.prevent_sleep_var, progress_color=T.CYAN
        ).pack(anchor="w", padx=14, pady=(5, 10))

        tcard = self._card(scroll, "Owner PC Control Permissions")
        perm_labels = [
            ("terminal", "Terminal & Shell Access (CMD / PowerShell commands)"),
            ("files_office", "Files, Apps & Office Documents (.docx, .xlsx, .pdf, .txt)"),
            ("web_videos", "Web Browser, Web View & YouTube Video Playback"),
            ("downloads", "Download Software & Files from Web into NovaPC/downloads/"),
            ("screen_narration", "Screen Capture & AI Screen Narration"),
            ("gui_navigation", "Mouse & Keyboard Screen Navigation (PyAutoGUI — Enable carefully)"),
        ]
        for key, label in perm_labels:
            var = tk.BooleanVar(value=bool(perms.get(key, False)))
            self._perm_vars[key] = var
            ctk.CTkSwitch(tcard, text=label, variable=var, progress_color=T.CYAN).pack(anchor="w", padx=14, pady=5)

        acard = self._card(scroll, "Hands-Free Boot & Windows Lock Screen Note")
        note = ctk.CTkTextbox(acard, height=115, fg_color=T.BG_AMOLED, text_color=T.TEXT_SECONDARY, font=("Segoe UI", 11))
        note.pack(fill="x", padx=12, pady=8)
        note.insert("1.0", AUTO_LOGIN_GUIDE)
        note.configure(state="disabled")

    def _build_diagnostics_tab(self, parent) -> None:
        frame = ctk.CTkFrame(parent, fg_color=T.BG_AMOLED)
        frame.pack(fill="both", expand=True, padx=6, pady=6)

        btn_row = ctk.CTkFrame(frame, fg_color="transparent")
        btn_row.pack(fill="x", padx=10, pady=8)

        ctk.CTkButton(
            btn_row, text="Refresh Live Sensors", fg_color=T.CYAN, text_color="#000000",
            hover_color=T.CYAN_DIM, font=("Segoe UI", 12, "bold"), command=self._refresh_diag
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            btn_row, text="Optimize PC Now", fg_color=T.BG_HOVER, text_color=T.SUCCESS,
            command=self._run_opt_now
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            btn_row, text="Open NovaPC Portable Folder", fg_color=T.BG_HOVER, text_color=T.CYAN,
            command=self._open_base_folder
        ).pack(side="left")

        self.diag_box = ctk.CTkTextbox(frame, fg_color=T.BG_SURFACE, text_color=T.TEXT_PRIMARY, font=("Consolas", 12))
        self.diag_box.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self._refresh_diag()

    def _card(self, parent, title: str) -> ctk.CTkFrame:
        card = ctk.CTkFrame(parent, fg_color=T.BG_CARD, border_width=1, border_color=T.BORDER_SUBTLE, corner_radius=10)
        card.pack(fill="x", padx=6, pady=6)
        ctk.CTkLabel(card, text=title, font=("Segoe UI", 13, "bold"), text_color=T.CYAN).pack(anchor="w", padx=12, pady=(10, 4))
        return card

    def _on_local_preset_change(self, choice: str) -> None:
        self.local_url_ent.delete(0, "end")
        if choice == "ollama":
            self.local_url_ent.insert(0, "http://127.0.0.1:11434/v1/chat/completions")
        elif choice == "openjarvis":
            self.local_url_ent.insert(0, "http://127.0.0.1:8000/v1/chat/completions")

    def _test_provider_async(self, provider_key: str) -> None:
        self._apply_entries_to_config()
        self.local_status_lbl.configure(text=f"Testing connection to {provider_key}...", text_color=T.CYAN)

        def _work():
            ok, msg = self.router.test_provider(provider_key)
            self.after(0, lambda: messagebox.showinfo("Connection Test", msg) if ok else messagebox.showerror("Connection Test", msg))
            self.after(0, lambda: self.local_status_lbl.configure(text=msg, text_color=T.SUCCESS if ok else T.DANGER))

        threading.Thread(target=_work, daemon=True).start()

    def _refresh_ollama_models(self) -> None:
        def _work():
            installed = self.router.list_installed_ollama_models()
            catalog_tags = [m["tag"] for m in LOCAL_MODEL_CATALOG]
            merged = list(dict.fromkeys(installed + catalog_tags))
            if installed:
                txt = f"Ollama Online! Installed models ({len(installed)}): {', '.join(installed)}"
                col = T.SUCCESS
            else:
                txt = "Ollama not running or no models installed yet. Click 'Start Ollama' or 'Download / Pull Model'."
                col = T.WARNING
            self.after(0, lambda: self.local_model_combo.configure(values=merged))
            self.after(0, lambda: self.local_status_lbl.configure(text=txt, text_color=col))

        threading.Thread(target=_work, daemon=True).start()

    def _pull_selected_model(self) -> None:
        tag = self.local_model_var.get().strip()
        if not tag:
            return
        self.local_status_lbl.configure(text=f"Starting download for '{tag}'...", text_color=T.CYAN)

        def _work():
            ok, msg = self.router.pull_ollama_model(
                tag,
                progress_cb=lambda s: self.after(0, lambda st=s: self.local_status_lbl.configure(text=f"Downloading {tag}: {st}", text_color=T.CYAN)),
            )
            self.after(0, lambda: self.local_status_lbl.configure(text=msg, text_color=T.SUCCESS if ok else T.DANGER))
            if ok:
                self._refresh_ollama_models()

        threading.Thread(target=_work, daemon=True).start()

    def _start_ollama_btn(self) -> None:
        self.config.set("ai", "local", "portable_models_dir", bool(self.portable_ollama_var.get()))
        ok, msg = self.router.start_ollama_server()
        self.local_status_lbl.configure(text=msg, text_color=T.SUCCESS if ok else T.WARNING)

    def _install_ollama_btn(self) -> None:
        ok, msg = self.router.install_ollama_helper()
        self.local_status_lbl.configure(text=msg, text_color=T.CYAN if ok else T.DANGER)

    def _test_hindi_voice(self) -> None:
        self._apply_entries_to_config()
        self.speaker.speak_greeting()

    def _test_english_voice(self) -> None:
        self._apply_entries_to_config()
        self.speaker.speak("Hello Malik, Nova PC voice engine is online with zero MP3 clutter.", force_hindi=False, priority=True)

    def _refresh_diag(self) -> None:
        info = self.monitor.get_static_pc_info()
        snap = self.monitor.get_snapshot()
        ollama_state = (
            "Running"
            if self.router.is_ollama_running()
            else ("Installed (Stopped)" if self.router.is_ollama_installed() else "Not Installed")
        )
        installed_models = self.router.list_installed_ollama_models()
        lines = [
            "=== NOVA PC HARDWARE & ENVIRONMENT DIAGNOSTICS ===",
            f"Portable Folder : {BASE_DIR}",
            f"Hostname        : {info['hostname']}",
            f"OS              : {info['os']} ({info['arch']})",
            f"CPU             : {info['processor']} ({info['cpu_cores_physical']}C/{info['cpu_cores_logical']}T)",
            f"Total RAM       : {info['ram_total_gb']} GB",
            f"Recommended LLM : {info['recommended_local_model']}",
            f"Ollama Status   : {ollama_state}",
            f"Local Models    : {', '.join(installed_models) if installed_models else 'None detected'}",
            f"Offline Vosk    : {find_vosk_model_dir() or 'Not installed (using online STT fallback)'}",
            "",
            self.monitor.format_ai_context(),
            "All Disk Partitions:",
        ]
        for d in snap.get("disks", []):
            lines.append(f"  - {d['mount']}  {d['free_gb']} GB free / {d['total_gb']} GB ({d['percent']}% used)")
        self.diag_box.configure(state="normal")
        self.diag_box.delete("1.0", "end")
        self.diag_box.insert("1.0", "\n".join(lines))
        self.diag_box.configure(state="disabled")

    def _run_opt_now(self) -> None:
        res = run_startup_optimization(flush_dns=bool(self.flush_dns_var.get()))
        messagebox.showinfo("Nova PC Optimizer", res["summary"])
        self._refresh_diag()

    def _open_base_folder(self) -> None:
        if platform.system() == "Windows":
            os.startfile(str(BASE_DIR))  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", str(BASE_DIR)])

    def _apply_entries_to_config(self) -> None:
        self.config.set("ai", "backend_mode", self.backend_mode_var.get())
        self.config.set("ai", "active_cloud_provider", self.active_cloud_var.get())
        for pkey, ents in self._provider_entries.items():
            self.config.set("ai", "providers", pkey, "api_key", ents["api_key"].get().strip())
            self.config.set("ai", "providers", pkey, "model", ents["model"].get().strip())
            if "account_id" in ents:
                self.config.set("ai", "providers", pkey, "account_id", ents["account_id"].get().strip())

        self.config.set("ai", "local", "server_type", self.local_preset_var.get())
        self.config.set("ai", "local", "base_url", self.local_url_ent.get().strip())
        self.config.set("ai", "local", "model", self.local_model_var.get().strip())
        self.config.set("ai", "local", "portable_models_dir", bool(self.portable_ollama_var.get()))

        self.config.set("voice", "tts_enabled", bool(self.tts_enabled_var.get()))
        self.config.set("voice", "voice_mode", self.voice_mode_var.get())
        self.config.set("voice", "hindi_voice", self.hindi_voice_var.get())
        self.config.set("voice", "english_voice", self.english_voice_var.get())
        self.config.set("voice", "rate", f"{int(self.rate_slider.get()):+d}%")
        self.config.set("voice", "volume", round(float(self.vol_slider.get()) / 100.0, 2))
        self.config.set("voice", "mic_device_index", self._mic_map.get(self.mic_var.get(), None))
        self.config.set("voice", "stt_engine", self.stt_engine_var.get())
        self.config.set("voice", "stt_language", self.stt_lang_var.get())
        self.config.set("voice", "wake_word_enabled", bool(self.wake_enabled_var.get()))
        wlist = [w.strip() for w in self.wake_words_ent.get().split(",") if w.strip()]
        self.config.set("voice", "wake_words", wlist or ["nova", "namaste nova"])
        self.config.set("voice", "greet_on_startup", bool(self.greet_startup_var.get()))
        self.config.set("voice", "greet_on_lid_open", bool(self.greet_lid_var.get()))
        self.config.set("voice", "speak_system_brief_on_wake", bool(self.speak_brief_var.get()))

        self.config.set("system", "auto_start_with_windows", bool(self.autostart_var.get()))
        self.config.set("system", "run_24_7_watchdog", bool(self.watchdog_var.get()))
        self.config.set("system", "auto_optimize_on_startup", bool(self.auto_opt_var.get()))
        self.config.set("system", "flush_dns_on_optimize", bool(self.flush_dns_var.get()))
        self.config.set("system", "prevent_sleep_on_ac", bool(self.prevent_sleep_var.get()))

        for key, var in self._perm_vars.items():
            self.config.set("system", "permissions", key, bool(var.get()))

    def _save_all(self) -> None:
        self._apply_entries_to_config()
        set_windows_autostart(bool(self.autostart_var.get()))
        set_prevent_sleep(bool(self.prevent_sleep_var.get()))
        if self.on_settings_saved:
            self.on_settings_saved()
        messagebox.showinfo("Nova PC", "Settings saved and applied inside NovaPC/config/settings.json!")
        self.destroy()
