"""Cursor-agent / agent-local model ids for Maestro: Cursor cloud + Ollama aliases."""

from __future__ import annotations

from dataclasses import dataclass

# Hard default for every cursor-agent invoke that is not a persist-thread work turn.
CURSOR_MODEL_AUTO = "auto"

BACKEND_CURSOR = "cursor"
BACKEND_OLLAMA = "ollama"

# Discord choice value → Ollama --model tag (short values for Discord limits).
OLLAMA_ALIAS_TO_TAG: dict[str, str] = {
    "ollama:gemma4": "gemma4:latest",
    "ollama:qwen": "qwen3.8:latest",
}

# Persist-thread allowlist (plus Auto). Expand deliberately.
# Display labels are what Discord slash choices show; values are choice ids.
# Grok 4.7 has no unsuffixed CLI id; High matches the Opus High convention.
CURSOR_MODEL_CHOICES: tuple[tuple[str, str], ...] = (
    (CURSOR_MODEL_AUTO, "[Cursor] Auto (default)"),
    ("claude-opus-4-8-high", "[Cursor] Opus 4.8 High"),
    ("claude-opus-5-5-high", "[Cursor] Opus 5.5 High"),
    ("grok-4.7-high", "[Cursor] Grok 4.7 High"),
    ("cursor-grok-4.6-high", "[Cursor] Grok 4.6"),
    ("cursor-grok-4.5-high", "[Cursor] Grok 4.5"),
    ("composer-2.5", "[Cursor] Composer 2.5"),
    ("ollama:gemma4", "[Ollama] gemma4"),
    ("ollama:qwen", "[Ollama] qwen"),
)

CURSOR_MODEL_WHITELIST: frozenset[str] = frozenset(mid for mid, _ in CURSOR_MODEL_CHOICES)

CURSOR_MODEL_LABELS: dict[str, str] = {mid: label for mid, label in CURSOR_MODEL_CHOICES}

# Friendly / NL names → canonical choice id (keys are casefold).
CURSOR_MODEL_ALIASES: dict[str, str] = {
    "gemma4": "ollama:gemma4",
    "qwen": "ollama:qwen",
    "grok-4.7": "grok-4.7-high",
    "grok 4.7": "grok-4.7-high",
    "grok-4.6": "cursor-grok-4.6-high",
    "grok 4.6": "cursor-grok-4.6-high",
    "cursor-grok-4.6": "cursor-grok-4.6-high",
    "grok-4.5": "cursor-grok-4.5-high",
    "grok 4.5": "cursor-grok-4.5-high",
    "cursor-grok-4.5": "cursor-grok-4.5-high",
    "composer 2.5": "composer-2.5",
}


@dataclass(frozen=True)
class ResolvedCursorModel:
    """Result of normalizing an operator-requested model choice id."""

    model: str
    """Choice id stored on the session (e.g. ``auto``, ``ollama:gemma4``)."""

    backend: str = BACKEND_CURSOR
    """``cursor`` (cloud CLI) or ``ollama`` (agent-local + OpenAI-compat)."""

    cli_model: str = CURSOR_MODEL_AUTO
    """Value passed to the CLI ``--model`` flag."""

    warning: str | None = None
    """Set when the request was rejected and Maestro fell back to Auto."""

    @property
    def label(self) -> str:
        return CURSOR_MODEL_LABELS.get(self.model, self.model)

    @property
    def is_ollama(self) -> bool:
        return self.backend == BACKEND_OLLAMA


def normalize_cursor_model_id(raw: str | None) -> str:
    """Strip a model id (empty → '')."""
    if raw is None:
        return ""
    return str(raw).strip()


def backend_for_model_id(choice_id: str) -> str:
    mid = normalize_cursor_model_id(choice_id)
    if mid.casefold().startswith("ollama:"):
        return BACKEND_OLLAMA
    return BACKEND_CURSOR


def _resolved_ok(choice_id: str) -> ResolvedCursorModel:
    backend = backend_for_model_id(choice_id)
    if backend == BACKEND_OLLAMA:
        tag = OLLAMA_ALIAS_TO_TAG.get(choice_id)
        if not tag:
            # Defensive: whitelist entry without map → treat as bare id after prefix.
            tag = choice_id.split(":", 1)[-1]
        return ResolvedCursorModel(
            model=choice_id,
            backend=BACKEND_OLLAMA,
            cli_model=tag,
            warning=None,
        )
    return ResolvedCursorModel(
        model=choice_id,
        backend=BACKEND_CURSOR,
        cli_model=choice_id,
        warning=None,
    )


def resolve_cursor_model(requested: str | None) -> ResolvedCursorModel:
    """Map an optional request to a whitelist id; invalid → Auto + warning.

    Empty / None → Auto with no warning (explicit default path).
    """
    mid = normalize_cursor_model_id(requested)
    if not mid:
        return _resolved_ok(CURSOR_MODEL_AUTO)
    key = mid.casefold()
    alias = CURSOR_MODEL_ALIASES.get(key)
    if alias:
        return _resolved_ok(alias)
    for allowed in CURSOR_MODEL_WHITELIST:
        if allowed.casefold() == key:
            return _resolved_ok(allowed)
    allowed = ", ".join(sorted(CURSOR_MODEL_WHITELIST))
    fallback = _resolved_ok(CURSOR_MODEL_AUTO)
    return ResolvedCursorModel(
        model=fallback.model,
        backend=fallback.backend,
        cli_model=fallback.cli_model,
        warning=(
            f"Model `{mid}` is not allowed (whitelist: {allowed}). "
            f"Falling back to `{CURSOR_MODEL_AUTO}`."
        ),
    )


def discord_cursor_model_choices():
    """Build discord.app_commands.Choice list from the whitelist (lazy import)."""
    from discord import app_commands

    return [
        app_commands.Choice(name=label, value=mid)
        for mid, label in CURSOR_MODEL_CHOICES
    ]
