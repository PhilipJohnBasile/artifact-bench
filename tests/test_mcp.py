import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

try:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
except ImportError:
    ClientSession = None

@unittest.skipIf(ClientSession is None, "Install the optional MCP SDK to test the stdio transport.")
class McpTest(unittest.IsolatedAsyncioTestCase):
    async def test_publish_and_read_over_stdio(self):
        with TemporaryDirectory() as d:
            env = dict(os.environ, ARTIFACT_BENCH_DB=str(Path(d) / "test.sqlite3"))
            params = StdioServerParameters(command=sys.executable, args=["-m", "artifact_bench.agent"], env=env)
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as s:
                    await s.initialize()
                    self.assertIn("publish_artifact", {t.name for t in (await s.list_tools()).tools})
                    result = await s.call_tool("publish_artifact", {"title":"Demo","kind":"text","content":"From MCP"})
                    self.assertFalse(result.isError)
                    result = await s.call_tool("read_artifact", {"slug":"demo"})
                    self.assertFalse(result.isError)
                    self.assertIn("From MCP", json.dumps(result.model_dump(mode="json")))
