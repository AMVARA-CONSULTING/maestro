"""Loopback aiohttp adapter for VEMA Request Gateway."""

from __future__ import annotations

import logging
from typing import Any

from aiohttp import web

from maestro.vema.auth import VemaAuth
from maestro.vema.gateway import RequestGateway
from maestro.vema.types import VemaRequest

logger = logging.getLogger(__name__)

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})


class VemaBindError(ValueError):
    """Raised when bind host is not loopback."""


def assert_loopback_bind(host: str) -> str:
    h = (host or "").strip() or "127.0.0.1"
    if h not in LOOPBACK_HOSTS:
        raise VemaBindError(
            f"VEMA HTTP must bind loopback only (got {host!r}); "
            "use SSH LocalForward from the Mac"
        )
    return h


def create_app(*, gateway: RequestGateway, auth: VemaAuth) -> web.Application:
    app = web.Application()
    app["vema_gateway"] = gateway
    app["vema_auth"] = auth

    async def health(_request: web.Request) -> web.Response:
        gw: RequestGateway = _request.app["vema_gateway"]
        resp = await gw.handle(
            VemaRequest(kind="query", owner_id=0, op="health")
        )
        # Health is unauthenticated but reveals no secrets.
        return web.json_response(resp.to_dict())

    async def query(request: web.Request) -> web.Response:
        principal = _require_auth(request)
        if principal is None:
            return web.json_response(
                {"ok": False, "state": "failed", "message": "unauthorized"},
                status=401,
            )
        try:
            body = await request.json()
        except Exception:
            return web.json_response(
                {"ok": False, "state": "failed", "message": "invalid JSON"},
                status=400,
            )
        try:
            req = VemaRequest.from_mapping(body, owner_id=principal.owner_id)
        except ValueError as e:
            return web.json_response(
                {"ok": False, "state": "failed", "message": str(e)},
                status=400,
            )
        if req.kind != "query":
            return web.json_response(
                {
                    "ok": False,
                    "state": "failed",
                    "message": "use POST /vema/v1/work for kind=work",
                },
                status=400,
            )
        gw: RequestGateway = request.app["vema_gateway"]
        resp = await gw.handle(req)
        return web.json_response(resp.to_dict())

    async def work(request: web.Request) -> web.Response:
        principal = _require_auth(request)
        if principal is None:
            return web.json_response(
                {"ok": False, "state": "failed", "message": "unauthorized"},
                status=401,
            )
        try:
            body = await request.json()
        except Exception:
            return web.json_response(
                {"ok": False, "state": "failed", "message": "invalid JSON"},
                status=400,
            )
        try:
            if isinstance(body, dict) and "kind" not in body:
                body = {**body, "kind": "work"}
            req = VemaRequest.from_mapping(body, owner_id=principal.owner_id)
        except ValueError as e:
            return web.json_response(
                {"ok": False, "state": "failed", "message": str(e)},
                status=400,
            )
        if req.kind != "work":
            return web.json_response(
                {
                    "ok": False,
                    "state": "failed",
                    "message": "kind must be work",
                },
                status=400,
            )
        gw: RequestGateway = request.app["vema_gateway"]
        resp = await gw.handle(req)
        status = 200 if resp.ok or resp.state == "need_clarification" else 400
        return web.json_response(resp.to_dict(), status=status)

    async def events(request: web.Request) -> web.Response:
        principal = _require_auth(request)
        if principal is None:
            return web.json_response(
                {"ok": False, "state": "failed", "message": "unauthorized"},
                status=401,
            )
        try:
            after = int(request.rel_url.query.get("after") or 0)
        except (TypeError, ValueError):
            after = 0
        try:
            limit = int(request.rel_url.query.get("limit") or 100)
        except (TypeError, ValueError):
            limit = 100
        gw: RequestGateway = request.app["vema_gateway"]
        rows = await gw.list_events(
            owner_id=principal.owner_id, after=after, limit=limit
        )
        return web.json_response({"ok": True, "events": rows})

    app.router.add_get("/vema/v1/health", health)
    app.router.add_post("/vema/v1/query", query)
    app.router.add_post("/vema/v1/work", work)
    app.router.add_get("/vema/v1/events", events)
    return app


def _require_auth(request: web.Request) -> Any:
    auth: VemaAuth = request.app["vema_auth"]
    return auth.authenticate(request.headers.get("Authorization"))


class VemaHttpServer:
    """Lifecycle wrapper started inside MaestroBot.setup_hook."""

    def __init__(
        self,
        *,
        gateway: RequestGateway,
        auth: VemaAuth,
        host: str = "127.0.0.1",
        port: int = 8765,
    ) -> None:
        self.gateway = gateway
        self.auth = auth
        self.host = assert_loopback_bind(host)
        self.port = int(port)
        self._runner: web.AppRunner | None = None
        self._site: web.TCPSite | None = None

    @property
    def enabled(self) -> bool:
        return self.auth.configured

    async def start(self) -> None:
        if not self.enabled:
            logger.info("VEMA HTTP disabled (no token / owner)")
            return
        assert_loopback_bind(self.host)
        app = create_app(gateway=self.gateway, auth=self.auth)
        self._runner = web.AppRunner(app, access_log=None)
        await self._runner.setup()
        self._site = web.TCPSite(self._runner, self.host, self.port)
        await self._site.start()
        logger.info(
            "VEMA HTTP listening on http://%s:%s/vema/v1/health",
            self.host,
            self.port,
        )

    async def stop(self) -> None:
        if self._runner is not None:
            await self._runner.cleanup()
            self._runner = None
            self._site = None
            logger.info("VEMA HTTP stopped")
