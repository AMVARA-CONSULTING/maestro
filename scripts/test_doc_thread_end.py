#!/usr/bin/env python3
"""Unit checks for /doc_and_thread_end job encode + prompt."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from maestro.doc_thread_end import (
    DOC_THREAD_END_PREFIX,
    build_doc_thread_end_prompt,
    encode_doc_thread_end_job,
    parse_doc_thread_end_job,
)


def main() -> int:
    assert parse_doc_thread_end_job("hello") is None
    assert encode_doc_thread_end_job("").startswith(DOC_THREAD_END_PREFIX)
    assert parse_doc_thread_end_job(encode_doc_thread_end_job("")) == ""
    assert parse_doc_thread_end_job(encode_doc_thread_end_job(" fix #8485 ")) == "fix #8485"

    base = build_doc_thread_end_prompt("")
    assert "Before closing this thread" in base
    assert "closed/solved" in base
    assert "Operator note" not in base

    with_note = build_doc_thread_end_prompt("Also close child #8490")
    assert "Before closing this thread" in with_note
    assert "### Operator note" in with_note
    assert "Also close child #8490" in with_note
    print("ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
