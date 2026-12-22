from __future__ import annotations

import sys
import threading
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.ai.router import AIRouter
from src.config_manager import ConfigManager
from src.paths import ensure_portable_dirs, get_guide_pdf_path, is_portable_usb_mode, setup_logging
from src.system.monitor import SystemMonitor
from src.system.optimizer import run_startup_optimization
from src.system.persistence import (
    clear_stop_flag,
    launch_watchdog_if_needed,
    set_prevent_sleep,
    set_windows_autostart,
    write_pid_file,
    write_stop_flag,
)
from src.system.power_events import PowerAndLidWatcher
from src.voice.tts import VoiceSpeaker


def main() -> None:
    ensure_portable_dirs()
    get_guide_pdf_path()
    logger = setup_logging()
    usb_mode = is_portable_usb_mode()
    logger.info("=== Nova PC v4.2 (Windows 10/11 Futuristic Cockpit | Mode: %s) starting ===", "PENDRIVE USB" if usb_mode else "NORMAL PC")

    clear_stop_flag()
    write_pid_file()

    config = ConfigManager()
    monitor = SystemMonitor(poll_interval=float(config.get("system", "sensor_poll_seconds", default=3)))
    monitor.start()

    router = AIRouter(config)
    speaker = VoiceSpeaker(config)

    if config.get("system", "run_24_7_watchdog", default=True):
        launch_watchdog_if_needed()
    if not usb_mode and config.get("system", "auto_start_with_windows", default=True):
        set_windows_autostart(True)
    set_prevent_sleep(bool(config.get("system", "prevent_sleep_on_ac", default=False)))

    if config.get("system", "auto_optimize_on_startup", default=True):
        threading.Thread(
            target=run_startup_optimization,
            kwargs={"flush_dns": bool(config.get("system", "flush_dns_on_optimize", default=False))},
            daemon=True,
        ).start()

    def _on_lid_or_screen_wake(reason: str) -> None:
        if not config.get("voice", "greet_on_lid_open", default=True):
            return
        logger.info("Greeting owner due to event: %s", reason)
        if config.get("voice", "speak_system_brief_on_wake", default=False):
            speaker.speak_greeting(with_brief=monitor.format_hindi_brief())
        else:
            speaker.speak_greeting()

    power_watcher = PowerAndLidWatcher(on_wake_callback=_on_lid_or_screen_wake, cooldown_seconds=12.0)
    power_watcher.start()

    def _explicit_owner_stop() -> None:
        logger.info("Owner pressed STOP NOVA PC — initiating clean shutdown.")
        write_stop_flag()
        set_prevent_sleep(False)
        power_watcher.stop()
        monitor.stop()

    # Launch Futuristic WebView2 Spatial Cockpit (with CustomTkinter fallback if WebView2 unavailable)
    try:
        import webview  # noqa: F401
        from src.ui.cockpit_window import NovaCockpitApp

        cockpit = NovaCockpitApp(
            config=config,
            router=router,
            monitor=monitor,
            speaker=speaker,
            on_explicit_stop=_explicit_owner_stop,
        )
        cockpit.run()
    except Exception as exc:
        logger.warning("WebView2 cockpit unavailable (%s); launching CustomTkinter fallback UI.", exc)
        from src.ui.chat_window import NovaChatWindow

        app = NovaChatWindow(
            config=config,
            router=router,
            monitor=monitor,
            speaker=speaker,
            on_explicit_stop=_explicit_owner_stop,
        )
        if config.get("voice", "greet_on_startup", default=True):
            app.after(900, speaker.speak_greeting)
        if not config.get("app", "first_run_completed", default=False):
            app.after(1100, app.open_setup_wizard)
        app.mainloop()
    finally:
        speaker.shutdown()
        monitor.stop()
        power_watcher.stop()
        logger.info("=== Nova PC v4.2 exited ===")


if __name__ == "__main__":
    main()
