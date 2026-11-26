"""SQLite persistence for CVE watch Phase A."""

from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator


SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cves (
  cve_id TEXT PRIMARY KEY,
  first_seen_at TEXT NOT NULL,
  state TEXT NOT NULL,
  date_published TEXT,
  notify_status TEXT NOT NULL,
  notify_message_id TEXT,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS source_records (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  cve_id TEXT NOT NULL,
  source TEXT NOT NULL,
  source_url TEXT,
  date_updated TEXT,
  payload_json TEXT NOT NULL,
  seen_at TEXT NOT NULL,
  UNIQUE(cve_id, source, source_url),
  FOREIGN KEY (cve_id) REFERENCES cves(cve_id)
);

CREATE TABLE IF NOT EXISTS source_state (
  source TEXT PRIMARY KEY,
  checkpoint_json TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
"""


def _utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


@dataclass
class Store:
    path: Path

    def connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.path), timeout=60)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        return conn

    def init(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA)
            conn.commit()

    def get_meta(self, key: str) -> str | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT value FROM meta WHERE key = ?", (key,)
            ).fetchone()
            return None if row is None else str(row["value"])

    def set_meta(self, key: str, value: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO meta(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
            conn.commit()

    def get_source_state(self, source: str) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT checkpoint_json FROM source_state WHERE source = ?",
                (source,),
            ).fetchone()
            if row is None:
                return {}
            return json.loads(str(row["checkpoint_json"]))

    def set_source_state(self, source: str, checkpoint: dict[str, Any]) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO source_state(source, checkpoint_json, updated_at) "
                "VALUES(?, ?, ?) "
                "ON CONFLICT(source) DO UPDATE SET "
                "checkpoint_json = excluded.checkpoint_json, "
                "updated_at = excluded.updated_at",
                (source, json.dumps(checkpoint, sort_keys=True), _utc_now()),
            )
            conn.commit()

    def upsert_cve_observation(
        self,
        *,
        cve_id: str,
        state: str,
        date_published: str | None,
        source: str,
        source_url: str | None,
        date_updated: str | None,
        payload: dict[str, Any],
        eligible_for_notify: bool,
    ) -> str:
        """Insert/update CVE + source record.

        Returns notify_status after the write:
        - pending: first eligible sighting, not yet sent
        - sent / uncertain / suppressed / stored: unchanged prior status
        """
        now = _utc_now()
        payload_json = json.dumps(payload, sort_keys=True)
        with self.connect() as conn:
            existing = conn.execute(
                "SELECT notify_status, state FROM cves WHERE cve_id = ?",
                (cve_id,),
            ).fetchone()
            if existing is None:
                if state == "REJECTED" or not eligible_for_notify:
                    notify_status = "suppressed"
                else:
                    notify_status = "pending"
                conn.execute(
                    "INSERT INTO cves("
                    "cve_id, first_seen_at, state, date_published, "
                    "notify_status, notify_message_id, updated_at"
                    ") VALUES(?, ?, ?, ?, ?, NULL, ?)",
                    (
                        cve_id,
                        now,
                        state,
                        date_published,
                        notify_status,
                        now,
                    ),
                )
            else:
                notify_status = str(existing["notify_status"])
                if state == "REJECTED" and notify_status == "pending":
                    notify_status = "suppressed"
                conn.execute(
                    "UPDATE cves SET state = ?, date_published = COALESCE(?, date_published), "
                    "notify_status = ?, updated_at = ? WHERE cve_id = ?",
                    (state, date_published, notify_status, now, cve_id),
                )

            conn.execute(
                "INSERT INTO source_records("
                "cve_id, source, source_url, date_updated, payload_json, seen_at"
                ") VALUES(?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(cve_id, source, source_url) DO UPDATE SET "
                "date_updated = excluded.date_updated, "
                "payload_json = excluded.payload_json, "
                "seen_at = excluded.seen_at",
                (
                    cve_id,
                    source,
                    source_url or "",
                    date_updated,
                    payload_json,
                    now,
                ),
            )
            conn.commit()
            return notify_status

    def list_pending(self) -> list[str]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT cve_id FROM cves WHERE notify_status = 'pending' "
                "ORDER BY cve_id"
            ).fetchall()
            return [str(r["cve_id"]) for r in rows]

    def payload_for(self, cve_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM source_records WHERE cve_id = ? "
                "ORDER BY id DESC LIMIT 1",
                (cve_id,),
            ).fetchone()
        if row is None:
            return None
        try:
            payload = json.loads(str(row["payload_json"]))
        except (TypeError, ValueError):
            return None
        return payload if isinstance(payload, dict) else None

    def assigner_for(self, cve_id: str) -> str | None:
        """Best-effort assignerShortName from a stored source payload."""
        payload = self.payload_for(cve_id)
        if not payload:
            return None
        meta = payload.get("cveMetadata")
        if not isinstance(meta, dict):
            return None
        name = str(meta.get("assignerShortName") or "").strip()
        return name or None

    def mark_notify(
        self, cve_id: str, status: str, message_id: str | None = None
    ) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE cves SET notify_status = ?, notify_message_id = ?, "
                "updated_at = ? WHERE cve_id = ?",
                (status, message_id, _utc_now(), cve_id),
            )
            conn.commit()

    def counts(self) -> dict[str, int]:
        with self.connect() as conn:
            total = conn.execute("SELECT COUNT(*) AS n FROM cves").fetchone()["n"]
            by = {
                str(r["notify_status"]): int(r["n"])
                for r in conn.execute(
                    "SELECT notify_status, COUNT(*) AS n FROM cves "
                    "GROUP BY notify_status"
                )
            }
            return {"cves": int(total), **{f"notify_{k}": v for k, v in by.items()}}


@contextmanager
def process_lock(lock_path: Path) -> Iterator[bool]:
    """Non-blocking exclusive flock. Yields True if acquired."""
    import fcntl
    import os

    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        yield False
        return
    try:
        os.ftruncate(fd, 0)
        os.write(fd, f"{os.getpid()}\n".encode())
        yield True
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
