"""SQLite persistence for local Luma check-ins."""

from __future__ import annotations
import json
import sqlite3
from typing import Any
from pathlib import Path
from dataclasses import dataclass


@dataclass(frozen=True)
class CheckinRecord:
    """Data required to create one local check-in."""

    ticket_fingerprint: str
    event_id: str
    guest_name: str
    guest_email: str
    guest_details: dict[str, Any]
    luma_response: dict[str, Any]
    checked_in_at: str


@dataclass(frozen=True)
class StoredCheckin(CheckinRecord):
    """Persisted check-in with its local identifier."""

    id: int


class CheckinStore:
    """Persist check-ins and enforce ticket idempotency."""

    def __init__(self, path: Path) -> None:
        """Initialize the database at `path`, creating its schema as needed."""
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10.0)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS checkins (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ticket_fingerprint TEXT NOT NULL UNIQUE,
                    event_id TEXT NOT NULL,
                    guest_name TEXT NOT NULL,
                    guest_email TEXT NOT NULL,
                    guest_details_json TEXT NOT NULL,
                    luma_response_json TEXT NOT NULL,
                    checked_in_at TEXT NOT NULL
                )
                """
            )

    @staticmethod
    def _from_row(row: sqlite3.Row) -> StoredCheckin:
        return StoredCheckin(
            id=int(row["id"]),
            ticket_fingerprint=str(row["ticket_fingerprint"]),
            event_id=str(row["event_id"]),
            guest_name=str(row["guest_name"]),
            guest_email=str(row["guest_email"]),
            guest_details=json.loads(str(row["guest_details_json"])),
            luma_response=json.loads(str(row["luma_response_json"])),
            checked_in_at=str(row["checked_in_at"]),
        )

    def insert(self, record: CheckinRecord) -> tuple[StoredCheckin, bool]:
        """Insert once, returning the existing row when the fingerprint repeats."""
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT OR IGNORE INTO checkins (
                    ticket_fingerprint, event_id, guest_name, guest_email,
                    guest_details_json, luma_response_json, checked_in_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.ticket_fingerprint,
                    record.event_id,
                    record.guest_name,
                    record.guest_email,
                    json.dumps(record.guest_details, ensure_ascii=False, sort_keys=True),
                    json.dumps(record.luma_response, ensure_ascii=False, sort_keys=True),
                    record.checked_in_at,
                ),
            )
            created = cursor.rowcount == 1
            row = connection.execute(
                "SELECT * FROM checkins WHERE ticket_fingerprint = ?",
                (record.ticket_fingerprint,),
            ).fetchone()
        if row is None:
            raise RuntimeError("Unable to read check-in after insert")
        return self._from_row(row), created

    def list_checkins(self, limit: int | None = None) -> list[StoredCheckin]:
        """List check-ins oldest-first, optionally selecting only the newest rows."""
        with self._connect() as connection:
            if limit is None:
                rows = connection.execute("SELECT * FROM checkins ORDER BY checked_in_at ASC, id ASC").fetchall()
            else:
                safe_limit = max(int(limit), 0)
                rows = connection.execute(
                    """
                    SELECT * FROM (
                        SELECT * FROM checkins ORDER BY checked_in_at DESC, id DESC LIMIT ?
                    ) ORDER BY checked_in_at ASC, id ASC
                    """,
                    (safe_limit,),
                ).fetchall()
        return [self._from_row(row) for row in rows]
