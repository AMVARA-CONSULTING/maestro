# Google Analytics GA4 — reference

## Ownership

**Luipy only** under catalog `google-luipy`. Never Amvara GA4.

## No real spend / no API spam

Never enable billing. On hard failure: **stop** (permanent ban risk). CLI only
bounded transient backoff.

## Auth

- SA: `maestro@maestro-agent-516111.iam.gserviceaccount.com`
- Scope: `analytics.readonly` only (no write scope)
- APIs: `analyticsdata.googleapis.com`, `analyticsadmin.googleapis.com`

## Endpoints

| Op | HTTP |
|----|------|
| List access | `GET …/v1beta/accountSummaries` |
| Metadata | `GET …/v1beta/{property}/metadata` |
| Report | `POST …/v1beta/{property}:runReport` |
| Realtime | `POST …/v1beta/{property}:runRealtimeReport` |

Property id form: `properties/123456789`.

## Presets

| Command | Typical dims | Typical metrics |
|---------|--------------|-----------------|
| `traffic` | date | sessions, totalUsers, newUsers, engagedSessions, bounceRate |
| `acquisition` | sessionDefaultChannelGroup, sessionSource, sessionMedium | sessions, totalUsers, engagedSessions |
| `pages` | pagePath, pageTitle | screenPageViews, sessions, averageSessionDuration |
| `events` | eventName | eventCount, totalUsers |
| `ecommerce` | itemName | itemsViewed, itemsAddedToCart, itemsPurchased, itemRevenue |
| `realtime` | unifiedScreenName, country | activeUsers |

Override with `--dimensions` / `--metrics`. `--compare` adds a previous equal-length date range.

## Serralleria

| Field | Value |
|-------|--------|
| Display name | Serralleria Solidària - Web |
| Account | `accounts/415903428` |
| Property | `properties/563805692` |
| Measurement ID | `G-TS9QP8HY4H` |
| Stream (docs) | Serralleria Solidària - E-commerce |
| Registry | `config/google/ga4_properties.json` |

## Limitations

- Admin `accountSummaries` empty ⇒ cannot auto-discover numeric property id; fill registry/`GOOGLE_ANALYTICS_PROPERTY_ID`.
- Ecommerce metrics empty if no purchases / consent-gated events.
- API returns top rows / sampled data under high volume.
- GTM container inspection is skill `google-tag-manager` (not this GA4 skill).

## Examples

```bash
python3 /root/bots/maestro/scripts/google_analytics.py properties --refresh
python3 /root/bots/maestro/scripts/google_analytics.py traffic --property properties/NNNN --days 28 --compare
python3 /root/bots/maestro/scripts/google_analytics.py pages --property serralleria --start 2026-11-01 --end 2026-11-28 --limit 20
```
