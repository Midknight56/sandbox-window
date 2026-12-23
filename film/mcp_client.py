"""A short client for the plugin: start `sbw mcp`, list its tools, call one. Prints names and a few lines only."""
import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SBW = str(Path(sys.executable).parent / "sbw.exe")


async def main() -> int:
    params = StdioServerParameters(command=SBW, args=["mcp"])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            print(f"The plugin has {len(tools)} tools:")
            for tool in tools:
                print(f"  {tool.name}")
            pick = next(t for t in tools if t.name == "sandbox_list")
            args = {"kind": "opportunities"}
            print(f"\ncall {pick.name} {json.dumps(args)}")
            result = await session.call_tool(pick.name, args)
            body = json.loads("".join(getattr(c, "text", "") for c in result.content))
            rows = [r for r in body["rows"] if r.get("LifeCycle", {}).get("Stage") != "Closed Lost"]
            print("The first five open records it returned:")
            for r in rows[:5]:
                company = r.get("Customer", {}).get("Account", {}).get("CompanyName", "")
                print(f"  {r['Id']}  {r['LifeCycle']['Stage']:<21} {company}")
    return 0


sys.exit(asyncio.run(main()))
