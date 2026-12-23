from __future__ import annotations

import io
import json
import logging
import os
import platform
import re
import shutil
import subprocess
import time
import urllib.parse
import webbrowser
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

import requests

from src.config_manager import ConfigManager
from src.paths import DOWNLOADS_DIR
from src.system.accessibility import BlindControlEngine
from src.system.planner_memory import PlannerMemoryManager
from src.system.routines import RoutineManager
from src.system.knowledge_base import LocalKnowledgeBase
from src.system.monitor import SystemMonitor
from src.system.optimizer import run_startup_optimization

logger = logging.getLogger("NovaPC.Tools")

TOOL_TAG_RE = re.compile(r"<tool>\s*(\{.*?\})\s*</tool>", re.DOTALL)

TOOLS_SYSTEM_INSTRUCTIONS = """
[AVAILABLE PC & BLIND-ACCESSIBLE VOICE TOOLS]
To control the PC, output a single JSON block inside <tool>...</tool> tags:
1. Terminal / Shell:
   <tool>{"name": "run_terminal", "args": {"command": "dir"}}</tool>
2. Open Application or File:
   <tool>{"name": "open_app", "args": {"target": "notepad"}}</tool>
3. List Files in a Folder:
   <tool>{"name": "list_files", "args": {"path": "C:/Users"}}</tool>
4. Read Text / Office File (.txt, .docx, .xlsx, .pdf):
   <tool>{"name": "read_file", "args": {"path": "C:/path/to/file.txt"}}</tool>
5. Create / Write Text or Office Document (.txt, .docx, .xlsx):
   <tool>{"name": "write_file", "args": {"path": "notes.txt", "content": "Hello"}}</tool>
6. Open Website:
   <tool>{"name": "open_url", "args": {"url": "https://www.google.com"}}</tool>
7. Play Web / YouTube Video:
   <tool>{"name": "play_youtube", "args": {"query": "lofi hindi music"}}</tool>
8. Download Software / File into NovaPC/downloads:
   <tool>{"name": "download_file", "args": {"url": "https://example.com/setup.exe", "filename": "setup.exe"}}</tool>
9. AI Vision Screen Narration:
   <tool>{"name": "describe_screen", "args": {"question": "What is currently open on my screen?"}}</tool>
10. Read Active Window & Focused Control (Blind Screen Reader):
   <tool>{"name": "read_active_window", "args": {}}</tool>
11. Read All Visible Screen Text (UIA + Offline OCR):
   <tool>{"name": "read_screen_text", "args": {}}</tool>
12. List Clickable Buttons, Links & Inputs by Number (No Mouse Needed):
   <tool>{"name": "list_buttons", "args": {}}</tool>
13. Click Any Button/Link by Accessible Name or Number:
   <tool>{"name": "click_element", "args": {"target": "Save"}}</tool>
14. List Open Windows / Switch to Window / Window Control:
   <tool>{"name": "list_windows", "args": {}}</tool>
   <tool>{"name": "switch_window", "args": {"name": "Chrome"}}</tool>
   <tool>{"name": "window_control", "args": {"action": "maximize"}}</tool>
15. System Volume & Screen Brightness & Clipboard & Time/Battery:
   <tool>{"name": "control_volume", "args": {"action": "set", "level": 60}}</tool>
   <tool>{"name": "control_brightness", "args": {"level": 70}}</tool>
   <tool>{"name": "read_clipboard", "args": {}}</tool>
   <tool>{"name": "time_battery", "args": {}}</tool>
16. GUI Typing / Hotkeys (PyAutoGUI):
   <tool>{"name": "gui_action", "args": {"action": "type", "text": "Hello"}}</tool>
17. PC Sensors & Optimize PC:
   <tool>{"name": "get_pc_status", "args": {}}</tool>
   <tool>{"name": "optimize_pc", "args": {}}</tool>
Only emit <tool>...</tool> when the user asks to perform an action on the PC.
"""


class PCToolExecutor:
    """Executes permission-gated PC & Blind-Accessible automation tools."""

    def __init__(
        self,
        config: ConfigManager,
        monitor: SystemMonitor,
        accessibility: Optional[BlindControlEngine] = None,
        planner_memory: Optional[PlannerMemoryManager] = None,
        routines: Optional[RoutineManager] = None,
        knowledge_base: Optional[LocalKnowledgeBase] = None,
        screen_vision_callback: Optional[Callable[[bytes, str], str]] = None,
    ) -> None:
        self.config = config
        self.monitor = monitor
        self.accessibility = accessibility or BlindControlEngine()
        self.planner_memory = planner_memory or PlannerMemoryManager()
        self.routines = routines or RoutineManager()
        self.knowledge_base = knowledge_base or LocalKnowledgeBase()
        self.screen_vision_callback = screen_vision_callback

    def _allowed(self, perm_key: str) -> bool:
        return bool(self.config.get("system", "permissions", perm_key, default=False))

    def parse_tool_call(self, ai_text: str) -> Optional[Dict[str, Any]]:
        m = TOOL_TAG_RE.search(ai_text or "")
        if not m:
            return None
        try:
            data = json.loads(m.group(1))
            if isinstance(data, dict) and "name" in data:
                return data
        except Exception as exc:
            logger.debug("Failed to parse tool JSON: %s", exc)
        return None

    def try_slash_command(self, user_text: str) -> Optional[Tuple[str, str]]:
        """Direct fast slash commands (instant response with zero AI wait)."""
        txt = user_text.strip()
        if not txt.startswith("/"):
            return None
        parts = txt.split(" ", 1)
        cmd = parts[0].lower()
        arg = parts[1].strip() if len(parts) > 1 else ""

        if cmd == "/status":
            return "get_pc_status", self.execute("get_pc_status", {})
        if cmd == "/optimize":
            return "optimize_pc", self.execute("optimize_pc", {})
        if cmd == "/youtube" and arg:
            return "play_youtube", self.execute("play_youtube", {"query": arg})
        if cmd == "/open" and arg:
            return "open_app", self.execute("open_app", {"target": arg})
        if cmd == "/url" and arg:
            return "open_url", self.execute("open_url", {"url": arg})
        if cmd == "/run" and arg:
            return "run_terminal", self.execute("run_terminal", {"command": arg})
        if cmd == "/download" and arg:
            return "download_file", self.execute("download_file", {"url": arg})
        if cmd == "/screen":
            return "describe_screen", self.execute("describe_screen", {"question": arg or "Describe what is on screen."})
        # Blind-accessible fast commands
        if cmd == "/read":
            return "read_screen_text", self.execute("read_screen_text", {})
        if cmd == "/where":
            return "read_active_window", self.execute("read_active_window", {})
        if cmd == "/buttons":
            return "list_buttons", self.execute("list_buttons", {})
        if cmd == "/click" and arg:
            return "click_element", self.execute("click_element", {"target": arg})
        if cmd == "/windows":
            return "list_windows", self.execute("list_windows", {})
        if cmd == "/switch" and arg:
            return "switch_window", self.execute("switch_window", {"name": arg})
        if cmd == "/vol":
            if arg.isdigit():
                return "control_volume", self.execute("control_volume", {"action": "set", "level": int(arg)})
            return "control_volume", self.execute("control_volume", {"action": arg or "get"})
        if cmd == "/bright":
            lvl = int(arg) if arg.isdigit() else None
            return "control_brightness", self.execute("control_brightness", {"level": lvl})
        if cmd == "/clip":
            return "read_clipboard", self.execute("read_clipboard", {})
        if cmd == "/time":
            return "time_battery", self.execute("time_battery", {})
        if cmd == "/media":
            return "media_control", self.execute("media_control", {"action": arg or "play_pause"})
        if cmd == "/find" and arg:
            return "search_files", self.execute("search_files", {"query": arg})
        if cmd == "/plan":
            return "list_tasks", self.execute("list_tasks", {})
        if cmd == "/addtask" and arg:
            parts = [p.strip() for p in arg.split("|", 1)]
            return "add_task", self.execute("add_task", {"title": parts[0], "due_time": parts[1] if len(parts) > 1 else ""})
        if cmd == "/done" and arg.isdigit():
            return "complete_task", self.execute("complete_task", {"id": int(arg)})
        if cmd == "/remember" and arg:
            return "save_memory", self.execute("save_memory", {"fact": arg})
        if cmd == "/memories":
            return "list_memories", self.execute("list_memories", {})
        if cmd == "/forget" and arg.isdigit():
            return "delete_memory", self.execute("delete_memory", {"id": int(arg)})
        if cmd == "/organize":
            return "organize_folder", self.execute("organize_folder", {"path": arg or "downloads"})
        if cmd == "/routine":
            return "run_routine", self.execute("run_routine", {"name": arg or "study"})
        if cmd == "/docs":
            docs = self.knowledge_base.list_documents()
            if not docs:
                return "docs", "No files in NovaPC/knowledge/ yet. Drop PDF, DOCX, or TXT files there for offline Q&A."
            return "docs", "Indexed Offline Documents:\n" + "\n".join(f"  - {d['filename']} ({d['chunks']} sections)" for d in docs)
        return None

    def execute(self, name: str, args: Dict[str, Any]) -> str:
        logger.info("Executing tool '%s' with args=%s", name, args)
        try:
            if name == "run_terminal":
                return self._run_terminal(args.get("command", ""))
            if name == "open_app":
                return self._open_app(args.get("target", ""))
            if name == "list_files":
                return self._list_files(args.get("path", str(Path.home())))
            if name == "read_file":
                return self._read_file(args.get("path", ""))
            if name == "write_file":
                return self._write_file(args.get("path", ""), args.get("content", ""))
            if name == "open_url":
                return self._open_url(args.get("url", ""))
            if name == "play_youtube":
                return self._play_youtube(args.get("query", ""))
            if name == "download_file":
                return self._download_file(args.get("url", ""), args.get("filename", ""))
            if name == "describe_screen":
                return self._describe_screen(args.get("question", "Narrate what is currently on the screen."))
            if name == "gui_action":
                return self._gui_action(args)
            if name == "get_pc_status":
                return self.monitor.format_ai_context()
            if name == "optimize_pc":
                flush = bool(self.config.get("system", "flush_dns_on_optimize", default=False))
                res = run_startup_optimization(flush_dns=flush)
                return res["summary"]
            # Blind-accessible controls
            if name == "read_active_window":
                return self.accessibility.describe_active_window()
            if name == "read_screen_text":
                return self.accessibility.read_screen_text()
            if name == "list_buttons":
                return self.accessibility.list_clickable_elements()
            if name == "click_element":
                return self._click_element_with_retry(str(args.get("target", "")))
            if name == "list_windows":
                wins = self.accessibility.list_open_windows()
                return "Open windows:\n" + "\n".join(f"  - {w}" for w in wins) if wins else "No open windows found."
            if name == "switch_window":
                return self.accessibility.switch_to_window(str(args.get("name", "")))
            if name == "window_control":
                return self.accessibility.window_control(str(args.get("action", "")))
            if name == "control_volume":
                return self.accessibility.control_volume(
                    action=str(args.get("action", "get")),
                    level=args.get("level"),
                )
            if name == "control_brightness":
                return self.accessibility.control_brightness(level=args.get("level"))
            if name == "read_clipboard":
                return self.accessibility.read_clipboard()
            if name == "time_battery":
                return self.accessibility.time_and_battery_report()
            if name == "media_control":
                return self._media_control(str(args.get("action", "play_pause")))
            if name == "search_files":
                return self._search_files(str(args.get("query", "")))
            if name == "add_task":
                t = self.planner_memory.add_task(str(args.get("title", "")), str(args.get("due_time", "")))
                return f"Added to Day Planner (#{t['id']}): {t['title']}" + (f" at {t['due_time']}" if t['due_time'] else "")
            if name == "list_tasks":
                return self.planner_memory.format_planner_prompt()
            if name == "complete_task":
                ok = self.planner_memory.toggle_task(int(args.get("id", 0)), completed=True)
                return "Task marked complete!" if ok else "Task ID not found."
            if name == "save_memory":
                m = self.planner_memory.add_memory(str(args.get("fact", "")), str(args.get("category", "general")))
                return f"Saved to Permanent Memory (#{m['id']}): {m['fact']}"
            if name == "list_memories":
                mems = self.planner_memory.list_memories()
                return "Permanent Memories:\n" + "\n".join(f"  #{m['id']}: {m['fact']}" for m in mems) if mems else "Memory vault is empty."
            if name == "delete_memory":
                ok = self.planner_memory.delete_memory(int(args.get("id", 0)))
                return "Memory deleted." if ok else "Memory ID not found."
            if name == "wait":
                secs = max(0.2, min(15.0, float(args.get("seconds", 2.0))))
                time.sleep(secs)
                return f"Waited {secs:.1f} seconds for screen/app to settle."
            if name == "organize_folder":
                return self._organize_folder(str(args.get("path", "downloads")))
            if name == "run_routine":
                return self.routines.run_routine(str(args.get("name", "study")), self.execute)
            if name == "search_knowledge":
                ctx = self.knowledge_base.format_context_for_query(str(args.get("query", "")))
                return ctx or "No matching passages found in NovaPC/knowledge/."
            return f"Unknown tool: {name}"
        except Exception as exc:
            return f"Tool '{name}' error: {exc}"

    def _run_terminal(self, command: str) -> str:
        if not self._allowed("terminal"):
            return "Terminal permission is disabled in Nova PC Settings."
        if not command.strip():
            return "No terminal command provided."
        proc = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        out = (proc.stdout or "") + (("\n[STDERR]\n" + proc.stderr) if proc.stderr else "")
        out = out.strip() or "(Command finished with no output)"
        return out[:2500]

    def _open_app(self, target: str) -> str:
        if not self._allowed("files_office"):
            return "App/File permission is disabled in Nova PC Settings."
        target = target.strip()
        if not target:
            return "No app or path specified."
        if platform.system() == "Windows":
            os.startfile(target)  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", target])
        return f"Opened '{target}' successfully."

    def _list_files(self, path_str: str) -> str:
        if not self._allowed("files_office"):
            return "File permission is disabled in Nova PC Settings."
        p = Path(os.path.expanduser(path_str or str(Path.home())))
        if not p.exists():
            return f"Path not found: {p}"
        entries = sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))[:60]
        lines = [f"{'[DIR] ' if e.is_dir() else '[FILE]'} {e.name}" for e in entries]
        return f"Contents of {p}:\n" + ("\n".join(lines) if lines else "(Empty folder)")

    def _read_file(self, path_str: str) -> str:
        if not self._allowed("files_office"):
            return "File/Office permission is disabled in Nova PC Settings."
        p = Path(os.path.expanduser(path_str))
        if not p.exists():
            return f"File not found: {p}"
        ext = p.suffix.lower()
        if ext == ".docx":
            try:
                import docx

                doc = docx.Document(str(p))
                text = "\n".join(par.text for par in doc.paragraphs if par.text.strip())
                return text[:4000] or "(Empty DOCX)"
            except ImportError:
                return "python-docx is not installed to read .docx files."
        if ext in (".xlsx", ".xlsm"):
            try:
                import openpyxl

                wb = openpyxl.load_workbook(str(p), data_only=True, read_only=True)
                ws = wb.active
                rows = []
                for idx, row in enumerate(ws.iter_rows(values_only=True)):
                    if idx >= 40:
                        break
                    rows.append(" | ".join("" if v is None else str(v) for v in row))
                return "\n".join(rows) or "(Empty Excel sheet)"
            except ImportError:
                return "openpyxl is not installed to read .xlsx files."
        if ext == ".pdf":
            try:
                import pypdf

                reader = pypdf.PdfReader(str(p))
                text = "\n".join((page.extract_text() or "") for page in reader.pages[:5])
                return text[:4000] or "(No extractable text in PDF)"
            except ImportError:
                return "pypdf is not installed to read .pdf files."
        return p.read_text(encoding="utf-8", errors="ignore")[:4000]

    def _write_file(self, path_str: str, content: str) -> str:
        if not self._allowed("files_office"):
            return "File/Office permission is disabled in Nova PC Settings."
        p = Path(os.path.expanduser(path_str))
        if not p.is_absolute():
            p = DOWNLOADS_DIR / p
        p.parent.mkdir(parents=True, exist_ok=True)
        ext = p.suffix.lower()
        if ext == ".docx":
            try:
                import docx

                doc = docx.Document()
                for line in content.splitlines():
                    doc.add_paragraph(line)
                doc.save(str(p))
                return f"Created Word document: {p}"
            except ImportError:
                pass
        if ext == ".xlsx":
            try:
                import openpyxl

                wb = openpyxl.Workbook()
                ws = wb.active
                for line in content.splitlines():
                    ws.append([c.strip() for c in line.split(",")])
                wb.save(str(p))
                return f"Created Excel workbook: {p}"
            except ImportError:
                pass
        p.write_text(content, encoding="utf-8")
        return f"Saved file: {p}"

    def _open_url(self, url: str) -> str:
        if not self._allowed("web_videos"):
            return "Web/Browser permission is disabled in Nova PC Settings."
        url = url.strip()
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
        webbrowser.open(url)
        return f"Opened in browser: {url}"

    def _play_youtube(self, query: str) -> str:
        if not self._allowed("web_videos"):
            return "Web/Video permission is disabled in Nova PC Settings."
        q = query.strip()
        if not q:
            return "Please tell me what video to play."
        search_url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(q)}"
        try:
            r = requests.get(search_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=6)
            m = re.search(r'"videoId":"([a-zA-Z0-9_-]{11})"', r.text)
            if m:
                video_url = f"https://www.youtube.com/watch?v={m.group(1)}"
                webbrowser.open(video_url)
                return f"Playing YouTube video for '{q}': {video_url}"
        except Exception:
            pass
        webbrowser.open(search_url)
        return f"Opened YouTube search for '{q}': {search_url}"

    def _download_file(self, url: str, filename: str = "") -> str:
        if not self._allowed("downloads"):
            return "Web Download permission is disabled in Nova PC Settings."
        url = url.strip()
        if not url.startswith(("http://", "https://")):
            return "Invalid download URL (must start with http:// or https://)."
        DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
        if not filename:
            parsed = urllib.parse.urlparse(url)
            filename = Path(parsed.path).name or "downloaded_file.bin"
        safe_name = re.sub(r'[<>:"/\\|?*]', "_", filename)
        dest = DOWNLOADS_DIR / safe_name
        with requests.get(url, stream=True, timeout=120) as r:
            r.raise_for_status()
            total = 0
            with open(dest, "wb") as f:
                for chunk in r.iter_content(chunk_size=65536):
                    if chunk:
                        f.write(chunk)
                        total += len(chunk)
        return f"Downloaded '{safe_name}' ({total / (1024 ** 2):.2f} MB) into {dest}"

    def _describe_screen(self, question: str) -> str:
        if not self._allowed("screen_narration"):
            return "Screen Narration permission is disabled in Nova PC Settings."
        try:
            from PIL import ImageGrab

            shot = ImageGrab.grab()
            shot.thumbnail((1280, 720))
            buf = io.BytesIO()
            shot.save(buf, format="PNG")
            img_bytes = buf.getvalue()
        except Exception as exc:
            return f"Could not capture screenshot: {exc}"

        if self.screen_vision_callback:
            try:
                return self.screen_vision_callback(img_bytes, question)
            except Exception as exc:
                # Fallback to UIA + offline OCR narration if active model is text-only!
                return self.accessibility.read_screen_text() + f"\n(Vision fallback note: {exc})"
        return self.accessibility.read_screen_text()

    def _gui_action(self, args: Dict[str, Any]) -> str:
        if not self._allowed("gui_navigation"):
            return "GUI Mouse/Keyboard Navigation is disabled for safety. Enable it in Settings."
        try:
            import pyautogui

            pyautogui.FAILSAFE = True
            act = str(args.get("action", "")).lower()
            if act == "type":
                pyautogui.write(str(args.get("text", "")), interval=0.02)
                return "Typed text on screen."
            if act == "press":
                pyautogui.press(str(args.get("key", "enter")))
                return f"Pressed key: {args.get('key')}"
            if act == "hotkey":
                keys = args.get("keys") or []
                pyautogui.hotkey(*[str(k) for k in keys])
                return f"Triggered hotkey: {'+'.join(keys)}"
            if act == "click":
                pyautogui.click(int(args.get("x", 0)), int(args.get("y", 0)))
                return f"Clicked at ({args.get('x')}, {args.get('y')})."
            if act == "scroll":
                pyautogui.scroll(int(args.get("clicks", -300)))
                return f"Scrolled {args.get('clicks')}."
            return f"Unsupported GUI action: {act}"
        except Exception as exc:
            return f"GUI automation error: {exc}"

    def _media_control(self, action: str) -> str:
        act = (action or "play_pause").strip().lower()
        vk_map = {
            "play": 0xB3,
            "pause": 0xB3,
            "play_pause": 0xB3,
            "next": 0xB0,
            "prev": 0xB1,
            "previous": 0xB1,
            "stop": 0xB2,
            "mute": 0xAD,
        }
        vk = vk_map.get(act)
        if vk is None:
            return f"Unknown media action '{act}'. Use play_pause, next, prev, stop, or mute."
        if platform.system() != "Windows":
            return f"Media control '{act}' is only supported on Windows."
        try:
            import ctypes

            ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
            ctypes.windll.user32.keybd_event(vk, 0, 2, 0)
            return f"Media command '{act}' sent."
        except Exception as exc:
            return f"Media control error: {exc}"

    def _search_files(self, query: str) -> str:
        q = (query or "").strip().lower()
        if not q:
            return "Please provide a filename keyword to search."
        home = Path.home()
        roots = [home / "Desktop", home / "Documents", home / "Downloads"]
        hits = []
        for root in roots:
            if not root.exists():
                continue
            try:
                for p in root.rglob("*"):
                    if q in p.name.lower():
                        hits.append(str(p))
                        if len(hits) >= 20:
                            break
            except Exception:
                continue
            if len(hits) >= 20:
                break
        if not hits:
            return f"No files matching '{query}' found in Desktop, Documents, or Downloads."
        return f"Found {len(hits)} matching file(s):\n" + "\n".join(f"  - {h}" for h in hits)


    def _click_element_with_retry(self, target: str) -> str:
        """Self-correcting screen check: if button isn't loaded yet, wait 2s, rescan, and retry once."""
        res = self.accessibility.click_element(target)
        low = (res or "").lower()
        if any(k in low for k in ("not found", "could not find", "no clickable", "failed")):
            time.sleep(2.0)
            self.accessibility.list_clickable_elements()
            res2 = self.accessibility.click_element(target)
            return f"{res2} (verified after rescan)"
        return res

    def _organize_folder(self, folder_hint: str) -> str:
        hint = (folder_hint or "downloads").strip().strip('"').strip("'")
        low = hint.lower()
        home = Path.home()
        if low in ("downloads", "download"):
            target = home / "Downloads"
        elif low == "desktop":
            target = home / "Desktop"
        elif low == "documents":
            target = home / "Documents"
        else:
            target = Path(hint).expanduser()
        if not target.exists() or not target.is_dir():
            return f"Folder not found: {target}"

        buckets = {
            "PDFs": {".pdf"},
            "Documents": {".doc", ".docx", ".txt", ".md", ".rtf", ".xls", ".xlsx", ".csv", ".ppt", ".pptx"},
            "Images": {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".ico"},
            "Videos": {".mp4", ".mkv", ".avi", ".mov", ".webm"},
            "Audio": {".mp3", ".wav", ".flac", ".m4a", ".ogg"},
            "Archives": {".zip", ".rar", ".7z", ".tar", ".gz"},
            "Installers": {".exe", ".msi", ".msix", ".bat"},
            "Code": {".py", ".js", ".ts", ".html", ".css", ".json", ".cpp", ".c", ".java"},
        }
        moved = 0
        summary: Dict[str, int] = {}
        for item in list(target.iterdir()):
            if not item.is_file() or item.name.startswith("."):
                continue
            ext = item.suffix.lower()
            dest_cat = None
            for cat, exts in buckets.items():
                if ext in exts:
                    dest_cat = cat
                    break
            if not dest_cat:
                continue
            dest_dir = target / dest_cat
            dest_dir.mkdir(exist_ok=True)
            dest_file = dest_dir / item.name
            if dest_file.exists():
                stem, suf = item.stem, item.suffix
                dest_file = dest_dir / f"{stem}_{int(time.time())}{suf}"
            try:
                shutil.move(str(item), str(dest_file))
                moved += 1
                summary[dest_cat] = summary.get(dest_cat, 0) + 1
            except Exception as exc:
                logger.debug("Skip moving %s: %s", item.name, exc)
        if moved == 0:
            return f"'{target}' is already organized — no loose files moved."
        detail = ", ".join(f"{k}: {v}" for k, v in sorted(summary.items()))
        return f"Organized {moved} file(s) in {target} ({detail})."
