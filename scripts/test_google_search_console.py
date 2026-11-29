#!/usr/bin/env python3
"""Unit checks for google_search_console helpers (no live GSC calls)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import google_search_console as gsc  # noqa: E402


def main() -> int:
    assert gsc.is_protected_site("sc-domain:serralleriasolidaria.cat")
    assert not gsc.is_protected_site("sc-domain:ldeluipy.es")
    try:
        gsc.assert_mutable("sc-domain:serralleriasolidaria.cat")
        raise AssertionError("expected refuse")
    except SystemExit:
        pass

    assert gsc._is_transient(429, "rate limit")
    hint = gsc._permission_hint(403, "insufficient permissions")
    assert hint and "Search Console" in hint

    parser = gsc.build_parser()
    args = parser.parse_args(
        ["analytics", "--site", "sc-domain:ldeluipy.es", "--limit", "5"]
    )
    assert args.site == "sc-domain:ldeluipy.es"
    assert args.limit == 5

    audit_args = parser.parse_args(
        [
            "audit",
            "--site",
            "sc-domain:ldeluipy.es",
            "--max-urls",
            "40",
            "--inspect-limit",
            "0",
        ]
    )
    assert audit_args.max_urls == 40
    assert audit_args.inspect_limit == 0

    assert gsc._extract_sitemap_locs(
        "<urlset><url><loc>https://ldeluipy.es/</loc></url></urlset>"
    ) == ["https://ldeluipy.es/"]

    signals = gsc._parse_html_signals(
        '<html><head><link rel="canonical" href="https://ldeluipy.es/a">'
        '<meta name="robots" content="noindex,follow"></head></html>'
    )
    assert signals["noindex_meta"] is True
    assert signals["canonical"] == "https://ldeluipy.es/a"

    action, reason = gsc._audit_classify(
        {
            "url": "https://ldeluipy.es/?lang=es",
            "final": "https://ldeluipy.es/?lang=es",
            "canonical": "https://ldeluipy.es/",
            "noindex_meta": False,
            "noindex_header": False,
        }
    )
    assert action == "IGNORE" and reason == "alternate_with_canonical"

    action2, reason2 = gsc._audit_classify(
        {
            "url": "https://ldeluipy.es/mapa",
            "final": "https://ldeluipy.es/mapa",
            "canonical": "",
            "noindex_meta": False,
            "noindex_header": False,
        }
    )
    assert action2 == "FIX" and reason2 == "missing_canonical"

    print("OK google_search_console unit")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
