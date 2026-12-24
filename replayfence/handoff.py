"""Exercise MCP over stdio and LangChain against a lost HTTP booking reply."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
from pathlib import Path

from .demo import LocalBookings, booking_service
from .engine import Contract, Fence, Intent
from .frameworks import langchain_tool, mcp_server

_ACTION = Intent("handoff-lab", "order-42", "book_seat")


def _binding(path, port):
    # Lookup only. The journal may never repeat an uncertain POST.
    return (
        Fence(path),
        _ACTION,
        {"seat": "14A"},
        Contract("lookup-only", lookup=True),
        LocalBookings(port),
    )


async def _session(path, port):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    child = StdioServerParameters(
        command=sys.executable,
        args=["-m", "replayfence.handoff", "--serve", str(path), str(port)],
    )
    async with stdio_client(child) as streams, ClientSession(*streams) as client:
        await client.initialize()
        tools = (await client.list_tools()).tools
        if [tool.name for tool in tools] != [_ACTION.tool]:
            raise RuntimeError("Unexpected MCP tool list")
        result = await client.call_tool(_ACTION.tool, {})
        if result.isError or not result.structuredContent:
            raise RuntimeError("Missing structured MCP decision")
        return result.structuredContent


async def handoff(*, stale_once=False):
    """Run two successive MCP processes and a LangChain worker on one journal."""
    with (
        tempfile.TemporaryDirectory() as folder,
        booking_service(stale_once=stale_once) as (service, requests, rows),
    ):
        path = Path(folder) / "journal.sqlite"
        actions = []
        for _ in range(2):
            actions.append(
                await asyncio.wait_for(_session(path, service.port), timeout=30)
            )
        tool = langchain_tool(*_binding(path, service.port))
        actions.append(await tool.ainvoke({}))
        return {"actions": actions, "http": requests, "bookings": len(rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stale-once",
        action="store_true",
        help="hide the booking from the first lookup",
    )
    parser.add_argument("--serve", nargs=2, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.serve:
        path, port = args.serve
        mcp_server(*_binding(path, int(port))).run(transport="stdio")
        return
    print(json.dumps(asyncio.run(handoff(stale_once=args.stale_once)), indent=2))


if __name__ == "__main__":
    main()
