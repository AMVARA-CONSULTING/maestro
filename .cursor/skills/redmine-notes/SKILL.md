---
name: redmine-notes
description: >-
  Post Redmine journal notes and tickets as MaestroBot (API). Use when Luipy asks
  to add a Redmine note, create/update an issue, when a session mentions tickets,
  or on material ops that need a durable trail. Notes must be ASD-STE100 English
  inside a Textile collapse. Catalog field redmine_doc_issue_id is the project hub.
---

# Redmine notes (MaestroBot)

Not an MCP server. It is a **Maestro skill + catalog field + runtime helper**:

| Layer | Role |
|-------|------|
| Catalog `redmine_doc_issue_id` | Per-project documentation / hub ticket |
| Skill + rule | How agents write notes during `/ca` |
| `maestro/redmine_notes.py` | API client + `/thread_end` auto close notes |
| `.env` `REDMINE_*` | Secrets (never Discord) |

## Purpose

This skill covers **how Maestro writes and posts journal notes** on **existing** Redmine tickets (durable work trail).

It does **not** cover human ticket planning: estimation, due date, WIP/Done/review workflow, merge/CI, or rewriting the issue description unless Luipy asks.

| Topic | Create / edit issue (human or separate ask) | Maestro note (this skill) |
|-------|-----------------------------------------------|---------------------------|
| Initial description, Need to, related links | Yes | No (unless Luipy asks) |
| Estimation and due date | Yes | **Never** via this skill |
| Continuous progress diary | Human wiki habit | **No** for the AI; report when work ends |
| Screenshots and file uploads | Sometimes useful for humans | **No** by default; only if Luipy asks |
| Log excerpts pasted as text | Useful | **Yes**, when they prove the result |
| ASD-STE100 + Textile + collapse | N/A for humans | **Mandatory** for MaestroBot |

## Create issue subject (mandatory)

When MaestroBot (or an agent via API) **creates** a new Redmine issue, the **subject must start** with a project tag in square brackets:

* Form: `[TAG] Short title`
* Short org/product codes → **UPPERCASE** (e.g. `AMVARA`, `KM0`).
* **Default tags (≈90%):** `[AMVARA]` or `[KM0]`.
* Examples: `[AMVARA] foo`, `[KM0] bar`.
* Choose the tag from the real project / customer / product (catalog, client, or Luipy wording). Other tags OK when they fit (`[Trucklog]`, `[Genesis]`, …).
* **Never** create an issue whose subject lacks the leading `[…]` prefix.
* When the bound catalog entry sets `redmine_project_identifier`, create the
  issue in **that** Redmine project (CMDIP → `dip-re`). Never park billed
  customer work in `amvara_internal`.
* Updating journals on existing issues does not rewrite the subject unless Luipy asks.

See also `contexts/redmine/CONTEXT.md` → New ticket subject.

## Account

| Field | Value |
|-------|--------|
| Login | `MaestroBot` (user id `86`) |
| Public URL | `https://redmine.amvara.de` |
| Secrets | `/root/bots/maestro/.env` → `REDMINE_URL`, `REDMINE_API_KEY`, `REDMINE_USER_LOGIN`, `REDMINE_DEFAULT_ISSUE_ID` |
| Maestro product hub | `#8066` via catalog id `maestro` |
| Lost & Found (orphan close notes) | `#8077` (`REDMINE_DEFAULT_ISSUE_ID`) |

**Never** print `REDMINE_API_KEY` to Discord.

Ultron reference (behavior only): `amvara4:/root/Repos/ultron-redmine/ultron/redmine.py` (`PUT /issues/{id}.json` with `issue.notes`).

## Lookup (read)

- **Default:** Redmine REST API (`/search.json`, `/issues/{id}.json`).
- **Writes (notes/tickets):** always API as MaestroBot.
- **Hard / exact text search** (journals, precise subject): read-only SQL on amvara3 `redmine7_postgres` when API search is weak or slow. **SELECT only.** See `contexts/redmine/CONTEXT.md` → Lookup policy.

## Catalog fields

In `catalog/hosts/<host>.json` projects:

```json
"redmine_doc_issue_id": 7530,
"redmine_project_identifier": "dip-re"
```

- `redmine_doc_issue_id`: hub ticket. Shown in `/list_projects` as `RM#7530`.
- `redmine_project_identifier`: Redmine project *identifier* for **new** issues
  (example: CMDIP / `howtocmdip` → `dip-re` / `93_DIP-RE`).
- Both are injected into persist session context when the project is bound.

### Billed customer projects (hard)

When `redmine_project_identifier` is set (CMDIP → `dip-re`):

1. **Create** new work tickets in that Redmine project only.
2. **Never** create that customer work under `amvara_internal` (not billed).
3. Subject `[TAG]` is not the billing project; the API `project_id` /
   identifier is.
4. **Never** add Redmine **time entries / hours as MaestroBot** (user id 86)
   or any Maestro login on tickets in that project. Journals/notes only.
5. Do not use MaestroBot time API / SQL `INSERT` into `time_entries` for those
   tickets. Yoel weekly booking is a separate skill and still needs Luipy
   confirm; it is not "hours as Maestro".


### Close-note target (exactly ONE)

On `/thread_end`, MaestroBot posts **one** close note. Hierarchy:

1. **Catalog hub** (`redmine_doc_issue_id`, or KM0 fallback `#7594`) when the project is bound.
2. Else **one** primary work ticket mentioned by the operator (first non-hub id).
3. Else **Maestro hub `#8066`** when:
   - catalog project is `maestro`, or
   - catalog project is `none`, or
   - the session summary looks like **Maestro product** work (bot, skills, rules, `redmine-notes`, restart)
4. Else **Lost & Found `#8077`**.

**Maestro product mid-session notes** (even if the Discord session is bound to another catalog project such as `redmine`): always post to **`#8066`**, never to `#8077`.

Never fan-out to every `#issue` that appeared in the chat or in agent tables.

**Skip / quiet close** (`/thread_end clean`):

| Mode | Discord home | LLM summary | Redmine close note |
|------|--------------|-------------|--------------------|
| **No** (default) | yes | yes | yes |
| **Yes** (legacy `True`) | yes | yes | no |
| **Super** | yes (reference only) | no | no |
| **Ultra** | no | no | no |

Known hubs:

| Catalog id | Doc ticket |
|------------|------------|
| `maestro` | `8066` |
| `opencloud` | `7530` |
| `km0-web` | `7529` |
| `km0-mail` | `7605` |
| `km0-sso` | `8249` |
| `sunday-updates` | `8555` |
| KM0 fallback | `7594` |
| Global orphan / Lost & Found | `8077` |

KM0 family without a specific `redmine_doc_issue_id` (`km0-auth`, …) uses **#7594** for close notes. `km0-sso` uses **#8249**. `sunday-updates` uses **#8555**.

If a non-KM0 project has no `redmine_doc_issue_id`, ask Luipy before inventing one (close notes still fall back to one primary mention, else `#8077`).

## When to write

Human wiki habit is frequent progress notes. **That does not apply to Maestro.**

1. **Default:** one note when material work for the session is done (or the automatic `/thread_end` close note).
2. **Mid-session:** only if Luipy asks, or there is a durable partial result that must land in Redmine now.
3. **Do not** post empty status journals (“still looking”, “WIP”, “checking X”) with no useful result.
4. Project-level documentation trail → catalog hub (still one note, not a diary).
5. On `/thread_end`, runtime posts the automatic close note unless `clean` is **Yes** / **Super** / **Ultra** (agents do not duplicate unless Luipy asks).
6. **Never** fan-out: one target ticket / hub; never the same note on every cited `#issue`.

Do not spam. One clear note beats many fragments.

### Close-note body style (same as mid-session, keep short)

Runtime close notes must match mid-session journals, but stay **short**:

* Topic: two to five English words for the problem or the fix, then ` · <project> · <cursor-stamp>`. Never `Session update`, `Note`, `WIP`, or `none`. Unbound project `none` is written as `maestro`.
* Body = **2–5** Textile bullets of concrete outcomes (1–2 if little happened)
* Do **not** force full `h3. What / Result / Evidence` scaffolding on close notes
* No “closed the Discord session…” boilerplate lead
* No metadata dump (issue id, Discord thread name, stamp repeats)
* No `<pre>` dump of the Discord summary
* No “posted automatically” footer
* No screenshots / file uploads unless Luipy asked

## Content (what the note must answer)

Keep the body short. Prefer lists and `pre.` / `@code@` over long prose.

| Question | Put this |
|----------|----------|
| What was done | Concrete action and result |
| Why / minimal context | Only what is needed to understand the change |
| Text evidence | Log excerpts, commands, paths, issue/commit IDs when useful |
| What remains (if any) | Real follow-up only; no filler |

### Include

- Verifiable facts (what changed, where, outcome).
- **Log excerpts pasted in the note text** when they prove the result (trimmed, no secrets).
- References: paths, hosts, `#issue`, commit hash, service name.
- On a fix: what changed and why (not only “fixed”).

### Do not include (unless Luipy asks)

- Screenshots / screen captures (do not attach or inject by default).
- File attachments (full logs, zips, dumps). Prefer a pasted excerpt.
- Estimation, due date, or other planning fields on the issue.
- Time entries / hours as MaestroBot (especially on billed projects such as
  `dip-re` / CMDIP).
- Secrets or sensitive end-user data.
- Markdown (`**bold**`, `#` headings, fences, `[text](url)`).

### Images (when Luipy asks to attach)

Still **off by default**. When Luipy asks to put an image in a journal or wiki body:

- Embed with Textile image markup at **at most 50% width**.
- Form: `!{width:50%}filename.png!` (filename = attachment name on the issue/wiki).
- Never use bare `!filename.png!` (full width). Never use Markdown `![](…)`.
- Smaller than 50% is fine if the image is already tiny; never go above 50%.

### Recommended Textile structure (inside the collapse)

Shape guide, not a rigid template. Omit empty sections.

```textile
{{collapse(Short title · project-id · aabbccdd)

h3. What

* …

h3. Result

* …

h3. Evidence

pre. …log excerpt…

h3. Follow-up

* …only if needed…

}}
```

Short notes may use one lead sentence plus `*` bullets instead of every `h3.`.

## Note format (mandatory)

1. **Language:** **English only** for the entire note body (collapse title topic may stay English too).
   - Discord may be Spanish/Catalan; **never** paste operator chat or Discord summaries in another language into a journal.
   - Paraphrase intent in English. Do not mix Spanish and English in one note.
   - `/thread_end` close summaries that feed Redmine must also be English (runtime prompt enforces this).
2. **Style:** ASD-STE100 (short sentences, active voice, one idea per sentence, simple tenses).
3. **Markup:** Redmine **Textile only**. **Never Markdown.**
4. **Wrap** the whole body in a collapse (do **not** break this rule):

```textile
{{collapse(Title · Project · cursor-stamp)

Your ASD-STE100 Textile text here.

}}
```

Title pattern: short topic · catalog project id · **Cursor chat stamp**.

The third field is the **first 8 hex characters** of the Cursor chat UUID
(`cursor_chat_id` / session id), e.g. `9b24dbfe-9335-…` → `9b24dbfe`.

It is **not** the Redmine issue id and **not** the Discord thread `HHMM`.

Example: Cursor chat `9b24dbfe-9335-4a0c-be69-d61cf3c57303` →
`Wiki note format · opencloud · 9b24dbfe` (note still goes to issue `#7530`).
Unbound session (`project` `none`, note on `#8066`) → `Discord table rewrite · maestro · 6c636d8a`.
Never `Session update · none`.

### Textile cheatsheet (use these)

| Need | Textile | Forbidden Markdown |
|------|---------|-------------------|
| Strong | `*bold*` | `**bold**` |
| Emphasis | `_italic_` | `*italic*` as MD |
| Inline code | `@code@` | `` `code` `` |
| Link | `"label":url` | `[label](url)` |
| Issue ref | `@#8066@` or `#8066` or `"#8066":https://redmine.amvara.de/issues/8066` | `#@8066@` / `[#8066](https://…)` |
| Heading | `h3. Title` | `# Title` / `## Title` |
| Bullet list | `* item` (start of line) | `- item` as MD list |
| Numbered | `# item` | `1. item` |
| Pre / block | `pre. …` or `<pre>…</pre>` | fenced ` ``` ` |
| Image (max 50% width) | `!{width:50%}foo.png!` | `![](foo.png)` / bare `!foo.png!` |
| Line break | blank line between ideas | HTML `<br>` unless needed |

Discord replies may use Markdown. **Journal notes must not.**

## How to post (from lu-zero)

1. Identify the **target ticket** (catalog hub, operator work ticket, or close-note policy).
2. Draft the note per Content + Note format (collapse always).
3. Publish via MaestroBot API (`issue.notes`). Do **not** change planning fields by default.
4. Confirm to Luipy with the `#issue` (no API key, no secrets).

Do not confuse “update the ticket with a note” with rewriting the issue description or filling estimation/due date.

```bash
set -a
# shellcheck disable=SC1091
source /root/bots/maestro/.env
set +a
URL="${REDMINE_URL%/}"
ISSUE=7530
# Build JSON payload in a file; never echo $REDMINE_API_KEY.
curl -sS -X PUT "$URL/issues/${ISSUE}.json" \
  -H "Content-Type: application/json" \
  -H "X-Redmine-API-Key: $REDMINE_API_KEY" \
  --data-binary @/tmp/redmine-note-payload.json
```

Payload shape: `{"issue":{"notes":"{{collapse(…)\n\n…\n\n}}"}}`

## Discord replies

- Say which issue(s) you updated (id + collapse title + URL).
- Never paste the API key or `.env` lines.
