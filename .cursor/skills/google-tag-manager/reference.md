# Google Tag Manager — reference

## Ownership

**Luipy only** under catalog `google-luipy`. Never Amvara GTM.

## No real spend / no API spam

Never enable billing. On hard failure: **stop** (permanent ban risk). CLI only
bounded transient backoff. Agents must not wrap the CLI in retry loops.

## Auth

- SA: `maestro@maestro-agent-516111.iam.gserviceaccount.com`
- Scope: `tagmanager.readonly` only (no write scope)
- API: `tagmanager.googleapis.com`

## Endpoints (v2)

| Op | HTTP |
|----|------|
| Accounts | `GET …/tagmanager/v2/accounts` |
| Containers | `GET …/accounts/{id}/containers` |
| Workspaces | `GET …/{container}/workspaces` |
| Tags / triggers / variables | `GET …/{workspace}/tags` (etc.) |
| Version headers | `GET …/{container}/version_headers` |
| Live version | `GET …/{container}/versions:live` |
| Version by id | `GET …/{container}/versions/{versionId}` |

Container path form: `accounts/N/containers/M`.

## Commands

| Command | Purpose |
|---------|---------|
| `doctor` | Token, API enabled, discovery, Serralleria probe + audit counts |
| `accounts` / `containers` / `workspaces` | Discovery |
| `tags` / `triggers` / `variables` / `folders` | Workspace entities (`--summary` for slim JSON) |
| `built_in_variables` | Workspace built-ins |
| `environments` | Live / Latest / custom environments |
| `versions` | Headers; `--live`; `--version ID` |
| `audit` | GA4 tags (`eventName`, `measurementId`/`destinationId`, ecommerce, `send_page_view`) + `consentSettings` |

## Serralleria

| Field | Value |
|-------|--------|
| Account | `accounts/6404266308` (Serralleria Solidària) |
| Container | `accounts/6404266308/containers/286345910` |
| Public ID | `GTM-KGM5ZJLJ` |
| Name | `serralleriasolidaria.cat` |
| Linked GA4 | `G-TS9QP8HY4H` |
| Registry | `config/google/gtm_containers.json` |

## Audit notes

- GA4 Event tags typically use type `gaawe`; config tags may use `googtag` / `dest_ga`.
- `consentSettings.consentStatus` (`needed` / `notNeeded` / …) and `consentType` list
  (e.g. `analytics_storage`) are summarized per tag.
- Consent Mode defaults on the **site** (banner / `gtag('consent', 'default', …)`) are
  **not** fully visible in GTM entity lists; audit covers container tag consent gating.

## Limitations

- Empty `accounts` ⇒ SA lacks GTM User Management read access; grant read and re-run.
- No GTM write / publish / Preview API in this skill.
- Live version payload can be large; prefer `--live --summary` or `audit`.
- Quotas: cache TTLs ~5 minutes; use `--refresh` sparingly.

## Examples

```bash
python3 /root/bots/maestro/scripts/google_tag_manager.py containers --refresh
python3 /root/bots/maestro/scripts/google_tag_manager.py audit --container GTM-KGM5ZJLJ --refresh
python3 /root/bots/maestro/scripts/google_tag_manager.py versions --container serralleria --live --summary
```
