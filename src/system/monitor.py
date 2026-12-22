from __future__ import annotations

import logging
import platform
import socket
import subprocess
import threading
import time
from typing import Any, Dict, List, Optional

import psutil

logger = logging.getLogger("NovaPC.Monitor")


class SystemMonitor:
    """Monitors CPU, RAM, Disks, Wi-Fi/Network speed, Battery, Temperatures, and PC Specs."""

    def __init__(self, poll_interval: float = 3.0) -> None:
        self.poll_interval = max(1.0, float(poll_interval))
        self._lock = threading.RLock()
        self._running = False
        self._thread: Optional[threading.Thread] = None

        self._last_net = psutil.net_io_counters()
        self._last_disk = psutil.disk_io_counters()
        self._last_ts = time.monotonic()

        self._snapshot: Dict[str, Any] = self._collect_snapshot(initial=True)

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="SensorMonitor", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False

    def _loop(self) -> None:
        while self._running:
            try:
                snap = self._collect_snapshot(initial=False)
                with self._lock:
                    self._snapshot = snap
            except Exception as exc:
                logger.debug("Monitor poll error: %s", exc)
            time.sleep(self.poll_interval)

    def get_snapshot(self) -> Dict[str, Any]:
        with self._lock:
            return dict(self._snapshot)

    def get_static_pc_info(self) -> Dict[str, Any]:
        vm = psutil.virtual_memory()
        total_ram_gb = round(vm.total / (1024 ** 3), 2)
        cpu_freq = psutil.cpu_freq()
        return {
            "hostname": socket.gethostname(),
            "os": f"{platform.system()} {platform.release()} ({platform.version()})",
            "arch": platform.machine(),
            "processor": platform.processor() or "Unknown CPU",
            "cpu_cores_physical": psutil.cpu_count(logical=False) or 1,
            "cpu_cores_logical": psutil.cpu_count(logical=True) or 1,
            "cpu_max_mhz": round(cpu_freq.max, 0) if cpu_freq and cpu_freq.max else 0,
            "ram_total_gb": total_ram_gb,
            "python_version": platform.python_version(),
            "recommended_local_model": self.recommend_model_for_ram(total_ram_gb),
        }

    @staticmethod
    def recommend_model_for_ram(ram_gb: float) -> str:
        if ram_gb < 6.0:
            return "qwen3.5:0.8b (0.8B) or gemma3:1b (1B)"
        if ram_gb < 11.0:
            return "qwen2.5:3b (3B) or llama3.2:3b (3B)"
        if ram_gb < 15.0:
            return "gemma3:4b (4B Vision) or qwen3.5:4b (4B)"
        return "qwen3.5:4b (4B) or deepseek-r1:8b (8B)"

    def _read_temperatures(self) -> Dict[str, float]:
        temps: Dict[str, float] = {}
        if hasattr(psutil, "sensors_temperatures"):
            try:
                raw = psutil.sensors_temperatures() or {}
                for name, entries in raw.items():
                    if entries and entries[0].current:
                        temps[name] = round(float(entries[0].current), 1)
            except Exception:
                pass

        if not temps and platform.system() == "Windows":
            try:
                import wmi  # type: ignore

                for ns in ("root\\LibreHardwareMonitor", "root\\OpenHardwareMonitor"):
                    try:
                        w = wmi.WMI(namespace=ns)
                        for sensor in w.Sensor():
                            if sensor.SensorType == "Temperature" and sensor.Value is not None:
                                temps[str(sensor.Name)] = round(float(sensor.Value), 1)
                        if temps:
                            break
                    except Exception:
                        continue

                if not temps:
                    w = wmi.WMI(namespace="root\\wmi")
                    for idx, tz in enumerate(w.MSAcpi_ThermalZoneTemperature()):
                        c = (float(tz.CurrentTemperature) / 10.0) - 273.15
                        if 5.0 < c < 120.0:
                            temps[f"ACPI Thermal {idx + 1}"] = round(c, 1)
            except Exception:
                pass
        return temps

    def _read_wifi_info(self) -> Dict[str, str]:
        info = {"ssid": "N/A", "signal": "N/A", "link_speed": "N/A"}
        if platform.system() != "Windows":
            return info
        try:
            out = subprocess.check_output(
                ["netsh", "wlan", "show", "interfaces"],
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=2,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            for line in out.splitlines():
                if ":" not in line:
                    continue
                k, v = [p.strip() for p in line.split(":", 1)]
                kl = k.lower()
                if kl == "ssid" and v:
                    info["ssid"] = v
                elif kl == "signal" and v:
                    info["signal"] = v
                elif "receive rate" in kl and v:
                    info["link_speed"] = f"{v} Mbps"
        except Exception:
            pass
        return info

    def _collect_snapshot(self, initial: bool = False) -> Dict[str, Any]:
        now = time.monotonic()
        dt = max(0.2, now - self._last_ts)

        cpu_pct = psutil.cpu_percent(interval=0.1 if initial else None)
        cpu_freq = psutil.cpu_freq()
        vm = psutil.virtual_memory()

        net_now = psutil.net_io_counters()
        down_mbps = 0.0
        up_mbps = 0.0
        if not initial and net_now and self._last_net:
            down_bps = max(0, net_now.bytes_recv - self._last_net.bytes_recv) / dt
            up_bps = max(0, net_now.bytes_sent - self._last_net.bytes_sent) / dt
            down_mbps = round((down_bps * 8.0) / 1_000_000.0, 2)
            up_mbps = round((up_bps * 8.0) / 1_000_000.0, 2)
        self._last_net = net_now

        disk_now = psutil.disk_io_counters()
        disk_read_mbs = 0.0
        disk_write_mbs = 0.0
        if not initial and disk_now and self._last_disk:
            disk_read_mbs = round(
                max(0, disk_now.read_bytes - self._last_disk.read_bytes) / dt / (1024 ** 2), 2
            )
            disk_write_mbs = round(
                max(0, disk_now.write_bytes - self._last_disk.write_bytes) / dt / (1024 ** 2), 2
            )
        self._last_disk = disk_now
        self._last_ts = now

        disks: List[Dict[str, Any]] = []
        for part in psutil.disk_partitions(all=False):
            try:
                usage = psutil.disk_usage(part.mountpoint)
                disks.append(
                    {
                        "mount": part.mountpoint,
                        "total_gb": round(usage.total / (1024 ** 3), 1),
                        "free_gb": round(usage.free / (1024 ** 3), 1),
                        "percent": round(usage.percent, 1),
                    }
                )
            except Exception:
                continue

        batt = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
        battery_info = {
            "present": batt is not None,
            "percent": round(batt.percent, 1) if batt else None,
            "plugged": bool(batt.power_plugged) if batt else True,
            "secs_left": batt.secsleft if batt else None,
        }

        temps = self._read_temperatures()
        wifi = (
            self._read_wifi_info()
            if (initial or int(now) % 15 < self.poll_interval)
            else (
                self._snapshot.get("wifi", {"ssid": "N/A", "signal": "N/A", "link_speed": "N/A"})
                if hasattr(self, "_snapshot")
                else {"ssid": "N/A", "signal": "N/A", "link_speed": "N/A"}
            )
        )

        return {
            "timestamp": time.strftime("%H:%M:%S"),
            "cpu_percent": round(cpu_pct, 1),
            "cpu_mhz": round(cpu_freq.current, 0) if cpu_freq else 0,
            "ram_percent": round(vm.percent, 1),
            "ram_used_gb": round(vm.used / (1024 ** 3), 2),
            "ram_total_gb": round(vm.total / (1024 ** 3), 2),
            "ram_free_gb": round(vm.available / (1024 ** 3), 2),
            "net_down_mbps": down_mbps,
            "net_up_mbps": up_mbps,
            "wifi": wifi,
            "disk_read_mbs": disk_read_mbs,
            "disk_write_mbs": disk_write_mbs,
            "disks": disks,
            "battery": battery_info,
            "temperatures": temps,
        }

    def format_ai_context(self) -> str:
        """Compact live PC telemetry injected into AI system context."""
        s = self.get_snapshot()
        info = self.get_static_pc_info()
        primary_disk = (
            s["disks"][0]
            if s["disks"]
            else {"mount": "C:\\", "free_gb": 0, "total_gb": 0, "percent": 0}
        )
        batt = s["battery"]
        batt_str = (
            f"{batt['percent']}% ({'Charging' if batt['plugged'] else 'On Battery'})"
            if batt["present"]
            else "Desktop / AC Power"
        )
        temp_str = (
            ", ".join(f"{k}: {v}C" for k, v in list(s["temperatures"].items())[:3])
            if s["temperatures"]
            else "Sensor unavailable (install LibreHardwareMonitor for detailed Windows temps)"
        )
        wifi = s.get("wifi", {})
        return (
            f"[LIVE PC TELEMETRY]\n"
            f"Host: {info['hostname']} | OS: {info['os']} | CPU: {s['cpu_percent']}% ({s['cpu_mhz']} MHz)\n"
            f"RAM: {s['ram_used_gb']}/{s['ram_total_gb']} GB ({s['ram_percent']}% used, {s['ram_free_gb']} GB free)\n"
            f"Disk ({primary_disk['mount']}): {primary_disk['free_gb']} GB free / {primary_disk['total_gb']} GB ({primary_disk['percent']}% used) | "
            f"R/W: {s['disk_read_mbs']}/{s['disk_write_mbs']} MB/s\n"
            f"Network/Wi-Fi: SSID={wifi.get('ssid', 'N/A')} Signal={wifi.get('signal', 'N/A')} | "
            f"Live Speed: Down {s['net_down_mbps']} Mbps / Up {s['net_up_mbps']} Mbps\n"
            f"Battery: {batt_str}\n"
            f"Temperatures: {temp_str}\n"
        )

    def format_hindi_brief(self) -> str:
        s = self.get_snapshot()
        batt = s["battery"]
        batt_part = (
            f" बैटरी {int(batt['percent'])} प्रतिशत है।"
            if batt["present"] and batt["percent"] is not None
            else ""
        )
        return (
            f"नमस्ते मालिक! सिस्टम तैयार है। CPU {int(s['cpu_percent'])} प्रतिशत, "
            f"RAM {s['ram_free_gb']} GB खाली है।{batt_part}"
        )
