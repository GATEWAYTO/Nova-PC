from __future__ import annotations

"""
Builds NovaPC.exe (Windows 10 & 11 Futuristic Spatial Cockpit + Full Blind-Accessible Voice Control)
and NovaWatchdog.exe into a single portable folder dist/NovaPC/.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List

ROOT = Path(__file__).resolve().parent.parent
DIST_PORTABLE = ROOT / "dist" / "NovaPC"
ICON = ROOT / "assets" / "icon.ico"


def run(cmd: List[str]) -> None:
    print(">>", " ".join(str(c) for c in cmd), flush=True)
    subprocess.check_call([str(c) for c in cmd], cwd=str(ROOT))


def main() -> None:
    if DIST_PORTABLE.exists():
        shutil.rmtree(DIST_PORTABLE)
    DIST_PORTABLE.mkdir(parents=True, exist_ok=True)

    add_assets = f"{ROOT / 'assets'}{os.pathsep}assets"
    add_docs = f"{ROOT / 'docs'}{os.pathsep}docs"
    add_hud = f"{ROOT / 'src' / 'ui' / 'hud'}{os.pathsep}src/ui/hud"

    nova_cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name",
        "NovaPC",
        "--icon",
        str(ICON),
        "--collect-all",
        "webview",
        "--collect-all",
        "vosk",
        "--collect-all",
        "sounddevice",
        "--collect-all",
        "_sounddevice_data",
        "--hidden-import",
        "speech_recognition",
        "--hidden-import",
        "vosk",
        "--hidden-import",
        "sounddevice",
        "--collect-data",
        "customtkinter",
        "--collect-data",
        "rapidocr_onnxruntime",
        "--add-data",
        add_assets,
        "--add-data",
        add_docs,
        "--add-data",
        add_hud,
        "--hidden-import",
        "webview",
        "--hidden-import",
        "clr_loader",
        "--hidden-import",
        "pythonnet",
        "--hidden-import",
        "uiautomation",
        "--hidden-import",
        "comtypes",
        "--hidden-import",
        "pycaw",
        "--hidden-import",
        "screen_brightness_control",
        "--hidden-import",
        "pyttsx3.drivers",
        "--hidden-import",
        "pyttsx3.drivers.sapi5",
        "--hidden-import",
        "pystray._win32",
        "--hidden-import",
        "PIL._tkinter_finder",
        "--distpath",
        str(DIST_PORTABLE),
        str(ROOT / "src" / "main.py"),
    ]
    run(nova_cmd)

    wd_cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--noconsole",
        "--name",
        "NovaWatchdog",
        "--icon",
        str(ICON),
        "--distpath",
        str(DIST_PORTABLE),
        str(ROOT / "src" / "watchdog.py"),
    ]
    run(wd_cmd)

    usb_cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--noconsole",
        "--name",
        "NovaUSBWatcher",
        "--icon",
        str(ICON),
        "--distpath",
        str(DIST_PORTABLE),
        str(ROOT / "src" / "usb_autolauncher.py"),
    ]
    run(usb_cmd)


    for sub in ("assets", "assets/fonts", "config", "docs", "knowledge", "runtime/ollama", "models/vosk", "models/ollama", "downloads", "logs"):
        (DIST_PORTABLE / sub).mkdir(parents=True, exist_ok=True)

    for asset in ("icon.ico", "icon.png"):
        src_a = ROOT / "assets" / asset
        if src_a.exists():
            shutil.copy2(src_a, DIST_PORTABLE / "assets" / asset)

    guide_pdf = ROOT / "docs" / "NovaPC_Complete_Guide.pdf"
    if guide_pdf.exists():
        shutil.copy2(guide_pdf, DIST_PORTABLE / "docs" / "NovaPC_Complete_Guide.pdf")

    readme = ROOT / "README.md"
    if readme.exists():
        shutil.copy2(readme, DIST_PORTABLE / "README.md")

    print(f"SUCCESS! Single-folder portable Nova PC v1.0.3 (Win 10/11) ready at: {DIST_PORTABLE}")


if __name__ == "__main__":
    main()
