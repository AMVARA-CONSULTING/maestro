#!/usr/bin/env python3
"""Fail if a Typst-produced PDF leaks markup/code into visible text.

Typst content mode ([...]) treats bare function calls as literal text.
A common failure is missing '#' before text(...)/align(...)/grid(...) inside
brackets, often squeezed into a narrow column and overlapping body text.

Usage:
  validate_pdf_text.py path/to/file.pdf
Exit 0 = clean, 1 = leak detected or unreadable.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

LEAK_PATTERNS = [
    (r"text\s*\(\s*fill\s*:", "Typst text(fill:...) leaked"),
    (r"text\s*\(\s*weight\s*:", "Typst text(weight:...) leaked"),
    (r"text\s*\(\s*size\s*:", "Typst text(size:...) leaked"),
    (r"text\s*\(\s*font\s*:", "Typst text(font:...) leaked"),
    (r"#let\s+\w+", "Typst #let leaked"),
    (r"#set\s+\w+", "Typst #set leaked"),
    (r"luipy-black\)", "Typst color token leaked"),
    (r"amvara-\w+\)", "Typst color token leaked"),
    (r"rgb\s*\(\s*\"#", "Typst rgb(...) leaked"),
    (r"columns\s*:\s*\(", "Typst columns:( leaked"),
    (r"align\s*\(\s*top\s*\)\s*\[", "Typst align(top)[ leaked"),
    (r"\[•\]", "Literal [•] from broken bullet markup"),
]

# Discord/PDF extractors sometimes collapse "text(fill:" into fragments
FRAGMENT_HINTS = (
    "text(fill:",
    "text(fill",
    "fill: luipy",
    "fill:black)",
    "black)\n[•]",
    "black)[•]",
)


def extract_text(pdf_path: Path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as e:
        raise SystemExit(
            "pypdf is required for PDF text QA: pip install pypdf"
        ) from e
    reader = PdfReader(str(pdf_path))
    parts = []
    for page in reader.pages:
        parts.append(page.extract_text() or "")
    return "\n".join(parts)


def main() -> int:
    if len(sys.argv) != 2:
        print(f"Usage: {sys.argv[0]} <file.pdf>", file=sys.stderr)
        return 2
    path = Path(sys.argv[1])
    if not path.is_file():
        print(f"Error: not a file: {path}", file=sys.stderr)
        return 1
    text = extract_text(path)
    # Normalize for matching (extractors insert odd newlines)
    flat = re.sub(r"\s+", " ", text)
    spaced = text
    findings: list[str] = []
    for pat, label in LEAK_PATTERNS:
        if re.search(pat, spaced, flags=re.IGNORECASE) or re.search(
            pat, flat, flags=re.IGNORECASE
        ):
            findings.append(label)
    for hint in FRAGMENT_HINTS:
        if hint in spaced or hint in flat:
            findings.append(f"fragment hint: {hint!r}")
    # Deduplicate preserving order
    seen = set()
    uniq = []
    for f in findings:
        if f not in seen:
            seen.add(f)
            uniq.append(f)
    if uniq:
        print(f"FAIL {path}: Typst markup likely leaked into PDF text:", file=sys.stderr)
        for f in uniq:
            print(f"  - {f}", file=sys.stderr)
        # Show a short excerpt around first hit
        for pat, _ in LEAK_PATTERNS:
            m = re.search(pat, spaced, flags=re.IGNORECASE)
            if m:
                a = max(0, m.start() - 40)
                b = min(len(spaced), m.end() + 60)
                print(f"  excerpt: {spaced[a:b]!r}", file=sys.stderr)
                break
        return 1
    print(f"OK {path}: no Typst markup leak patterns in extracted text")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
