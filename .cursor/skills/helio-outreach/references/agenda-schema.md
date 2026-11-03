# Agenda schema

Single editable file:

`/root/bots/maestro/data/helio-outreach/agenda.json`

Generated view (do not edit by hand):

`/root/bots/maestro/data/helio-outreach/agenda.md`

Append-only trail:

`/root/bots/maestro/data/helio-outreach/history.jsonl`

## Root object

| Field | Meaning |
|-------|---------|
| `version` | Schema version (int) |
| `updated_at` | ISO-8601 UTC of last write |
| `project_snapshot` | Optional volatile product facts (may lag) |
| `contacts` | Array of contact/opportunity records |

## Contact object (minimum)

| Field | Meaning |
|-------|---------|
| `id` | Stable slug (e.g. `ideco-games`) |
| `contact_name` | Person name if known |
| `studio` | Studio / org |
| `game` | Game title |
| `game_url` | Store or site URL |
| `type` | `desarrollador` \| `creador` \| `prensa` \| `publisher` \| `servicio` |
| `email` | Primary email (nullable) |
| `channels` | Other channels (`discord`, etc.) |
| `origin` | How we found them |
| `match_url` | Match / thread URL if any |
| `status` | Relationship status |
| `summary` | Short factual summary |
| `last_outbound` | `{date, summary, source}` |
| `last_inbound` | `{date, summary, source}` |
| `next_action` | What should happen next |
| `next_owner` | `luipy` \| `them` \| `either` \| `maestro` |
| `follow_up` | `{date, condition}` |
| `proposals` | List of proposed (not agreed) items |
| `agreements` | Confirmed agreements only |
| `source_confidence` | How we know this |
| `pending` | Missing facts |
| `imported_at` | Import timestamp (≠ send date) |
| `history` | Array of `{at, event, detail}` |

## Status values

`identificado`, `borrador_preparado`, `contactado`, `en_conversacion`,
`pendiente_de_lanzamiento`, `acuerdo_confirmado`, `colaboracion_activa`,
`pausado`, `cerrado`

## Dedupe keys (in order)

1. Exact email (case-insensitive)
2. Same `match_url`
3. Same studio + game (when both known)
4. Same `game_url`

Do not merge when identity is ambiguous.
