#!/usr/bin/env python3
"""Unit checks for /thread_end clean mode normalization."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from maestro.bot import (  # noqa: E402
    _THREAD_END_CLEAN_NO,
    _THREAD_END_CLEAN_SUPER,
    _THREAD_END_CLEAN_ULTRA,
    _THREAD_END_CLEAN_YES,
    normalize_thread_end_clean,
)


def main() -> int:
    cases = [
        (None, _THREAD_END_CLEAN_NO),
        (False, _THREAD_END_CLEAN_NO),
        ("no", _THREAD_END_CLEAN_NO),
        ("No", _THREAD_END_CLEAN_NO),
        (True, _THREAD_END_CLEAN_YES),
        ("yes", _THREAD_END_CLEAN_YES),
        ("True", _THREAD_END_CLEAN_YES),
        ("super", _THREAD_END_CLEAN_SUPER),
        ("Super", _THREAD_END_CLEAN_SUPER),
        ("ultra", _THREAD_END_CLEAN_ULTRA),
        ("Ultra", _THREAD_END_CLEAN_ULTRA),
        ("weird", _THREAD_END_CLEAN_NO),
    ]
    failed = 0
    for raw, want in cases:
        got = normalize_thread_end_clean(raw)
        if got != want:
            print(f"FAIL {raw!r} -> {got!r} (want {want!r})")
            failed += 1
        else:
            print(f"ok   {raw!r} -> {got!r}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
