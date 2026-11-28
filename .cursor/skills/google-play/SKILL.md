---
name: google-play
description: >-
  Google Play Developer API for Maestro (Helio-3 and other linked apps):
  read tracks, listings, bundles, details, reviews via the Maestro service
  account. Use when Luipy asks about Google Play, Play Console API, Helio-3
  store listing, release tracks, or Activa Google Play. Read-only by default;
  never publish or upload without an explicit later write command.
disable-model-invocation: true
---

# Google Play (Maestro)

Opt-in. Load when Luipy names **Google Play** / **Play Console** / **Activa Google Play**, or asks about Helio-3 store/release data via API.

Not an MCP server. **Skill + helper CLI** on lu-zero. Reuses **google-cloud** credentials (`GOOGLE_APPLICATION_CREDENTIALS` + isolated `CLOUDSDK_CONFIG`). Issues a JWT access token with scope `https://www.googleapis.com/auth/androidpublisher` (gcloud ADC tokens lack this scope).

## Scope

| In scope (read) | Out of scope / blocked |
|-----------------|------------------------|
| App details, tracks, listings, bundles, APKs, reviews | Commit edit / upload AAB / publish |
| Ephemeral edit create+delete (required for most reads) | Legacy `inappproducts` (Play returns migrate error) |
| Capability probe / doctor | Orders / voided purchases (permission missing) |

Product integrations beyond read inspect stay future work.

## Layout

| Layer | Role |
|-------|------|
| Skill + `reference.md` | When/how agents call Play safely |
| `scripts/google_play.py` | Read CLI |
| `scripts/google_cloud.py` | Shared env / secret paths / harden |
| `data/secrets/google/` | SA JSON + token/response caches (gitignored) |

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

- **No secrets on Discord** (tokens, SA JSON, `.env`).
- **Read-only:** never `edits.commit`, never upload, never publish from this skill.
- Ephemeral edits: create → GET → **DELETE** (always). Do not leave open edits.
- Reuse caches (5m) and bounded retries; do not poll or spam Play quotas.
- Prefer `--package` when not Helio-3.

## Related

- Foundation: skill `google-cloud` (API enablement / GCP project).
- Details: `reference.md` in this skill directory.
- Redmine Maestro hub: `#8066`.
