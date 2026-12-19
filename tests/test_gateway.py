import asyncio
import os
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

try:
    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client
    import uvicorn
except ImportError:
    ClientSession = None

from artifact_bench.store import Shelf

@unittest.skipIf(ClientSession is None, "Install the optional MCP SDK to test the gateway.")
class GatewayTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from artifact_bench.gateway import create_gateway
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.shelf = Shelf(Path(self.tmp.name) / "test.sqlite3")
        self.token = "fixture-token-for-remote-publisher-only"
        self.auth = {"Authorization":"Bearer " + self.token}
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        self.base = f"http://127.0.0.1:{port}"
        gate = create_gateway(self.shelf, self.token, [f"127.0.0.1:{port}"])
        self.server = uvicorn.Server(uvicorn.Config(gate, log_level="error", lifespan="on", access_log=False))
        self.thread = threading.Thread(target=self.server.run, kwargs={"sockets":[sock]}, daemon=True)
        self.thread.start()
        self.addAsyncCleanup(self.stop_gateway)
        async with asyncio.timeout(10):
            while not self.server.started:
                await asyncio.sleep(0.02)

    async def stop_gateway(self):
        self.server.should_exit = True
        await asyncio.to_thread(self.thread.join, 5)

    async def test_rest_is_publish_only_and_deduplicates(self):
        async with httpx.AsyncClient(base_url=self.base, trust_env=False) as client:
            url = "/v1/artifacts"
            data = {"title":"Launch", "kind":"text", "content":"New from an AI", "request_id":"unique-request-1"}
            self.assertEqual((await client.post(url, json=data)).status_code, 401)
            self.assertEqual((await client.post(url, json=data, headers={**self.auth,"Origin":"https://example.test"})).status_code, 403)
            self.assertEqual((await client.get("/openapi.json")).status_code, 200)
            with patch("artifact_bench.store.MAX_REMOTE_DAILY", 1):
                one = await client.post(url, json=data, headers=self.auth)
                two = await client.post(url, json=data, headers=self.auth)
                other = await client.post(url, json={**data,"request_id":"unique-request-2"}, headers=self.auth)
            self.assertEqual(one.status_code, 201)
            self.assertEqual(two.status_code, 200)
            self.assertEqual(other.status_code, 429)
            self.assertEqual(one.json()["slug"], two.json()["slug"])
            self.assertTrue(two.json()["replayed"])
            self.assertEqual((await client.post(url, json={**data,"content":"Different"}, headers=self.auth)).status_code, 400)
            self.assertEqual((await client.get(url, headers=self.auth)).status_code, 405)
            self.assertEqual((await client.get("/api/v1/artifacts", headers=self.auth)).status_code, 404)
            self.assertEqual(len(self.shelf.list()), 1)

    async def test_mcp_streamable_http_exposes_create_only(self):
        async with httpx.AsyncClient(headers=self.auth, trust_env=False) as http:
            async with streamable_http_client(self.base + "/mcp", http_client=http) as (read, write, _):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    self.assertEqual([t.name for t in (await session.list_tools()).tools], ["create_artifact"])
                    result = await session.call_tool("create_artifact", {"title":"App output","kind":"markdown",
                        "content":"# From MCP","request_id":"mcp-launch-123"})
                    self.assertFalse(result.isError, result)
                    self.assertEqual(self.shelf.list()[0]["title"], "App output")
