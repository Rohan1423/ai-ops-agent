"""Tool loading. The agent gets its tools either through the MCP server (USE_MCP=true)
or from in-process LangChain tools wrapping the same service functions."""
import asyncio
import logging
from typing import List

from langchain_core.tools import BaseTool, StructuredTool

from ..config import settings
from ..services.business import ALL_TOOLS

log = logging.getLogger("agent.tools")


def local_tools() -> List[BaseTool]:
    return [
        StructuredTool.from_function(coroutine=fn, name=fn.__name__, description=(fn.__doc__ or "").strip())
        for fn in ALL_TOOLS
    ]


async def mcp_tools() -> List[BaseTool]:
    from langchain_mcp_adapters.client import MultiServerMCPClient

    client = MultiServerMCPClient(
        {"business": {"url": settings.mcp_url, "transport": "streamable_http"}}
    )
    return await client.get_tools()


async def load_tools() -> List[BaseTool]:
    if settings.use_mcp:
        for attempt in range(1, 6):
            try:
                tools = await mcp_tools()
                log.info("Loaded %d tools via MCP (%s)", len(tools), settings.mcp_url)
                return tools
            except Exception as exc:  # MCP server may still be booting
                log.warning("MCP not ready (attempt %d): %s", attempt, exc)
                await asyncio.sleep(2 * attempt)
        if settings.environment == "production":
            raise RuntimeError("MCP is enabled but unavailable; refusing local-tool fallback")
        log.error("MCP unavailable, falling back to in-process tools")
    return local_tools()
