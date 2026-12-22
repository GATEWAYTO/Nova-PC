from __future__ import annotations

"""
Blind-Accessible Hands-Free PC Control & Screen Reader Engine for Windows 10 & 11.
Allows a blind or visually impaired user to control the entire PC purely by voice:
  - Audio Earcons (in-memory zero-file chimes for Listening, Heard, Success, Approval, Error)
  - Read Active Window & Focused Element (Windows UI Automation)
  - List Clickable Buttons/Links/Inputs by Number & Click by Name or Number (no mouse coordinates!)
  - Read All Visible Screen Text (UIA Text Extraction + Offline RapidOCR fallback)
  - List Open Windows & Switch / Minimize / Maximize / Close Windows by Voice
  - Control System Volume, Screen Brightness & Clipboard Aloud
  - Automatic Window-Switch Announcer (speaks window title whenever focus changes in Accessibility Mode)
"""

import ctypes
import io
import logging
import platform
import threading
import time
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger("NovaPC.Accessibility")


class AudioEarcons:
    """Zero-disk-clutter sound cues so blind users always know Nova PC's live state."""

    @staticmethod
    def _beep_seq(seq: List[Tuple[int, int]]) -> None:
        if platform.system() != "Windows":
            return

        def _play():
            try:
                import winsound

                for freq, dur in seq:
                    winsound.Beep(freq, dur)
            except Exception:
                pass

        threading.Thread(target=_play, daemon=True).start()

    @classmethod
    def listening(cls) -> None:
        cls._beep_seq([(660, 70), (880, 90)])

    @classmethod
    def heard(cls) -> None:
        cls._beep_seq([(880, 60), (660, 70)])

    @classmethod
    def success(cls) -> None:
        cls._beep_seq([(587, 65), (880, 100)])

    @classmethod
    def approval_needed(cls) -> None:
        cls._beep_seq([(784, 90), (659, 90), (784, 110)])

    @classmethod
    def error(cls) -> None:
        cls._beep_seq([(330, 140), (260, 180)])

    @classmethod
    def thinking_pulse(cls) -> None:
        cls._beep_seq([(520, 45)])

    @classmethod
    def incoming_call(cls) -> None:
        cls._beep_seq([(880, 120), (1046, 140), (880, 120)])

    @classmethod
    def emergency_stop(cls) -> None:
        cls._beep_seq([(900, 90), (600, 90), (350, 200)])


class BlindControlEngine:
    """Complete Windows 10/11 UI Automation, OCR, Window, Audio & Brightness voice controller."""

    def __init__(self) -> None:
        self._last_elements: List[Dict[str, Any]] = []
        self._ocr_engine = None
        self._lock = threading.RLock()

    def get_active_window_title(self) -> str:
        if platform.system() != "Windows":
            return "Desktop"
        try:
            user32 = ctypes.windll.user32
            hwnd = user32.GetForegroundWindow()
            length = user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                return buf.value.strip() or "Desktop"
        except Exception:
            pass
        return "Desktop"

    def describe_active_window(self) -> str:
        title = self.get_active_window_title()
        if platform.system() != "Windows":
            return f"Active window: {title}"
        try:
            import uiautomation as auto

            with auto.UIAutomationInitializerInThread():
                focused = auto.GetFocusedControl()
                fname = (focused.Name or "").strip() if focused else ""
                ftype = (focused.ControlTypeName or "").replace("Control", "") if focused else ""
                if fname:
                    return f"Active window is '{title}'. Focused item: '{fname}' ({ftype})."
                return f"Active window is '{title}'."
        except Exception as exc:
            logger.debug("UIA describe_active_window fallback: %s", exc)
            return f"Active window is '{title}'."

    def list_clickable_elements(self, limit: int = 25) -> str:
        """Scan interactive buttons, links, tabs, menu items & text fields in active window."""
        if platform.system() != "Windows":
            return "UI Automation element listing is only supported on Windows 10/11."
        interactive_types = {
            "ButtonControl",
            "HyperlinkControl",
            "MenuItemControl",
            "TabItemControl",
            "EditControl",
            "CheckBoxControl",
            "RadioButtonControl",
            "ComboBoxControl",
            "ListItemControl",
        }
        found: List[Dict[str, Any]] = []
        seen = set()
        try:
            import uiautomation as auto

            with auto.UIAutomationInitializerInThread():
                win = auto.GetForegroundControl()
                if not win:
                    return "No active window detected."
                win_title = (win.Name or self.get_active_window_title()).strip()
                queue_ctrl = [(win, 0)]
                while queue_ctrl and len(found) < limit:
                    ctrl, depth = queue_ctrl.pop(0)
                    if depth > 6:
                        continue
                    try:
                        ctype = ctrl.ControlTypeName
                        cname = (ctrl.Name or "").strip()
                        if ctype in interactive_types and cname:
                            key = (cname.lower(), ctype)
                            if key not in seen:
                                seen.add(key)
                                rect = ctrl.BoundingRectangle
                                cx = int((rect.left + rect.right) / 2) if rect else 0
                                cy = int((rect.top + rect.bottom) / 2) if rect else 0
                                found.append(
                                    {
                                        "index": len(found) + 1,
                                        "name": cname,
                                        "type": ctype.replace("Control", ""),
                                        "x": cx,
                                        "y": cy,
                                    }
                                )
                        for child in ctrl.GetChildren():
                            queue_ctrl.append((child, depth + 1))
                    except Exception:
                        continue

            with self._lock:
                self._last_elements = found

            if not found:
                return f"No labeled buttons or links found in '{win_title}'. Try /screen or /read for OCR."
            lines = [f"Interactive items in '{win_title}' (say 'click <number>' or 'click <name>'):"]
            for el in found:
                lines.append(f"  {el['index']}. {el['name']} ({el['type']})")
            return "\n".join(lines)
        except Exception as exc:
            return f"Could not scan UI elements: {exc}"

    def click_element(self, target: str) -> str:
        """Click an element by cached number (e.g. '3') or by accessible name (e.g. 'Save')."""
        if platform.system() != "Windows":
            return "UI element clicking is only supported on Windows 10/11."
        t = (target or "").strip()
        if not t:
            return "Please specify a button name or number to click."

        # 1. Check cached numbered list first
        if t.isdigit():
            idx = int(t)
            with self._lock:
                match = next((e for e in self._last_elements if e["index"] == idx), None)
            if match:
                return self._click_by_name_or_coords(match["name"], match["x"], match["y"])
            return f"Item number {idx} not in last scanned list. Say 'list buttons' first."

        # 2. Check cached elements by partial name
        tl = t.lower()
        with self._lock:
            cached = next((e for e in self._last_elements if tl in e["name"].lower()), None)
        if cached:
            return self._click_by_name_or_coords(cached["name"], cached["x"], cached["y"])

        # 3. Live search in active foreground window via UIA
        return self._click_by_name_or_coords(t, 0, 0)

    def _click_by_name_or_coords(self, name: str, fallback_x: int, fallback_y: int) -> str:
        try:
            import uiautomation as auto

            with auto.UIAutomationInitializerInThread():
                win = auto.GetForegroundControl()
                if win:
                    ctrl = win.Control(SubName=name, searchDepth=7)
                    if ctrl.Exists(0.8, 0.1):
                        try:
                            ctrl.Click(simulateMove=False)
                            return f"Clicked '{ctrl.Name or name}'."
                        except Exception:
                            pass
        except Exception as exc:
            logger.debug("UIA click fallback: %s", exc)

        if fallback_x > 0 and fallback_y > 0:
            try:
                import pyautogui

                pyautogui.click(fallback_x, fallback_y)
                return f"Clicked '{name}' at ({fallback_x}, {fallback_y})."
            except Exception as exc:
                return f"Failed to click '{name}': {exc}"

        return f"Could not find an interactive element named '{name}' in the current window."

    def read_screen_text(self) -> str:
        """Read visible text from active window via Windows UIA, with offline RapidOCR fallback."""
        title = self.get_active_window_title()
        texts: List[str] = []

        if platform.system() == "Windows":
            try:
                import uiautomation as auto

                with auto.UIAutomationInitializerInThread():
                    win = auto.GetForegroundControl()
                    if win:
                        queue_ctrl = [(win, 0)]
                        seen = set()
                        while queue_ctrl and len(texts) < 60:
                            ctrl, depth = queue_ctrl.pop(0)
                            if depth > 6:
                                continue
                            try:
                                cname = (ctrl.Name or "").strip()
                                ctype = ctrl.ControlTypeName
                                if cname and ctype in ("TextControl", "DocumentControl", "EditControl", "ListItemControl"):
                                    if cname not in seen and len(cname) > 1:
                                        seen.add(cname)
                                        texts.append(cname)
                                for ch in ctrl.GetChildren():
                                    queue_ctrl.append((ch, depth + 1))
                            except Exception:
                                continue
            except Exception as exc:
                logger.debug("UIA text scan fallback: %s", exc)

        if len(" ".join(texts)) >= 30:
            joined = "\n".join(texts[:45])
            return f"Screen text in '{title}':\n{joined[:2400]}"

        # Offline RapidOCR fallback for images, PDFs, or custom apps
        ocr_text = self._ocr_active_screen()
        if ocr_text:
            return f"OCR screen reading for '{title}':\n{ocr_text[:2400]}"
        if texts:
            return f"Screen text in '{title}':\n" + "\n".join(texts)
        return f"Active window is '{title}', but no readable text was detected."

    def _ocr_active_screen(self) -> str:
        try:
            from PIL import ImageGrab
            import numpy as np

            if self._ocr_engine is None:
                from rapidocr_onnxruntime import RapidOCR

                self._ocr_engine = RapidOCR()

            img = ImageGrab.grab()
            img.thumbnail((1440, 900))
            result, _ = self._ocr_engine(np.array(img))
            if not result:
                return ""
            lines = [str(item[1]).strip() for item in result if len(item) >= 2 and str(item[1]).strip()]
            return "\n".join(lines[:50])
        except Exception as exc:
            logger.debug("Offline RapidOCR skipped: %s", exc)
            return ""

    def list_open_windows(self) -> List[str]:
        if platform.system() != "Windows":
            return []
        titles: List[str] = []
        try:
            user32 = ctypes.windll.user32
            WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

            def _enum_cb(hwnd, _lparam):
                if user32.IsWindowVisible(hwnd):
                    length = user32.GetWindowTextLengthW(hwnd)
                    if length > 0:
                        buf = ctypes.create_unicode_buffer(length + 1)
                        user32.GetWindowTextW(hwnd, buf, length + 1)
                        t = buf.value.strip()
                        if t and t not in ("Program Manager", "Settings", "Windows Input Experience"):
                            titles.append(t)
                return True

            user32.EnumWindows(WNDENUMPROC(_enum_cb), 0)
        except Exception:
            pass
        return titles[:25]

    def switch_to_window(self, query: str) -> str:
        if platform.system() != "Windows":
            return "Window switching is only supported on Windows."
        q = (query or "").strip().lower()
        if not q:
            return "Tell me which window or app name to switch to."
        try:
            user32 = ctypes.windll.user32
            WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
            matched: List[Tuple[int, str]] = []

            def _enum_cb(hwnd, _lparam):
                if user32.IsWindowVisible(hwnd):
                    length = user32.GetWindowTextLengthW(hwnd)
                    if length > 0:
                        buf = ctypes.create_unicode_buffer(length + 1)
                        user32.GetWindowTextW(hwnd, buf, length + 1)
                        t = buf.value.strip()
                        if q in t.lower():
                            matched.append((hwnd, t))
                return True

            user32.EnumWindows(WNDENUMPROC(_enum_cb), 0)
            if not matched:
                return f"No open window matching '{query}' found."
            hwnd, title = matched[0]
            SW_RESTORE = 9
            user32.ShowWindow(hwnd, SW_RESTORE)
            user32.SetForegroundWindow(hwnd)
            return f"Switched to '{title}'."
        except Exception as exc:
            return f"Could not switch window: {exc}"

    def window_control(self, action: str) -> str:
        if platform.system() != "Windows":
            return "Window control is only supported on Windows."
        act = (action or "").strip().lower()
        try:
            user32 = ctypes.windll.user32
            hwnd = user32.GetForegroundWindow()
            title = self.get_active_window_title()
            if act in ("minimize", "min"):
                user32.ShowWindow(hwnd, 6)
                return f"Minimized '{title}'."
            if act in ("maximize", "max"):
                user32.ShowWindow(hwnd, 3)
                return f"Maximized '{title}'."
            if act in ("restore", "normal"):
                user32.ShowWindow(hwnd, 9)
                return f"Restored '{title}'."
            if act in ("close", "exit"):
                WM_CLOSE = 0x0010
                user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
                return f"Closed '{title}'."
            return f"Unsupported window action '{action}'. Use minimize, maximize, restore, or close."
        except Exception as exc:
            return f"Window control error: {exc}"

    def control_volume(self, action: str = "get", level: Optional[int] = None) -> str:
        """Control Windows master audio volume by voice (mute, unmute, up, down, set 0-100)."""
        if platform.system() != "Windows":
            return "Volume control is only supported on Windows."
        act = (action or "get").strip().lower()
        try:
            from ctypes import cast, POINTER
            from comtypes import CLSCTX_ALL
            from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

            devices = AudioUtilities.GetSpeakers()
            interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            vol = cast(interface, POINTER(IAudioEndpointVolume))

            if act == "mute":
                vol.SetMute(1, None)
                return "System volume muted."
            if act == "unmute":
                vol.SetMute(0, None)
                return "System volume unmuted."
            if act == "set" and level is not None:
                lvl = max(0, min(100, int(level)))
                vol.SetMute(0, None)
                vol.SetMasterVolumeLevelScalar(lvl / 100.0, None)
                return f"System volume set to {lvl}%."
            cur = int(round(vol.GetMasterVolumeLevelScalar() * 100))
            if act == "up":
                nxt = min(100, cur + 15)
                vol.SetMute(0, None)
                vol.SetMasterVolumeLevelScalar(nxt / 100.0, None)
                return f"Volume increased to {nxt}%."
            if act == "down":
                nxt = max(0, cur - 15)
                vol.SetMasterVolumeLevelScalar(nxt / 100.0, None)
                return f"Volume decreased to {nxt}%."
            muted = " (Muted)" if vol.GetMute() else ""
            return f"Current system volume is {cur}%{muted}."
        except Exception as exc:
            # Fallback via virtual media keys
            try:
                user32 = ctypes.windll.user32
                vk = {"mute": 0xAD, "unmute": 0xAD, "down": 0xAE, "up": 0xAF}.get(act)
                if vk:
                    steps = 5 if act in ("up", "down") else 1
                    for _ in range(steps):
                        user32.keybd_event(vk, 0, 0, 0)
                        user32.keybd_event(vk, 0, 2, 0)
                    return f"Volume {act} command sent."
            except Exception:
                pass
            return f"Volume control error: {exc}"

    def control_brightness(self, level: Optional[int] = None) -> str:
        if platform.system() != "Windows":
            return "Brightness control is only supported on Windows."
        try:
            import screen_brightness_control as sbc

            if level is None:
                cur = sbc.get_brightness()
                val = cur[0] if isinstance(cur, list) and cur else cur
                return f"Current screen brightness is {val}%."
            lvl = max(10, min(100, int(level)))
            sbc.set_brightness(lvl)
            return f"Screen brightness set to {lvl}%."
        except Exception as exc:
            return f"Brightness control unavailable on this display: {exc}"

    def read_clipboard(self) -> str:
        try:
            import pyperclip

            txt = (pyperclip.paste() or "").strip()
            if not txt:
                return "Clipboard is currently empty."
            return f"Clipboard content:\n{txt[:1500]}"
        except Exception as exc:
            return f"Could not read clipboard: {exc}"

    def copy_to_clipboard(self, text: str) -> str:
        try:
            import pyperclip

            pyperclip.copy(text)
            return "Copied text to clipboard."
        except Exception as exc:
            return f"Could not copy to clipboard: {exc}"

    def time_and_battery_report(self) -> str:
        now_str = datetime.now().strftime("%I:%M %p, %A, %d %B %Y")
        batt_str = ""
        try:
            import psutil

            b = psutil.sensors_battery()
            if b:
                batt_str = f" Battery is {int(b.percent)}% ({'charging' if b.power_plugged else 'on battery'})."
        except Exception:
            pass
        return f"Current time is {now_str}.{batt_str}"


class WindowFocusAnnouncer:
    """
    Background accessibility watcher: when Blind / Accessibility Mode is enabled,
    automatically speaks the new window title whenever the user switches apps.
    """

    def __init__(
        self,
        engine: BlindControlEngine,
        is_enabled_cb: Callable[[], bool],
        speak_cb: Callable[[str], None],
    ) -> None:
        self.engine = engine
        self.is_enabled_cb = is_enabled_cb
        self.speak_cb = speak_cb
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._last_title = ""

    def start(self) -> None:
        if self._running or platform.system() != "Windows":
            return
        self._running = True
        self._last_title = self.engine.get_active_window_title()
        self._thread = threading.Thread(target=self._loop, name="FocusAnnouncer", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False

    def _loop(self) -> None:
        while self._running:
            time.sleep(1.2)
            if not self.is_enabled_cb():
                continue
            try:
                title = self.engine.get_active_window_title()
                if title and title != self._last_title and "Nova PC" not in title:
                    self._last_title = title
                    self.speak_cb(f"Window: {title}")
            except Exception:
                pass
