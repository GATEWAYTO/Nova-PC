from __future__ import annotations

import ctypes
import logging
import os
import platform
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List

import psutil

logger = logging.getLogger("NovaPC.Optimizer")


def _clean_temp_folder(max_age_hours: float = 12.0) -> Dict[str, Any]:
    """Safely remove stale temporary files older than max_age_hours from user %TEMP%."""
    temp_dir = Path(tempfile.gettempdir())
    cutoff = time.time() - (max_age_hours * 3600.0)
    removed_files = 0
    freed_bytes = 0

    try:
        for entry in temp_dir.iterdir():
            try:
                stat = entry.stat()
                if stat.st_mtime > cutoff:
                    continue
                if entry.is_file() or entry.is_symlink():
                    size = stat.st_size
                    entry.unlink(missing_ok=True)
                    removed_files += 1
                    freed_bytes += size
                elif entry.is_dir():
                    # Only remove clearly stale subdirs
                    size = sum(f.stat().st_size for f in entry.rglob("*") if f.is_file())
                    shutil.rmtree(entry, ignore_errors=True)
                    if not entry.exists():
                        removed_files += 1
                        freed_bytes += size
            except Exception:
                continue
    except Exception as exc:
        logger.debug("Temp cleanup skipped: %s", exc)

    return {
        "files_removed": removed_files,
        "freed_mb": round(freed_bytes / (1024 ** 2), 2),
    }


def _trim_working_sets() -> int:
    """Ask Windows gently to trim idle working-set RAM on accessible user processes."""
    if platform.system() != "Windows":
        return 0
    trimmed = 0
    try:
        kernel32 = ctypes.windll.kernel32
        psapi = ctypes.windll.psapi
        PROCESS_SET_QUOTA = 0x0100
        PROCESS_QUERY_INFORMATION = 0x0400

        current_pid = os.getpid()
        for proc in psutil.process_iter(["pid", "name"]):
            pid = proc.info.get("pid")
            if not pid or pid <= 4 or pid == current_pid:
                continue
            handle = kernel32.OpenProcess(PROCESS_SET_QUOTA | PROCESS_QUERY_INFORMATION, False, pid)
            if handle:
                try:
                    if psapi.EmptyWorkingSet(handle):
                        trimmed += 1
                finally:
                    kernel32.CloseHandle(handle)
    except Exception as exc:
        logger.debug("RAM trim error: %s", exc)
    return trimmed


def _flush_dns() -> bool:
    if platform.system() != "Windows":
        return False
    try:
        subprocess.run(
            ["ipconfig", "/flushdns"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return True
    except Exception:
        return False


def _top_resource_processes(limit: int = 3) -> List[str]:
    procs = []
    for p in psutil.process_iter(["name", "memory_percent"]):
        try:
            mem = p.info.get("memory_percent") or 0.0
            procs.append((mem, p.info.get("name") or "unknown"))
        except Exception:
            continue
    procs.sort(reverse=True)
    return [f"{name} ({mem:.1f}% RAM)" for mem, name in procs[:limit]]


def run_startup_optimization(flush_dns: bool = False) -> Dict[str, Any]:
    """Run Nova PC's safe optimization pass on startup or user demand."""
    ram_before = psutil.virtual_memory().available
    temp_res = _clean_temp_folder(max_age_hours=12.0)
    trimmed_count = _trim_working_sets()
    dns_flushed = _flush_dns() if flush_dns else False
    ram_after = psutil.virtual_memory().available
    ram_reclaimed_mb = max(0.0, round((ram_after - ram_before) / (1024 ** 2), 1))
    top_procs = _top_resource_processes(3)

    summary = (
        f"Optimization complete: Cleared {temp_res['files_removed']} stale temp items "
        f"({temp_res['freed_mb']} MB), trimmed {trimmed_count} background processes "
        f"(~{ram_reclaimed_mb} MB RAM freed)"
        + (", DNS flushed" if dns_flushed else "")
        + f". Top RAM apps: {', '.join(top_procs)}."
    )
    logger.info(summary)
    return {
        "temp_files_removed": temp_res["files_removed"],
        "temp_freed_mb": temp_res["freed_mb"],
        "processes_trimmed": trimmed_count,
        "ram_reclaimed_mb": ram_reclaimed_mb,
        "dns_flushed": dns_flushed,
        "top_processes": top_procs,
        "summary": summary,
    }
