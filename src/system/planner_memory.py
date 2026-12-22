from __future__ import annotations

"""
Day Planner, Proactive Deadline Reminders & Permanent Long-Term Memory Vault for Nova PC v5.0.
Stored locally inside config/chat_history.db (portable across PCs & Pendrives).
"""

import logging
import sqlite3
import threading
import time
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from src.paths import CHAT_DB_FILE, ensure_portable_dirs

logger = logging.getLogger("NovaPC.PlannerMemory")


class PlannerMemoryManager:
    def __init__(self) -> None:
        ensure_portable_dirs()
        self._lock = threading.RLock()
        self._init_tables()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(CHAT_DB_FILE))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_tables(self) -> None:
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS planner_tasks (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        title TEXT NOT NULL,
                        due_time TEXT DEFAULT '',
                        completed INTEGER DEFAULT 0,
                        reminded INTEGER DEFAULT 0,
                        created_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS long_term_memory (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        fact TEXT NOT NULL,
                        category TEXT DEFAULT 'general',
                        created_at TEXT NOT NULL
                    )
                    """
                )
                conn.commit()

    # -------------------- Day Planner --------------------
    def add_task(self, title: str, due_time: str = "") -> Dict[str, Any]:
        clean_title = (title or "").strip()
        clean_due = (due_time or "").strip()
        if not clean_title:
            raise ValueError("Task title cannot be empty.")
        now = datetime.now().isoformat(timespec="seconds")
        with self._lock:
            with self._connect() as conn:
                cur = conn.execute(
                    "INSERT INTO planner_tasks (title, due_time, completed, reminded, created_at) VALUES (?, ?, 0, 0, ?)",
                    (clean_title, clean_due, now),
                )
                conn.commit()
                tid = int(cur.lastrowid)
        return {"id": tid, "title": clean_title, "due_time": clean_due, "completed": False, "created_at": now}

    def list_tasks(self, include_completed: bool = True) -> List[Dict[str, Any]]:
        with self._lock:
            with self._connect() as conn:
                if include_completed:
                    rows = conn.execute(
                        "SELECT id, title, due_time, completed, reminded, created_at FROM planner_tasks ORDER BY completed ASC, id DESC LIMIT 30"
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT id, title, due_time, completed, reminded, created_at FROM planner_tasks WHERE completed = 0 ORDER BY id DESC LIMIT 30"
                    ).fetchall()
        return [
            {
                "id": int(r["id"]),
                "title": str(r["title"]),
                "due_time": str(r["due_time"] or ""),
                "completed": bool(r["completed"]),
                "reminded": bool(r["reminded"]),
                "created_at": str(r["created_at"]),
            }
            for r in rows
        ]

    def toggle_task(self, task_id: int, completed: Optional[bool] = None) -> bool:
        with self._lock:
            with self._connect() as conn:
                row = conn.execute("SELECT completed FROM planner_tasks WHERE id = ?", (int(task_id),)).fetchone()
                if not row:
                    return False
                new_val = (1 if completed else 0) if completed is not None else (0 if row["completed"] else 1)
                conn.execute("UPDATE planner_tasks SET completed = ? WHERE id = ?", (new_val, int(task_id)))
                conn.commit()
                return bool(new_val)

    def delete_task(self, task_id: int) -> bool:
        with self._lock:
            with self._connect() as conn:
                cur = conn.execute("DELETE FROM planner_tasks WHERE id = ?", (int(task_id),))
                conn.commit()
                return cur.rowcount > 0

    def get_due_reminders(self) -> List[Dict[str, Any]]:
        """Return unreminded, incomplete tasks whose due_time matches current HH:MM or 12-hour time."""
        now = datetime.now()
        hhmm_24 = now.strftime("%H:%M")
        hhmm_12 = now.strftime("%I:%M %p").lstrip("0").lower()
        hhmm_12_compact = hhmm_12.replace(" ", "")
        due: List[Dict[str, Any]] = []
        for t in self.list_tasks(include_completed=False):
            if t["reminded"] or not t["due_time"]:
                continue
            dt = t["due_time"].strip().lower()
            if dt == hhmm_24 or dt == hhmm_12 or dt.replace(" ", "") == hhmm_12_compact:
                due.append(t)
        return due

    def mark_reminded(self, task_id: int) -> None:
        with self._lock:
            with self._connect() as conn:
                conn.execute("UPDATE planner_tasks SET reminded = 1 WHERE id = ?", (int(task_id),))
                conn.commit()

    def format_planner_prompt(self) -> str:
        tasks = self.list_tasks(include_completed=False)
        if not tasks:
            return "[TODAY'S PLANNER]: No pending tasks."
        lines = ["[TODAY'S PLANNER (Pending Tasks)]:"]
        for t in tasks[:8]:
            due = f" (Due: {t['due_time']})" if t["due_time"] else ""
            lines.append(f"  - #{t['id']}: {t['title']}{due}")
        return "\n".join(lines)

    # -------------------- Permanent Memory Vault --------------------
    def add_memory(self, fact: str, category: str = "general") -> Dict[str, Any]:
        clean = (fact or "").strip()
        if not clean:
            raise ValueError("Memory fact cannot be empty.")
        now = datetime.now().isoformat(timespec="seconds")
        with self._lock:
            with self._connect() as conn:
                cur = conn.execute(
                    "INSERT INTO long_term_memory (fact, category, created_at) VALUES (?, ?, ?)",
                    (clean, (category or "general").strip(), now),
                )
                conn.commit()
                mid = int(cur.lastrowid)
        return {"id": mid, "fact": clean, "category": category, "created_at": now}

    def list_memories(self, limit: int = 40) -> List[Dict[str, Any]]:
        with self._lock:
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT id, fact, category, created_at FROM long_term_memory ORDER BY id DESC LIMIT ?",
                    (int(limit),),
                ).fetchall()
        return [
            {
                "id": int(r["id"]),
                "fact": str(r["fact"]),
                "category": str(r["category"] or "general"),
                "created_at": str(r["created_at"]),
            }
            for r in rows
        ]

    def delete_memory(self, memory_id: int) -> bool:
        with self._lock:
            with self._connect() as conn:
                cur = conn.execute("DELETE FROM long_term_memory WHERE id = ?", (int(memory_id),))
                conn.commit()
                return cur.rowcount > 0

    def format_memory_prompt(self) -> str:
        mems = self.list_memories(limit=15)
        if not mems:
            return ""
        lines = ["[PERMANENT MEMORY VAULT (Remembered Owner Facts)]:"]
        for m in mems:
            lines.append(f"  - {m['fact']}")
        return "\n".join(lines)


class PlannerReminderWatcher:
    def __init__(
        self,
        manager: PlannerMemoryManager,
        on_due: Callable[[Dict[str, Any]], None],
    ) -> None:
        self.manager = manager
        self.on_due = on_due
        self._running = False
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="PlannerReminders", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False

    def _loop(self) -> None:
        while self._running:
            try:
                for task in self.manager.get_due_reminders():
                    self.manager.mark_reminded(task["id"])
                    self.on_due(task)
            except Exception as exc:
                logger.debug("PlannerReminderWatcher error: %s", exc)
            time.sleep(25.0)
