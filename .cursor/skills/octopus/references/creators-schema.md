# Creators agenda schema (YouTubers / TikTok / Twitch / publishers / press)

Second Octopus register. **Not** the Mad Octopus developer agenda.

| File | Role |
|------|------|
| `/root/bots/maestro/data/octopus/creators.json` | **Only** editable source of truth |
| `/root/bots/maestro/data/octopus/creators.md` | Generated view (never edit by hand) |
| `/root/bots/maestro/data/octopus/creators-history.jsonl` | Append-only change trail |

Regenerate:

```bash
python3 /root/bots/maestro/.cursor/skills/octopus/scripts/creators_view.py
```

## Root object

| Field | Meaning |
|-------|---------|
| `version` | Schema version (**1**) |
| `updated_at` | ISO-8601 UTC of last write |
| `project` | Usually `helio-3-the-lab` |
| `contacts` | Array of creator/publisher records |

## Contact object

One **person / channel / org**.

| Field | Meaning |
|-------|---------|
| `id` | Stable slug (e.g. `patata-yt`) |
| `name` | Display name / channel name |
| `type` | `youtuber` \| `tiktoker` \| `twitch` \| `publisher` \| `prensa` \| `otro` |
| `platform_url` | Channel or site URL |
| `email` | Business email (nullable) |
| `lang` | Channel / audience language hint: `en` \| `es` \| `other` \| null |
| `mail_lang` | **Outbound mail language:** `en` \| `es` \| `ca` \| `ask` \| null |
| `followers_approx` | Optional rough size (nullable; do not invent) |
| `contactado` | **`no`** \| **`borrador`** \| **`si`** |
| `video` | **`n_a`** \| **`no`** \| **`en_espera`** \| **`hecho`** |
| `status` | One-word rollup for Discord tables (see below) |
| `summary` | **One short phrase** (or a few words) |
| `origin` | How we found them |
| `last_outbound` / `last_inbound` | `{date, summary, source}` |
| `next_action` / `next_owner` | Next step |
| `key_offered` | bool - offered a Steam key (never store key codes) |
| `key_sent` | bool - Luipy confirmed a key was sent (never store the key) |
| `pending` | Missing facts |
| `history` | `{at, event, detail}[]` |
| `imported_at` | Import timestamp |

## Status vocabulary (short)

Prefer these **status** values (one word / short token):

| status | Meaning |
|--------|---------|
| `identificado` | Found; not drafted |
| `borrador` | Discord draft ready; not sent |
| `contactado` | First pitch sent |
| `respondio` | They replied |
| `key_enviada` | Key sent (confirmed); waiting coverage |
| `video_en_espera` | They said they will cover; video not out |
| `video_hecho` | Coverage published |
| `paso` | Soft pass / not a fit |
| `cerrado` | Done or dead |

Keep `contactado` and `video` in sync when you can:

- After send → `contactado: si`, `status: contactado` (or `respondio` if they already replied)
- Waiting on a video → `video: en_espera`, `status: video_en_espera`
- Video live → `video: hecho`, `status: video_hecho`
- Publishers with no video expectation → `video: n_a`

## Dedupe

1. Exact email (case-insensitive)
2. Same `platform_url`
3. Same `name` + `type` when both known

Do not invent channels, emails, follower counts, or videos.

Agenda field text (`summary`, `status` tokens, `next_action`, history) stays
**English**. Only the **outbound email body** follows `mail_lang`.

### `mail_lang` rules

| Value | Behaviour |
|-------|-----------|
| `en` | Draft the pitch in English |
| `es` | Draft in Castilian Spanish |
| `ca` | Draft in Catalan (only if Luipy set this or asked) |
| `ask` | Do **not** draft yet; ask Luipy which language |
| `null` / missing | Infer from channel if clear; **if unsure, ask Luipy** (do not default to English blindly) |

Never invent a language. Prefer asking over guessing.

## Discord summary shape

```
Nombre           Tipo        Mail  Contactado  Video        Status           Resumen
Patata           youtuber    es    si          en_espera    video_en_espera  Demo pitch ES
```
