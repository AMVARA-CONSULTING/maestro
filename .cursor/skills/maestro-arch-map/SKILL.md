---
name: maestro-arch-map
description: >-
  Update the Maestro interactive architecture map at test.ldeluipy.es (All-in /
  detail diagrams; lineage of architecture-diagram-skill). Also the Maestro
  wrapper for konraddzbik/architecture-diagram-skill when building a new
  interactive HTML diagram from that template. Use when Luipy asks to revise
  the live Maestro map, add a fleet/integration stack, fix node placement, or
  build a new click-through architecture HTML. Not Archify. Not visual-explainer.
  Not slides-animejs.
license: MIT
metadata:
  upstream: "https://github.com/konraddzbik/architecture-diagram-skill"
  upstream_version: "1.5.0"
  upstream_commit: "e0e43282dd9c9a3482331e674b39d518c2239c29"
  upstream_tag: "v1.5.0"
  clone: "/root/outils/architecture-diagram-skill"
  skill_path: "/root/outils/architecture-diagram-skill/skills/architecture-diagram/SKILL.md"
  note: "Maestro live map is a custom descendant; upstream template is for NEW diagrams."
---

# Maestro architecture map + architecture-diagram-skill

## Install (canonical)

| What | Where |
|------|--------|
| Upstream clone | `/root/outils/architecture-diagram-skill` @ **v1.5.0** (`e0e43282`) |
| Upstream skill body | `…/skills/architecture-diagram/SKILL.md` |
| Upstream template | `…/skills/architecture-diagram/assets/template.html` |
| Maestro playbook (this file) | `.cursor/skills/maestro-arch-map/SKILL.md` |
| Catalog id | `maestro-arch-map` (group **ops**) |
| Rule | `.cursor/rules/maestro-arch-map.mdc` |

Check for updates (non-mutating):

```bash
cd /root/outils/architecture-diagram-skill && git fetch --tags origin && git log -1 --oneline origin/main && git describe --tags --always
```

Do **not** auto-merge upstream into the live Maestro map. Pin bumps need Luipy OK
when they would regenerate or replace `test.ldeluipy.es`.

## Bakeoff decision (closed)

| Prototype | Upstream | Status |
|-----------|----------|--------|
| **architecture-diagram** | konraddzbik/architecture-diagram-skill | **WINNER — live product map** |
| visual-explainer | nicobailon/visual-explainer | Parked |
| slides-animejs | tagius/slides-animejs | Parked |

Luipy chose `/architecture-diagram/` (15-nov). Live URL
`https://test.ldeluipy.es/` is that lineage, heavily evolved (All-in + detail
views). Frozen bakeoff copies: site `visual-explainer/`, `slides-animejs/`.

## Two jobs (do not mix)

### A) Maintain the Maestro live map (default when Luipy talks about “el diagrama”)

Canonical files:

| Role | Path |
|------|------|
| Live map | `/var/www/test.ldeluipy.es/index.html` |
| Sync copy | `/var/www/test.ldeluipy.es/architecture-diagram/index.html` |
| Archives | `/var/www/test.ldeluipy.es/archived/` |
| Bakeoff notes | `/var/www/test.ldeluipy.es/comparison.md` |

Topbar version must track Maestro `__version__`.

Hard layout rules:

1. **Hosts ≠ integrations.** Never park a catalog/SA pack as a fleet peer of
   `lu-zero` (wrong: `google-luipy` beside `lu-zero` as a hop).
2. **Catalog bind ≠ architecture.** Catalog id = footnote; main drawing =
   Maestro → gateway → **dedicated service nodes**.
3. **Gateway in the middle** for shared-credential APIs (Google Cloud project →
   Play / GSC / Calendar / GA4 / GTM / Play Reporting). Only shipped services.
4. **Edge meaning.** Every edge answers “what flows?” (`API`, `SA`, `VPN`…).
5. **Skills strip is inventory**, not the only representation of an integration.
6. **No region/node overlap.** Validate ids, JS parse, sync copies, archive bak.

Workflow: diff reality vs HTML → classify (fleet / bind / integration / guts /
skills) → draw gateway+services first → validate → archive → sync → short Discord summary.

### B) Build a NEW interactive diagram from upstream (only if Luipy asks)

Read the full upstream skill at the clone path above. Copy
`assets/template.html`, follow its `EDIT THESE THINGS` regions, use
`references/flow-design-patterns.md`. Output a self-contained HTML (outbound or
a project path Luipy names). Do **not** overwrite `test.ldeluipy.es` unless
explicitly asked.

## Anti-patterns

- Claiming the upstream skill is installed when only this playbook exists (clone
  must be under `/root/outils/architecture-diagram-skill`)
- Using Archify / visual-explainer / slides-animejs for the Maestro live map
- Flat skill-row as the only Google (or similar) architecture
- Inventing unshipped Google apps as live nodes

## Related

- Live map: `https://test.ldeluipy.es/`
- Archify = different skill (JSON IR → validated HTML)
- Google pack: `contexts/google-luipy/CONTEXT.md`
