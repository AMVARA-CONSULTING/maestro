#!/usr/bin/env python3
"""Unit checks for ASK MODE detection and chat store mode reset."""

from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from maestro.cursor_agent import (  # noqa: E402
    resolve_cli_execution_mode,
    set_cursor_chat_store_mode,
    wants_ask_mode,
)


def _write_store(db: Path, mode: str) -> None:
    db.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db))
    con.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
    meta = {
        "agentId": db.parent.name,
        "mode": mode,
        "name": "Test",
    }
    con.execute(
        "INSERT INTO meta (key, value) VALUES (?, ?)",
        ("0", json.dumps(meta, separators=(",", ":")).encode().hex()),
    )
    con.commit()
    con.close()


def _read_mode(db: Path) -> str:
    con = sqlite3.connect(str(db))
    raw = bytes.fromhex(con.execute("SELECT value FROM meta").fetchone()[0])
    con.close()
    return json.loads(raw.decode())["mode"]


def main() -> int:
    assert wants_ask_mode("ASK MODE please")
    assert wants_ask_mode("ask mode: what would you do?")
    assert wants_ask_mode("prefix ASK MODE suffix")
    assert not wants_ask_mode("please execute the plan")
    assert not wants_ask_mode("")

    assert resolve_cli_execution_mode("ASK MODE x") == "ask"
    assert resolve_cli_execution_mode("do it", cli_mode="ask") == "ask"
    assert resolve_cli_execution_mode("ASK MODE x", cli_mode="agent") == "agent"
    assert resolve_cli_execution_mode("normal task") == "agent"

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        chat = "11111111-2222-3333-4444-555555555555"
        db = root / "deadbeef" / chat / "store.db"
        _write_store(db, "search")
        import maestro.cursor_agent as ca

        old = ca.cursor_chats_root
        ca.cursor_chats_root = lambda: root  # type: ignore[assignment]
        try:
            n = set_cursor_chat_store_mode(chat, "default")
            assert n == 1
            assert _read_mode(db) == "default"
            n2 = set_cursor_chat_store_mode(chat, "search")
            assert n2 == 1
            assert _read_mode(db) == "search"
        finally:
            ca.cursor_chats_root = old

    print("test_cursor_ask_mode: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
