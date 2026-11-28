# Google Play Developer Reporting — reference

## Ownership

**Luipy only** under catalog `google-luipy`. Never Amvara Play apps.

## Auth

- SA: `maestro@maestro-agent-516111.iam.gserviceaccount.com`
- Scope: `https://www.googleapis.com/auth/playdeveloperreporting`
- Linked via Play Console Users and permissions (same SA as `google-play`)
- API: `playdeveloperreporting.googleapis.com` (v1beta1)

## Metric sets (`--metric-set`)

| Id | Resource | Default metrics |
|----|----------|-----------------|
| `crash` | crashRateMetricSet | crashRate, userPerceivedCrashRate |
| `anr` | anrRateMetricSet | anrRate, userPerceivedAnrRate |
| `slow_start` | slowStartRateMetricSet | slowStartRate |
| `lmk` | lmkRateMetricSet | lmkRate |
| `excessive_wakeup` | excessiveWakeupRateMetricSet | excessiveWakeupRate |
| `stuck_wakelock` | stuckBackgroundWakelockRateMetricSet | stuckBackgroundWakelockRate |
| `slow_rendering` | slowRenderingRateMetricSet | slowRenderingRate |
| `error_counts` | errorCountMetricSet | errorReportCount, distinctUsers (+ required dim `reportType`; default agg HOURLY) |
| `anon_rss` | anonRssAndSwapMemoryUsageMetricSet | (pass `--metrics`) |
| `bitmap_memory` | bitmapMemoryUsageMetricSet | (pass `--metrics`) |

## Commands

| Command | Purpose |
|---------|---------|
| `doctor` | Token, API enabled, apps:search, releases, crash/anr/error probes |
| `apps` | Accessible apps |
| `releases` | Tracks + serving versionCodes |
| `metric-set` | Freshness metadata |
| `query` / `crash` / `anr` | Timeseries query |
| `issues` | Error issues |
| `reports` | Error reports / stack traces (`reportText`) |
| `anomalies` | Detected anomalies |
| `compare` | Same window, two `versionCode` filters |

## Filters / dimensions

- `--version-code N` → `versionCode = N`
- `--api-level N` → `apiLevel = N`
- `--device-model "Pixel 7"` → `deviceModel = "Pixel 7"`
- `--dimensions versionCode,apiLevel,deviceModel`
- `--filter` raw AIP-style expression (AND-combined with the above)

## Comparisons

`compare --version-a 13 --version-b 14` runs two filtered queries. Empty on both
sides is **missing data**, not a failed compare.

## Limitations

- v1beta1 API; field names can evolve.
- Empty vitals common for low-install / early apps — not a permission error if
  `apps:search` and `metric-set` GET succeed.
- Memory metric sets may need explicit `--metrics` from Console docs.
- No write / publish / permission changes from this skill.
- Quotas: ~5 min cache; prefer `--days 28` and small `--limit`.

## Helio-3

| Field | Value |
|-------|--------|
| Package | `es.ldeluipy.helio3` |
| Display (API) | Helio-3 The Lab Incremental |
| Sibling skill | `google-play` (tracks/listings/reviews) |

## Examples

```bash
python3 /root/bots/maestro/scripts/google_play_reporting.py doctor
python3 /root/bots/maestro/scripts/google_play_reporting.py query \
  --metric-set crash --days 28 --dimensions versionCode --refresh
python3 /root/bots/maestro/scripts/google_play_reporting.py reports \
  --days 28 --summary --version-code 14
```
