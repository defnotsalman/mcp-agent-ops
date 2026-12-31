"""MCP-style JSON-RPC 2.0 server over stdio (initialize/tools/list/tools/call).

Implements the core Model Context Protocol message shapes so any MCP
client can discover and call the registered tools. Guardrails and
approval gates apply to tools/call exactly as in the agent loop.
"""
from __future__ import annotations
import json, sys
from .guardrails import GuardrailEngine, Policy
from .registry import ToolRegistry, validate_args

PROTOCOL_VERSION = "2024-11-05"

class MCPServer:
    def __init__(self, registry: ToolRegistry, policy: Policy | None = None,
                 approve=None, server_name: str = "mcp-agent-ops"):
        self.registry = registry
        self.guardrails = GuardrailEngine(policy)
        self.approve = approve or (lambda spec, args: False)
        self.server_name = server_name

    def handle(self, message: dict) -> dict | None:
        method, mid = message.get("method"), message.get("id")
        params = message.get("params") or {}
        try:
            if method == "initialize":
                result = {"protocolVersion": PROTOCOL_VERSION,
                          "capabilities": {"tools": {}},
                          "serverInfo": {"name": self.server_name, "version": "1.0.0"}}
            elif method == "notifications/initialized":
                return None
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": self.registry.list()}
            elif method == "tools/call":
                result = self._call(params)
            else:
                return self._error(mid, -32601, f"method not found: {method}")
        except Exception as exc:
            return self._error(mid, -32000, str(exc))
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    def _call(self, params: dict) -> dict:
        spec = self.registry.get(params.get("name", ""))
        args = params.get("arguments") or {}
        validate_args(spec.input_schema, args)
        check = self.guardrails.check_tool(spec, step=0, calls_made=0)
        if not check.allowed:
            return {"content": [{"type": "text", "text": check.reason}],
                    "isError": True}
        if check.needs_approval and not self.approve(spec, args):
            return {"content": [{"type": "text",
                    "text": f"approval denied for {spec.name}"}], "isError": True}
        out = spec.handler(**args)
        return {"content": [{"type": "text", "text": json.dumps(out)}],
                "isError": False}

    @staticmethod
    def _error(mid, code, message):
        return {"jsonrpc": "2.0", "id": mid,
                "error": {"code": code, "message": message}}

    def serve_stdio(self, stdin=None, stdout=None):
        stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
        for line in stdin:
            line = line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                stdout.write(json.dumps(self._error(None, -32700, "parse error")) + "\n")
                stdout.flush(); continue
            response = self.handle(message)
            if response is not None:
                stdout.write(json.dumps(response) + "\n"); stdout.flush()
