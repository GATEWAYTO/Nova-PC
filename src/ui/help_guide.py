from __future__ import annotations

import os
import platform
import subprocess
import threading
from tkinter import messagebox
from typing import Callable, Optional

import customtkinter as ctk

from src.ai.router import AIRouter
from src.config_manager import LOCAL_MODEL_CATALOG
from src.paths import BASE_DIR, OLLAMA_MODELS_DIR, SETTINGS_FILE, get_guide_pdf_path
from src.ui import theme as T


class HelpGuideWindow(ctk.CTkToplevel):
    """
    In-App 3-Tab Help, Hotkeys & Detailed Local-First Backend Configuration Guide.
    Accessible anytime from the Nova PC cockpit header ('Help ?') or System Tray.
    """

    def __init__(
        self,
        master,
        router: AIRouter,
        on_open_settings: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(master)
        self.router = router
        self.on_open_settings = on_open_settings

        self.title("Nova PC — Help, Hotkeys & Backend Guide")
        self.geometry("860x640")
        self.minsize(760, 560)
        self.configure(fg_color=T.BG_AMOLED)
        self.transient(master)
        self.grab_set()

        self._build_ui()

    def _build_ui(self) -> None:
        header = ctk.CTkFrame(self, fg_color=T.BG_SURFACE, height=58, corner_radius=0)
        header.pack(fill="x")
        header.pack_propagate(False)

        ctk.CTkLabel(
            header, text="NOVA PC  |  USER MANUAL, HOTKEYS & LOCAL-FIRST GUIDE",
            font=("Segoe UI", 15, "bold"), text_color=T.CYAN
        ).pack(side="left", padx=18)

        ctk.CTkButton(
            header, text="Open Offline PDF Guide", width=160, fg_color=T.CYAN, hover_color=T.CYAN_DIM,
            text_color="#000000", font=("Segoe UI", 11, "bold"), command=self._open_pdf
        ).pack(side="right", padx=16, pady=12)

        tabs = ctk.CTkTabview(
            self,
            fg_color=T.BG_SURFACE,
            segmented_button_fg_color=T.BG_CARD,
            segmented_button_selected_color=T.CYAN,
            segmented_button_selected_hover_color=T.CYAN_DIM,
            segmented_button_unselected_color=T.BG_CARD,
            text_color=T.TEXT_PRIMARY,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        tabs.pack(fill="both", expand=True, padx=14, pady=10)

        t1 = tabs.add("1. How to Use")
        t2 = tabs.add("2. Global Hotkeys & Safety")
        t3 = tabs.add("3. Local-First Backend Guide")

        self._build_tab_usage(t1)
        self._build_tab_hotkeys(t2)
        self._build_tab_backend(t3)

        footer = ctk.CTkFrame(self, fg_color=T.BG_SURFACE, height=52, corner_radius=0)
        footer.pack(fill="x")
        footer.pack_propagate(False)

        ctk.CTkButton(
            footer, text="Open Settings Studio", fg_color=T.BG_CARD, hover_color=T.BG_HOVER,
            border_width=1, border_color=T.BORDER_CYAN, text_color=T.CYAN, command=self._go_settings
        ).pack(side="left", padx=14, pady=10)

        ctk.CTkButton(
            footer, text="Open config/settings.json", fg_color=T.BG_CARD, hover_color=T.BG_HOVER,
            text_color=T.TEXT_PRIMARY, command=self._open_settings_json
        ).pack(side="left", padx=6, pady=10)

        ctk.CTkButton(
            footer, text="Test Local Server Now", fg_color=T.BG_CARD, hover_color=T.BG_HOVER,
            text_color=T.SUCCESS, command=self._test_local
        ).pack(side="right", padx=14, pady=10)

    def _make_readonly_box(self, parent, content: str) -> None:
        box = ctk.CTkTextbox(parent, fg_color=T.BG_AMOLED, text_color=T.TEXT_PRIMARY, font=("Consolas", 11.5), wrap="word")
        box.pack(fill="both", expand=True, padx=8, pady=8)
        box.insert("1.0", content)
        box.configure(state="disabled")

    def _build_tab_usage(self, parent) -> None:
        text = (
            "WELCOME TO NOVA PC v2.0 (24/7 LOCAL-FIRST PERSONAL AI)\n"
            "=====================================================\n\n"
            "1. TALK OR TYPE ANYTIME\n"
            "   - Press Ctrl + Alt + V (or click MIC) to speak in Hindi, Hinglish, or English.\n"
            "   - Press Ctrl + Alt + Space to pop open the floating cockpit and type immediately.\n"
            "   - All AI replies stream directly through RAM (zero .mp3 files saved on your PC).\n\n"
            "2. FAST SLASH COMMANDS (INSTANT — NO AI WAIT)\n"
            "   /status            -> Live CPU, RAM, Disk, Wi-Fi speed, Battery & Temperatures\n"
            "   /optimize          -> Clean stale %TEMP% files & trim idle background RAM\n"
            "   /youtube <query>   -> Play a YouTube video directly in your browser\n"
            "   /open <app/path>   -> Open any Windows app, folder, or Office document\n"
            "   /screen            -> Capture & narrate what is currently on your screen\n"
            "   /run <command>     -> Run a CMD/PowerShell command (asks Y/N approval first)\n"
            "   /download <url>    -> Download software/files into NovaPC/downloads/\n"
            "   resume             -> Unlock Nova PC after pressing Emergency Stop (Ctrl+Alt+End)\n\n"
            "3. LAPTOP HINGE (LID OPEN) GREETING\n"
            "   - Whenever your PC starts or your laptop lid/screen opens, Nova PC automatically\n"
            "     greets you in natural Hindi: 'नमस्ते मालिक'.\n\n"
            "4. 24/7 BACKGROUND MODE & SINGLE STOP BUTTON\n"
            "   - Clicking the window X button hides Nova PC to the Windows System Tray so voice,\n"
            "     hotkeys, lid detection, and sensors keep running 24/7.\n"
            "   - Only clicking the red 'STOP NOVA PC' button shuts down NovaPC.exe and its Watchdog.\n"
        )
        self._make_readonly_box(parent, text)

    def _build_tab_hotkeys(self, parent) -> None:
        text = (
            "ITACHI-STYLE GLOBAL HOTKEYS (WORK OVER ANY APP OR GAME)\n"
            "=======================================================\n\n"
            "  Ctrl + Alt + V      | Push-to-Talk Voice (start listening)\n"
            "  Ctrl + Alt + Space  | Quick Type (open cockpit & focus input bar)\n"
            "  Ctrl + Alt + H      | Toggle Floating Cockpit HUD (show / hide)\n"
            "  Ctrl + Alt + X      | Dismiss & Mute (stop speaking & hide HUD)\n"
            "  Ctrl + Alt + Y      | APPROVE pending guarded PC action\n"
            "  Ctrl + Alt + N      | DENY pending guarded PC action\n"
            "  Ctrl + Alt + End    | EMERGENCY STOP (pauses everything until you type 'resume')\n\n"
            "SAFETY & PERMISSION GUARDRAILS\n"
            "------------------------------\n"
            "- Safe Tools (Run automatically): /status, /optimize, /youtube, /open, list_files, /screen.\n"
            "- Guarded Tools (Require Ctrl+Alt+Y approval before executing):\n"
            "    * run_terminal   (CMD / PowerShell commands)\n"
            "    * write_file     (Creating or modifying text / .docx / .xlsx files)\n"
            "    * download_file  (Downloading files/installers from the web)\n"
            "    * gui_action     (Mouse clicks and keyboard typing via PyAutoGUI)\n\n"
            "- Every approved/denied action and emergency stop is logged in:\n"
            f"  {BASE_DIR / 'logs' / 'nova.log'}\n"
        )
        self._make_readonly_box(parent, text)

    def _build_tab_backend(self, parent) -> None:
        scroll = ctk.CTkScrollableFrame(parent, fg_color=T.BG_AMOLED)
        scroll.pack(fill="both", expand=True, padx=6, pady=6)

        cmd_local = f'set OLLAMA_MODELS={OLLAMA_MODELS_DIR} && set OLLAMA_HOST=127.0.0.1:11434 && ollama serve'
        cmd_restart = 'taskkill /IM "ollama app.exe" /F & taskkill /IM "ollama.exe" /F'

        copy_row = ctk.CTkFrame(scroll, fg_color=T.BG_CARD, border_width=1, border_color=T.BORDER_SUBTLE)
        copy_row.pack(fill="x", padx=6, pady=6)
        ctk.CTkLabel(copy_row, text="One-Click Copy CMD Commands (Isolated 127.0.0.1:11434)", font=("Segoe UI", 12, "bold"), text_color=T.CYAN).pack(anchor="w", padx=12, pady=(8, 4))

        brow = ctk.CTkFrame(copy_row, fg_color="transparent")
        brow.pack(fill="x", padx=12, pady=(0, 10))
        ctk.CTkButton(brow, text="Copy Start Isolated Ollama CMD", width=215, fg_color=T.CYAN_DARK, text_color=T.TEXT_PRIMARY, command=lambda: self._copy(cmd_local)).pack(side="left", padx=(0, 8))
        ctk.CTkButton(brow, text="Copy Stop Old Ollama CMD", width=185, fg_color=T.BG_HOVER, text_color=T.WARNING, command=lambda: self._copy(cmd_restart)).pack(side="left", padx=(0, 8))
        ctk.CTkButton(brow, text="Copy Pull qwen3.5:4b", width=155, fg_color=T.BG_HOVER, text_color=T.SUCCESS, command=lambda: self._copy("ollama pull qwen3.5:4b")).pack(side="left")

        model_rows = "\n".join(
            f"  {m['tag']:<16} | {m['params']:<4} | {m['size']:<11} | {m['ram']:<12} | {m['best_for']}"
            for m in LOCAL_MODEL_CATALOG
        )
        details = (
            "1. LOCAL-FIRST PRIORITY ROUTING (DEFAULT)\n"
            "   - local_first   : Tries Local Ollama Server FIRST, then Cloud APIs if offline.\n"
            "   - local_server  : 100% private offline local server only.\n"
            "   - cloud_api     : Cloud providers only (Gemini, Groq, OpenRouter, Grok, Cloudflare).\n"
            "   - auto_fallback : Primary Cloud API -> Backup Clouds -> Local Server.\n\n"
            "2. LOCAL SERVER ENDPOINTS & CPU TIMEOUT PROTECTION\n"
            "   - Ollama URL     : http://127.0.0.1:11434/v1/chat/completions\n"
            "   - OpenJarvis URL : http://127.0.0.1:8000/v1/chat/completions\n"
            "   - Read Timeout   : 300 seconds (5 minutes) for smooth CPU inference.\n"
            "   - Thinking Mode  : Disabled by default ('think': false) so qwen3.5:4b replies fast.\n"
            f"   - Portable Folder: {BASE_DIR}\n"
            f"   - Models Folder  : {OLLAMA_MODELS_DIR}\n\n"
            "3. LOCAL OPEN-SOURCE MODEL RAM GUIDE\n"
            f"{model_rows}\n\n"
            "4. CLOUD API PROVIDERS (OPTIONAL FALLBACK IN SETTINGS)\n"
            "   - Google Gemini      : gemini-3.5-flash\n"
            "   - Groq Cloud         : llama-3.3-70b-versatile\n"
            "   - OpenRouter         : openrouter/free\n"
            "   - xAI Grok           : grok-4.7\n"
            "   - Cloudflare Workers : @cf/meta/llama-3.1-8b-instruct (requires Account ID)\n"
        )
        box = ctk.CTkTextbox(scroll, height=390, fg_color=T.BG_SURFACE, text_color=T.TEXT_PRIMARY, font=("Consolas", 11))
        box.pack(fill="both", expand=True, padx=6, pady=6)
        box.insert("1.0", details)
        box.configure(state="disabled")

    def _copy(self, txt: str) -> None:
        self.clipboard_clear()
        self.clipboard_append(txt)
        messagebox.showinfo("Copied", f"Copied command to clipboard:\n\n{txt}")

    def _open_pdf(self) -> None:
        pdf = get_guide_pdf_path()
        if not pdf.exists():
            messagebox.showwarning("PDF Not Found", f"Expected offline guide at:\n{pdf}")
            return
        if platform.system() == "Windows":
            os.startfile(str(pdf))  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", str(pdf)])

    def _open_settings_json(self) -> None:
        if SETTINGS_FILE.exists():
            if platform.system() == "Windows":
                os.startfile(str(SETTINGS_FILE))  # type: ignore[attr-defined]
            else:
                subprocess.Popen(["xdg-open", str(SETTINGS_FILE)])

    def _go_settings(self) -> None:
        self.destroy()
        if self.on_open_settings:
            self.on_open_settings()

    def _test_local(self) -> None:
        def _work():
            ok, msg = self.router.test_provider("local")
            self.after(0, lambda: messagebox.showinfo("Local Server Test", msg) if ok else messagebox.showerror("Local Server Test", msg))

        threading.Thread(target=_work, daemon=True).start()
