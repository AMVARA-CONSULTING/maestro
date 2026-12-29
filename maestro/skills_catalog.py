"""Scan Maestro ``.cursor/skills/*/SKILL.md`` and format a Discord listing."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

# Operator-facing groups (stable order). Unknown skills land in ``other``.
_GROUP_ORDER: tuple[tuple[str, str, frozenset[str]], ...] = (
    (
        "tools",
        "Opt-in tools (say the name / trigger to load)",
        frozenset(
            {
                "archify",
                "brag",
                "brag-slim",
                "humanizer",
                "impeccable",
                "ui-ux-pro-max",
                "code-task",
                "octopus",
                "blockbench",
                "blockbench-handheld-calibration",
                "blockbench-mechanical-animation",
                "blockbench-multiblock",
                "blockbench-wearable",
            }
        ),
    ),
    (
        "hyperframes",
        "HyperFrames (video)",
        frozenset(
            {
                "hyperframes",
                "hyperframes-animation",
                "hyperframes-audio",
                "hyperframes-cli",
                "hyperframes-core",
                "hyperframes-creative",
                "hyperframes-keyframes",
                "hyperframes-registry",
                "hyperframes-studio",
                "media-use",
            }
        ),
    ),
    (
        "docs",
        "Docs / PDF",
        frozenset(
            {
                "typst-document",
                "invoice-generator",
                "contract-generator",
                "contract-review",
            }
        ),
    ),
    (
        "ops",
        "Ops / fleet",
        frozenset(
            {
                "browser-tools",
                "cdmon-dns",
                "google-cloud",
                "google-play",
                "google-play-reporting",
                "google-search-console",
                "google-calendar",
                "google-analytics",
                "google-tag-manager",
                "howtocmdip",
                "km0-mail-read",
                "opencloud-space",
                "redmine-notes",
                "schedules",
                "weekly",
                "autoagents",
                "sentinel",
                "fleet-cve",
                "maestro-arch-map",
                "alh-v100",
            }
        ),
    ),
    (
        "policy",
        "Always-on policy",
        frozenset(
            {
                "no-secrets-discord",
                "no-host-reboot",
                "protect-user-data",
                "reply-language",
            }
        ),
    ),
)

_GROUP_ALIASES: dict[str, str] = {
    "all": "all",
    "*": "all",
    "tools": "tools",
    "tool": "tools",
    "opt-in": "tools",
    "optin": "tools",
    "hyperframes": "hyperframes",
    "hf": "hyperframes",
    "video": "hyperframes",
    "docs": "docs",
    "pdf": "docs",
    "ops": "ops",
    "fleet": "ops",
    "policy": "policy",
    "policies": "policy",
    "other": "other",
}


@dataclass(frozen=True)
class SkillEntry:
    id: str
    name: str
    description: str
    disable_model_invocation: bool
    path: Path

    @property
    def group(self) -> str:
        for gid, _title, members in _GROUP_ORDER:
            if self.id in members:
                return gid
        return "other"


def _parse_frontmatter(text: str) -> dict[str, str]:
    """Minimal YAML-ish frontmatter (name / description / disable-model-invocation)."""
    raw = text.lstrip("\ufeff")
    if not raw.startswith("---"):
        return {}
    end = raw.find("\n---", 3)
    if end < 0:
        return {}
    block = raw[3:end].strip("\n")
    out: dict[str, str] = {}
    key: str | None = None
    buf: list[str] = []
    folded = False

    def _flush() -> None:
        nonlocal key, buf, folded
        if key is None:
            return
        if folded:
            val = " ".join(line.strip() for line in buf if line.strip())
        else:
            val = "\n".join(buf).strip()
            if len(buf) == 1:
                val = buf[0].strip()
                if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
                    val = val[1:-1]
        out[key] = val
        key = None
        buf = []
        folded = False

    for line in block.splitlines():
        if key is not None and (line.startswith("  ") or line.startswith("\t")):
            buf.append(line.strip())
            continue
        m = re.match(r"^([A-Za-z0-9_-]+)\s*:\s*(.*)$", line)
        if not m:
            if key is not None and line.strip():
                buf.append(line.strip())
            continue
        _flush()
        key = m.group(1).strip().casefold()
        rest = m.group(2).strip()
        if rest in {">", ">-", "|", "|-"}:
            folded = rest.startswith(">")
            buf = []
        elif rest == "":
            folded = False
            buf = []
        else:
            folded = False
            buf = [rest]
    _flush()
    return out


def _short_desc(text: str, *, max_len: int = 110) -> str:
    one = " ".join((text or "").split())
    if len(one) <= max_len:
        return one
    cut = one[: max_len + 1]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    else:
        cut = one[:max_len]
    return cut.rstrip(".,;:") + "…"


def load_skills(skills_dir: Path) -> list[SkillEntry]:
    """Load every ``*/SKILL.md`` under the Maestro skills directory."""
    root = skills_dir
    if not root.is_dir():
        return []
    out: list[SkillEntry] = []
    for path in sorted(root.glob("*/SKILL.md")):
        sid = path.parent.name
        if sid in {"registry"}:
            # Nested plugin registry, not an operator skill entry.
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        meta = _parse_frontmatter(text)
        name = (meta.get("name") or sid).strip() or sid
        desc = (meta.get("description") or "").strip()
        dmi_raw = (meta.get("disable-model-invocation") or "").strip().casefold()
        dmi = dmi_raw in {"1", "true", "yes", "on"}
        out.append(
            SkillEntry(
                id=sid,
                name=name,
                description=desc,
                disable_model_invocation=dmi,
                path=path,
            )
        )
    return out


def normalize_skills_group(raw: str | None) -> str:
    key = (raw or "all").strip().casefold() or "all"
    return _GROUP_ALIASES.get(key, key if key in {g[0] for g in _GROUP_ORDER} | {"other", "all"} else "all")


def format_list_skills(
    skills_dir: Path,
    *,
    group: str | None = None,
) -> str:
    """Discord-safe skills listing (no Markdown pipe tables)."""
    want = normalize_skills_group(group)
    skills = load_skills(skills_dir)
    if not skills:
        return f"No skills found under `{skills_dir}`."

    by_group: dict[str, list[SkillEntry]] = {}
    for s in skills:
        by_group.setdefault(s.group, []).append(s)

    known_ids = {gid for gid, _t, _m in _GROUP_ORDER}
    if want not in known_ids | {"all", "other"}:
        available = ", ".join(f"`{g}`" for g, _t, _m in _GROUP_ORDER) + ", `other`, `all`"
        return f"Unknown skills group `{want}`. Available: {available}."

    lines: list[str] = []
    if want == "all":
        lines.append("**Maestro skills**")
        lines.append(f"_Source:_ `{skills_dir}` · {len(skills)} entries")
        lines.append("")
        groups_to_show = [g[0] for g in _GROUP_ORDER]
        if "other" in by_group:
            groups_to_show.append("other")
    else:
        title = next((t for g, t, _m in _GROUP_ORDER if g == want), want)
        lines.append(f"**Maestro skills · `{want}`**")
        lines.append(title)
        lines.append("")
        groups_to_show = [want]

    titles = {g: t for g, t, _m in _GROUP_ORDER}
    titles["other"] = "Other"

    any_rows = False
    multi = len(groups_to_show) > 1
    for gid in groups_to_show:
        rows = by_group.get(gid) or []
        if not rows:
            continue
        any_rows = True
        if multi:
            lines.append(f"**{titles.get(gid, gid)}**")
        for s in sorted(rows, key=lambda x: x.id):
            gate = " · opt-in" if s.disable_model_invocation else ""
            desc = _short_desc(s.description) or "(no description)"
            lines.append(f"• **`{s.id}`**{gate} — {desc}")
        lines.append("")

    if not any_rows:
        lines.append(f"_No skills in group `{want}`._")
        return "\n".join(lines).strip()

    if want == "all":
        lines.append(
            "Filter: `/list_skills group:tools|hyperframes|docs|ops|policy|other`"
        )
    return "\n".join(lines).strip()
