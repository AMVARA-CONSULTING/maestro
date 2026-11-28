---
name: google-play-reporting
description: >-
  Luipy-only Google Play Developer Reporting / Android Vitals (Helio-3
  es.ldeluipy.helio3). Never Amvara. Crash/ANR rates, error issues, stack traces,
  anomalies, release filters, version comparisons. Use when Luipy asks about
  Play vitals, crash rate, ANR, Play reporting, Activa Google Play Reporting, or
  catalog google-luipy. Strictly read-only. No real spend. No API spam.
disable-model-invocation: true
---

# Google Play Developer Reporting (Luipy)

Opt-in. Load when Luipy names **Play Reporting** / **Android Vitals** / **crash rate** / **ANR** / **Activa Google Play Reporting**, binds **`google-luipy`**, or asks for Helio-3 vitals via API.

Not an MCP server. **Skill + helper CLI** on lu-zero. Reuses **google-cloud** Luipy SA (same Play Console user as `google-play`). Scope:

`https://www.googleapis.com/auth/playdeveloperreporting`

(Not `androidpublisher` — that scope alone returns `ACCESS_TOKEN_SCOPE_INSUFFICIENT`.)

## Ownership

| Item | Owner |
|------|-------|
| Play apps linked to Maestro SA | **Luipy** |
| Default package `es.ldeluipy.helio3` | **Luipy** (Helio-3) |
| Catalog | **`google-luipy`** |
| Never | Amvara Play apps |

## Defaults

| Item | Value |
|------|-------|
| Package | `es.ldeluipy.helio3` (`GOOGLE_PLAY_DEFAULT_PACKAGE`) |
| API | `playdeveloperreporting.googleapis.com` v1beta1 |
| CLI | `scripts/google_play_reporting.py` |

## CLI

```bash
python3 /root/bots/maestro/scripts/google_play_reporting.py doctor
python3 /root/bots/maestro/scripts/google_play_reporting.py apps
python3 /root/bots/maestro/scripts/google_play_reporting.py releases
python3 /root/bots/maestro/scripts/google_play_reporting.py crash --days 28
python3 /root/bots/maestro/scripts/google_play_reporting.py anr --days 28
python3 /root/bots/maestro/scripts/google_play_reporting.py query --metric-set slow_start --days 28
python3 /root/bots/maestro/scripts/google_play_reporting.py issues --days 28
python3 /root/bots/maestro/scripts/google_play_reporting.py reports --days 28 --summary
python3 /root/bots/maestro/scripts/google_play_reporting.py anomalies
python3 /root/bots/maestro/scripts/google_play_reporting.py compare --version-a 13 --version-b 14 --metric-set crash --days 28
```

Filters (where supported): `--version-code`, `--api-level`, `--device-model`, or raw `--filter`. Dimensions: `--dimensions versionCode,apiLevel,deviceModel`.

## Safety

- **Read-only:** never publish, upload, edit tracks, or change Play permissions.
- **No real spend** (absolute).
- **No API spam:** cache, pagination bounded, **stop on failure**.

## Empty data vs errors

| Symptom | Meaning |
|---------|---------|
| HTTP 200, `data_status=empty` | Access OK; no rows (low traffic / no crashes) |
| `PERMISSION` / 403 | SA not linked or wrong scope |
| `UNSUPPORTED` / 404 | Metric set not available for app |

## Related

- Catalog: `contexts/google-luipy/CONTEXT.md`
- Store reads: `google-play` (`androidpublisher`)
- Foundation: `google-cloud`
- Details: `reference.md`
- Redmine: `#8066`
