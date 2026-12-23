from __future__ import annotations

"""
Global Win32 Hotkey Manager for Nova PC v1.0 (11 Global Hotkeys: HUD + Voice + Blind + Dictation + Select-Text AI).
Works globally over any Windows 10/11 app:
  Ctrl + Alt + V      -> Push-to-Talk Voice
  Ctrl + Alt + Space  -> Quick Type (open futuristic HUD + focus input)
  Ctrl + Alt + H      -> Toggle Futuristic Cockpit HUD (show/hide)
  Ctrl + Alt + X      -> Dismiss, Mute & Stop Dictation
  Ctrl + Alt + Y      -> Approve guarded action OR Answer Incoming Call
  Ctrl + Alt + N      -> Deny guarded action OR Decline Incoming Call
  Ctrl + Alt + End    -> Emergency Stop (pause all voice & automation until 'resume')
  Ctrl + Alt + R      -> [Blind Mode] Read Active Window & Screen Text Aloud
  Ctrl + Alt + L      -> [Blind Mode] List Clickable Buttons & Links Aloud
  Ctrl + Alt + D      -> [Hands-Free] Toggle Live Dictation Mode (voice typing in any app)
"""

import ctypes
import logging
import platform
import threading
from ctypes import wintypes
from typing import Callable, Dict, Optional

logger = logging.getLogger("NovaPC.Hotkeys")

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_NOREPEAT = 0x4000

VK_SPACE = 0x20
VK_END = 0x23
VK_A = 0x41
VK_D = 0x44
VK_H = 0x48
VK_L = 0x4C
VK_N = 0x4E
VK_R = 0x52
VK_V = 0x56
VK_X = 0x58
VK_Y = 0x59

HOTKEY_SPECS = [
    (1, "voice_toggle", MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_V, "Ctrl+Alt+V"),
    (2, "quick_type", MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_SPACE, "Ctrl+Alt+Space"),
    (3, "toggle_cockpit", MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_H, "Ctrl+Alt+H"),
    (4, "dismiss_mute", MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_X, "Ctrl+Alt+X"),
    (5, "approve_action", MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_Y, "Ctrl+Alt+Y"),
    (6, "deny_action", MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_N, "Ctrl+Alt+N"),
    (7, "emergency_stop", MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_END, "Ctrl+Alt+End"),
    (8, "read_screen", MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_R, "Ctrl+Alt+R"),
    (9, "list_buttons", MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_L, "Ctrl+Alt+L"),
    (10, "toggle_dictation", MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_D, "Ctrl+Alt+D"),
    (11, "select_text_action", MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_A, "Ctrl+Alt+A"),
]


class GlobalHotkeyManager:
    def __init__(self, callbacks: Dict[str, Callable[[], None]]) -> None:
        self.callbacks = callbacks
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._thread_id: Optional[int] = None

    def start(self) -> None:
        if self._running or platform.system() != "Windows":
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="GlobalHotkeys", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if platform.system() == "Windows" and self._thread_id:
            try:
                ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            except Exception:
                pass

    def _loop(self) -> None:
        try:
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            self._thread_id = kernel32.GetCurrentThreadId()

            id_to_action: Dict[int, str] = {}
            registered_ids = []
            for hk_id, action, mods, vk, label in HOTKEY_SPECS:
                if user32.RegisterHotKey(None, hk_id, mods, vk):
                    id_to_action[hk_id] = action
                    registered_ids.append(hk_id)
                else:
                    logger.debug("Could not register global hotkey %s (already in use).", label)

            logger.info("Registered %d/%d global hotkeys.", len(registered_ids), len(HOTKEY_SPECS))

            msg = wintypes.MSG()
            while self._running and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY:
                    action = id_to_action.get(int(msg.wParam))
                    cb = self.callbacks.get(action or "")
                    if cb:
                        try:
                            cb()
                        except Exception as exc:
                            logger.debug("Hotkey callback '%s' error: %s", action, exc)

            for hk_id in registered_ids:
                user32.UnregisterHotKey(None, hk_id)
        except Exception as exc:
            logger.error("GlobalHotkeyManager loop failed: %s", exc)
