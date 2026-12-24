"""Bind one trusted, already authorized action to one tool instance."""

from copy import deepcopy
from dataclasses import asdict
from typing import Any

from .engine import Contract, Fence, Intent, Provider


def bind(
    fence: Fence, intent: Intent, approved: dict, contract: Contract, provider: Provider
):
    """Freeze arguments before exposing the tool. Re-authorize for each session."""
    args = deepcopy(approved)

    def execute() -> dict[str, Any]:
        """Execute the approved action. A review result requires reconciliation."""
        return asdict(fence.execute(intent, args, contract, provider))

    return execute


def langchain_tool(fence, intent, approved, contract, provider):
    from langchain_core.tools import StructuredTool

    return StructuredTool.from_function(
        bind(fence, intent, approved, contract, provider), name=intent.tool
    )


def mcp_server(fence, intent, approved, contract, provider):
    """One private FastMCP instance per approved operation. Use stdio locally."""
    from mcp.server.fastmcp import FastMCP

    server = FastMCP("ReplayFence")
    server.add_tool(bind(fence, intent, approved, contract, provider), name=intent.tool)
    return server
