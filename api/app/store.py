"""SQLite persistence for inspections and the human-review queue.

Separate from LangGraph checkpoints on purpose: checkpoints record how the
agent reached a verdict; this store is the operational record reviewers
act on (approve/reject with reviewer + note). Single-writer SQLite is a
deliberate scope choice for a single-replica deployment — see README.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS inspections (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    status TEXT NOT NULL,
    label TEXT NOT NULL,
    confidence REAL NOT NULL,
    severity TEXT NOT NULL,
    route TEXT NOT NULL,
    line_id TEXT NOT NULL DEFAULT '',
    part_id TEXT NOT NULL DEFAULT '',
    payload_json TEXT NOT NULL,
    reviewer TEXT,
    review_note TEXT,
    reviewed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_inspections_status ON inspections(status);
"""


class ReviewStore:
    def __init__(self, db_path: Path) -> None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    def save(self, payload: dict) -> dict:
        record = {
            **payload,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "reviewer": None,
            "review_note": None,
            "reviewed_at": None,
        }
        with self._lock:
            self._conn.execute(
                "INSERT INTO inspections (id, created_at, status, label, confidence,"
                " severity, route, line_id, part_id, payload_json)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    record["inspection_id"],
                    record["created_at"],
                    record["status"],
                    record["label"],
                    record["confidence"],
                    record["severity"]["severity"],
                    record["route"],
                    record.get("line_id", ""),
                    record.get("part_id", ""),
                    json.dumps(record),
                ),
            )
            self._conn.commit()
        return record

    def _row_to_record(self, row: sqlite3.Row) -> dict:
        record = json.loads(row["payload_json"])
        record.update(
            status=row["status"],
            reviewer=row["reviewer"],
            review_note=row["review_note"],
            reviewed_at=row["reviewed_at"],
        )
        return record

    def get(self, inspection_id: str) -> dict | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM inspections WHERE id = ?", (inspection_id,)
            ).fetchone()
        return self._row_to_record(row) if row else None

    def list_by_status(self, status: str | None = None, limit: int = 100) -> list[dict]:
        query = "SELECT * FROM inspections"
        params: tuple = ()
        if status:
            query += " WHERE status = ?"
            params = (status,)
        query += " ORDER BY created_at DESC LIMIT ?"
        with self._lock:
            rows = self._conn.execute(query, (*params, limit)).fetchall()
        return [self._row_to_record(row) for row in rows]

    def pending_count(self) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS n FROM inspections WHERE status = 'pending_review'"
            ).fetchone()
        return int(row["n"])

    def review(
        self, inspection_id: str, decision: str, reviewer: str, note: str
    ) -> dict | None:
        """Approve/reject a pending item. Returns None if not pending/found
        distinction is left to the caller via get()."""
        status = "approved" if decision == "approve" else "rejected"
        with self._lock:
            cursor = self._conn.execute(
                "UPDATE inspections SET status = ?, reviewer = ?, review_note = ?,"
                " reviewed_at = ? WHERE id = ? AND status = 'pending_review'",
                (
                    status,
                    reviewer,
                    note,
                    datetime.now(timezone.utc).isoformat(),
                    inspection_id,
                ),
            )
            self._conn.commit()
            changed = cursor.rowcount
        return self.get(inspection_id) if changed else None
