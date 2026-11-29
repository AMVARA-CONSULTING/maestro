# Google Play — reference

## Ownership

**Luipy only** (Helio-3 and other Luipy-linked Play apps). Catalog `google-luipy`.
Never Amvara Play accounts or packages.

## No real spend (absolute)

Never publish, buy, or enable paid Play/GCP paths that incur charges. Default
read-only. Unclear spend risk → stop and ask Luipy.

## No API spam / ban risk (absolute)

On failure: stop. No polling / no agent retry storms. Play API bans are real.

## Authentication

1. Same SA JSON as google-cloud: `data/secrets/google/maestro-agent-516111.json`.
2. CLI builds a JWT assertion with scope `https://www.googleapis.com/auth/androidpublisher` and exchanges it at `https://oauth2.googleapis.com/token`.
3. Access tokens cached under `data/secrets/google/cache/play/androidpublisher_token.json` (mode `600`, refresh ~1h).
4. Plain `gcloud auth print-access-token` is **not** enough (missing Play scope).

Play Console must list the SA as a user with app access (Luipy completed this for Helio-3), including permission to release to **testing** tracks for `upload-bundle`.

## Ephemeral edits (reads)

Most store/release GETs require an **edit** id:

1. `POST /applications/{package}/edits`
2. `GET …/edits/{editId}/…`
3. `DELETE …/edits/{editId}`

Read paths **never** call `…:commit`. Deleting the edit discards it. This does not publish or change the live store listing.

## Testing upload (writes)

Command: `upload-bundle` (requires `--yes`).

1. Validate AAB path / size / `.aab` suffix
2. Refuse `production`; allow only `internal` | `alpha` | `beta`
3. Without `--yes`: print JSON plan and exit (no Play write)
4. With `--yes`:
   1. `POST …/edits`
   2. Media `POST` upload to `…/upload/androidpublisher/v3/…/bundles?uploadType=media`
   3. `PUT …/tracks/{track}` with versionCodes + status
   4. `POST …/edits/{editId}:commit` (unless `--no-commit`)
   5. On failure before commit: best-effort `DELETE` edit

Default `--status` is `draft` (appears in Console without rolling out to testers).
Use `--status completed` only when Luipy asks to roll out on that testing track.

Closed testing in Play Console maps to track **`alpha`**.

## CLI map

| Command | HTTP | Notes |
|---------|------|-------|
| `whoami` | token exchange | No Play app call beyond token |
| `doctor` | reviews + edit/details/tracks + inapp probe | Validation |
| `details` | GET edits/details | Cached 5m |
| `tracks` [`--track`] | GET edits/tracks | Cached 5m (list) |
| `listings` [`--language`] | GET edits/listings | Cached 5m (list) |
| `bundles` [`--limit`] | GET edits/bundles | |
| `apks` | GET edits/apks | Often empty for AAB-only apps |
| `reviews` | GET reviews | Pagination via `--token` |
| `upload-bundle` | media upload + track PUT + commit | Testing tracks; `--yes` required |
| `capabilities` | local table | No API call |

## Helio-3 validation (read-only)

Package: `es.ldeluipy.helio3`

Observed with Maestro SA:

* details → `defaultLanguage=en-US`, contact website/email present
* tracks → `production`, `beta`, `alpha` (with releases), `internal`
* listings → `en-US`, `es-ES` (and any others returned by list)
* bundles → multiple versionCodes
* reviews → empty object / no reviews page
* `inappproducts` → blocked (“migrate to the new publishing API”)
* `purchases/voidedpurchases` → 401 insufficient permissions

## Caching / retries

| Cache | TTL |
|-------|-----|
| Play access token | ~expires_in − 60s |
| details / tracks list / listings list | 5 minutes |

Transient HTTP 429/5xx → up to 4 retries with exponential backoff (`1.5s * 2^n`).
AAB media upload uses a longer timeout (600s).

## Missing permissions / manual actions

| Gap | Action |
|-----|--------|
| Finance / voided purchases | Grant finance-related Play permission if Luipy wants order void reads |
| In-app products API | Use new monetization APIs when wired; or Console UI |
| Other apps | Invite SA on each Play app (or account-level) before `--package` works |
| Production upload | Hard refuse in CLI; Console UI only unless Luipy asks for a future change |

## Examples

```bash
python3 /root/bots/maestro/scripts/google_play.py doctor --package es.ldeluipy.helio3
python3 /root/bots/maestro/scripts/google_play.py tracks --track alpha
python3 /root/bots/maestro/scripts/google_play.py listings --language es-ES
python3 /root/bots/maestro/scripts/google_play.py upload-bundle \
  --aab /path/Helio-3.aab --track alpha
python3 /root/bots/maestro/scripts/google_play.py upload-bundle \
  --aab /path/Helio-3.aab --track alpha --status draft --yes
```

## Agent rules

1. Never call `upload-bundle --yes` unless Luipy explicitly asked to upload in that turn
2. Prefer `--status draft` unless they asked to roll out to testers
3. Never target `production`
4. Do not spam retries on failure
