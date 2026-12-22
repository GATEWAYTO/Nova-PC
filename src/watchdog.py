from __future__ import annotations

"""
NovaWatchdog — 24/7 lightweight supervisor for Nova PC.
Checks every 3 seconds whether NovaPC.exe is alive.
If NovaPC exits unexpectedly (crash or external kill) AND config/stop.flag does NOT exist,
NovaWatchdog automatically relaunches NovaPC.exe.
When the owner clicks the single in-app 'STOP NOVA PC' button, config/stop.flag is written
and NovaWatchdog exits cleanly.
"""

import subprocess
import sys
import time
from pathlib import Path

import psutil


def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _is_nova_running(pid_file: Path) -> bool:
    if pid_file.exists():
        try:
            pid = int(pid_file.read_text(encoding="utf-8").strip())
            if psutil.pid_exists(pid):
                p = psutil.Process(pid)
                if p.is_running() and p.status() != psutil.STATUS_ZOMBIE:
                    return True
        except Exception:
            pass
    for proc in psutil.process_iter(["name", "cmdline"]):
        try:
            name = (proc.info.get("name") or "").lower()
            cmd = " ".join(proc.info.get("cmdline") or []).lower()
            if name == "novapc.exe" or "src\\main.py" in cmd or "src/main.py" in cmd:
                return True
        except Exception:
            continue
    return False


def _launch_nova(base: Path) -> None:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    exe = base / "NovaPC.exe"
    if exe.exists():
        subprocess.Popen([str(exe), "--from-watchdog"], cwd=str(base), creationflags=flags)
    else:
        main_py = base / "src" / "main.py"
        if main_py.exists():
            subprocess.Popen([sys.executable, str(main_py), "--from-watchdog"], cwd=str(base), creationflags=flags)


def main() -> None:
    base = _base_dir()
    config_dir = base / "config"
    stop_flag = config_dir / "stop.flag"
    pid_file = config_dir / "novapc.pid"

    time.sleep(2.5)

    while True:
        if stop_flag.exists():
            break
        if not _is_nova_running(pid_file):
            if stop_flag.exists():
                break
            _launch_nova(base)
            time.sleep(6.0)
        time.sleep(3.0)


if __name__ == "__main__":
    main()
