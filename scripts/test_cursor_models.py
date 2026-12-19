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

    grok47 = resolve_cursor_model("grok-4.7-high")
    assert grok47.backend == BACKEND_CURSOR
    assert grok47.cli_model == "grok-4.7-high"
    assert grok47.label == "[Cursor] Grok 4.7 High"
    grok47_alias = resolve_cursor_model("grok-4.7")
    assert grok47_alias.model == "grok-4.7-high"

    grok46 = resolve_cursor_model("cursor-grok-4.6-high")
    assert grok46.cli_model == "cursor-grok-4.6-high"
    assert resolve_cursor_model("Grok 4.6").model == "cursor-grok-4.6-high"

    grok45 = resolve_cursor_model("cursor-grok-4.5-high")
    assert grok45.cli_model == "cursor-grok-4.5-high"
    assert resolve_cursor_model("grok-4.5").model == "cursor-grok-4.5-high"

    composer = resolve_cursor_model("composer-2.5")
    assert composer.cli_model == "composer-2.5"
    assert composer.label == "[Cursor] Composer 2.5"

    gemma_alias = resolve_cursor_model("gemma4")
    assert gemma_alias.model == "ollama:gemma4"

    bad = resolve_cursor_model("nope")
    assert bad.model == CURSOR_MODEL_AUTO
    assert bad.warning

    print("test_cursor_models: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
