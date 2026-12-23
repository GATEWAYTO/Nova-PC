from __future__ import annotations

"""
Zero-Click First-Run Native Bootstrap & Self-Tester for Nova PC.
Designed so even a 10-year-old can run NovaPC.exe once and have:
1. Isolated portable folders (runtime/ollama/, models/ollama/, docs/NovaPC_Complete_Guide.pdf)
2. Local Ollama server started on 127.0.0.1:11434
3. Selected or RAM-matched open-source model pulled natively inside NovaPC/models/ollama/
4. Live self-test ("Ping" -> "OK") verifying the AI replies cleanly.
"""

import logging
import platform
import shutil
import subprocess
import time
import zipfile
from typing import Callable, Tuple

import requests

from src.ai.router import AIRouter
from src.config_manager import ConfigManager
from src.paths import (
    OLLAMA_MODELS_DIR,
    OLLAMA_RUNTIME_DIR,
    VOSK_MODELS_DIR,
    get_writable_vosk_dir,
    ensure_portable_dirs,
    get_guide_pdf_path,
)
from src.system.monitor import SystemMonitor

logger = logging.getLogger("NovaPC.Bootstrap")

OLLAMA_WIN_INSTALLER_URL = "https://ollama.com/download/OllamaSetup.exe"


VOSK_MODEL_CATALOG = [
    {
        "id": "vosk-model-small-en-in-0.4",
        "name": "Indian English (Small ~36 MB — Best for Hinglish & Indian Accent)",
        "size": "36 MB",
        "url": "https://alphacephei.com/vosk/models/vosk-model-small-en-in-0.4.zip",
    },
    {
        "id": "vosk-model-small-hi-0.22",
        "name": "Hindi Native (Small ~42 MB — Devanagari Hindi)",
        "size": "42 MB",
        "url": "https://alphacephei.com/vosk/models/vosk-model-small-hi-0.22.zip",
    },
    {
        "id": "vosk-model-small-en-us-0.15",
        "name": "US English (Small ~40 MB — General English)",
        "size": "40 MB",
        "url": "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip",
    },
]


def check_windows_mic_permission() -> dict:
    """Inspect Windows 10/11 Microphone Privacy ConsentStore for current user."""
    if platform.system() != "Windows":
        return {"supported": False, "allowed": True, "detail": "Non-Windows OS"}
    try:
        import winreg

        base = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"
        app_val = "Unknown"
        desk_val = "Unknown"
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base) as k:
                app_val = str(winreg.QueryValueEx(k, "Value")[0])
        except Exception:
            pass
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base + r"\NonPackaged") as k:
                desk_val = str(winreg.QueryValueEx(k, "Value")[0])
        except Exception:
            pass
        allowed = (app_val.lower() != "deny") and (desk_val.lower() != "deny")
        return {
            "supported": True,
            "allowed": allowed,
            "apps_value": app_val,
            "desktop_value": desk_val,
            "detail": f"Windows Mic Privacy -> Apps: {app_val} | Desktop Apps: {desk_val}",
        }
    except Exception as exc:
        return {"supported": True, "allowed": True, "detail": f"Check skipped: {exc}"}


def enable_windows_mic_permission_user() -> tuple:
    """Set HKCU microphone & NonPackaged desktop-app consent to Allow (mirrors toggling On in Settings)."""
    if platform.system() != "Windows":
        return True, "Non-Windows OS"
    try:
        import winreg

        base = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"
        for sub in (base, base + r"\NonPackaged"):
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, sub) as k:
                winreg.SetValueEx(k, "Value", 0, winreg.REG_SZ, "Allow")
        return True, "Windows Desktop Microphone permission set to Allow."
    except Exception as exc:
        return False, f"Could not update Windows Mic Privacy registry: {exc}"



class LocalBootstrapManager:
    def __init__(self, config: ConfigManager, router: AIRouter, monitor: SystemMonitor) -> None:
        self.config = config
        self.router = router
        self.monitor = monitor

    def detect_nvidia_vram_gb(self) -> float:
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            out = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                creationflags=flags,
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=3,
            ).strip()
            if out:
                mb = float(out.splitlines()[0].strip())
                return round(mb / 1024.0, 2)
        except Exception:
            pass
        return 0.0

    def choose_best_model_for_pc(self) -> str:
        vram = self.detect_nvidia_vram_gb()
        if 3.0 <= vram <= 5.5:
            # 4 GB VRAM GPUs like GTX 1650: qwen2.5:3b is rock-solid for Hindi/Hinglish/English
            return "qwen2.5:3b"
        if vram >= 6.0:
            return "qwen3.5:4b"
        info = self.monitor.get_static_pc_info()
        ram = float(info.get("ram_total_gb", 8.0))
        if ram < 6.5:
            return "qwen2.5:0.5b"
        if ram < 10.5:
            return "qwen2.5:1.5b"
        return "qwen2.5:3b"

    def run_zero_click_setup(
        self,
        target_model: str,
        progress_cb: Callable[[str], None],
    ) -> Tuple[bool, str]:
        """Full guided native setup + live local server self-test."""
        ensure_portable_dirs()
        guide_pdf = get_guide_pdf_path()
        if guide_pdf.exists():
            progress_cb(f"[1/5] Offline PDF Manual verified: {guide_pdf.name}")
        else:
            progress_cb("[1/5] Portable folders initialized.")

        # Step 2: Check / install Ollama runtime
        progress_cb("[2/5] Checking local Ollama server runtime...")
        if not self.router.is_ollama_installed():
            if platform.system() == "Windows":
                ok_dl, dl_msg = self._download_and_run_ollama_installer(progress_cb)
                if not ok_dl:
                    return False, dl_msg
            else:
                return False, "Ollama is not installed on this OS. Install Ollama from https://ollama.com/download"

        # Step 3: Start isolated local server on 127.0.0.1:11434
        progress_cb("[3/5] Starting isolated local server on 127.0.0.1:11434...")
        self.config.set("ai", "backend_mode", "local_first")
        self.config.set("ai", "local", "portable_models_dir", True)
        self.config.set("ai", "local", "isolated_native_install", True)
        self.config.set("ai", "local", "read_timeout_seconds", 300)
        self.config.set("ai", "local", "disable_thinking", True)

        if not self.router.is_ollama_running():
            ok_start, start_msg = self.router.start_ollama_server()
            if not ok_start:
                return False, start_msg
            # Wait up to 15 seconds for port 11434 to come online
            for _ in range(15):
                if self.router.is_ollama_running():
                    break
                time.sleep(1.0)
            if not self.router.is_ollama_running():
                return False, "Ollama started but port 127.0.0.1:11434 did not respond yet. Wait 5 seconds and click Self-Test."

        # Step 4: Pull model natively into NovaPC/models/ollama/ if not already present
        model_tag = (target_model or self.choose_best_model_for_pc()).strip()
        self.config.set("ai", "local", "model", model_tag)
        installed = self.router.list_installed_ollama_models()
        if not any(m == model_tag or m.startswith(model_tag + ":") for m in installed):
            progress_cb(f"[4/5] Downloading '{model_tag}' into {OLLAMA_MODELS_DIR}...")
            ok_pull, pull_msg = self.router.pull_ollama_model(
                model_tag, progress_cb=lambda s: progress_cb(f"[4/5] {model_tag}: {s}")
            )
            if not ok_pull:
                return False, pull_msg
        else:
            progress_cb(f"[4/5] Model '{model_tag}' is already available locally!")

        # Step 5: Live Local Server Self-Test
        progress_cb(f"[5/5] Running live self-test on '{model_tag}' (please wait)...")
        ok_test, test_msg = self.router.test_provider("local")
        if ok_test:
            self.config.set("app", "first_run_completed", True)
            progress_cb(f"ALL CHECKS PASSED! {test_msg}")
            return True, f"Local-First AI Ready! {test_msg}"
        return False, f"Model installed, but self-test returned: {test_msg}"

    def _download_and_run_ollama_installer(self, progress_cb: Callable[[str], None]) -> Tuple[bool, str]:
        """Download OllamaSetup.exe into NovaPC/runtime/ollama/ and launch silent installer."""
        OLLAMA_RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        installer = OLLAMA_RUNTIME_DIR / "OllamaSetup.exe"
        try:
            if not installer.exists():
                progress_cb("[2/5] Downloading OllamaSetup.exe into NovaPC/runtime/ollama/...")
                with requests.get(OLLAMA_WIN_INSTALLER_URL, stream=True, timeout=300) as r:
                    r.raise_for_status()
                    total = int(r.headers.get("content-length") or 0)
                    done = 0
                    with open(installer, "wb") as f:
                        for chunk in r.iter_content(chunk_size=131072):
                            if chunk:
                                f.write(chunk)
                                done += len(chunk)
                                if total > 0:
                                    pct = int((done / total) * 100)
                                    progress_cb(f"[2/5] Downloading OllamaSetup.exe: {pct}%")
            progress_cb("[2/5] Installing Ollama runtime natively (please accept prompt if shown)...")
            subprocess.run([str(installer), "/VERYSILENT", "/NORESTART"], check=False, timeout=180)
            time.sleep(3.0)
            if self.router.is_ollama_installed() or shutil.which("ollama"):
                return True, "Ollama installed."
            return False, "Ollama installer finished, please restart NovaPC.exe once so Windows refreshes PATH."
        except Exception as exc:
            return False, f"Auto-download failed ({exc}). Click 'Install Ollama' manually."

    def run_vosk_setup(
        self,
        model_id: str,
        progress_cb: Callable[[str], None],
    ) -> Tuple[bool, str]:
        """One-Click Offline Vosk Audio Input Installer & Live Mic Verifier (bulletproof)."""
        ensure_portable_dirs()
        vosk_root = get_writable_vosk_dir()
        vosk_root.mkdir(parents=True, exist_ok=True)
        entry = next((m for m in VOSK_MODEL_CATALOG if m["id"] == model_id), VOSK_MODEL_CATALOG[0])
        mid = entry["id"]
        target_dir = vosk_root / mid
        part_file = vosk_root / f"{mid}.zip.part"
        zip_file = vosk_root / f"{mid}.zip"

        # Step 1: Ensure Windows desktop microphone permission is enabled
        progress_cb("[1/4] Checking & enabling Windows Microphone permission for desktop apps...")
        enable_windows_mic_permission_user()

        def _is_valid_vosk(p: Path) -> bool:
            return p.is_dir() and ((p / "conf").exists() or (p / "am").exists())

        # Step 2: Download official Vosk model zip if not already extracted
        if not _is_valid_vosk(target_dir):
            try:
                progress_cb(f"[2/4] Downloading {mid} ({entry['size']}) into {vosk_root}...")
                headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) NovaPC/1.0.3"}
                with requests.get(entry["url"], headers=headers, stream=True, timeout=(20, 300), allow_redirects=True) as r:
                    r.raise_for_status()
                    total = int(r.headers.get("content-length") or 0)
                    done = 0
                    last_pct = -1
                    with open(part_file, "wb") as f:
                        for chunk in r.iter_content(chunk_size=131072):
                            if chunk:
                                f.write(chunk)
                                done += len(chunk)
                                if total > 0:
                                    pct = int((done / total) * 100)
                                    if pct != last_pct:
                                        last_pct = pct
                                        progress_cb(f"[2/4] Downloading {mid}: {pct}% ({done // (1024*1024)}/{max(1, total // (1024*1024))} MB)")
                part_file.replace(zip_file)
            except Exception as exc:
                try:
                    part_file.unlink(missing_ok=True)
                except Exception:
                    pass
                return False, f"Vosk download failed ({exc}). Check internet connection and retry."

            # Step 3: Extract cleanly and locate extracted folder
            try:
                progress_cb(f"[3/4] Extracting {mid} into {vosk_root}...")
                with zipfile.ZipFile(zip_file, "r") as zf:
                    zf.extractall(vosk_root)
                try:
                    zip_file.unlink(missing_ok=True)
                except Exception:
                    pass
                if not _is_valid_vosk(target_dir):
                    for child in sorted(vosk_root.iterdir()):
                        if _is_valid_vosk(child):
                            target_dir = child
                            mid = child.name
                            break
                if not _is_valid_vosk(target_dir):
                    return False, f"Extracted {mid}, but could not find conf/am model files inside {vosk_root}."
            except Exception as exc:
                return False, f"Vosk extraction failed: {exc}"
        else:
            progress_cb(f"[2/4] Vosk model '{mid}' is already installed locally at {target_dir}!")

        # Step 4: Verify Vosk loads & probe microphone
        progress_cb(f"[4/4] Verifying offline Vosk engine ({mid}) & testing your microphone...")
        vosk_loaded = False
        vosk_warn = ""
        try:
            from vosk import Model, SetLogLevel

            SetLogLevel(-1)
            _ = Model(str(target_dir))
            vosk_loaded = True
        except Exception as exc:
            vosk_warn = f" (Vosk DLL note: {exc})"
            logger.warning("Vosk load warning: %s", exc)

        self.config.set("voice", "vosk_model", mid)
        self.config.set("voice", "stt_engine", "auto")
        from src.voice.stt import probe_microphone

        dev_idx = self.config.get("voice", "mic_device_index", default=None)
        probe = probe_microphone(device_index=dev_idx, duration=0.8)
        if vosk_loaded and probe.get("ok"):
            msg = f"ALL VOICE CHECKS PASSED! Offline Vosk ({mid}) Ready | {probe['message']}"
            progress_cb(msg)
            return True, msg
        if not vosk_loaded:
            msg = f"Model saved at {target_dir}, but Vosk engine could not initialize{vosk_warn}. Online sounddevice mic is still active."
            progress_cb(msg)
            return False, msg
        msg = f"Vosk ({mid}) ready, but mic check reported: {probe.get('message')}"
        progress_cb(msg)
        return True, msg
