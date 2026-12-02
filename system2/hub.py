"""
MCP client side: starts the three servers over stdio, routes tool calls and keeps a trace of every call.
"""
import json
import os
import sys
from contextlib import AsyncExitStack
from pathlib import Path

from mcp import Client, StdioServerParameters
from mcp.client.stdio import get_default_environment

ROOT = Path(__file__).resolve().parent.parent

SERVERS = {
    "hr-records-server": "mcp_servers.records_server",
    "hr-analytics-server": "mcp_servers.analytics_server",
    "verification-log-server": "mcp_servers.log_server",
}
# The SDK starts servers with a minimal environment, so our own settings have to be passed on explicitly.
PASS_THROUGH = ("TALENT_DB_PATH", "TALENT_LOG_PATH")


class ToolFailed(RuntimeError):
    pass


class ToolHub:
    """async with ToolHub() as hub:  await hub.call("analyst", "get_record", record_id="M00001")"""

    def __init__(self):
        self._stack = AsyncExitStack()
        self._owner = {}          # tool name -> (server name, client)
        self.schemas = {}         # tool name -> {name, description, input_schema}
        self.trace = []

    async def __aenter__(self):
        env = get_default_environment()
        env.update({k: os.environ[k] for k in PASS_THROUGH if os.environ.get(k)})
        env["PYTHONIOENCODING"] = "utf-8"
        await self._stack.__aenter__()
        try:
            for server, module in SERVERS.items():
                params = StdioServerParameters(command=sys.executable, args=["-m", module], cwd=str(ROOT), env=env)
                client = await self._stack.enter_async_context(Client(params))
                for tool in (await client.list_tools()).tools:
                    self._owner[tool.name] = (server, client)
                    self.schemas[tool.name] = {"name": tool.name, "description": tool.description or "",
                                               "input_schema": tool.input_schema}
        except BaseException:
            await self._stack.__aexit__(*sys.exc_info())
            raise
        return self

    async def __aexit__(self, *exc):
        return await self._stack.__aexit__(*exc)

    async def call(self, agent: str, tool: str, /, **arguments) -> dict:
        if tool not in self._owner:
            raise ToolFailed(f"Unknown tool {tool!r}")
        server, client = self._owner[tool]
        entry = {"agent": agent, "server": server, "tool": tool, "args": arguments, "ok": False, "chars": 0}
        self.trace.append(entry)
        result = await client.call_tool(tool, arguments)
        if result.is_error:
            raise ToolFailed(result.content[0].text if result.content else f"{tool} failed")
        data = result.structured_content
        entry["ok"] = True
        entry["chars"] = len(json.dumps(data, ensure_ascii=False))
        return data
