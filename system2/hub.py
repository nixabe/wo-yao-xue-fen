"""
MCP client side: starts the three servers over stdio, routes tool calls and resource reads, and keeps a trace
of every one.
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
PASS_THROUGH = ("TALENT_DB_PATH", "TALENT_LOG_PATH", "TALENT_EXCLUDE_DIRECT")


class ToolFailed(RuntimeError):
    pass


class ToolHub:
    """async with ToolHub() as hub:  await hub.call("analyst", "get_record", record_id="M00001")"""

    def __init__(self, env: dict | None = None):
        self._env = dict(env or {})   # settings for this analysis only, e.g. {"TALENT_EXCLUDE_DIRECT": "1"}
        self._stack = AsyncExitStack()
        self._owner = {}          # tool name -> (server name, client)
        self.schemas = {}         # tool name -> {name, description, input_schema}
        self._resources = {}      # URI prefix (scheme://first-segment) -> (server name, client)
        self.resource_uris = []   # every URI and URI template the servers advertise
        self.trace = []

    async def __aenter__(self):
        env = get_default_environment()
        env.update({k: os.environ[k] for k in PASS_THROUGH if os.environ.get(k)})
        env.update(self._env)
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
                uris = [str(r.uri) for r in (await client.list_resources()).resources]
                uris += [t.uri_template for t in (await client.list_resource_templates()).resource_templates]
                for uri in uris:
                    self.resource_uris.append(uri)
                    self._resources[self._prefix(uri)] = (server, client)
        except BaseException:
            await self._stack.__aexit__(*sys.exc_info())
            raise
        return self

    async def __aexit__(self, *exc):
        return await self._stack.__aexit__(*exc)

    @staticmethod
    def _prefix(uri: str) -> str:
        scheme, _, rest = uri.partition("://")
        return f"{scheme}://{rest.split('/')[0]}"

    async def read(self, agent: str, uri: str) -> dict:
        """Read an MCP resource (application-controlled context, as opposed to a tool the model may choose)."""
        owner = self._resources.get(self._prefix(uri))
        if owner is None:
            raise ToolFailed(f"No server offers the resource {uri!r}")
        server, client = owner
        entry = {"agent": agent, "server": server, "kind": "resource", "tool": uri, "args": {}, "ok": False,
                 "chars": 0}
        self.trace.append(entry)
        result = await client.read_resource(uri, cache_mode="bypass")
        text = result.contents[0].text
        entry["ok"] = True
        entry["chars"] = len(text)
        return json.loads(text)

    async def call(self, agent: str, tool: str, /, **arguments) -> dict:
        if tool not in self._owner:
            raise ToolFailed(f"Unknown tool {tool!r}")
        server, client = self._owner[tool]
        entry = {"agent": agent, "server": server, "kind": "tool", "tool": tool, "args": arguments, "ok": False,
                 "chars": 0}
        self.trace.append(entry)
        result = await client.call_tool(tool, arguments)
        if result.is_error:
            raise ToolFailed(result.content[0].text if result.content else f"{tool} failed")
        data = result.structured_content
        entry["ok"] = True
        entry["chars"] = len(json.dumps(data, ensure_ascii=False))
        return data
