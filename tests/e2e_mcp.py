"""End-to-end check with the official MCP client against a running server.

Run the server first, then:  python tests/e2e_mcp.py http://localhost:8000 <token>
"""
import asyncio
import json
import sys

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


async def main(base: str, token: str):
    url = f"{base}/mcp?token={token}"
    async with streamablehttp_client(url) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            print("tools:", [t.name for t in tools.tools])

            result = await session.call_tool("add_expenses", {"receipts": [
                {"merchant": "Uber", "amount": 342.5, "currency": "INR", "date": "2026-11-26", "category": "Travel", "notes": "Airport ride"},
                {"merchant": "Starbucks", "amount": 480, "category": "Meals"},
            ]})
            print("add_expenses ->", result.content[0].text[:300])

            result = await session.call_tool("get_summary", {})
            print("get_summary ->", result.content[0].text)

            bad = await session.call_tool("add_expense", {"merchant": "X", "amount": -5})
            print("bad amount isError:", bad.isError, "|", bad.content[0].text[:120])

    async with streamablehttp_client(f"{base}/mcp?token=wrong") as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            denied = await session.call_tool("list_expenses", {})
            print("wrong token isError:", denied.isError, "|", denied.content[0].text[:120])


asyncio.run(main(sys.argv[1], sys.argv[2]))
