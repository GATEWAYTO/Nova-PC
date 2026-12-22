from __future__ import annotations

r"""
Nova PC USB Auto-Launcher (NovaUSBWatcher.exe) for Windows 10 & 11.
Because Windows 10/11 blocks silent USB autorun.inf execution for security,
this lightweight, zero-dependency background watcher detects whenever your
Nova PC Pendrive is plugged into this PC and automatically launches NovaPC.exe!

Behavior:
  - Runs silently in the background (minimal RAM/CPU).
  - Detects any removable USB drive containing <Drive>:\NovaPC\NovaPC.exe or <Drive>:\NovaPC.exe.
  - Automatically launches NovaPC.exe once per plug-in event (never loops if you close Nova PC).
  - Re-arms automatically as soon as the pendrive is unplugged.
"""

import ctypes
import os
import platform
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, Optional, Set

DRIVE_REMOVABLE = 2
POLL_SECONDS = 1.5
MUTEX_NAME = "Global\\NovaPC_USB_AutoLauncher_Mutex_v1"


def _acquire_single_instance() -> bool:
    if platform.system() != "Windows":
        return True
    try:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
        ERROR_ALREADY_EXISTS = 183
        if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
            return False
        # Keep handle alive for process lifetime
        globals()["_MUTEX_HANDLE"] = handle
        return True
    except Exception:
        return True


def _get_removable_drives() -> Set[str]:
    drives: Set[str] = set()
    if platform.system() != "Windows":
        return drives
    try:
        kernel32 = ctypes.windll.kernel32
        bitmask = kernel32.GetLogicalDrives()
        for idx in range(26):
            if bitmask & (1 << idx):
                letter = chr(ord("A") + idx)
                root = f"{letter}:\\"
                if kernel32.GetDriveTypeW(root) == DRIVE_REMOVABLE:
                    drives.add(root)
    except Exception:
        pass
    return drives


def _find_nova_on_drive(drive_root: str) -> Optional[Path]:
    root = Path(drive_root)
    candidates = [
        root / "NovaPC" / "NovaPC.exe",
        root / "Nova PC" / "NovaPC.exe",
        root / "NovaPC.exe",
    ]
    for cand in candidates:
        try:
            if cand.is_file():
                return cand
        except Exception:
            continue
    return None


def _is_novapc_running() -> bool:
    if platform.system() != "Windows":
        return False
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        out = subprocess.check_output(
            ["tasklist", "/FI", "IMAGENAME eq NovaPC.exe", "/NH"],
            creationflags=flags,
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
        return "novapc.exe" in out.lower()
    except Exception:
        return False


def _launch_from_usb(exe_path: Path) -> None:
    try:
        flags = getattr(subprocess, "DETACHED_PROCESS", 0)
        subprocess.Popen([str(exe_path)], cwd=str(exe_path.parent), creationflags=flags)
    except Exception:
        pass


def main() -> None:
    if platform.system() != "Windows":
        return
    if not _acquire_single_instance():
        return

    # Track drives already plugged in so we only auto-launch on new plug-in
    # (or if a NovaPC pendrive is plugged in right when the watcher starts).
    launched_drives: Dict[str, float] = {}

    while True:
        try:
            current_drives = _get_removable_drives()

            # Forget unplugged drives so re-plugging triggers auto-launch again
            for old in list(launched_drives.keys()):
                if old not in current_drives:
                    launched_drives.pop(old, None)

            for drv in sorted(current_drives):
                if drv in launched_drives:
                    continue
                exe = _find_nova_on_drive(drv)
                if exe is not None:
                    launched_drives[drv] = time.time()
                    if not _is_novapc_running():
                        _launch_from_usb(exe)
        except Exception:
            pass
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
