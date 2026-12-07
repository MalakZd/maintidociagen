"""MCP protocol client. One stdio session per batch, with a bounded timeout."""
import asyncio
import json
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from .store import ROOT, MaintenanceStore


class MaintenanceClient:
    def __init__(self, store: MaintenanceStore, user="technicien-demo", timeout=30):
        self.store = store
        self.user = user
        self.timeout = timeout

    async def _exchange(self, calls):
        env = {**os.environ, "PYTHONUTF8": "1",
               "MAINTIDOC_MAINTENANCE_HOME": str(self.store.home.resolve()),
               "MAINTIDOC_MCP_CREDENTIAL": self.store.credential(self.user)}
        params = StdioServerParameters(command=sys.executable,
                                       args=["-m", "src.maintenance.server"], env=env, cwd=str(ROOT))
        refused = None
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                if calls is None:
                    return [tool.name for tool in (await session.list_tools()).tools]
                results = []
                for name, arguments in calls:
                    result = await session.call_tool(name, arguments)
                    if result.is_error:
                        # Do not reflect tool arguments or credentials in UI logs.
                        refused = name
                        break
                    data = result.structured_content
                    if data is None:
                        data = json.loads(next(c.text for c in result.content if c.type == "text"))
                    results.append(data)
        if refused:
            raise RuntimeError(f"MCP : l'outil {refused} a refusé la demande.")
        return results

    def call_many(self, calls):
        async def bounded():
            return await asyncio.wait_for(self._exchange(calls), timeout=self.timeout)
        return asyncio.run(bounded())

    def call(self, name, arguments):
        return self.call_many([(name, arguments)])[0]

    def list_tools(self):
        return self.call_many(None)
