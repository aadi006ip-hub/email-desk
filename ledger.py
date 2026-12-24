"""Atomic delivery claims; store only workflow IDs, safe outcomes and timestamps."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from schemas import DeliveryResult


class DeliveryLedger:
    def __init__(self, path: str):
        self.path = str(Path(path).expanduser())
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path, timeout=10) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS delivery_attempts (
                    workflow_id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    message TEXT NOT NULL DEFAULT ''
                )
            """)
            # Upgrade an existing v1 database without erasing any claims.
            columns = {row[1] for row in conn.execute("PRAGMA table_info(delivery_attempts)")}
            if "message" not in columns:
                try:
                    conn.execute("ALTER TABLE delivery_attempts ADD COLUMN message TEXT NOT NULL DEFAULT ''")
                except sqlite3.OperationalError:
                    # Multiple sessions can start together. Ignore only if another added the column.
                    if "message" not in {row[1] for row in conn.execute("PRAGMA table_info(delivery_attempts)")}:
                        raise

    def claim(self, workflow_id: str) -> bool:
        with sqlite3.connect(self.path, timeout=10) as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO delivery_attempts (workflow_id, status) VALUES (?, 'claimed')",
                (workflow_id,),
            )
            return cur.rowcount == 1

    def finish(self, workflow_id: str, status: str, message: str = "") -> None:
        with sqlite3.connect(self.path, timeout=10) as conn:
            conn.execute("UPDATE delivery_attempts SET status = ?, message = ? WHERE workflow_id = ?",
                         (status, message, workflow_id))

    def result(self, workflow_id: str) -> DeliveryResult | None:
        """Recover the latest safe outcome if a graph is interrupted after claiming delivery."""
        with sqlite3.connect(self.path, timeout=10) as conn:
            row = conn.execute("SELECT status, message FROM delivery_attempts WHERE workflow_id = ?",
                               (workflow_id,)).fetchone()
        if row is None:
            return None
        status, message = row
        if status == "claimed":
            return DeliveryResult(status="uncertain", message="A delivery attempt was interrupted. Check Gmail Sent before sending again.")
        if status not in {"sent", "simulated", "failed", "uncertain", "duplicate"}:
            return DeliveryResult(status="uncertain", message="Unknown delivery outcome. Check Gmail Sent before retrying.")
        return DeliveryResult(status=status, message=message or "A delivery attempt was recorded. Check Gmail Sent if unsure.")
