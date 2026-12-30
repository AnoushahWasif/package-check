"""Remembers answers for a while. It only saves time: a missing or damaged cache counts as empty."""

import json
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any


class Cache:
    def __init__(self, path: Path | str, now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self._now = now
        self._db: sqlite3.Connection | None = None
        try:
            if path != ":memory:":
                Path(path).parent.mkdir(parents=True, exist_ok=True)
            self._db = sqlite3.connect(path, timeout=2.0)
            with self._db:
                self._db.execute(
                    "CREATE TABLE IF NOT EXISTS answers (key TEXT PRIMARY KEY, value TEXT NOT NULL, at TEXT NOT NULL)"
                )
        except (OSError, sqlite3.Error):
            self.close()

    def close(self) -> None:
        if self._db is not None:
            self._db.close()
            self._db = None

    def get(self, key: str, max_age: Callable[[Any], timedelta]) -> Any:
        """The stored value, or None. `max_age` sees the value, because bad news is kept for less time."""
        if self._db is None:
            return None
        try:
            row = self._db.execute("SELECT value, at FROM answers WHERE key = ?", (key,)).fetchone()
            if row is None:
                return None
            value = json.loads(row[0])
            age = self._now() - datetime.fromisoformat(row[1])
            return value if timedelta(0) <= age <= max_age(value) else None
        except (sqlite3.Error, ValueError, TypeError, KeyError, AttributeError):
            return None

    def put(self, key: str, value: Any) -> None:
        if self._db is None:
            return
        try:
            with self._db:
                self._db.execute(
                    "INSERT OR REPLACE INTO answers VALUES (?, ?, ?)", (key, json.dumps(value), self._now().isoformat())
                )
        except sqlite3.Error:
            return
