# FEAT-0-20261212-3003-http-auth-health

## Meta
- **Depends on:** 3002 · **P0** · watch `sentinel-vema-maestro-gateway-20261212`

## One-sentence diff
Loopback-only aiohttp adapter + bearer token auth mapping to Maestro `owner_id`, started inside the live Maestro bot process.

## Plan
- `maestro/vema/http_server.py` + `auth.py`
- Bind `127.0.0.1` only; settings `VEMA_HTTP_*` / `.env`
- Share bot's `SessionStore` + `ThreadQueueManager`
- Routes: `GET /vema/v1/health`, `POST /vema/v1/query`
- Preserve Discord behavior (no regression)

## Acceptance Criteria
- [x] Unauthorized → 401
- [x] Authorized query works
- [x] Non-loopback bind refused
- [x] Health when up; clear failure if disabled
