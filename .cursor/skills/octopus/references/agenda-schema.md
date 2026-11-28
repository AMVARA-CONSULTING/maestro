# Agenda schema

## Files

| File | Role |
|------|------|
| `/root/bots/maestro/data/octopus/agenda.json` | **Only** editable source of truth (**JSON**) |
| `/root/bots/maestro/data/octopus/agenda.md` | Generated view (never edit by hand) |
| `/root/bots/maestro/data/octopus/history.jsonl` | Append-only change trail |

Not YAML. Not the primary store as Markdown/TXT — those are views/exports only.

Regenerate the view:

```bash
python3 /root/bots/maestro/.cursor/skills/octopus/scripts/agenda_view.py
```

## Root object

| Field | Meaning |
|-------|---------|
| `version` | Schema version (**2** = `games[]` per contact) |
| `updated_at` | ISO-8601 UTC of last write |
| `project_snapshot` | Optional volatile product facts (may lag) |
| `contacts` | Array of contact records |

## Contact object

One **person/studio/email**. May own **many games**.

| Field | Meaning |
|-------|---------|
| `id` | Stable slug (e.g. `mediaverse-labs`) |
| `contact_name` | Person name if known |
| `studio` | Studio / org |
| `type` | `desarrollador` \| `creador` \| `prensa` \| `publisher` \| `servicio` |
| `email` | Primary email (nullable) |
| `channels` | Other channels (`discord`, etc.) |
| `mail_lang` | Optional outbound mail language: `en` \| `es` \| `ca` \| `ask` (agenda text stays English; ask Luipy if unsure) |
| `origin` | How we first found them |
| `status` | **Rollup** of game statuses (most advanced) |
| `summary` | Short factual summary for the contact |
| `last_outbound` / `last_inbound` | Optional contact-level mirrors (prefer per-game) |
| `next_action` / `next_owner` | Contact-level default next step |
| `follow_up` | `{date, condition}` |
| `proposals` / `agreements` | Contact-level lists |
| `source_confidence` | How we know this |
| `pending` | Missing facts |
| `imported_at` | Import timestamp (≠ send date) |
| `history` | Array of `{at, event, detail}` |
| `games` | **Array of game opportunities** (schema v2) |

Legacy mirrors (optional, for old readers): `game`, `game_url`, `match_url` —
if `games.length == 1`, mirror that game; if many, `game` may be `"N games"`.

## Game object (`games[]`)

| Field | Meaning |
|-------|---------|
| `title` | Game title |
| `game_url` | Store or site URL |
| `match_url` | Mad Octopus / board URL (**agenda only** — do not paste in outbound mail) |
| `status` | Per-game relationship status |
| `origin` | How this game opportunity appeared |
| `last_outbound` | `{date, summary, source}` for this title |
| `last_inbound` | `{date, summary, source}` for this title |
| `next_action` / `next_owner` | Next step for this title |
| `follow_up` | `{date, condition}` |
| `proposals` | Proposed items for this title |
| `notes` | Free text |

## Status values (contact rollup + per game)

`identificado`, `borrador_preparado`, `contactado`, `en_conversacion`,
`pendiente_de_lanzamiento` (sleep until Helio-3 The Lab release; keep history),
`acuerdo_confirmado`, `colaboracion_activa`, `pausado`, `cerrado`

## Dedupe keys (in order)

1. Exact email (case-insensitive) → **merge games** into that contact
2. Same `match_url` (on a game)
3. Same studio + game title (when both known)
4. Same `game_url`

Do not merge when identity is ambiguous. One studio email with two matches
→ one contact, two `games[]` entries.
