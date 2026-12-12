"""Unit checks for VEMA HTTP auth + loopback bind (FEAT 3003/3006)."""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from aiohttp import ClientSession, web  # noqa: E402

from maestro.catalog import CatalogIndex  # noqa: E402
from maestro.sessions import SessionStore  # noqa: E402
from maestro.thread_queue import ThreadQueueManager  # noqa: E402
from maestro.vema.auth import VemaAuth  # noqa: E402
from maestro.vema.events import EventLog  # noqa: E402
from maestro.vema.gateway import RequestGateway  # noqa: E402
from maestro.vema.http_server import (  # noqa: E402
    VemaBindError,
    assert_loopback_bind,
    create_app,
)
from maestro.vema.ledger import RequestLedger  # noqa: E402


def _gateway(tmp: Path) -> RequestGateway:
    return RequestGateway(
        store=SessionStore(tmp / "sessions.json"),
        catalog=CatalogIndex(local_host="lu-zero", hosts={}),
        queues=ThreadQueueManager(),
        ledger=RequestLedger(tmp / "ledger.json"),
        events=EventLog(tmp / "events.json"),
        version="test",
    )


class BindTests(unittest.TestCase):
    def test_non_loopback_refused(self) -> None:
        with self.assertRaises(VemaBindError):
            assert_loopback_bind("0.0.0.0")
        self.assertEqual(assert_loopback_bind("127.0.0.1"), "127.0.0.1")


class HttpAuthTests(unittest.TestCase):
    def test_unauthorized_and_authorized_query(self) -> None:
        async def _run() -> None:
            with tempfile.TemporaryDirectory() as td:
                tmp = Path(td)
                gw = _gateway(tmp)
                auth = VemaAuth(token="secret-token", owner_id=7)
                app = create_app(gateway=gw, auth=auth)
                runner = web.AppRunner(app)
                await runner.setup()
                site = web.TCPSite(runner, "127.0.0.1", 0)
                await site.start()
                try:
                    sockets = list(site._server.sockets)  # type: ignore[attr-defined]
                    port = sockets[0].getsockname()[1]
                    base = f"http://127.0.0.1:{port}"
                    async with ClientSession() as session:
                        async with session.get(f"{base}/vema/v1/health") as resp:
                            self.assertEqual(resp.status, 200)
                            body = await resp.json()
                            self.assertTrue(body["ok"])
                        async with session.post(
                            f"{base}/vema/v1/query",
                            json={"kind": "query", "op": "list_projects"},
                        ) as resp:
                            self.assertEqual(resp.status, 401)
                        async with session.post(
                            f"{base}/vema/v1/query",
                            json={"kind": "query", "op": "list_projects"},
                            headers={"Authorization": "Bearer secret-token"},
                        ) as resp:
                            self.assertEqual(resp.status, 200)
                            body = await resp.json()
                            self.assertTrue(body["ok"])
                            self.assertIn("projects", body["data"])
                        async with session.get(
                            f"{base}/vema/v1/events?after=0",
                            headers={"Authorization": "Bearer secret-token"},
                        ) as resp:
                            self.assertEqual(resp.status, 200)
                            body = await resp.json()
                            self.assertTrue(body["ok"])
                finally:
                    await runner.cleanup()

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
