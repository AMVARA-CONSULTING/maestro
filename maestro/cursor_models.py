"""Cursor-agent model ids for Maestro: default Auto + short whitelist."""

from __future__ import annotations

from dataclasses import dataclass

# Hard default for every cursor-agent invoke that is not a persist-thread work turn.
CURSOR_MODEL_AUTO = "auto"

# Persist-thread allowlist (plus Auto). Expand deliberately.
# Display labels are what Discord slash choices show; values are CLI --model ids.
CURSOR_MODEL_CHOICES: tuple[tuple[str, str], ...] = (
    (CURSOR_MODEL_AUTO, "auto - Auto (default)"),
    ("claude-opus-4-8-high", "claude-opus-4-8-high - Claude Opus 4.8 High"),
    ("claude-opus-5-5-high", "claude-opus-5-5-high - Claude Opus 5.5 High"),
)

CURSOR_MODEL_WHITELIST: frozenset[str] = frozenset(mid for mid, _ in CURSOR_MODEL_CHOICES)


@dataclass(frozen=True)
class ResolvedCursorModel:
    """Result of normalizing an operator-requested cursor-agent model id."""

    model: str
    warning: str | None = None
    """Set when the request was rejected and Maestro fell back to Auto."""


def normalize_cursor_model_id(raw: str | None) -> str:
    """Strip and casefold a model id (empty → '')."""
    if raw is None:
        return ""
    return str(raw).strip()


def resolve_cursor_model(requested: str | None) -> ResolvedCursorModel:
    """Map an optional request to a whitelist id; invalid → Auto + warning.

    Empty / None → Auto with no warning (explicit default path).
    """
    mid = normalize_cursor_model_id(requested)
    if not mid:
        return ResolvedCursorModel(model=CURSOR_MODEL_AUTO, warning=None)
    # Preserve canonical casing from the whitelist entry.
    for allowed in CURSOR_MODEL_WHITELIST:
        if allowed.casefold() == mid.casefold():
            return ResolvedCursorModel(model=allowed, warning=None)
    allowed = ", ".join(sorted(CURSOR_MODEL_WHITELIST))
    return ResolvedCursorModel(
        model=CURSOR_MODEL_AUTO,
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
