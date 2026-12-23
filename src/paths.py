from __future__ import annotations

import logging
import os
import sys
from pathlib import Path


def get_base_dir() -> Path:
    """Return the single portable NovaPC root folder next to NovaPC.exe (or repo root in dev)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_bundle_dir() -> Path:
    """Return PyInstaller temporary bundle dir if frozen, else repo root."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent


BASE_DIR = get_base_dir()
CONFIG_DIR = BASE_DIR / "config"
RUNTIME_DIR = BASE_DIR / "runtime"
OLLAMA_RUNTIME_DIR = RUNTIME_DIR / "ollama"
MODELS_DIR = BASE_DIR / "models"
VOSK_MODELS_DIR = MODELS_DIR / "vosk"
OLLAMA_MODELS_DIR = MODELS_DIR / "ollama"
DOCS_DIR = BASE_DIR / "docs"
DOWNLOADS_DIR = BASE_DIR / "downloads"
LOGS_DIR = BASE_DIR / "logs"
ASSETS_DIR = BASE_DIR / "assets"
FONTS_DIR = ASSETS_DIR / "fonts"
KNOWLEDGE_DIR = BASE_DIR / "knowledge"

SETTINGS_FILE = CONFIG_DIR / "settings.json"
CHAT_DB_FILE = CONFIG_DIR / "chat_history.db"
WIDGETS_FILE = CONFIG_DIR / "widgets.json"
ROUTINES_FILE = CONFIG_DIR / "routines.json"
KNOWLEDGE_DB_FILE = CONFIG_DIR / "knowledge_index.db"
STOP_FLAG_FILE = CONFIG_DIR / "stop.flag"
PID_FILE = CONFIG_DIR / "novapc.pid"
LOG_FILE = LOGS_DIR / "nova.log"
GUIDE_PDF_FILE = DOCS_DIR / "NovaPC_Complete_Guide.pdf"
PORTABLE_FLAG_FILE = BASE_DIR / "portable.flag"


def ensure_portable_dirs() -> None:
    """Create all single-folder portable directories if missing."""
    for folder in (
        CONFIG_DIR,
        RUNTIME_DIR,
        OLLAMA_RUNTIME_DIR,
        MODELS_DIR,
        VOSK_MODELS_DIR,
        OLLAMA_MODELS_DIR,
        DOCS_DIR,
        DOWNLOADS_DIR,
        LOGS_DIR,
        ASSETS_DIR,
        FONTS_DIR,
        KNOWLEDGE_DIR,
    ):
        folder.mkdir(parents=True, exist_ok=True)


def get_asset_path(filename: str) -> Path:
    """Look up an asset in portable assets/ first, then PyInstaller bundle."""
    portable = ASSETS_DIR / filename
    if portable.exists():
        return portable
    bundled = get_bundle_dir() / "assets" / filename
    if bundled.exists():
        return bundled
    return portable


def get_guide_pdf_path() -> Path:
    """Return path to bundled NovaPC_Complete_Guide.pdf (copies from PyInstaller bundle if needed)."""
    if GUIDE_PDF_FILE.exists():
        return GUIDE_PDF_FILE
    bundled = get_bundle_dir() / "docs" / "NovaPC_Complete_Guide.pdf"
    if bundled.exists():
        try:
            DOCS_DIR.mkdir(parents=True, exist_ok=True)
            import shutil

            shutil.copy2(bundled, GUIDE_PDF_FILE)
            return GUIDE_PDF_FILE
        except Exception:
            return bundled
    return GUIDE_PDF_FILE


def setup_logging() -> logging.Logger:
    """Configure rotating file + console logging inside NovaPC/logs/nova.log."""
    ensure_portable_dirs()
    logger = logging.getLogger("NovaPC")
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)
    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    try:
        from logging.handlers import RotatingFileHandler

        fh = RotatingFileHandler(
            str(LOG_FILE), maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"
        )
        fh.setFormatter(fmt)
        logger.addHandler(fh)
    except Exception:
        pass

    if not getattr(sys, "frozen", False):
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        logger.addHandler(sh)

    os.environ.setdefault("NOVA_PC_HOME", str(BASE_DIR))
    return logger


def is_portable_usb_mode() -> bool:
    """Return True if Nova PC is running in Pendrive / Portable USB mode (via portable.flag or removable drive)."""
    if PORTABLE_FLAG_FILE.exists():
        return True
    try:
        if sys.platform == "win32":
            import ctypes

            drive = os.path.splitdrive(str(BASE_DIR))[0]
            if drive:
                drive_root = drive + "\\"
                # DRIVE_REMOVABLE = 2
                if ctypes.windll.kernel32.GetDriveTypeW(drive_root) == 2:
                    return True
    except Exception:
        pass
    return False


def get_user_vosk_dir() -> Path:
    """User-writable fallback directory for Vosk models if Program Files is read-only."""
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        return Path(local_app) / "NovaPC" / "models" / "vosk"
    return Path.home() / ".novapc" / "models" / "vosk"


def get_writable_vosk_dir() -> Path:
    """Return VOSK_MODELS_DIR if writable, otherwise fall back to user LocalAppData."""
    for candidate in (VOSK_MODELS_DIR, get_user_vosk_dir()):
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            probe = candidate / ".write_test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            return candidate
        except Exception:
            continue
    return get_user_vosk_dir()
