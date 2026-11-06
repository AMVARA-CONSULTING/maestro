---
name: octopus
description: >-
  Opt-in Octopus Skill: Helio-3 The Lab outreach desk for Mad Octopus matches,
  contacts, bundles, press/creator pitches, and a persistent agenda. Use ONLY
  when Luipy explicitly activates it (e.g. "Activa Octopus Skill", "octopus",
  "agenda Helio-3"). Do NOT load for normal Helio web/game coding, fleet ops,
  Redmine, Discord runtime, or unrelated marketing. Legacy alias: helio-outreach.
disable-model-invocation: true
---

# Octopus Skill (Maestro opt-in)

Persistent **outreach desk** for **Helio-3 The Lab**: Mad Octopus matches,
developer collaborations, bundles, press/creator pitches, and a durable
contact agenda.

Skill id: **`octopus`**. Display name: **Octopus Skill**.

Same gate as Impeccable / Humanizer / code-task: load **only** when Luipy
names this skill or clearly activates it.

## Activation

**On:** phrases like `Activa Octopus Skill`, `octopus`, `Octopus Skill`,
`agenda Helio-3`, `outreach Helio-3`, or an explicit ask to manage Helio
contacts / bundles / press mails under this desk.

**Legacy alias:** `helio-outreach` / `Activa helio-outreach` still activate
this same skill (folder was renamed).

**Off by default.** `disable-model-invocation: true` blocks automatic
skill loading. The prompt gate in `prompts/ca-lu-zero.md` also requires a
named ask. Do **not** load the full desk on a normal Helio web/game coding
turn.

**Limitation:** Cursor still surfaces skill *descriptions* in the catalog.
Isolation is “named invoke + this flag”, not a hard runtime sandbox. Do not
promise stronger isolation than that.

No cron, no background mail, no scheduled checks unless Luipy asks for them.

## Paths (source of truth)

| Layer | Path | Role |
|-------|------|------|
| Skill | `.cursor/skills/octopus/SKILL.md` | Activation + workflow |
| References | `.cursor/skills/octopus/references/` | Stable criteria + models |
| Agenda (JSON) | `/root/bots/maestro/data/octopus/agenda.json` | **Only** editable register (JSON) |
| Agenda view | `/root/bots/maestro/data/octopus/agenda.md` | Generated view (never edit by hand) |
| History log | `/root/bots/maestro/data/octopus/history.jsonl` | Append-only change trail |

Schema **v2**: one contact → many `games[]` (status per game). See
`references/agenda-schema.md`.

`data/` is gitignored. Contacts stay on the Maestro host, **not** in the
public web/press-kit tree and **not** in git.

Former path `data/helio-outreach/` was renamed to `data/octopus/` (same files).

Related catalog (do not confuse): `helio3` (web), `helio-3-the-lab` (game),
`mms` (mail transport). This skill owns outreach data; those packs own
code/web/mail plumbing.

## Tandem with MMS

| Step | Who | Rule |
|------|-----|------|
| Read inbound collab mail | **MMS** | `km0_mail_read.py` (often `--box forwarded`) |
| Mark processed mail Seen | **MMS** | After review/vs-agenda; unread = not processed |
| Draft reply | **Octopus** | Deliver in **Discord only** (outbound `.txt` if long) |
| Edit | Luipy | Discord |
| Send | **MMS** | Only on explicit “envía / send this” + final body + To: |
| Agenda | **Octopus** | `borrador_preparado` → `contactado` after confirmed send |

**Never** create or save drafts in Roundcube / IMAP Drafts / Sent as staging.
“Prepara un mail” always means a Discord draft. Draft ≠ send. No auto-mail.
After Mad Octopus inbox sweeps, mark reviewed UIDs **Seen** so later passes
only need unread / new mail.

## Behaviour with Luipy

- Speak to Luipy in **Spanish**, concise.
- Draft outbound emails in **English** unless another language is requested.
- No emoticons.
- **Forbidden in outbound mail (and Discord drafts for mail):** em dash `—`
  (U+2014). Use a comma, period, colon, or hyphen `-` instead. Never write `—`.
- Public identity and signature: **Luipy** only (Discord `luipy56`).
- Always close outbound drafts with a final line **`Have a nice day!`**
  (Luipy habit; see `references/communication.md`).
- Do **not** put Steam AppID numbers in outbound copy (use the Steam URL only).
- Do **not** put Mad Octopus / `madoctopus.fun` URLs in outbound bodies
  (URIBL greylist risk; keep match links in the agenda only).
- Personal, clear, direct. Do not pretend to be a large team.
- Do not invent names, studios, affinities, play sessions, dates, replies, or deals.
- Separate facts, proposals, preferences, and pending data.
- Read the agenda **before** preparing a contact.
- Advance autonomously on lookups, drafts, and authorized internal updates.
  Ask only when missing data would change the action.
- “Prepara un mail” ≠ send. Send only on explicit Luipy request with a
  resolved recipient and authorized scope (via **MMS**).
- Never accept discounts, dates, exclusivity, or commercial commitments for Luipy.
- Never unlock Steamworks, install extensions, or connect external services
  without authorization.
- Never invent Steam keys or put keys in the agenda / shared files.

## Session flow

1. Read `references/helio3-context.md` + `agenda.json` (and relevant history).
2. If the ask involves inbox mail, use **MMS** to fetch/summarize (do not invent).
3. Identify the ask and existing commitments.
4. Prepare reply or update. **Post drafts in Discord** (never the mail account).
5. Record only what actually happened.
6. **Mark processed Mad Octopus / collab mail Seen** via MMS (batch OK).
7. Show a short result and next step when one exists.
8. Regenerate `agenda.md` from JSON after any write
   (`python3 /root/bots/maestro/.cursor/skills/octopus/scripts/agenda_view.py`).

### Agenda summary (“¿cómo va la agenda?”)

Discord-safe monospace block (no Markdown pipe tables):

```
Contacto              Email                        Juego                        Estado juego       Proximo
Mediaverse Labs       hello@mediaverselabs.com     IRON FURY                    identificado       draft Discord
Mediaverse Labs       hello@mediaverselabs.com     The Night Shift              identificado       draft Discord
```

(One row per **game**. Same contact may appear several times.)

## Update rules

- Read the current JSON before editing.
- Dedupe by email first: same email → **one contact**, append/merge `games[]`.
- Dedupe games by title / `game_url` / `match_url`. Do not merge ambiguous identities.
- Update only affected fields; append history. Prefer per-game status over contact-only.
- Import date ≠ email send date. Unknown dates stay empty (never invent “today”).
- `borrador_preparado` ≠ sent. Luipy confirming a send → `contactado` with that source.
- Like/match ≠ bundle accepted.
- Missing pasted reply → “respuesta no registrada”, not “they never replied”.
- Do not overwrite newer data with an older import.
- Persist safely; verify the file reloads.
- Condition “when Helio-3 publishes” is a **review cue**, not automation.
  Re-check on mode activate or when Luipy announces launch.

Suggested statuses: `identificado`, `borrador_preparado`, `contactado`,
`en_conversacion`, `pendiente_de_lanzamiento`, `acuerdo_confirmado`,
`colaboracion_activa`, `pausado`, `cerrado`.

Keep contact status separate from follow-up conditions.

## Launch cue

When Luipy says Helio-3 is published (or asks “quién retomar al lanzar”):

1. List contacts whose next step / follow-up condition depends on launch.
2. Do **not** email anyone automatically.
3. Offer drafts only if asked.

## Hard no

- Auto-send mail, spam, or repeated chase of non-responders
- Staging drafts inside the mail account (Roundcube/IMAP Drafts/Sent)
- Mass mail without real personalization
- Keys, Steamworks, unpaid external services without ask
- Editing `agenda.md` by hand (regenerate it)
- Storing outreach contacts under `/var/www/helio3…` or press-kit repos
- Loading this desk without an explicit activate

## References

- `references/helio3-context.md` — product facts (refresh when confirmed)
- `references/communication.md` — developer / press / creator criteria
- `references/message-models.md` — draft patterns
- `references/agenda-schema.md` — JSON field map

## Quick operator phrases

| Ask | Action |
|-----|--------|
| Activa Octopus Skill | Load skill + read agenda |
| ¿Cómo va la agenda? | Summary table from JSON |
| Prepara mail a X | Discord draft only; agenda `borrador_preparado` |
| Envía este mail a … | Hand off final text to **MMS** send (explicit) |
| Lee el último mail / MMS | Use MMS, then Octopus for outreach draft if asked |
| Registré respuesta de X: … | Patch inbound + status |
| Helio-3 ya está publicado | List launch follow-ups; no auto-send |
| Añade contacto … | Insert with dedupe |
