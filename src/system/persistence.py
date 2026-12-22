from __future__ import annotations

import ctypes
import logging
import os
import platform
import subprocess
import sys
from typing import Tuple

from src.paths import BASE_DIR, PID_FILE, STOP_FLAG_FILE

logger = logging.getLogger("NovaPC.Persistence")

TASK_NAME = "NovaPC_AutoStart"
RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"


def get_launch_command() -> str:
    """Command used by Windows Startup / Watchdog to launch Nova PC."""
    if getattr(sys, "frozen", False):
        watchdog = BASE_DIR / "NovaWatchdog.exe"
        if watchdog.exists():
            return f'"{watchdog}"'
        return f'"{sys.executable}"'
    return f'"{sys.executable}" "{BASE_DIR / "src" / "main.py"}"'


def clear_stop_flag() -> None:
    try:
        if STOP_FLAG_FILE.exists():
            STOP_FLAG_FILE.unlink()
    except Exception:
        pass


def write_stop_flag() -> None:
    """Signal NovaWatchdog.exe to stand down so only the in-app STOP button shuts Nova PC down."""
    STOP_FLAG_FILE.parent.mkdir(parents=True, exist_ok=True)
    STOP_FLAG_FILE.write_text("STOP_REQUESTED_BY_OWNER\n", encoding="utf-8")


def write_pid_file() -> None:
    try:
        PID_FILE.parent.mkdir(parents=True, exist_ok=True)
        PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    except Exception:
        pass


def launch_watchdog_if_needed() -> None:
    """Start NovaWatchdog.exe (or src/watchdog.py in dev) if not already running."""
    if platform.system() != "Windows":
        return
    try:
        import psutil

        for proc in psutil.process_iter(["name", "cmdline"]):
            name = (proc.info.get("name") or "").lower()
            cmd = " ".join(proc.info.get("cmdline") or []).lower()
            if "novawatchdog" in name or "watchdog.py" in cmd:
                return

        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
        if getattr(sys, "frozen", False):
            wd = BASE_DIR / "NovaWatchdog.exe"
            if wd.exists():
                subprocess.Popen([str(wd)], cwd=str(BASE_DIR), creationflags=flags)
                logger.info("Started 24/7 NovaWatchdog.exe")
        else:
            wd_py = BASE_DIR / "src" / "watchdog.py"
            if wd_py.exists():
                subprocess.Popen([sys.executable, str(wd_py)], cwd=str(BASE_DIR), creationflags=flags)
                logger.info("Started 24/7 watchdog.py")
    except Exception as exc:
        logger.warning("Could not start watchdog: %s", exc)


def set_windows_autostart(enable: bool) -> Tuple[bool, str]:
    """Register/unregister Nova PC to start automatically on Windows boot (HKCU Run + Task Scheduler)."""
    if platform.system() != "Windows":
        return False, "Auto-start is only supported on Windows."

    cmd = get_launch_command()
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
            if enable:
                winreg.SetValueEx(key, "NovaPC", 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, "NovaPC")
                except FileNotFoundError:
                    pass
    except Exception as exc:
        logger.warning("Registry autostart update failed: %s", exc)

    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        if enable:
            subprocess.run(
                ["schtasks", "/Create", "/TN", TASK_NAME, "/TR", cmd, "/SC", "ONLOGON", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=flags,
                check=False,
            )
        else:
            subprocess.run(
                ["schtasks", "/Delete", "/TN", TASK_NAME, "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=flags,
                check=False,
            )
    except Exception:
        pass

    return True, ("Auto-start on PC boot ENABLED." if enable else "Auto-start on PC boot DISABLED.")


def set_prevent_sleep(enable: bool) -> None:
    """Keep system awake while running 24/7 if user toggles prevent_sleep_on_ac."""
    if platform.system() != "Windows":
        return
    try:
        ES_CONTINUOUS = 0x80000000
        ES_SYSTEM_REQUIRED = 0x00000001
        flags = (ES_CONTINUOUS | ES_SYSTEM_REQUIRED) if enable else ES_CONTINUOUS
        ctypes.windll.kernel32.SetThreadExecutionState(flags)
    except Exception:
        pass


AUTO_LOGIN_GUIDE = (
    "Windows Lock Screen Security Note:\n"
    "Windows blocks normal user-mode apps from typing a password on the secure login screen.\n"
    "To let your PC boot straight to the desktop so Nova PC greets you ('नमस्ते मालिक') hands-free:\n"
    "1. Press Win + R, type  netplwiz  and press Enter.\n"
    "2. Select your account and uncheck 'Users must enter a user name and password to use this computer'.\n"
    "3. Click Apply, enter your Windows password once, and restart.\n"
    "(Only enable Auto-Login on a private personal PC.)"
)
