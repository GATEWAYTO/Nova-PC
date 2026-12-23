from __future__ import annotations

"""
Custom Widget Studio Engine for Nova PC v1.0.
Allows users to add, edit, reorder, dock, float, or delete custom HUD widgets
directly inside the installed .exe without recompiling.
Stored portably in config/widgets.json (works on PC and USB Pendrive).
"""

import copy
import json
import threading
import uuid
from typing import Any, Dict, List, Optional

from src.paths import WIDGETS_FILE, ensure_portable_dirs

WIDGET_TEMPLATES: List[Dict[str, Any]] = [
    {
        "type": "countdown_timer",
        "label": "Focus / Study Countdown Timer",
        "description": "Live countdown timer with Start, Pause, Reset & voice alert when time ends.",
        "default_title": "Focus Timer",
        "default_dock": "right",
        "default_config": {"minutes": 50, "alert_text": "Malik, your focus session is complete!"},
    },
    {
        "type": "quick_launcher",
        "label": "Quick App & URL Launcher",
        "description": "Grid of 1-click buttons to launch Windows apps, folders, or websites.",
        "default_title": "Quick Launchpad",
        "default_dock": "left",
        "default_config": {
            "items": [
                {"label": "YouTube", "action": "/url https://www.youtube.com"},
                {"label": "Notepad", "action": "/open notepad"},
                {"label": "Calculator", "action": "/open calc"},
                {"label": "Downloads", "action": "/open explorer"},
            ]
        },
    },
    {
        "type": "ai_prompt_button",
        "label": "One-Click AI Action Buttons",
        "description": "Trigger saved AI prompts, visual diagrams, or voice routines with one tap.",
        "default_title": "Quick AI Prompts",
        "default_dock": "right",
        "default_config": {
            "prompts": [
                {"label": "Study Mode", "prompt": "/routine study"},
                {"label": "Gaming Mode", "prompt": "/routine gaming"},
                {"label": "Explain Clipboard", "prompt": "/clipai"},
                {"label": "Clean Downloads", "prompt": "/organize downloads"},
            ]
        },
    },
    {
        "type": "sticky_note",
        "label": "Glass Sticky Note",
        "description": "Editable floating note saved automatically across restarts.",
        "default_title": "Quick Notes",
        "default_dock": "right",
        "default_config": {"text": "Type your study goals, formulas, or reminders here..."},
    },
    {
        "type": "sensor_mini",
        "label": "Live PC Sensor Mini-Card",
        "description": "Compact live readout for CPU, RAM, Battery, Temperature & Network.",
        "default_title": "Hardware Pulse",
        "default_dock": "left",
        "default_config": {"metrics": ["cpu", "ram", "temp", "net"]},
    },
    {
        "type": "world_clock",
        "label": "World Clock & Timezones",
        "description": "Display live clocks for multiple timezones alongside local time.",
        "default_title": "World Clock",
        "default_dock": "left",
        "default_config": {
            "zones": [
                {"label": "India (IST)", "offset_min": 330},
                {"label": "UTC", "offset_min": 0},
                {"label": "New York (EST)", "offset_min": -300},
            ]
        },
    },
    {
        "type": "daily_quote",
        "label": "Daily Focus & Motivation Card",
        "description": "Clean glass quote card with one-tap next quote rotation.",
        "default_title": "Daily Drive",
        "default_dock": "right",
        "default_config": {
            "quotes": [
                "Small consistent focus blocks beat last-minute marathons.",
                "Build systems that work for you even when motivation dips.",
                "Clarity first, speed second — master the fundamentals.",
                "One focused hour without distractions equals three scattered hours.",
            ]
        },
    },
    {
        "type": "system_toggles",
        "label": "Quick PC Controls Bar",
        "description": "Instant controls for Media Play/Pause, Volume, Optimize RAM & Captions.",
        "default_title": "PC Quick Controls",
        "default_dock": "left",
        "default_config": {
            "buttons": [
                {"label": "Play/Pause", "cmd": "/media play_pause"},
                {"label": "Next", "cmd": "/media next"},
                {"label": "Vol +", "cmd": "/vol up"},
                {"label": "Vol -", "cmd": "/vol down"},
            ]
        },
    },
    {
        "type": "custom_html",
        "label": "Custom HTML / CSS Widget (Advanced)",
        "description": "Write your own mini HTML & CSS card directly inside Nova PC.",
        "default_title": "Custom HUD Card",
        "default_dock": "float",
        "default_config": {
            "html": "<div style='text-align:center;padding:6px;'><div style='font-size:16px;font-weight:800;color:#00e5ff;'>NOVA CUSTOM</div><div style='font-size:11px;color:#9cc4d8;margin-top:4px;'>Edit this HTML in Widget Studio anytime!</div></div>"
        },
    },
]

DEFAULT_WIDGETS: List[Dict[str, Any]] = [
    {
        "id": "w_focus_timer",
        "type": "countdown_timer",
        "title": "50-Min Focus Timer",
        "dock": "right",
        "enabled": True,
        "x": 980,
        "y": 460,
        "width": 270,
        "height": 170,
        "config": {"minutes": 50, "alert_text": "Malik, your 50-minute focus session is complete!"},
    },
    {
        "id": "w_quick_ai",
        "type": "ai_prompt_button",
        "title": "Quick Routines & AI",
        "dock": "left",
        "enabled": True,
        "x": 24,
        "y": 540,
        "width": 270,
        "height": 170,
        "config": {
            "prompts": [
                {"label": "Study Mode", "prompt": "/routine study"},
                {"label": "Gaming Mode", "prompt": "/routine gaming"},
                {"label": "Explain Clipboard", "prompt": "/clipai"},
                {"label": "Clean Downloads", "prompt": "/organize downloads"},
            ]
        },
    },
    {
        "id": "w_sticky_note",
        "type": "sticky_note",
        "title": "Quick Sticky Note",
        "dock": "right",
        "enabled": True,
        "x": 980,
        "y": 650,
        "width": 270,
        "height": 160,
        "config": {"text": "Nova PC v1.0 Ready! Edit this note or add more widgets in Widget Studio."},
    },
]


class WidgetManager:
    def __init__(self) -> None:
        ensure_portable_dirs()
        self._lock = threading.RLock()
        self._widgets: List[Dict[str, Any]] = []
        self.load()

    def load(self) -> List[Dict[str, Any]]:
        with self._lock:
            if WIDGETS_FILE.exists():
                try:
                    raw = json.loads(WIDGETS_FILE.read_text(encoding="utf-8"))
                    if isinstance(raw, list):
                        self._widgets = raw
                        return copy.deepcopy(self._widgets)
                except Exception:
                    pass
            self._widgets = copy.deepcopy(DEFAULT_WIDGETS)
            self.save()
            return copy.deepcopy(self._widgets)

    def save(self) -> None:
        with self._lock:
            WIDGETS_FILE.parent.mkdir(parents=True, exist_ok=True)
            WIDGETS_FILE.write_text(
                json.dumps(self._widgets, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )

    def list_widgets(self) -> List[Dict[str, Any]]:
        with self._lock:
            return copy.deepcopy(self._widgets)

    def get_templates(self) -> List[Dict[str, Any]]:
        return copy.deepcopy(WIDGET_TEMPLATES)

    def get_widget(self, widget_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            for w in self._widgets:
                if w.get("id") == widget_id:
                    return copy.deepcopy(w)
        return None

    def add_widget(
        self,
        widget_type: str,
        title: str = "",
        dock: str = "right",
        config: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        tpl = next((t for t in WIDGET_TEMPLATES if t["type"] == widget_type), WIDGET_TEMPLATES[0])
        wid = f"w_{uuid.uuid4().hex[:8]}"
        merged_cfg = copy.deepcopy(tpl["default_config"])
        if isinstance(config, dict):
            merged_cfg.update(config)
        item = {
            "id": wid,
            "type": tpl["type"],
            "title": (title or tpl["default_title"]).strip(),
            "dock": dock if dock in ("left", "right", "float") else tpl["default_dock"],
            "enabled": True,
            "x": 120 + (len(self._widgets) * 28) % 240,
            "y": 140 + (len(self._widgets) * 28) % 200,
            "width": 280,
            "height": 190,
            "config": merged_cfg,
        }
        with self._lock:
            self._widgets.append(item)
            self.save()
        return copy.deepcopy(item)

    def update_widget(self, widget_id: str, patch: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        with self._lock:
            for w in self._widgets:
                if w.get("id") == widget_id:
                    for key in ("title", "dock", "enabled", "x", "y", "width", "height"):
                        if key in patch:
                            w[key] = patch[key]
                    if isinstance(patch.get("config"), dict):
                        w.setdefault("config", {}).update(patch["config"])
                    self.save()
                    return copy.deepcopy(w)
        return None

    def delete_widget(self, widget_id: str) -> bool:
        with self._lock:
            before = len(self._widgets)
            self._widgets = [w for w in self._widgets if w.get("id") != widget_id]
            if len(self._widgets) != before:
                self.save()
                return True
        return False

    def reset_defaults(self) -> List[Dict[str, Any]]:
        with self._lock:
            self._widgets = copy.deepcopy(DEFAULT_WIDGETS)
            self.save()
            return copy.deepcopy(self._widgets)
