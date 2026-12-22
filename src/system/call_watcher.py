from __future__ import annotations

"""
Incoming Call Watcher & Hands-Free Call Controller for Windows 10 & 11.
Monitors visible windows/popups for incoming calls from:
  - Microsoft Phone Link (Bluetooth mobile calls)
  - WhatsApp Desktop
  - Microsoft Teams
  - Zoom / Google Meet
Provides hands-free Answer, Decline, and Hang Up via Windows UI Automation.
"""

import ctypes
import logging
import platform
import threading
import time
from typing import Callable, List, Optional, Tuple

logger = logging.getLogger("NovaPC.CallWatcher")

CALL_APP_KEYWORDS = (
    "phone link",
    "your phone",
    "whatsapp",
    "microsoft teams",
    "teams",
    "zoom",
    "meet",
)

INCOMING_TITLE_KEYWORDS = (
    "incoming call",
    "incoming audio call",
    "incoming video call",
    "is calling",
    "voice call",
    "video call",
)

ANSWER_BUTTON_NAMES = ("Accept with audio", "Accept", "Answer", "Pick up", "Join with audio", "Join")
DECLINE_BUTTON_NAMES = ("Decline", "Reject", "Ignore", "Dismiss")
HANGUP_BUTTON_NAMES = ("Hang up", "End call", "Leave", "End")


class IncomingCallWatcher:
    def __init__(
        self,
        is_enabled_cb: Callable[[], bool],
        on_incoming_call: Callable[[str, str], None],
        on_call_cleared: Callable[[], None],
    ) -> None:
        self.is_enabled_cb = is_enabled_cb
        self.on_incoming_call = on_incoming_call
        self.on_call_cleared = on_call_cleared
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._active_call_hwnd: Optional[int] = None
        self._active_call_label: str = ""
        self._last_alert_ts = 0.0

    @property
    def has_incoming_call(self) -> bool:
        return self._active_call_hwnd is not None

    def start(self) -> None:
        if self._running or platform.system() != "Windows":
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="IncomingCallWatcher", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False

    def _scan_incoming_window(self) -> Optional[Tuple[int, str, str]]:
        """Return (hwnd, app_source, title) if an incoming call popup is visible."""
        if platform.system() != "Windows":
            return None
        found: List[Tuple[int, str, str]] = []
        try:
            user32 = ctypes.windll.user32
            WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

            def _cb(hwnd, _lparam):
                if user32.IsWindowVisible(hwnd):
                    length = user32.GetWindowTextLengthW(hwnd)
                    if length > 0:
                        buf = ctypes.create_unicode_buffer(length + 1)
                        user32.GetWindowTextW(hwnd, buf, length + 1)
                        title = buf.value.strip()
                        tl = title.lower()
                        if any(k in tl for k in INCOMING_TITLE_KEYWORDS):
                            source = next((a.title() for a in CALL_APP_KEYWORDS if a in tl), "Call Popup")
                            found.append((int(hwnd), source, title))
                return True

            user32.EnumWindows(WNDENUMPROC(_cb), 0)
        except Exception:
            pass
        return found[0] if found else None

    def _loop(self) -> None:
        while self._running:
            time.sleep(1.3)
            if not self.is_enabled_cb():
                continue
            try:
                hit = self._scan_incoming_window()
                if hit:
                    hwnd, source, title = hit
                    now = time.time()
                    if hwnd != self._active_call_hwnd or (now - self._last_alert_ts) > 25.0:
                        self._active_call_hwnd = hwnd
                        self._active_call_label = title
                        self._last_alert_ts = now
                        logger.info("Incoming call detected: [%s] %s", source, title)
                        self.on_incoming_call(source, title)
                else:
                    if self._active_call_hwnd is not None:
                        self._active_call_hwnd = None
                        self._active_call_label = ""
                        self.on_call_cleared()
            except Exception as exc:
                logger.debug("IncomingCallWatcher error: %s", exc)

    def _click_call_button(self, button_names: Tuple[str, ...]) -> str:
        if platform.system() != "Windows":
            return "Call button automation is only supported on Windows 10/11."
        try:
            import uiautomation as auto

            with auto.UIAutomationInitializerInThread():
                root = auto.GetRootControl()
                # Check active call window first, then foreground, then top-level call app windows
                candidates = []
                if self._active_call_hwnd:
                    try:
                        candidates.append(auto.ControlFromHandle(self._active_call_hwnd))
                    except Exception:
                        pass
                fg = auto.GetForegroundControl()
                if fg:
                    candidates.append(fg)
                for win in root.GetChildren():
                    wname = (win.Name or "").lower()
                    if any(k in wname for k in CALL_APP_KEYWORDS + INCOMING_TITLE_KEYWORDS):
                        candidates.append(win)

                for win in candidates:
                    if not win:
                        continue
                    for bname in button_names:
                        try:
                            btn = win.ButtonControl(SubName=bname, searchDepth=7)
                            if btn.Exists(0.35, 0.05):
                                btn.Click(simulateMove=False)
                                self._active_call_hwnd = None
                                self.on_call_cleared()
                                return f"Clicked '{btn.Name or bname}' on '{win.Name or 'Call Window'}'."
                        except Exception:
                            continue
        except Exception as exc:
            return f"Call control error: {exc}"
        return f"No active call button ({', '.join(button_names[:3])}) found on screen right now."

    def answer_call(self) -> str:
        return self._click_call_button(ANSWER_BUTTON_NAMES)

    def decline_call(self) -> str:
        return self._click_call_button(DECLINE_BUTTON_NAMES)

    def hang_up_call(self) -> str:
        return self._click_call_button(HANGUP_BUTTON_NAMES)
