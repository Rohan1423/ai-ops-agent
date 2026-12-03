"""MCP server exposing the business operations as tools.

Run:  python -m app.mcp_server.server        (streamable HTTP on :8001/mcp)
Any MCP client (this repo's LangGraph agent, Claude Desktop, Cursor, ...) can connect.
"""
from mcp.server.fastmcp import FastMCP

from ..services.business import ALL_TOOLS

mcp = FastMCP("business-ops", host="0.0.0.0", port=8001)

for fn in ALL_TOOLS:
    mcp.tool()(fn)

if __name__ == "__main__":
    mcp.run(transport="streamable-http")
