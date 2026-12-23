from __future__ import annotations

"""
Offline Local Document & PDF Knowledge Base for Nova PC v1.0.
Drop any .pdf, .docx, .txt, or .md notes into NovaPC/knowledge/.
Indexes text chunks into SQLite and retrieves top matching passages via fast TF-IDF scoring
with zero heavy vector DB or GPU overhead.
"""

import logging
import math
import re
import sqlite3
import threading
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List

from src.paths import KNOWLEDGE_DB_FILE, KNOWLEDGE_DIR, ensure_portable_dirs

logger = logging.getLogger("NovaPC.Knowledge")

_WORD_RE = re.compile(r"[a-zA-Z0-9\u0900-\u097F]{2,}")
_SUPPORTED_EXTS = {".txt", ".md", ".pdf", ".docx"}


class LocalKnowledgeBase:
    def __init__(self) -> None:
        ensure_portable_dirs()
        self._lock = threading.RLock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(KNOWLEDGE_DB_FILE))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS kb_files (
                        filename TEXT PRIMARY KEY,
                        mtime REAL NOT NULL,
                        chunk_count INTEGER DEFAULT 0
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS kb_chunks (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        filename TEXT NOT NULL,
                        chunk_idx INTEGER NOT NULL,
                        content TEXT NOT NULL
                    )
                    """
                )
                conn.commit()

    @staticmethod
    def _extract_text(path: Path) -> str:
        ext = path.suffix.lower()
        if ext in (".txt", ".md"):
            return path.read_text(encoding="utf-8", errors="replace")
        if ext == ".pdf":
            try:
                from pypdf import PdfReader

                reader = PdfReader(str(path))
                return "\n".join((p.extract_text() or "") for p in reader.pages)
            except Exception as exc:
                logger.warning("PDF parse failed for %s: %s", path.name, exc)
                return ""
        if ext == ".docx":
            try:
                import docx

                d = docx.Document(str(path))
                return "\n".join(p.text for p in d.paragraphs if p.text.strip())
            except Exception as exc:
                logger.warning("DOCX parse failed for %s: %s", path.name, exc)
                return ""
        return ""

    @staticmethod
    def _chunk_text(text: str, chunk_size: int = 700, overlap: int = 100) -> List[str]:
        clean = re.sub(r"\s+", " ", text or "").strip()
        if not clean:
            return []
        chunks: List[str] = []
        i = 0
        n = len(clean)
        while i < n:
            chunks.append(clean[i : i + chunk_size])
            if i + chunk_size >= n:
                break
            i += max(100, chunk_size - overlap)
        return chunks

    def sync_folder(self) -> Dict[str, Any]:
        """Scan NovaPC/knowledge/ and index any new or modified documents."""
        ensure_portable_dirs()
        indexed = 0
        skipped = 0
        removed = 0

        disk_files: Dict[str, Path] = {}
        if KNOWLEDGE_DIR.exists():
            for p in KNOWLEDGE_DIR.iterdir():
                if p.is_file() and p.suffix.lower() in _SUPPORTED_EXTS:
                    disk_files[p.name] = p

        with self._lock:
            with self._connect() as conn:
                existing = {
                    r["filename"]: float(r["mtime"])
                    for r in conn.execute("SELECT filename, mtime FROM kb_files").fetchall()
                }
                for old_name in list(existing.keys()):
                    if old_name not in disk_files:
                        conn.execute("DELETE FROM kb_chunks WHERE filename = ?", (old_name,))
                        conn.execute("DELETE FROM kb_files WHERE filename = ?", (old_name,))
                        removed += 1

                for name, p in disk_files.items():
                    mtime = p.stat().st_mtime
                    if name in existing and abs(existing[name] - mtime) < 0.5:
                        skipped += 1
                        continue
                    text = self._extract_text(p)
                    chunks = self._chunk_text(text)
                    conn.execute("DELETE FROM kb_chunks WHERE filename = ?", (name,))
                    for idx, ch in enumerate(chunks):
                        conn.execute(
                            "INSERT INTO kb_chunks (filename, chunk_idx, content) VALUES (?, ?, ?)",
                            (name, idx, ch),
                        )
                    conn.execute(
                        "INSERT OR REPLACE INTO kb_files (filename, mtime, chunk_count) VALUES (?, ?, ?)",
                        (name, mtime, len(chunks)),
                    )
                    indexed += 1
                conn.commit()
                total_files = conn.execute("SELECT COUNT(*) FROM kb_files").fetchone()[0]
                total_chunks = conn.execute("SELECT COUNT(*) FROM kb_chunks").fetchone()[0]

        return {
            "indexed": indexed,
            "skipped": skipped,
            "removed": removed,
            "total_files": int(total_files),
            "total_chunks": int(total_chunks),
            "folder": str(KNOWLEDGE_DIR),
        }

    def list_documents(self) -> List[Dict[str, Any]]:
        self.sync_folder()
        with self._lock:
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT filename, chunk_count FROM kb_files ORDER BY filename ASC"
                ).fetchall()
        return [{"filename": str(r["filename"]), "chunks": int(r["chunk_count"])} for r in rows]

    def search(self, query: str, top_k: int = 3) -> List[Dict[str, Any]]:
        self.sync_folder()
        q_tokens = [t.lower() for t in _WORD_RE.findall(query or "")]
        if not q_tokens:
            return []
        q_counts = Counter(q_tokens)

        with self._lock:
            with self._connect() as conn:
                rows = conn.execute("SELECT filename, chunk_idx, content FROM kb_chunks").fetchall()

        if not rows:
            return []

        df: Counter = Counter()
        doc_tokens: List[Counter] = []
        for r in rows:
            toks = [t.lower() for t in _WORD_RE.findall(r["content"])]
            c = Counter(toks)
            doc_tokens.append(c)
            for k in c.keys():
                df[k] += 1

        n_docs = len(rows)
        scored: List[Dict[str, Any]] = []
        for idx, r in enumerate(rows):
            c = doc_tokens[idx]
            score = 0.0
            for qt, qf in q_counts.items():
                tf = c.get(qt, 0)
                if tf > 0:
                    idf = math.log(1.0 + n_docs / (1.0 + df.get(qt, 0)))
                    score += (1.0 + math.log(tf)) * idf * qf
            if score > 0:
                scored.append(
                    {
                        "filename": str(r["filename"]),
                        "chunk_idx": int(r["chunk_idx"]),
                        "score": round(score, 3),
                        "content": str(r["content"]),
                    }
                )
        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:top_k]

    def format_context_for_query(self, query: str, top_k: int = 3) -> str:
        hits = self.search(query, top_k=top_k)
        if not hits:
            return ""
        parts = ["[LOCAL KNOWLEDGE BASE EXCERPTS (from NovaPC/knowledge/)]:"]
        for h in hits:
            parts.append(f"--- {h['filename']} (part {h['chunk_idx'] + 1}) ---\n{h['content']}")
        return "\n".join(parts)
