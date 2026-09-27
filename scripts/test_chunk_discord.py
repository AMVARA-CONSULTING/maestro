"""Unit checks for fence-aware Discord chunking (no network)."""

from __future__ import annotations

from maestro.sanitize import chunk_discord


def test_short_passthrough() -> None:
    assert chunk_discord("hola") == ["hola"]


def test_empty_becomes_placeholder() -> None:
    assert chunk_discord("   ") == ["(empty)"]


def test_plain_split_under_limit() -> None:
    text = ("word\n" * 500).strip()
    parts = chunk_discord(text, limit=100)
    assert all(len(p) <= 100 for p in parts)
    assert len(parts) > 1
    # Newline-oriented: no part should start mid-word from a prior cut of "word\n"
    joined_lines = "".join(parts).replace("```", "")
    assert "word" in joined_lines


def test_mid_sed_fence_reopens() -> None:
    """Reproduce the GitLab runbook leak: cut inside ```bash sed …```."""
    sed = (
        "sed -i 's|gitlab/gitlab-ce:19.4.0-ce.0|"
        "gitlab/gitlab-ce:19.4.1-ce.0|' docker-compose.yml"
    )
    head = "Plan\n\nComandos:\n```bash\ncd /x\ncp a b\n"
    marker = "gitlab/gitlab-c"
    idx = (head + sed).index(marker) + len(marker)
    pad = "P" * (1900 - idx)
    text = pad + head + sed + "\n```\n\nafter"
    assert text[1900:1910].startswith("e:")

    parts = chunk_discord(text, limit=1900)
    assert len(parts) >= 2
    assert all(len(p) <= 1900 for p in parts)

    # First chunk must end with a closed fence (no bare mid-sed leak).
    assert parts[0].rstrip().endswith("```")
    # Second chunk must reopen bash so the sed remainder stays monospace.
    assert parts[1].startswith("```bash\n")
    assert "e:19.4.0-ce.0|gitlab/gitlab-ce:19.4.1-ce.0|" in parts[1]
    assert parts[1].count("```") >= 2  # reopen + author closer


def test_fence_language_preserved() -> None:
    body = "```python\n" + ("x = 1\n" * 200) + "```"
    parts = chunk_discord(body, limit=80)
    assert len(parts) > 1
    assert parts[0].startswith("```python\n")
    assert parts[0].rstrip().endswith("```")
    assert parts[1].startswith("```python\n")


def test_no_fence_hard_cut_stays_under_limit() -> None:
    text = "a" * 5000
    parts = chunk_discord(text, limit=100)
    assert all(len(p) <= 100 for p in parts)
    assert "".join(parts) == text


def test_limit_2000_discord_cap() -> None:
    text = "```\n" + ("line\n" * 800) + "```"
    parts = chunk_discord(text, limit=2000)
    assert all(len(p) <= 2000 for p in parts)
    assert len(parts) > 1
    assert parts[0].rstrip().endswith("```")
    assert parts[1].startswith("```\n")


if __name__ == "__main__":
    test_short_passthrough()
    test_empty_becomes_placeholder()
    test_plain_split_under_limit()
    test_mid_sed_fence_reopens()
    test_fence_language_preserved()
    test_no_fence_hard_cut_stays_under_limit()
    test_limit_2000_discord_cap()
    print("ok")
