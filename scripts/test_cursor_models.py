#!/usr/bin/env python3
"""Quick unit checks for cursor/ollama model resolution."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from maestro.cursor_models import (  # noqa: E402
    BACKEND_CURSOR,
    BACKEND_OLLAMA,
    CURSOR_MODEL_AUTO,
    resolve_cursor_model,
)


def main() -> int:
    auto = resolve_cursor_model(None)
    assert auto.model == CURSOR_MODEL_AUTO
    assert auto.backend == BACKEND_CURSOR
    assert auto.cli_model == "auto"

    gemma = resolve_cursor_model("ollama:gemma4")
    assert gemma.backend == BACKEND_OLLAMA
    assert gemma.cli_model == "gemma4:latest"
    assert gemma.label.startswith("[Ollama]")

    qwen = resolve_cursor_model("ollama:qwen")
    assert qwen.cli_model == "qwen3.8:latest"

    opus = resolve_cursor_model("claude-opus-4-8-high")
    assert opus.backend == BACKEND_CURSOR
    assert opus.cli_model == "claude-opus-4-8-high"

    bad = resolve_cursor_model("nope")
    assert bad.model == CURSOR_MODEL_AUTO
    assert bad.warning

    print("test_cursor_models: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
