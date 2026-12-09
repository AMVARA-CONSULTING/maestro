#!/usr/bin/env python3
"""Catalog redmine_project_identifier parse + howtocmdip dip-re."""

from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from maestro.catalog import (  # noqa: E402
    _parse_redmine_project_identifier,
    load_catalog_index,
)


def test_parse() -> None:
    assert _parse_redmine_project_identifier("dip-re") == "dip-re"
    assert _parse_redmine_project_identifier("DIP-RE") == "dip-re"
    assert _parse_redmine_project_identifier("") is None
    assert _parse_redmine_project_identifier("bad id") is None
    print("OK parse")


def test_howtocmdip() -> None:
    idx = load_catalog_index(ROOT / "catalog", "lu-zero")
    p = idx.get("howtocmdip")
    assert p is not None
    assert p.redmine_doc_issue_id == 8421
    assert p.redmine_project_identifier == "dip-re"
    print("OK howtocmdip dip-re")


if __name__ == "__main__":
    test_parse()
    test_howtocmdip()
