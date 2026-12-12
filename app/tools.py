"""The three tools the agent can call. The MCP server in mcp_server.py reuses these."""
import ast
import json
import operator as op

from . import config
from .guardrails import detect_injection
from .rag import Retriever

TOOL_SCHEMAS = [
    {
        "name": "search_knowledge_base",
        "description": "Search the company knowledge base (HR, security, expense and refund "
                       "policies). Use it for any policy or process question.",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "What to look for"}},
            "required": ["query"],
        },
    },
    {
        "name": "calculate",
        "description": "Evaluate an arithmetic expression exactly. Supports + - * / ** % and brackets.",
        "parameters": {
            "type": "object",
            "properties": {"expression": {"type": "string", "description": "e.g. (15/100)*2400"}},
            "required": ["expression"],
        },
    },
    {
        "name": "get_order_status",
        "description": "Look up a customer order by its ID, which looks like ORD-1234.",
        "parameters": {
            "type": "object",
            "properties": {"order_id": {"type": "string"}},
            "required": ["order_id"],
        },
    },
]

# fake order data, stands in for a real orders service
ORDERS = {
    "ORD-1001": {"status": "shipped", "carrier": "BlueDart", "eta": "3 days"},
    "ORD-1002": {"status": "delivered", "carrier": "Delhivery", "eta": "none"},
    "ORD-1003": {"status": "delayed", "carrier": "EcomExpress", "eta": "7 days", "reason": "weather"},
}

_OPS = {
    ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul,
    ast.Div: op.truediv, ast.Pow: op.pow, ast.Mod: op.mod,
}


def safe_eval(expression):
    """Do arithmetic by walking the AST, so there is no eval() anywhere."""

    def walk(node):
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            left, right = walk(node.left), walk(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 100:
                raise ValueError("exponent too large")
            return _OPS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -walk(node.operand)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.UAdd):
            return walk(node.operand)
        raise ValueError("unsupported expression")

    if len(expression) > 200:
        raise ValueError("expression too long")
    result = walk(ast.parse(expression.strip(), mode="eval"))
    if isinstance(result, float) and result.is_integer():
        return int(result)
    return round(result, 6)


def execute_tool(name, args, retriever: Retriever):
    """Run a tool and return a JSON string.

    Errors come back as {"error": ...} instead of being raised, so the model sees
    what went wrong and can try again or explain it.
    """
    try:
        if name == "search_knowledge_base":
            hits = retriever.search(args["query"], k=config.RETRIEVAL_TOP_K,
                                    min_score=config.RETRIEVAL_MIN_SCORE)
            # a document that tries to give the model orders gets dropped here
            hits = [(c, s) for c, s in hits if not detect_injection(c.text)]
            return json.dumps({"results": [
                {"source": c.source, "section": c.section, "text": c.text, "score": round(s, 3)}
                for c, s in hits
            ]})

        if name == "calculate":
            return json.dumps({"expression": args["expression"],
                               "result": safe_eval(args["expression"])})

        if name == "get_order_status":
            order_id = str(args["order_id"]).upper().strip()
            order = ORDERS.get(order_id)
            if order is None:
                return json.dumps({"error": f"order {order_id} not found"})
            return json.dumps({"order_id": order_id, **order})

        return json.dumps({"error": f"unknown tool {name}"})
    except Exception as exc:
        return json.dumps({"error": f"{type(exc).__name__}: {exc}"})
