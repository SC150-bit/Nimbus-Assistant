"""The same tools as an MCP server over stdio.

    python -m app.mcp_server

Point any MCP client at that command (see the README for a config snippet).
"""
from mcp.server.fastmcp import FastMCP

from . import config
from .rag import Retriever
from .tools import execute_tool

mcp = FastMCP("nimbus-knowledge")
_retriever = Retriever(config.DOCS_DIR)


@mcp.tool()
def search_knowledge_base(query: str) -> str:
    """Search company policies (HR, security, expenses, refunds)."""
    return execute_tool("search_knowledge_base", {"query": query}, _retriever)


@mcp.tool()
def calculate(expression: str) -> str:
    """Evaluate an arithmetic expression safely."""
    return execute_tool("calculate", {"expression": expression}, _retriever)


@mcp.tool()
def get_order_status(order_id: str) -> str:
    """Look up an order by ID (e.g. ORD-1001)."""
    return execute_tool("get_order_status", {"order_id": order_id}, _retriever)


if __name__ == "__main__":
    mcp.run()
