from __future__ import annotations

import os
import platform
import subprocess
import threading
import tkinter as tk
from typing import Callable, Optional

import customtkinter as ctk

from src.ai.router import AIRouter
from src.config_manager import ConfigManager, LOCAL_MODEL_CATALOG
from src.paths import BASE_DIR, OLLAMA_MODELS_DIR, VOSK_MODELS_DIR, get_guide_pdf_path
from src.system.bootstrap import LocalBootstrapManager
from src.system.monitor import SystemMonitor
from src.system.persistence import AUTO_LOGIN_GUIDE, set_windows_autostart
from src.ui import theme as T
from src.voice.tts import VoiceSpeaker


class SetupWizardWindow(ctk.CTkToplevel):
    """
    Beginner-Friendly Zero-Click First-Launch Setup Wizard inside NovaPC.exe.
    Includes One-Click Native Local Server Setup + Live Self-Test + Bundled Offline PDF Manual.
    """

    def __init__(
        self,
        master,
        config: ConfigManager,
        router: AIRouter,
        speaker: VoiceSpeaker,
        monitor: SystemMonitor,
        on_complete: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(master)
        self.config = config
        self.router = router
        self.speaker = speaker
        self.monitor = monitor
        self.on_complete = on_complete
        self.bootstrap = LocalBootstrapManager(config=config, router=router, monitor=monitor)

        self.title("Nova PC v2.0 — Easy First-Launch Setup Wizard")
        self.geometry("840x640")
        self.minsize(760, 560)
        self.configure(fg_color=T.BG_AMOLED)
        self.transient(master)
        self.grab_set()

        self.step = 0
        self.total_steps = 4

        self.mode_var = tk.StringVar(value=self.config.get("ai", "backend_mode", default="local_first"))
        self.cloud_provider_var = tk.StringVar(value=self.config.get("ai", "active_cloud_provider", default="gemini"))
        self.cloud_key_var = tk.StringVar(
            value=self.config.get("ai", "providers", self.cloud_provider_var.get(), "api_key", default="")
        )
        default_mod = self.config.get("ai", "local", "model", default=self.bootstrap.choose_best_model_for_pc())
        self.local_model_var = tk.StringVar(value=default_mod)
        self.voice_mode_var = tk.StringVar(value=self.config.get("voice", "voice_mode", default="multi_voice"))
        self.hindi_voice_var = tk.StringVar(value=self.config.get("voice", "hindi_voice", default="hi-IN-MadhurNeural"))
        self.autostart_var = tk.BooleanVar(value=bool(self.config.get("system", "auto_start_with_windows", default=True)))
        self.watchdog_var = tk.BooleanVar(value=bool(self.config.get("system", "run_24_7_watchdog", default=True)))
        self.lid_greet_var = tk.BooleanVar(value=bool(self.config.get("voice", "greet_on_lid_open", default=True)))

        self._build_shell()
        self._render_step()

    def _build_shell(self) -> None:
        top = ctk.CTkFrame(self, fg_color=T.BG_SURFACE, height=64, corner_radius=0)
        top.pack(fill="x")
        top.pack_propagate(False)

        ctk.CTkLabel(
            top, text="NOVA PC v2.0 — ZERO-CLICK LOCAL-FIRST SETUP", font=("Segoe UI", 16, "bold"), text_color=T.CYAN
        ).pack(side="left", padx=20)

        ctk.CTkButton(
            top, text="Open Offline PDF Guide", width=155, height=30, fg_color=T.BG_CARD,
            border_width=1, border_color=T.BORDER_CYAN, text_color=T.CYAN, command=self._open_pdf
        ).pack(side="right", padx=(6, 16))

        self.step_badge = ctk.CTkLabel(top, text="Step 1 / 4", font=("Segoe UI", 12, "bold"), text_color=T.TEXT_SECONDARY)
        self.step_badge.pack(side="right", padx=8)

        self.body = ctk.CTkScrollableFrame(self, fg_color=T.BG_AMOLED)
        self.body.pack(fill="both", expand=True, padx=16, pady=12)

        footer = ctk.CTkFrame(self, fg_color=T.BG_SURFACE, height=58, corner_radius=0)
        footer.pack(fill="x")
        footer.pack_propagate(False)

        self.back_btn = ctk.CTkButton(
            footer, text="Back", width=100, fg_color=T.BG_HOVER, text_color=T.TEXT_PRIMARY, command=self._prev_step
        )
        self.back_btn.pack(side="left", padx=18, pady=12)

        self.next_btn = ctk.CTkButton(
            footer, text="Next  ->", width=130, fg_color=T.CYAN, hover_color=T.CYAN_DIM,
            text_color="#000000", font=("Segoe UI", 12, "bold"), command=self._next_step
        )
        self.next_btn.pack(side="right", padx=18, pady=12)

    def _clear_body(self) -> None:
        for w in self.body.winfo_children():
            w.destroy()

    def _render_step(self) -> None:
        self._clear_body()
        self.step_badge.configure(text=f"Step {self.step + 1} / {self.total_steps}")
        self.back_btn.configure(state="normal" if self.step > 0 else "disabled")
        self.next_btn.configure(text="Finish & Launch" if self.step == self.total_steps - 1 else "Next  ->")

        if self.step == 0:
            self._render_step_1_hardware()
        elif self.step == 1:
            self._render_step_2_one_click_local()
        elif self.step == 2:
            self._render_step_3_voice()
        else:
            self._render_step_4_persistence()

    def _render_step_1_hardware(self) -> None:
        info = self.monitor.get_static_pc_info()
        pdf_ok = "Bundled & Ready" if get_guide_pdf_path().exists() else "Will copy on launch"
        ctk.CTkLabel(
            self.body, text="1. Welcome to Nova PC v2.0 — Automatic PC & RAM Check",
            font=("Segoe UI", 15, "bold"), text_color=T.CYAN
        ).pack(anchor="w", pady=(4, 8))

        card = ctk.CTkFrame(self.body, fg_color=T.BG_CARD, border_width=1, border_color=T.BORDER_SUBTLE)
        card.pack(fill="x", pady=6)
        summary = (
            f"PC Name         : {info['hostname']}\n"
            f"Operating Sys   : {info['os']}\n"
            f"Processor       : {info['processor']} ({info['cpu_cores_logical']} threads)\n"
            f"Detected RAM    : {info['ram_total_gb']} GB\n"
            f"Recommended LLM : {info['recommended_local_model']}\n"
            f"Portable Folder : {BASE_DIR}\n"
            f"Offline Manual  : {pdf_ok} (docs/NovaPC_Complete_Guide.pdf)\n\n"
            "Local Server is set as PRIORITY by default, with 300s timeout and thinking overhead disabled."
        )
        ctk.CTkLabel(card, text=summary, font=("Consolas", 12), text_color=T.TEXT_PRIMARY, justify="left").pack(
            anchor="w", padx=14, pady=12
        )

    def _render_step_2_one_click_local(self) -> None:
        ctk.CTkLabel(
            self.body, text="2. One-Click Native Local AI Setup & Automatic Self-Test",
            font=("Segoe UI", 15, "bold"), text_color=T.CYAN
        ).pack(anchor="w", pady=(4, 8))

        # Big Beginner-Friendly One-Click Card
        auto_card = ctk.CTkFrame(self.body, fg_color=T.BG_CARD, border_width=2, border_color=T.CYAN)
        auto_card.pack(fill="x", pady=6)
        ctk.CTkLabel(
            auto_card, text="PRIORITY: Isolated Local AI Server (127.0.0.1:11434)",
            font=("Segoe UI", 13, "bold"), text_color=T.CYAN
        ).pack(anchor="w", padx=12, pady=(10, 4))

        ctk.CTkLabel(
            auto_card,
            text=(
                "Just pick a model (e.g. qwen3.5:4b) and click the big cyan button below.\n"
                "Nova PC will automatically install/start Ollama natively inside NovaPC/, download\n"
                "the model into NovaPC/models/ollama/, and run a live self-test to prove it replies!"
            ),
            text_color=T.TEXT_SECONDARY, justify="left"
        ).pack(anchor="w", padx=12, pady=(0, 8))

        r = ctk.CTkFrame(auto_card, fg_color="transparent")
        r.pack(fill="x", padx=12, pady=6)
        ctk.CTkLabel(r, text="Model:", font=("Segoe UI", 12, "bold")).pack(side="left", padx=(0, 8))
        ctk.CTkOptionMenu(
            r, variable=self.local_model_var, values=[m["tag"] for m in LOCAL_MODEL_CATALOG],
            fg_color=T.BG_INPUT, button_color=T.CYAN_DARK, width=190
        ).pack(side="left", padx=(0, 10))

        self.one_click_btn = ctk.CTkButton(
            r, text="ONE-CLICK AUTO-SETUP & SELF-TEST", height=36, fg_color=T.CYAN,
            hover_color=T.CYAN_DIM, text_color="#000000", font=("Segoe UI", 12, "bold"),
            command=self._run_zero_click
        )
        self.one_click_btn.pack(side="left", fill="x", expand=True)

        self.wiz_status = ctk.CTkLabel(
            auto_card, text=f"Isolated models folder: {OLLAMA_MODELS_DIR}",
            text_color=T.TEXT_SECONDARY, anchor="w", justify="left"
        )
        self.wiz_status.pack(fill="x", padx=12, pady=(6, 10))

        # Optional Cloud Fallback Card
        ccard = ctk.CTkFrame(self.body, fg_color=T.BG_SURFACE, border_width=1, border_color=T.BORDER_SUBTLE)
        ccard.pack(fill="x", pady=8)
        ctk.CTkLabel(
            ccard, text="Optional Backup Cloud API Key (Used only if Local Server is offline)",
            font=("Segoe UI", 12, "bold"), text_color=T.TEXT_PRIMARY
        ).pack(anchor="w", padx=12, pady=(8, 4))
        cr = ctk.CTkFrame(ccard, fg_color="transparent")
        cr.pack(fill="x", padx=12, pady=(2, 10))
        ctk.CTkOptionMenu(
            cr, variable=self.cloud_provider_var, values=["gemini", "groq", "openrouter", "grok", "cloudflare"],
            fg_color=T.BG_INPUT, button_color=T.CYAN_DARK, width=130
        ).pack(side="left", padx=(0, 8))
        ctk.CTkEntry(
            cr, textvariable=self.cloud_key_var,
            placeholder_text="Optional API key (leave empty for 100% local offline AI)",
            show="*", fg_color=T.BG_INPUT
        ).pack(side="left", fill="x", expand=True)

    def _run_zero_click(self) -> None:
        self.one_click_btn.configure(state="disabled", text="Setting up & Testing...")
        target = self.local_model_var.get().strip()

        def _work():
            ok, msg = self.bootstrap.run_zero_click_setup(
                target_model=target,
                progress_cb=lambda s: self.after(0, lambda st=s: self.wiz_status.configure(text=st, text_color=T.CYAN)),
            )
            self.after(0, lambda: self.wiz_status.configure(text=msg, text_color=T.SUCCESS if ok else T.DANGER))
            self.after(0, lambda: self.one_click_btn.configure(state="normal", text="ONE-CLICK AUTO-SETUP & SELF-TEST"))

        threading.Thread(target=_work, daemon=True).start()

    def _render_step_3_voice(self) -> None:
        ctk.CTkLabel(
            self.body, text="3. Voice Talk, Native Hindi Greeting & Multi-Voice Setup",
            font=("Segoe UI", 15, "bold"), text_color=T.CYAN
        ).pack(anchor="w", pady=(4, 8))

        card = ctk.CTkFrame(self.body, fg_color=T.BG_CARD, border_width=1, border_color=T.BORDER_SUBTLE)
        card.pack(fill="x", pady=6)

        r1 = ctk.CTkFrame(card, fg_color="transparent")
        r1.pack(fill="x", padx=12, pady=8)
        ctk.CTkLabel(r1, text="Conversation Voice Mode:", width=175, anchor="w").pack(side="left")
        ctk.CTkOptionMenu(
            r1, variable=self.voice_mode_var, values=["multi_voice", "hindi_native", "hinglish", "english_in"],
            fg_color=T.BG_INPUT, button_color=T.CYAN_DARK, width=200
        ).pack(side="left")

        r2 = ctk.CTkFrame(card, fg_color="transparent")
        r2.pack(fill="x", padx=12, pady=6)
        ctk.CTkLabel(r2, text="Natural Hindi Voice:", width=175, anchor="w").pack(side="left")
        ctk.CTkOptionMenu(
            r2, variable=self.hindi_voice_var, values=["hi-IN-MadhurNeural", "hi-IN-SwaraNeural"],
            fg_color=T.BG_INPUT, button_color=T.CYAN_DARK, width=200
        ).pack(side="left")

        ctk.CTkSwitch(
            card, text="Monitor Laptop Hinge (Lid Open) & Screen Wake -> Speak 'नमस्ते मालिक'",
            variable=self.lid_greet_var, progress_color=T.CYAN
        ).pack(anchor="w", padx=12, pady=8)

        ctk.CTkButton(
            card, text="Test Voice Now ('नमस्ते मालिक')", fg_color=T.CYAN, text_color="#000000",
            hover_color=T.CYAN_DIM, font=("Segoe UI", 12, "bold"), command=self._wiz_test_voice
        ).pack(anchor="w", padx=12, pady=(4, 12))

        info = (
            "• Zero MP3 Clutter: All spoken replies stream straight through RAM using edge-tts + pygame.\n"
            "• Global Voice Hotkey: Press Ctrl + Alt + V from anywhere on Windows to talk.\n"
            f"• Offline Wake Word (Optional): Extract vosk-model-small-hi-0.22 inside {VOSK_MODELS_DIR}"
        )
        ctk.CTkLabel(self.body, text=info, text_color=T.TEXT_SECONDARY, justify="left").pack(anchor="w", padx=6, pady=8)

    def _render_step_4_persistence(self) -> None:
        ctk.CTkLabel(
            self.body, text="4. 24/7 Always-On Engine & Global Hotkeys Ready",
            font=("Segoe UI", 15, "bold"), text_color=T.CYAN
        ).pack(anchor="w", pady=(4, 8))

        card = ctk.CTkFrame(self.body, fg_color=T.BG_CARD, border_width=1, border_color=T.BORDER_SUBTLE)
        card.pack(fill="x", pady=6)

        ctk.CTkSwitch(
            card, text="Auto-Start Nova PC automatically when Windows boots",
            variable=self.autostart_var, progress_color=T.CYAN
        ).pack(anchor="w", padx=14, pady=8)

        ctk.CTkSwitch(
            card, text="Run 24/7 Watchdog Guard (Closing window hides to tray; only STOP NOVA PC shuts down)",
            variable=self.watchdog_var, progress_color=T.CYAN
        ).pack(anchor="w", padx=14, pady=8)

        note = ctk.CTkTextbox(card, height=130, fg_color=T.BG_AMOLED, text_color=T.TEXT_SECONDARY, font=("Segoe UI", 11))
        note.pack(fill="x", padx=12, pady=10)
        note.insert("1.0", AUTO_LOGIN_GUIDE)
        note.configure(state="disabled")

    def _open_pdf(self) -> None:
        pdf = get_guide_pdf_path()
        if pdf.exists():
            if platform.system() == "Windows":
                os.startfile(str(pdf))  # type: ignore[attr-defined]
            else:
                subprocess.Popen(["xdg-open", str(pdf)])

    def _wiz_test_voice(self) -> None:
        self.config.set("voice", "hindi_voice", self.hindi_voice_var.get())
        self.speaker.speak_greeting()

    def _prev_step(self) -> None:
        if self.step > 0:
            self.step -= 1
            self._render_step()

    def _next_step(self) -> None:
        if self.step < self.total_steps - 1:
            self.step += 1
            self._render_step()
        else:
            self._finish()

    def _finish(self) -> None:
        self.config.set("ai", "backend_mode", self.mode_var.get())
        provider = self.cloud_provider_var.get()
        self.config.set("ai", "active_cloud_provider", provider)
        if self.cloud_key_var.get().strip():
            self.config.set("ai", "providers", provider, "api_key", self.cloud_key_var.get().strip())
        self.config.set("ai", "local", "model", self.local_model_var.get().strip())
        self.config.set("voice", "voice_mode", self.voice_mode_var.get())
        self.config.set("voice", "hindi_voice", self.hindi_voice_var.get())
        self.config.set("voice", "greet_on_lid_open", bool(self.lid_greet_var.get()))
        self.config.set("system", "auto_start_with_windows", bool(self.autostart_var.get()))
        self.config.set("system", "run_24_7_watchdog", bool(self.watchdog_var.get()))
        self.config.set("app", "first_run_completed", True)
        set_windows_autostart(bool(self.autostart_var.get()))
        if self.on_complete:
            self.on_complete()
        self.destroy()
