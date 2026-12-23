from __future__ import annotations

"""
One-Command Voice Routines (Macros) for Nova PC v1.0.
Trigger by voice ("Study Mode", "Gaming Mode", "Focus Mode") or /routine <name>.
Stored in config/routines.json so users can customize routines after installing .exe.
"""

import copy
import json
import logging
import threading
from typing import Any, Callable, Dict, List, Optional

from src.paths import ROUTINES_FILE, ensure_portable_dirs

logger = logging.getLogger("NovaPC.Routines")

DEFAULT_ROUTINES: Dict[str, Dict[str, Any]] = {
    "study": {
        "name": "Study Mode",
        "triggers": ["study mode", "start study mode", "पढ़ाई मोड"],
        "announcement": "Study Mode activated, Malik. Brightness balanced, notifications hushed, and focus tools ready.",
        "steps": [
            {"tool": "control_brightness", "args": {"level": 70}},
            {"tool": "control_volume", "args": {"action": "set", "level": 35}},
            {"tool": "add_task", "args": {"title": "Focused Study Session (50 min)", "due_time": ""}},
        ],
    },
    "gaming": {
        "name": "Gaming Mode",
        "triggers": ["gaming mode", "start gaming mode", "गेमिंग मोड"],
        "announcement": "Gaming Mode activated, Malik. RAM and temp files optimized for smooth GTX 1650 performance.",
        "steps": [
            {"tool": "optimize_pc", "args": {}},
            {"tool": "control_volume", "args": {"action": "set", "level": 80}},
        ],
    },
    "focus": {
        "name": "Deep Focus Mode",
        "triggers": ["focus mode", "deep focus", "फोकस मोड"],
        "announcement": "Deep Focus Mode ready, Malik. Volume muted and screen set for comfortable reading.",
        "steps": [
            {"tool": "control_volume", "args": {"action": "mute"}},
            {"tool": "control_brightness", "args": {"level": 65}},
        ],
    },
    "chill": {
        "name": "Chill Music Mode",
        "triggers": ["chill mode", "relax mode", "म्यूजिक मोड"],
        "announcement": "Chill Mode activated, Malik. Playing relaxing lofi music.",
        "steps": [
            {"tool": "control_volume", "args": {"action": "set", "level": 55}},
            {"tool": "play_youtube", "args": {"query": "lofi chill beats to relax"}},
        ],
    },
}


class RoutineManager:
    def __init__(self) -> None:
        ensure_portable_dirs()
        self._lock = threading.RLock()
        self._routines: Dict[str, Dict[str, Any]] = {}
        self.load()

    def load(self) -> Dict[str, Dict[str, Any]]:
        with self._lock:
            if ROUTINES_FILE.exists():
                try:
                    raw = json.loads(ROUTINES_FILE.read_text(encoding="utf-8"))
                    if isinstance(raw, dict):
                        self._routines = raw
                        return copy.deepcopy(self._routines)
                except Exception:
                    pass
            self._routines = copy.deepcopy(DEFAULT_ROUTINES)
            self.save()
            return copy.deepcopy(self._routines)

    def save(self) -> None:
        with self._lock:
            ROUTINES_FILE.parent.mkdir(parents=True, exist_ok=True)
            ROUTINES_FILE.write_text(
                json.dumps(self._routines, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )

    def list_routines(self) -> Dict[str, Dict[str, Any]]:
        with self._lock:
            return copy.deepcopy(self._routines)

    def match_voice_trigger(self, text: str) -> Optional[str]:
        low = (text or "").strip().lower()
        with self._lock:
            for key, r in self._routines.items():
                if low == key or low == f"{key} mode":
                    return key
                for trig in r.get("triggers", []):
                    if trig.lower() in low:
                        return key
        return None

    def run_routine(
        self,
        key: str,
        execute_tool_cb: Callable[[str, Dict[str, Any]], str],
    ) -> str:
        k = (key or "").strip().lower()
        with self._lock:
            routine = copy.deepcopy(self._routines.get(k))
        if not routine:
            avail = ", ".join(sorted(self._routines.keys()))
            return f"Routine '{key}' not found. Available routines: {avail}."

        results: List[str] = []
        for step in routine.get("steps", []):
            tname = str(step.get("tool", ""))
            targs = step.get("args") or {}
            try:
                out = execute_tool_cb(tname, targs)
                results.append(f"• {tname}: {out}")
            except Exception as exc:
                results.append(f"• {tname} failed: {exc}")

        ann = routine.get("announcement") or f"{routine.get('name', key)} executed."
        return ann + ("\n" + "\n".join(results) if results else "")
