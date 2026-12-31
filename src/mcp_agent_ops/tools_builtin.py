"""Built-in demo tools (original, local, no network, no secrets)."""
from __future__ import annotations
import ast, operator, re
from .registry import ToolRegistry

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.Pow: operator.pow,
        ast.USub: operator.neg, ast.Mod: operator.mod}

def _eval(node):
    if isinstance(node, ast.Expression): return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.left), _eval(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand))
    raise ValueError("unsupported expression")

def calculator(expression: str) -> dict:
    return {"expression": expression, "result": _eval(ast.parse(expression, mode="eval"))}

def summarize_text(text: str, max_sentences: int = 2) -> dict:
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    scored = sorted(sentences, key=lambda s: -len(set(s.lower().split())))
    keep = [s for s in sentences if s in scored[:max_sentences]]
    return {"summary": " ".join(keep), "sentences_in": len(sentences),
            "sentences_out": len(keep)}

_TICKETS: list[dict] = []
def create_ticket(title: str, priority: str = "normal") -> dict:
    ticket = {"id": f"TCK-{len(_TICKETS)+1:04d}", "title": title,
              "priority": priority, "status": "open"}
    _TICKETS.append(ticket)
    return ticket

def draft_email(subject: str, body: str) -> dict:
    return {"subject": subject, "body": body, "status": "draft",
            "note": "draft only - a human sends it"}

def word_count(text: str) -> dict:
    words = text.split()
    return {"words": len(words), "characters": len(text)}

def default_registry() -> ToolRegistry:
    r = ToolRegistry()
    r.tool("calculator", "Evaluate an arithmetic expression safely",
           {"type": "object", "properties": {"expression": {"type": "string", "minLength": 1}},
            "required": ["expression"], "additionalProperties": False},
           tags=("demo", "math"))(calculator)
    r.tool("summarize_text", "Extractive summary of a text",
           {"type": "object", "properties": {"text": {"type": "string", "minLength": 1},
            "max_sentences": {"type": "integer", "minimum": 1, "maximum": 10}},
            "required": ["text"], "additionalProperties": False},
           tags=("demo", "text"))(summarize_text)
    r.tool("word_count", "Count words and characters",
           {"type": "object", "properties": {"text": {"type": "string"}},
            "required": ["text"], "additionalProperties": False},
           tags=("demo", "text"))(word_count)
    r.tool("create_ticket", "Create a support ticket (write action)",
           {"type": "object", "properties": {"title": {"type": "string", "minLength": 1},
            "priority": {"type": "string", "enum": ["low", "normal", "high"]}},
            "required": ["title"], "additionalProperties": False},
           risk="write", tags=("demo", "ops"))(create_ticket)
    r.tool("draft_email", "Draft an email; never sends (write action)",
           {"type": "object", "properties": {"subject": {"type": "string"},
            "body": {"type": "string"}}, "required": ["subject", "body"],
            "additionalProperties": False},
           risk="write", tags=("demo", "ops"))(draft_email)
    return r
