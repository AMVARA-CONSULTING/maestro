---
name: ui-ux-pro-max
description: >-
  Opt-in UI/UX catalog lookup (styles, palettes, type, UX guidelines). Use ONLY
  when Luipy names ui-ux-pro-max / "pro max" / "/ui-ux-pro-max" for a style or
  palette search. Do NOT own UI reviews (Impeccable does). Do NOT use for fleet
  ops, SSH, Redmine, Discord, or HyperFrames.
disable-model-invocation: true
license: MIT
metadata:
  upstream: "https://github.com/nextlevelbuilder/ui-ux-pro-max-skill"
  upstream_commit: "28b3b8dee8c976df4fa3e94aed4e092ad43fcb03"
  clone: "/root/outils/ui-ux-pro-max-skill"
  note: "Local CSV + Python stdlib search.py only. No npm, no uipro CLI."
---

# UI/UX Pro Max (Maestro opt-in lookup)

Upstream: [nextlevelbuilder/ui-ux-pro-max-skill](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) (MIT).
Pinned clone: `/root/outils/ui-ux-pro-max-skill` @ `28b3b8d`.

**Lookup only.** Impeccable owns critique / audit / craft when Luipy names it.
Load this skill **only** when the operator names Pro Max (or asks for its
catalog: style, palette, font pairing from this pack).

## Hard no

- `npm`, `npx`, `ui-ux-pro-max-cli`, `uipro init`, `uipro --global`
- Installing into `~/.cursor/skills` via upstream, or writing `.cursor/` /
  `.shared/` into product repos
- `--persist` / writing `design-system/` unless Luipy asks **and** a catalog
  web project is bound
- Owning a full UI review (that is Impeccable)
- Fleet ops, Redmine, Discord runtime, HyperFrames

## Paths

- Data: `/root/outils/ui-ux-pro-max-skill/src/ui-ux-pro-max/data/`
- Search (Python 3 stdlib, no pip): `src/ui-ux-pro-max/scripts/search.py`
- Catalog id: `ui-ux-pro-max` on lu-zero
- Context: `contexts/ui-ux-pro-max/CONTEXT.md`
- Uninstall (pair): `../impeccable/UNINSTALL.md`

## Agent workflow

1. Confirm Luipy named this skill.
2. Run search from the scripts directory (cwd matters for `core` imports):

```bash
cd /root/outils/ui-ux-pro-max-skill/src/ui-ux-pro-max/scripts
python3 search.py "<2-5 term query>" --domain style
```

Useful flags: `--domain color|typography|ux|landing`, `--stack <name>`,
`--design-system` (print only). Never `--persist` by default.

3. If Python search fails, `Grep` the CSVs under `data/` instead. Do not
   install packages.
4. Return a short pick (style, palette, type) on Discord. Freeze it in chat
   (or in the bound project's `DESIGN.md` only if Luipy asked Impeccable to
   write it).
5. Stop. Do not redesign the product from this catalog alone.
