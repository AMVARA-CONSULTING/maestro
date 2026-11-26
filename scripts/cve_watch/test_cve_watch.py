#!/usr/bin/env python3
"""Local fixtures for CVE watch Phase A (no live Discord)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from cvelist_v5 import (  # noqa: E402
    CveRecord,
    DeltaItem,
    extract_cvss,
    normalize_cve_id,
    parse_delta_items,
    parse_iso,
)
from notify import format_message  # noqa: E402
from store import Store  # noqa: E402
from watch import RunStats, _eligible_for_notify, process_delta_items  # noqa: E402


class NormalizeTests(unittest.TestCase):
    def test_ok(self) -> None:
        self.assertEqual(normalize_cve_id("cve-2026-12345"), "CVE-2026-12345")

    def test_bad(self) -> None:
        self.assertIsNone(normalize_cve_id("CVE-2026-12"))
        self.assertIsNone(normalize_cve_id("not-a-cve"))


class MessageTests(unittest.TestCase):
    def test_fixed_english_markdown_link(self) -> None:
        self.assertEqual(
            format_message("CVE-2026-1"),
            "New vulnerability detected: "
            "[CVE-2026-1](https://www.cve.org/CVERecord?id=CVE-2026-1)",
        )

    def test_assigner_and_cvss(self) -> None:
        self.assertEqual(
            format_message(
                "CVE-2026-1",
                assigner="PostgreSQL",
                cvss_score="5.9",
                cvss_severity="MEDIUM",
            ),
            "New vulnerability detected: PostgreSQL "
            "[CVE-2026-1](https://www.cve.org/CVERecord?id=CVE-2026-1) "
            "· CVSS 5.9 MEDIUM",
        )


class EligibilityTests(unittest.TestCase):
    def test_published_after_t0(self) -> None:
        t0_ts = parse_iso("2026-11-25T00:00:00Z")
        now_ts = parse_iso("2026-11-25T23:00:00Z")
        assert t0_ts is not None and now_ts is not None
        ok, why = _eligible_for_notify(
            state="PUBLISHED",
            date_published="2026-11-25T12:00:00Z",
            t0_ts=t0_ts,
            now_ts=now_ts,
        )
        self.assertTrue(ok, why)

    def test_rejected(self) -> None:
        ok, why = _eligible_for_notify(
            state="REJECTED",
            date_published="2026-11-25T12:00:00Z",
            t0_ts=1.0,
            now_ts=9e9,
        )
        self.assertFalse(ok)
        self.assertIn("REJECTED", why)


class StoreDedupeTests(unittest.TestCase):
    def test_one_cve_two_sources_one_pending(self) -> None:
        tmp = Path(tempfile.mkdtemp()) / "t.sqlite3"
        store = Store(tmp)
        store.init()
        s1 = store.upsert_cve_observation(
            cve_id="CVE-2026-99999",
            state="PUBLISHED",
            date_published="2026-11-25T12:00:00Z",
            source="cvelistV5",
            source_url="https://example/a.json",
            date_updated="2026-11-25T12:00:00Z",
            payload={"a": 1},
            eligible_for_notify=True,
        )
        s2 = store.upsert_cve_observation(
            cve_id="CVE-2026-99999",
            state="PUBLISHED",
            date_published="2026-11-25T12:00:00Z",
            source="cvelistV5",
            source_url="https://example/b.json",
            date_updated="2026-11-25T13:00:00Z",
            payload={"b": 2},
            eligible_for_notify=True,
        )
        self.assertEqual(s1, "pending")
        self.assertEqual(s2, "pending")
        self.assertEqual(store.list_pending(), ["CVE-2026-99999"])
        with store.connect() as conn:
            n = conn.execute("SELECT COUNT(*) AS n FROM source_records").fetchone()["n"]
        self.assertEqual(int(n), 2)


class ProcessDryRunTests(unittest.TestCase):
    def test_dry_run_does_not_mark_sent(self) -> None:
        tmp = Path(tempfile.mkdtemp()) / "t.sqlite3"
        store = Store(tmp)
        store.init()
        item = DeltaItem(
            cve_id="CVE-2026-42424",
            github_link="https://example/CVE-2026-42424.json",
            cve_org_link=None,
            date_updated="2026-11-25T20:00:00Z",
            bucket="new",
        )
        record = CveRecord(
            cve_id="CVE-2026-42424",
            state="PUBLISHED",
            date_published="2026-11-25T20:00:00Z",
            date_updated="2026-11-25T20:00:00Z",
            source_url=item.github_link,
            payload={"cveMetadata": {"cveId": "CVE-2026-42424", "state": "PUBLISHED"}},
        )
        stats = RunStats(dry_run=True)
        with mock.patch("watch.fetch_cve_record", return_value=record):
            process_delta_items(
                store,
                [item],
                t0="2026-11-25T00:00:00Z",
                dry_run=True,
                repo_root=HERE.parents[2],
                stats=stats,
                send_notifications=True,
            )
        self.assertIn("CVE-2026-42424", stats.would_notify)
        self.assertEqual(store.list_pending(), ["CVE-2026-42424"])


class CvssExtractTests(unittest.TestCase):
    def test_cvss31(self) -> None:
        score, sev = extract_cvss(
            {
                "containers": {
                    "cna": {
                        "metrics": [
                            {
                                "cvssV3_1": {
                                    "baseScore": 5.9,
                                    "baseSeverity": "MEDIUM",
                                }
                            }
                        ]
                    }
                }
            }
        )
        self.assertEqual(score, "5.9")
        self.assertEqual(sev, "MEDIUM")

    def test_missing(self) -> None:
        score, sev = extract_cvss({"containers": {"cna": {}}})
        self.assertIsNone(score)
        self.assertIsNone(sev)


class ParseDeltaTests(unittest.TestCase):
    def test_parse(self) -> None:
        items = parse_delta_items(
            {
                "new": [
                    {
                        "cveId": "CVE-2026-1111",
                        "githubLink": "https://example/x.json",
                        "dateUpdated": "2026-11-25T00:00:00Z",
                    }
                ],
                "updated": [],
                "error": [],
            }
        )
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].cve_id, "CVE-2026-1111")


if __name__ == "__main__":
    unittest.main()
