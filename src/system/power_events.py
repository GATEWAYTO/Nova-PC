from __future__ import annotations

import ctypes
import logging
import platform
import threading
import time
from ctypes import wintypes
from typing import Callable, Optional

logger = logging.getLogger("NovaPC.PowerEvents")

# Windows Messages & Power Constants
WM_POWERBROADCAST = 0x0218
WM_WTSSESSION_CHANGE = 0x02B1
PBT_APMRESUMESUSPEND = 0x0007
PBT_APMRESUMEAUTOMATIC = 0x0012
PBT_POWERSETTINGCHANGE = 0x8013
WTS_SESSION_UNLOCK = 0x8
NOTIFY_FOR_THIS_SESSION = 0


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class POWERBROADCAST_SETTING(ctypes.Structure):
    _fields_ = [
        ("PowerSetting", GUID),
        ("DataLength", wintypes.DWORD),
        ("Data", ctypes.c_ubyte * 4),
    ]


# {BA3E0F4D-B817-4094-A2D1-D56379E6A0F3} -> Laptop Hinge / Lid Switch State (0=closed, 1=open)
GUID_LIDSWITCH_STATE_CHANGE = GUID(
    0xBA3E0F4D, 0xB817, 0x4094, (ctypes.c_ubyte * 8)(0xA2, 0xD1, 0xD5, 0x63, 0x79, 0xE6, 0xA0, 0xF3)
)

# {6FE69556-704A-47A0-8F24-C28D936FDA47} -> Console Display State (0=off, 1=on, 2=dimmed)
GUID_CONSOLE_DISPLAY_STATE = GUID(
    0x6FE69556, 0x704A, 0x47A0, (ctypes.c_ubyte * 8)(0x8F, 0x24, 0xC2, 0x8D, 0x93, 0x6F, 0xDA, 0x47)
)


def _guid_equals(a: GUID, b: GUID) -> bool:
    return (
        a.Data1 == b.Data1
        and a.Data2 == b.Data2
        and a.Data3 == b.Data3
        and bytes(a.Data4) == bytes(b.Data4)
    )


class PowerAndLidWatcher:
    """
    Listens natively to Windows laptop hinge (lid open), display turn-on,
    wake-from-sleep, and session unlock events via Win32 message-only window.
    Triggers on_wake_callback(reason: str) with cooldown de-duplication.
    """

    def __init__(
        self,
        on_wake_callback: Callable[[str], None],
        cooldown_seconds: float = 12.0,
    ) -> None:
        self.on_wake_callback = on_wake_callback
        self.cooldown_seconds = cooldown_seconds
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._last_trigger = 0.0
        self._last_lid_state: Optional[int] = None
        self._last_display_state: Optional[int] = None
        self._hwnd: Optional[int] = None

    def start(self) -> None:
        if self._running or platform.system() != "Windows":
            return
        self._running = True
        self._thread = threading.Thread(target=self._run_win32_loop, name="PowerLidWatcher", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if platform.system() == "Windows" and self._hwnd:
            try:
                ctypes.windll.user32.PostMessageW(self._hwnd, 0x0012, 0, 0)  # WM_QUIT
            except Exception:
                pass

    def _fire(self, reason: str) -> None:
        now = time.monotonic()
        if now - self._last_trigger < self.cooldown_seconds:
            return
        self._last_trigger = now
        logger.info("Wake/Lid event detected: %s", reason)
        try:
            threading.Thread(target=self.on_wake_callback, args=(reason,), daemon=True).start()
        except Exception as exc:
            logger.error("Wake callback failed: %s", exc)

    def _run_win32_loop(self) -> None:
        try:
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            wtsapi32 = ctypes.windll.wtsapi32

            WNDPROC = ctypes.WINFUNCTYPE(
                ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
            )

            class WNDCLASSW(ctypes.Structure):
                _fields_ = [
                    ("style", wintypes.UINT),
                    ("lpfnWndProc", WNDPROC),
                    ("cbClsExtra", ctypes.c_int),
                    ("cbWndExtra", ctypes.c_int),
                    ("hInstance", wintypes.HINSTANCE),
                    ("hIcon", wintypes.HICON),
                    ("hCursor", wintypes.HICON),
                    ("hbrBackground", wintypes.HBRUSH),
                    ("lpszMenuName", wintypes.LPCWSTR),
                    ("lpszClassName", wintypes.LPCWSTR),
                ]

            def wnd_proc(hwnd, msg, wparam, lparam):
                try:
                    if msg == WM_POWERBROADCAST:
                        if wparam in (PBT_APMRESUMESUSPEND, PBT_APMRESUMEAUTOMATIC):
                            self._fire("pc_wake_from_sleep")
                        elif wparam == PBT_POWERSETTINGCHANGE and lparam:
                            pbs = ctypes.cast(lparam, ctypes.POINTER(POWERBROADCAST_SETTING)).contents
                            val = int(pbs.Data[0])
                            if _guid_equals(pbs.PowerSetting, GUID_LIDSWITCH_STATE_CHANGE):
                                prev = self._last_lid_state
                                self._last_lid_state = val
                                # 0 -> 1 means laptop hinge was opened!
                                if prev == 0 and val == 1:
                                    self._fire("laptop_hinge_opened")
                            elif _guid_equals(pbs.PowerSetting, GUID_CONSOLE_DISPLAY_STATE):
                                prev_d = self._last_display_state
                                self._last_display_state = val
                                # 0 -> 1 means laptop/PC display turned on!
                                if prev_d == 0 and val == 1:
                                    self._fire("display_turned_on")
                    elif msg == WM_WTSSESSION_CHANGE and wparam == WTS_SESSION_UNLOCK:
                        self._fire("session_unlocked")
                except Exception as exc:
                    logger.debug("WndProc power event error: %s", exc)
                return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

            proc_cb = WNDPROC(wnd_proc)
            hinst = kernel32.GetModuleHandleW(None)
            cls_name = f"NovaPCPowerWatcher_{int(time.time())}"

            wc = WNDCLASSW()
            wc.lpfnWndProc = proc_cb
            wc.hInstance = hinst
            wc.lpszClassName = cls_name

            if not user32.RegisterClassW(ctypes.byref(wc)):
                logger.warning("Could not register Win32 power watcher class.")
                return

            HWND_MESSAGE = wintypes.HWND(-3)
            hwnd = user32.CreateWindowExW(
                0, cls_name, "NovaPCPowerWatcher", 0, 0, 0, 0, 0, HWND_MESSAGE, None, hinst, None
            )
            if not hwnd:
                logger.warning("Could not create hidden power watcher window.")
                return

            self._hwnd = hwnd
            h_lid = user32.RegisterPowerSettingNotification(hwnd, ctypes.byref(GUID_LIDSWITCH_STATE_CHANGE), 0)
            h_disp = user32.RegisterPowerSettingNotification(hwnd, ctypes.byref(GUID_CONSOLE_DISPLAY_STATE), 0)
            try:
                wtsapi32.WTSRegisterSessionNotification(hwnd, NOTIFY_FOR_THIS_SESSION)
            except Exception:
                pass

            logger.info("Win32 Laptop Hinge (Lid) & Screen-On monitor active.")

            msg = wintypes.MSG()
            while self._running and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))

            if h_lid:
                user32.UnregisterPowerSettingNotification(h_lid)
            if h_disp:
                user32.UnregisterPowerSettingNotification(h_disp)
            try:
                wtsapi32.WTSUnRegisterSessionNotification(hwnd)
            except Exception:
                pass
            user32.DestroyWindow(hwnd)
        except Exception as exc:
            logger.error("PowerAndLidWatcher loop crashed: %s", exc)
