---
name: google-play
description: >-
  Luipy-only Google Play Developer API (Helio-3 es.ldeluipy.helio3 and other
  Luipy-linked apps). Never Amvara. Read tracks, listings, bundles, details,
  reviews via the Maestro SA. Use when Luipy asks about Google Play, Play
  Console API, Helio-3 store/release data, Activa Google Play, or catalog
  google-luipy. Read-only by default; never publish/upload without an explicit
  later write command.
disable-model-invocation: true
---

# Google Play (Luipy)

Opt-in. Load when Luipy names **Google Play** / **Play Console** / **Activa Google Play**, binds catalog **`google-luipy`**, or asks about Helio-3 store/release data via API.

Not an MCP server. **Skill + helper CLI** on lu-zero. Reuses **google-cloud** Luipy credentials. JWT scope `https://www.googleapis.com/auth/androidpublisher` (gcloud ADC tokens lack this scope).

## Ownership (hard rule — never Amvara)

| Item | Owner |
|------|-------|
| Play apps linked to Maestro SA | **Luipy** |
| Default package `es.ldeluipy.helio3` | **Luipy** (Helio-3) |
| GCP / SA | **Luipy** (`google-luipy`) |

Do **not** target Amvara Play apps or Amvara Google accounts with this skill. Amvara Play asks → refuse and clarify.

## Scope

| In scope (read) | Out of scope / blocked |
|-----------------|------------------------|
| App details, tracks, listings, bundles, APKs, reviews | Commit edit / upload AAB / publish |
| Ephemeral edit create+delete (required for most reads) | Legacy `inappproducts` (migrate error) |
| Capability probe / doctor | Orders / voided purchases (permission missing) |

## Layout

| Layer | Role |
|-------|------|
| Skill + `reference.md` | When/how agents call Play safely |
| Catalog `google-luipy` | Bound-project CONTEXT |
| `scripts/google_play.py` | Read CLI |
| `scripts/google_cloud.py` | Shared Luipy env / secrets |
| `data/secrets/google/` | SA JSON + token/response caches |

## Defaults

| Item | Value |
|------|-------|
| Host | `lu-zero` |
| Service account | `maestro@maestro-agent-516111.iam.gserviceaccount.com` |
| Default package | `es.ldeluipy.helio3` (Helio-3) |
| Env override | `GOOGLE_PLAY_DEFAULT_PACKAGE` |

## CLI (preferred)

```bash
python3 /root/bots/maestro/scripts/google_play.py whoami
python3 /root/bots/maestro/scripts/google_play.py doctor
python3 /root/bots/maestro/scripts/google_play.py capabilities
python3 /root/bots/maestro/scripts/google_play.py details --package es.ldeluipy.helio3
python3 /root/bots/maestro/scripts/google_play.py tracks
python3 /root/bots/maestro/scripts/google_play.py tracks --track alpha
python3 /root/bots/maestro/scripts/google_play.py listings --language en-US
python3 /root/bots/maestro/scripts/google_play.py bundles --limit 10
python3 /root/bots/maestro/scripts/google_play.py reviews --limit 20
```

## Safety

### No real spend (absolute)

**Never** take Play/GCP actions that can create **real economic cost** (paid
Play services, billable Google APIs, ads, billing account changes). Read-only
inspect is the default. If spend risk is unclear: **stop** and ask Luipy.

### No API spam / ban risk (absolute)

Play / Google can **permanently ban** API access.

- Minimum calls. Prefer cache. No polling. No agent retry loops.
- **On failure: stop** and report once — do not re-spam edits/list/enable.
- CLI bounded backoff for transients only; never wrap with more retries.
- One ephemeral edit per read batch when possible; always delete it.

### Other

- **No secrets on Discord** (tokens, SA JSON, `.env`).
- **Read-only:** never `edits.commit`, never upload, never publish from this skill.
- Ephemeral edits: create → GET → **DELETE** (always). Do not leave open edits.
- Prefer `--package` when not Helio-3 (still Luipy apps only).

## Related

- Catalog: `contexts/google-luipy/CONTEXT.md`
- Foundation: skill `google-cloud`
- Android Vitals / crash-ANR: skill `google-play-reporting`
- Details: `reference.md`
- Redmine hub: `#8066`
