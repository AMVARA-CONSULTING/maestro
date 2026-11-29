---
name: google-play
description: >-
  Luipy-only Google Play Developer API (Helio-3 es.ldeluipy.helio3 and other
  Luipy-linked apps). Never Amvara. Read tracks, listings, bundles, details,
  reviews via the Maestro SA. Gated AAB upload to testing tracks
  (internal/alpha/beta) with --yes. Use when Luipy asks about Google Play, Play
  Console API, Helio-3 store/release data, Activa Google Play, or catalog
  google-luipy. Read-only by default; never upload without explicit Luipy ask
  + --yes; never production.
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

| In scope | Out of scope / blocked |
|----------|------------------------|
| App details, tracks, listings, bundles, APKs, reviews | Production upload / production publish |
| Ephemeral edit create+delete (required for most reads) | Legacy `inappproducts` (migrate error) |
| `upload-bundle` to **testing** tracks (`internal`, `alpha`, `beta`) with `--yes` | Orders / voided purchases (permission missing) |
| Capability probe / doctor | Any write without `--yes` |

## Layout

| Layer | Role |
|-------|------|
| Skill + `reference.md` | When/how agents call Play safely |
| Catalog `google-luipy` | Bound-project CONTEXT |
| `scripts/google_play.py` | Read CLI + gated testing upload |
| `scripts/google_cloud.py` | Shared Luipy env / secrets |
| `data/secrets/google/` | SA JSON + token/response caches |

## Defaults

| Item | Value |
|------|-------|
| Host | `lu-zero` |
| Service account | `maestro@maestro-agent-516111.iam.gserviceaccount.com` |
| Default package | `es.ldeluipy.helio3` (Helio-3) |
| Env override | `GOOGLE_PLAY_DEFAULT_PACKAGE` |
| Closed testing (Console) | Track `alpha` |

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

### Testing upload (gated)

Requires an explicit Luipy ask **and** `--yes`. Default release status is `draft`.

```bash
# Dry plan only (no Play write):
python3 /root/bots/maestro/scripts/google_play.py upload-bundle \
  --aab /path/to/Helio-3.aab --track alpha

# Real upload to closed testing (alpha), draft release:
python3 /root/bots/maestro/scripts/google_play.py upload-bundle \
  --aab /path/to/Helio-3.aab --track alpha --status draft --yes

# Roll out to testers on that track:
python3 /root/bots/maestro/scripts/google_play.py upload-bundle \
  --aab /path/to/Helio-3.aab --track alpha --status completed \
  --note-en "Bug fixes" --note-es "Bug fixes" --yes
```

Allowed tracks: `internal`, `alpha`, `beta`. **`production` is hard-refused.**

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
- Upload creates one edit → upload → track update → commit (or delete edit on failure).

### Other

- **No secrets on Discord** (tokens, SA JSON, `.env`, keystore passwords).
- **Read-first.** Do not call `upload-bundle` unless Luipy explicitly asks to upload.
- Without `--yes`, print plan only (no Play write).
- Never upload to **production** from this skill/CLI.
- Prefer `--package` when not Helio-3 (still Luipy apps only).

## Related

- Catalog: `contexts/google-luipy/CONTEXT.md`
- Foundation: skill `google-cloud`
- Android Vitals / crash-ANR: skill `google-play-reporting`
- Details: `reference.md`
- Redmine hub: `#8066` / google-luipy doc `#8533`
