"""Atomic delivery claim. No recipient, subject, body, or credentials are stored."""
from __future__ import annotations

import sqlite3
from pathlib import Path


class DeliveryLedger:
    def __init__(self, path: str):
        self.path = str(Path(path).expanduser())
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path, timeout=10) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS delivery_attempts (
                    workflow_id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)

    def claim(self, workflow_id: str) -> bool:
        with sqlite3.connect(self.path, timeout=10) as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO delivery_attempts (workflow_id, status) VALUES (?, 'claimed')",
                (workflow_id,),
            )
            return cur.rowcount == 1

    def finish(self, workflow_id: str, status: str) -> None:
        with sqlite3.connect(self.path, timeout=10) as conn:
            conn.execute("UPDATE delivery_attempts SET status = ? WHERE workflow_id = ?", (status, workflow_id))
