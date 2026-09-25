from __future__ import annotations

import re

_DISCORD_TOKEN_RE = re.compile(
    r"\bMT[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{10,}\b"
)
_KV_SECRET_RE = re.compile(
    r"(?im)(^|[;\s])("
    r"(?:api[_-]?key|client[_-]?secret|secret|token|password|passwd|"
    r"authorization|bearer|passphrase)"
    r"\s*[:=]\s*)(\S+)"
)
_BEARER_RE = re.compile(r"(?i)(Bearer\s+)([A-Za-z0-9._\-+/=]{20,})")
_ENV_ASSIGN_RE = re.compile(
    r"(?im)^(\s*(?:"
    r"DISCORD_TOKEN|DISCORD_BOT_TOKEN|DISCORD_PUBLIC_KEY|"
    r"OPENAI_API_KEY|REDMINE_API_KEY|LLM_API_KEY|"
    r"GH_TOKEN|GITHUB_TOKEN|AWS_SECRET_ACCESS_KEY|"
    r"MAESTRO_[A-Z_]*TOKEN|TOR_[A-Z_]*TOKEN|"
    r"[A-Z][A-Z0-9_]*(?:_TOKEN|_SECRET|_PASSWORD|_PASS|_API_KEY|_PRIVATE_KEY)"
    r")\s*=\s*)(.+)$"
)
_SSH_PRIVATE_KEY_RE = re.compile(
    r"-----BEGIN (?:OPENSSH|RSA|EC|DSA|ENCRYPTED) PRIVATE KEY-----[\s\S]*?"
    r"-----END (?:OPENSSH|RSA|EC|DSA|ENCRYPTED) PRIVATE KEY-----"
)
_REDACT = "[REDACTED]"
_SEP_CELL = re.compile(r"^:?-{3,}:?$")
_FENCE_CLOSE = re.compile(r"^`{3,}$")
# Short cells stay in a monospace block. Long cells become a list (mobile).
_CODE_MAX_CELL = 28
_CODE_MAX_WIDTH = 56


def _redact_known_literals(text: str, literals: list[str]) -> str:
    out = text
    for val in literals:
        v = val.strip()
        if len(v) >= 8:
            out = out.replace(v, _REDACT)
    return out


def _split_pipe_row(line: str) -> list[str] | None:
    s = line.strip()
    if len(s) < 5 or not s.startswith("|") or not s.endswith("|"):
        return None
    cells = [c.strip() for c in s[1:-1].split("|")]
    if len(cells) < 2:
        return None
    return cells


def _is_separator(cells: list[str]) -> bool:
    return bool(cells) and all(_SEP_CELL.fullmatch(c) for c in cells)


def _strip_emphasis(cell: str) -> str:
    return cell.replace("**", "").replace("__", "").strip()


def _bold_key(cell: str) -> str:
    text = cell.strip()
    if not text:
        return "**n/a**"
    if text.startswith("**") and text.endswith("**") and len(text) >= 4:
        return text
    return f"**{text}**"


def _as_bullets(body: list[list[str]]) -> str:
    lines: list[str] = []
    for row in body:
        key = _bold_key(row[0] if row else "")
        val = row[1].strip() if len(row) > 1 else ""
        lines.append(f"- {key} → {val}")
    return "\n".join(lines)


def _as_blocks(header: list[str], body: list[list[str]]) -> str:
    blocks: list[str] = []
    width = max(len(header), max((len(r) for r in body), default=0))
    for row in body:
        bits = [_bold_key(row[0] if row else "")]
        for i in range(1, width):
            label = header[i].strip() if i < len(header) and header[i].strip() else f"col {i + 1}"
            val = row[i].strip() if i < len(row) else ""
            bits.append(f"{_strip_emphasis(label)}: {val}")
        blocks.append("\n".join(bits))
    return "\n\n".join(blocks)


def _as_code(header: list[str], body: list[list[str]]) -> str:
    rows = [[_strip_emphasis(c) for c in header]]
    rows.extend([_strip_emphasis(c) for c in r] for r in body)
    ncols = max(len(r) for r in rows)
    rows = [r + [""] * (ncols - len(r)) for r in rows]
    widths = [max(len(r[i]) for r in rows) for i in range(ncols)]
    lines = [
        "  ".join(r[i].ljust(widths[i]) for i in range(ncols)).rstrip()
        for r in rows
    ]
    return "```\n" + "\n".join(lines) + "\n```"


def _render_table(header: list[str], body: list[list[str]]) -> str:
    ncols = max(len(header), max(len(r) for r in body))
    header = header + [""] * (ncols - len(header))
    body = [r + [""] * (ncols - len(r)) for r in body]
    longest = max(len(_strip_emphasis(c)) for c in header + [c for r in body for c in r])
    if ncols >= 5 or (ncols > 2 and longest > _CODE_MAX_CELL):
        return _as_blocks(header, body)
    plain = [[_strip_emphasis(c) for c in header]]
    plain.extend([_strip_emphasis(c) for c in r] for r in body)
    widths = [max(len(r[i]) for r in plain) for i in range(ncols)]
    width = sum(widths) + 2 * (ncols - 1)
    if ncols == 2 and (longest > _CODE_MAX_CELL or width > _CODE_MAX_WIDTH):
        return _as_bullets(body)
    if width > _CODE_MAX_WIDTH:
        return _as_blocks(header, body)
    return _as_code(header, body)


def _rewrite_unfenced(text: str) -> str:
    lines = text.splitlines()
    out: list[str] = []
    i = 0
    n = len(lines)
    while i < n:
        row = _split_pipe_row(lines[i])
        nxt = _split_pipe_row(lines[i + 1]) if i + 1 < n else None
        if row is not None and nxt is not None and _is_separator(nxt):
            body: list[list[str]] = []
            j = i + 2
            while j < n:
                body_row = _split_pipe_row(lines[j])
                if body_row is None or _is_separator(body_row):
                    break
                body.append(body_row)
                j += 1
            if body:
                out.append(_render_table(row, body))
                i = j
                continue
        out.append(lines[i])
        i += 1
    return "\n".join(out)


def rewrite_discord_tables(text: str) -> str:
    """Turn GitHub pipe tables outside code fences into Discord-safe text.

    Fenced blocks stay as written (that is the aligned form Discord can show).
    """
    if not text or "|" not in text:
        return text
    lines = text.splitlines()
    parts: list[str] = []
    buf: list[str] = []
    in_fence = False
    for line in lines:
        stripped = line.lstrip()
        if not in_fence and stripped.startswith("```"):
            if buf:
                parts.append(_rewrite_unfenced("\n".join(buf)))
                buf = []
            in_fence = True
            buf.append(line)
            continue
        if in_fence:
            buf.append(line)
            if _FENCE_CLOSE.fullmatch(stripped):
                parts.append("\n".join(buf))
                buf = []
                in_fence = False
            continue
        buf.append(line)
    if buf:
        chunk = "\n".join(buf)
        parts.append(chunk if in_fence else _rewrite_unfenced(chunk))
    return "\n".join(parts)


def sanitize_for_discord(
    text: str,
    *,
    secret_literals: list[str] | None = None,
    rewrite_tables: bool = True,
) -> str:
    if not text:
        return text
    out = _redact_known_literals(text, list(secret_literals or []))
    out = _DISCORD_TOKEN_RE.sub(_REDACT, out)
    out = _KV_SECRET_RE.sub(rf"\1\2{_REDACT}", out)
    out = _BEARER_RE.sub(rf"\1{_REDACT}", out)
    out = _ENV_ASSIGN_RE.sub(rf"\1{_REDACT}", out)
    out = _SSH_PRIVATE_KEY_RE.sub(_REDACT, out)
    if rewrite_tables:
        out = rewrite_discord_tables(out)
    return out


def chunk_discord(text: str, limit: int = 1900) -> list[str]:
    text = text.strip() or "(empty)"
    if len(text) <= limit:
        return [text]
    parts: list[str] = []
    while text:
        parts.append(text[:limit])
        text = text[limit:]
    return parts
