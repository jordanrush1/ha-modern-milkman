"""Tests for companion MCP server tools, dry-run gating, credential store, and bearer auth."""

from __future__ import annotations

import asyncio
import importlib
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent


def _install_mcp_stubs() -> None:
    def _make(name: str) -> types.ModuleType:
        m = types.ModuleType(name)
        sys.modules[name] = m
        return m

    httpx = _make("httpx")
    httpx.AsyncClient = type("AsyncClient", (), {"__init__": lambda self, **_kw: None})
    httpx.Timeout = lambda v: v

    _make("mcp")
    _make("mcp.server")
    ff = _make("mcp.server.fastmcp")

    class _FakeFastMCP:
        def __init__(self, name, **kw):
            self.name = name
            self.settings = types.SimpleNamespace(
                host=kw.get("host", "0.0.0.0"),
                port=kw.get("port", 8104),
                log_level="INFO",
            )

        def tool(self):
            return lambda fn: fn

        def custom_route(self, *_a, **_kw):
            return lambda fn: fn

    ff.FastMCP = _FakeFastMCP
    ts = _make("mcp.server.transport_security")
    ts.TransportSecuritySettings = lambda **kw: kw

    _make("starlette")
    _make("starlette.requests").Request = object
    sr = _make("starlette.responses")

    class _JSONResponse:
        def __init__(self, content, status_code=200):
            self.content = content
            self.status_code = status_code

        async def __call__(self, _scope, _receive, send):
            await send({"type": "http.response.start", "status": self.status_code, "headers": []})
            await send({"type": "http.response.body", "body": json.dumps(self.content).encode()})

    sr.JSONResponse = _JSONResponse


class MCPServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        _install_mcp_stubs()
        sys.path.insert(0, str(REPO_ROOT / "mcp_server" / "src"))
        cls.client_mod = importlib.import_module("modern_milkman_mcp.client")
        cls.server_mod = importlib.import_module("modern_milkman_mcp.server")

    def test_credentials_save_and_load_0600(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old_dir = os.environ.get("MODERN_MILKMAN_DATA_DIR")
            old_u = os.environ.pop("MODERN_MILKMAN_USERNAME", None)
            old_p = os.environ.pop("MODERN_MILKMAN_PASSWORD", None)
            os.environ["MODERN_MILKMAN_DATA_DIR"] = tmp
            try:
                path = self.client_mod.save_credentials("u@example.com", "pw123")
                mode = path.stat().st_mode & 0o777
                self.assertEqual(mode, 0o600)
                u, p, b = self.client_mod.load_credentials()
                self.assertEqual(u, "u@example.com")
                self.assertEqual(p, "pw123")
                self.assertEqual(b, "https://themodernmilkman.co.uk/api")
            finally:
                if old_dir is None:
                    os.environ.pop("MODERN_MILKMAN_DATA_DIR", None)
                else:
                    os.environ["MODERN_MILKMAN_DATA_DIR"] = old_dir
                if old_u is not None:
                    os.environ["MODERN_MILKMAN_USERNAME"] = old_u
                if old_p is not None:
                    os.environ["MODERN_MILKMAN_PASSWORD"] = old_p

    def test_write_tools_dry_run_by_default(self) -> None:
        fake_snap = {
            "next_delivery_date": "2026-12-30",
            "next_items": [{"subscriptionItemId": 100, "productName": "Milk"}],
            "active_subscriptions": [{"subscriptionItemId": 100, "productName": "Milk"}],
        }
        calls = []

        async def _fake_fetch(**_kw):
            return fake_snap

        async def _fake_skip(d, ids, donate=False):
            calls.append(("skip", d, ids, donate))
            return {"ok": True}

        async def _fake_pause(f, t, ids, donate=False):
            calls.append(("pause", f, t, ids, donate))
            return {"ok": True}

        orig_fetch = self.server_mod.client.fetch_snapshot
        orig_skip = self.server_mod.client.skip_items
        orig_pause = self.server_mod.client.pause_items
        self.server_mod.client.fetch_snapshot = _fake_fetch
        self.server_mod.client.skip_items = _fake_skip
        self.server_mod.client.pause_items = _fake_pause
        try:
            r1 = asyncio.run(self.server_mod.mm_skip_delivery(confirm=False))
            self.assertTrue(r1["dry_run"])
            self.assertEqual(calls, [])

            r2 = asyncio.run(self.server_mod.mm_skip_delivery(donate=True, confirm=True))
            self.assertFalse(r2["dry_run"])
            self.assertEqual(calls, [("skip", "2026-12-30", [100], True)])

            r3 = asyncio.run(self.server_mod.mm_pause_holiday("2027-01-01", "2027-01-07", confirm=False))
            self.assertTrue(r3["dry_run"])
            self.assertEqual(len(calls), 1)
        finally:
            self.server_mod.client.fetch_snapshot = orig_fetch
            self.server_mod.client.skip_items = orig_skip
            self.server_mod.client.pause_items = orig_pause

    def test_bearer_auth_middleware(self) -> None:
        events = []

        async def _app(_scope, _receive, send):
            await send({"type": "http.response.start", "status": 200, "headers": []})

        mw = self.server_mod._BearerAuthMiddleware(_app, "topsecret")

        async def _send(ev):
            events.append(ev)

        # Missing token -> 401
        events.clear()
        asyncio.run(mw({"type": "http", "path": "/mcp", "headers": []}, None, _send))
        self.assertEqual(events[0]["status"], 401)

        # /healthz bypasses auth -> 200
        events.clear()
        asyncio.run(mw({"type": "http", "path": "/healthz", "headers": []}, None, _send))
        self.assertEqual(events[0]["status"], 200)

        # Valid bearer -> 200
        events.clear()
        asyncio.run(
            mw(
                {"type": "http", "path": "/mcp", "headers": [(b"authorization", b"Bearer topsecret")]},
                None,
                _send,
            )
        )
        self.assertEqual(events[0]["status"], 200)


if __name__ == "__main__":
    unittest.main()
