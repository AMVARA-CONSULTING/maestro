---
name: google-tag-manager
description: >-
  Luipy-only GTM read access (Serralleria Solidària container GTM-KGM5ZJLJ and
  other granted containers). Never Amvara. Discover accounts/containers/workspaces;
  list tags, triggers, variables, published versions; audit GA4 events and consent.
  Use when Luipy asks about Google Tag Manager, GTM, Activa Google Tag Manager, or
  catalog google-luipy. Strictly read-only; no create/update/publish. No real spend.
  No API spam.
disable-model-invocation: true
---

# Google Tag Manager (Luipy)

Opt-in. Load when Luipy names **Google Tag Manager** / **GTM** / **Activa Google Tag Manager**, binds **`google-luipy`**, or asks to inspect Serralleria / Luipy GTM containers via API.

Not an MCP server. **Skill + helper CLI** on lu-zero. Reuses **google-cloud** Luipy SA. Scope (read-only only):

`https://www.googleapis.com/auth/tagmanager.readonly`

## Ownership

| Item | Owner |
|------|-------|
| GTM accounts/containers granted to Maestro SA | **Luipy** |
| Catalog | **`google-luipy`** |
| Never | Amvara GTM containers |

## Defaults / registry

| Item | Value |
|------|-------|
| Serralleria public ID | `GTM-KGM5ZJLJ` |
| Registry | `config/google/gtm_containers.json` |
| Env | `GOOGLE_TAG_MANAGER_CONTAINER` (path, `GTM-…`, or alias) |

## CLI

```bash
python3 /root/bots/maestro/scripts/google_tag_manager.py doctor
python3 /root/bots/maestro/scripts/google_tag_manager.py containers
python3 /root/bots/maestro/scripts/google_tag_manager.py workspaces --container serralleria
python3 /root/bots/maestro/scripts/google_tag_manager.py tags --container GTM-KGM5ZJLJ --summary
python3 /root/bots/maestro/scripts/google_tag_manager.py triggers --container serralleria --summary
python3 /root/bots/maestro/scripts/google_tag_manager.py variables --container serralleria --summary
python3 /root/bots/maestro/scripts/google_tag_manager.py folders --container serralleria --summary
python3 /root/bots/maestro/scripts/google_tag_manager.py built_in_variables --container serralleria --summary
python3 /root/bots/maestro/scripts/google_tag_manager.py environments --container serralleria --summary
python3 /root/bots/maestro/scripts/google_tag_manager.py versions --container serralleria
python3 /root/bots/maestro/scripts/google_tag_manager.py versions --container serralleria --live --summary
python3 /root/bots/maestro/scripts/google_tag_manager.py audit --container serralleria
```

## Safety

- **Read-only:** never create/update/delete/publish tags, triggers, variables, workspaces, or versions.
- **No real spend** (absolute).
- **No API spam / ban risk:** minimum calls, cache, **stop on failure** (no retry storms).
- Prefer `--summary` for Discord-sized output.

## Related

- Catalog: `contexts/google-luipy/CONTEXT.md`
- Foundation: `google-cloud` (`tagmanager.googleapis.com`)
- GA4 reports: `google-analytics`
- Details: `reference.md`
- Redmine: `#8066` (Serra analytics docs also `#8465`)
