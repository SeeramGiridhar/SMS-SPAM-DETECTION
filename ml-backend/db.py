"""Thread-safe SQLite database layer for SMS Guard multi-device storage & feedback training.

Uses stdlib sqlite3 (zero extra dependencies). Set DB_PATH env var to point to a persistent
disk (e.g. /data/sms_guard.db on Render Persistent Disk).
"""

from __future__ import annotations

import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_DB_PATH = Path(os.environ.get("DB_PATH", str(Path(__file__).parent / "sms_guard.db")))
_DB_LOCK = threading.Lock()


@contextmanager
def _connect(db_path: Path | None = None):
    target = Path(db_path) if db_path else DEFAULT_DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=10.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        yield conn
    finally:
        conn.close()


def init_db(db_path: Path | None = None) -> None:
    with _DB_LOCK:
        with _connect(db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sms_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    sender TEXT NOT NULL,
                    text TEXT NOT NULL,
                    label TEXT NOT NULL,
                    category TEXT NOT NULL,
                    tx_type TEXT NOT NULL DEFAULT 'none',
                    amount REAL NOT NULL DEFAULT 0.0,
                    reason TEXT NOT NULL DEFAULT '',
                    spam_prob REAL NOT NULL DEFAULT 0.0,
                    confidence REAL NOT NULL DEFAULT 0.0,
                    feedback_label TEXT
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_sms_created_at ON sms_events(created_at DESC)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_sms_cat_device ON sms_events(category, device_id)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_sms_device ON sms_events(device_id)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_sms_feedback ON sms_events(feedback_label)")
            conn.commit()


def insert_event(
    device_id: str,
    sender: str,
    text: str,
    label: str,
    category: str,
    tx_type: str,
    amount: float,
    reason: str,
    spam_prob: float,
    confidence: float,
    db_path: Path | None = None,
) -> int:
    ts = datetime.now(timezone.utc).isoformat()
    with _DB_LOCK:
        with _connect(db_path) as conn:
            cur = conn.execute(
                """
                INSERT INTO sms_events (
                    created_at, device_id, sender, text, label,
                    category, tx_type, amount, reason, spam_prob, confidence
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (ts, device_id, sender, text, label, category, tx_type, float(amount), reason, float(spam_prob), float(confidence)),
            )
            conn.commit()
            return int(cur.lastrowid)


def set_feedback_by_id(event_id: int, feedback_label: str, db_path: Path | None = None) -> bool:
    with _DB_LOCK:
        with _connect(db_path) as conn:
            cur = conn.execute(
                "UPDATE sms_events SET feedback_label = ? WHERE id = ?",
                (feedback_label, event_id),
            )
            conn.commit()
            return cur.rowcount > 0


def upsert_feedback(
    device_id: str,
    sender: str,
    masked_text: str,
    feedback_label: str,
    db_path: Path | None = None,
) -> int:
    """Update the newest matching SMS from this device, or insert a new verified feedback row."""
    with _DB_LOCK:
        with _connect(db_path) as conn:
            row = conn.execute(
                """
                SELECT id FROM sms_events
                WHERE device_id = ? AND sender = ? AND text = ?
                ORDER BY id DESC LIMIT 1
                """,
                (device_id, sender, masked_text),
            ).fetchone()
            if row:
                event_id = int(row["id"])
                conn.execute(
                    "UPDATE sms_events SET feedback_label = ? WHERE id = ?",
                    (feedback_label, event_id),
                )
                conn.commit()
                return event_id

            ts = datetime.now(timezone.utc).isoformat()
            lbl = "spam" if feedback_label == "spam" else "safe"
            cur = conn.execute(
                """
                INSERT INTO sms_events (
                    created_at, device_id, sender, text, label,
                    category, tx_type, amount, reason, spam_prob, confidence, feedback_label
                ) VALUES (?, ?, ?, ?, ?, ?, 'none', 0.0, 'User feedback', ?, 1.0, ?)
                """,
                (ts, device_id, sender, masked_text, lbl, feedback_label, 1.0 if lbl == "spam" else 0.0, feedback_label),
            )
            conn.commit()
            return int(cur.lastrowid)


def get_summary_stats(db_path: Path | None = None) -> dict[str, object]:
    with _DB_LOCK:
        with _connect(db_path) as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(id) AS total_sms,
                    COUNT(DISTINCT device_id) AS unique_devices,
                    SUM(CASE WHEN category = 'transaction' THEN 1 ELSE 0 END) AS tx_count,
                    SUM(CASE WHEN category = 'spam' THEN 1 ELSE 0 END) AS spam_count,
                    SUM(CASE WHEN feedback_label IS NOT NULL THEN 1 ELSE 0 END) AS feedback_count
                FROM sms_events
                """
            ).fetchone()
            devices = [
                r["device_id"]
                for r in conn.execute("SELECT DISTINCT device_id FROM sms_events ORDER BY device_id ASC LIMIT 100").fetchall()
            ]
    total = int(row["total_sms"] or 0)
    tx = int(row["tx_count"] or 0)
    spam = int(row["spam_count"] or 0)
    return {
        "total_sms": total,
        "unique_devices": int(row["unique_devices"] or 0),
        "tx_count": tx,
        "spam_count": spam,
        "general_count": max(0, total - tx - spam),
        "feedback_count": int(row["feedback_count"] or 0),
        "devices": devices,
    }


def list_recent_events(limit: int = 100, db_path: Path | None = None) -> list[dict[str, object]]:
    with _DB_LOCK:
        with _connect(db_path) as conn:
            rows = conn.execute(
                """
                SELECT id, created_at, device_id, sender, text, label,
                       category, tx_type, amount, reason, spam_prob, confidence, feedback_label
                FROM sms_events
                ORDER BY id DESC
                LIMIT ?
                """,
                (max(1, min(limit, 500)),),
            ).fetchall()
    return [dict(r) for r in rows]


def get_labeled_training_rows(db_path: Path | None = None) -> list[tuple[str, str]]:
    """Return deduplicated human-confirmed training rows (safe against self-training collapse)."""
    with _DB_LOCK:
        with _connect(db_path) as conn:
            rows = conn.execute(
                """
                SELECT DISTINCT text, feedback_label
                FROM sms_events
                WHERE feedback_label IN ('spam', 'transaction', 'general')
                  AND LENGTH(TRIM(text)) > 0
                """
            ).fetchall()
    return [(str(r["text"]).strip(), str(r["feedback_label"])) for r in rows]


def get_all_for_csv(db_path: Path | None = None) -> list[dict[str, object]]:
    with _DB_LOCK:
        with _connect(db_path) as conn:
            rows = conn.execute(
                """
                SELECT id, created_at, device_id, sender, text, label,
                       category, tx_type, amount, reason, spam_prob, confidence, feedback_label
                FROM sms_events
                ORDER BY id ASC
                """
            ).fetchall()
    return [dict(r) for r in rows]
