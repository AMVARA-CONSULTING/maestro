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


def _fence_info(line: str) -> str | None:
    """Return fence language (possibly "") if *line* is a fence marker, else None."""
    stripped = line.lstrip().rstrip("\r\n")
    if not stripped.startswith("```"):
        return None
    return stripped[3:].strip()


def chunk_discord(text: str, limit: int = 1900) -> list[str]:
    """Split text for Discord without breaking Markdown code fences mid-block.

    Prefer newline boundaries. If a cut falls inside a fence, close the fence in
    the current chunk and reopen it (same language tag) in the next chunk so
    Discord does not leak code as plain text.
    """
    text = text.strip() or "(empty)"
    if limit < 32:
        raise ValueError("chunk_discord limit must be >= 32")
    if len(text) <= limit:
        return [text]

    parts: list[str] = []
    buf: list[str] = []
    length = 0
    in_fence = False
    fence_lang = ""
    need_reopen: str | None = None

    def _flush(*, close_fence: bool) -> None:
        nonlocal buf, length, in_fence, need_reopen
        if not buf:
            return
        body = "".join(buf)
        if close_fence and in_fence:
            if not body.endswith("\n"):
                body += "\n"
            body += "```"
            need_reopen = fence_lang
            in_fence = False
        if len(body) > limit:
            body = body[:limit]
        parts.append(body)
        buf = []
        length = 0

    def _ensure_reopen() -> None:
        nonlocal buf, length, in_fence, need_reopen
        if need_reopen is None:
            return
        opener = f"```{need_reopen}\n"
        buf.append(opener)
        length += len(opener)
        in_fence = True
        need_reopen = None

    def _reserve_after(line_info: str | None) -> int:
        """Bytes to reserve so a mid-fence chunk can still append a closer."""
        if line_info is not None:
            # Toggle: open → will be in fence; close → will be outside.
            will_in = not in_fence
        else:
            will_in = in_fence
        # Worst case closer is "\\n```" (4 chars).
        return 4 if will_in else 0

    def _apply_fence(line_info: str | None) -> None:
        nonlocal in_fence, fence_lang
        if line_info is None:
            return
        if in_fence:
            in_fence = False
            fence_lang = ""
        else:
            in_fence = True
            fence_lang = line_info

    for raw_line in text.splitlines(keepends=True):
        line = raw_line
        line_info = _fence_info(line)
        while line:
            _ensure_reopen()
            reserve = _reserve_after(line_info)
            room = limit - length - reserve
            if room < 1 and buf:
                _flush(close_fence=True)
                continue
            if room < 1:
                # Pathological: opener alone filled the chunk.
                _flush(close_fence=True)
                _ensure_reopen()
                reserve = _reserve_after(line_info)
                room = max(1, limit - length - reserve)

            if length + len(line) + reserve <= limit:
                buf.append(line)
                length += len(line)
                _apply_fence(line_info)
                break

            if buf and length + len(line) + reserve > limit:
                # Prefer splitting before this line when the buffer already has content.
                _flush(close_fence=True)
                continue

            # Single line longer than the remaining budget: hard-cut mid-line.
            take_n = max(1, room)
            buf.append(line[:take_n])
            length += take_n
            line = line[take_n:]
            line_info = None
            _flush(close_fence=True)

    _ensure_reopen()
    if buf:
        # Keep the author's final fence state (no synthetic closer on the last chunk).
        _flush(close_fence=False)

    return parts or [text[:limit]]
