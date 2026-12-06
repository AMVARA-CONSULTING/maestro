#!/usr/bin/env python3
"""Guards for catalog bind false positives (home∈/home, host-ops alerts)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from maestro.catalog import alias_name_hit, load_catalog_index  # noqa: E402
from maestro.laya import (  # noqa: E402
    _project_text_match_score,
    candidates_for_text,
    host_ops_project_hint,
    strong_text_project_match,
)


ALERT = """### Replied Discord message
author: Amvara Status Checker
embeds:
embed[1]:
title: Server: amvara3
field Journal (err+ 8h): 14077
field Top sources: 14077 rsyslogd
field Path: /root File: /home/amvara/projects/scripts/test-monitor-alert.sh

### Operator request
Check Journal on amvara3. What happened?
"""


def test_home_alias_ignores_unix_path() -> None:
    blob = "file: /home/amvara/projects/scripts/test-monitor-alert.sh"
    assert not alias_name_hit("home", blob)
    assert alias_name_hit("home", "ssh home and check the tunnel")
    assert alias_name_hit("homemac", "reach homemac please")


def test_alert_does_not_resolve_howtohome() -> None:
    idx = load_catalog_index(ROOT / "catalog", "lu-zero")
    hit = idx.resolve_from_text(ALERT)
    assert hit is None or hit.id != "howtohome"
    howto = idx.get("howtohome")
    assert howto is not None
    assert _project_text_match_score(howto, ALERT.casefold()) == 0


def test_amvara3_journal_prefers_ops() -> None:
    idx = load_catalog_index(ROOT / "catalog", "lu-zero")
    ops = host_ops_project_hint(idx, ALERT)
    assert ops is not None and ops.id == "amvara3-ops"
    cands = candidates_for_text(idx, ALERT)
    strong = strong_text_project_match(cands, ALERT)
    assert strong is not None and strong.id == "amvara3-ops"


def main() -> int:
    test_home_alias_ignores_unix_path()
    print("OK home_alias_ignores_unix_path")
    test_alert_does_not_resolve_howtohome()
    print("OK alert_does_not_resolve_howtohome")
    test_amvara3_journal_prefers_ops()
    print("OK amvara3_journal_prefers_ops")
    print("OK catalog_bind_guards")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
