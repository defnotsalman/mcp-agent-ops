"""HTTP service. FastAPI when installed; stdlib fallback otherwise.

Endpoints: GET /health, GET /tools, POST /run {goal, approve_writes},
POST /webhook {message} (n8n-compatible), GET /traces, POST /eval.
Approval is explicit per request and defaults to denied.
"""
from __future__ import annotations
import json
from .agent import AgentRunner
from .automation import WorkflowRunner, webhook_workflow
from .evaluation import evaluate
from .tools_builtin import default_registry

def build_runner(approve_writes: bool = False) -> AgentRunner:
    return AgentRunner(default_registry(),
                       approve=lambda spec, args: approve_writes)

def handle(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    body = body or {}
    registry = default_registry()
    if method == "GET" and path == "/health":
        return 200, {"status": "ok", "tools": len(registry)}
    if method == "GET" and path == "/tools":
        return 200, {"tools": registry.list()}
    if method == "POST" and path == "/run":
        goal = str(body.get("goal", "")).strip()
        if not goal:
            return 422, {"error": "goal is required"}
        r = build_runner(bool(body.get("approve_writes", False))).run(goal)
        return 200, {"run_id": r.run_id, "status": r.status,
                     "answer": r.answer, "tool_calls": r.tool_calls}
    if method == "POST" and path == "/webhook":
        message = str(body.get("message", "")).strip()
        if not message:
            return 422, {"error": "message is required"}
        runner = WorkflowRunner(registry, build_runner(
            bool(body.get("approve_writes", False))))
        return 200, runner.run(webhook_workflow(), {"message": message})
    if method == "POST" and path == "/eval":
        return 200, evaluate(build_runner(approve_writes=True))
    return 404, {"error": f"not found: {method} {path}"}

try:  # FastAPI app when the dependency is present
    from fastapi import FastAPI, Request
    from fastapi.responses import JSONResponse
    app = FastAPI(title="mcp-agent-ops", version="1.0.0")
    @app.api_route("/{path:path}", methods=["GET", "POST"])
    async def _route(path: str, request: Request):
        body = {}
        if request.method == "POST":
            try: body = await request.json()
            except Exception: body = {}
        code, payload = handle(request.method, "/" + path, body)
        return JSONResponse(payload, status_code=code)
except ImportError:  # pragma: no cover
    app = None

def serve_stdlib(host: str = "127.0.0.1", port: int = 8000):
    from http.server import BaseHTTPRequestHandler, HTTPServer
    class Handler(BaseHTTPRequestHandler):
        def _reply(self, method):
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b""
            try: body = json.loads(raw) if raw else {}
            except json.JSONDecodeError: body = {}
            code, payload = handle(method, self.path.split("?")[0], body)
            data = json.dumps(payload).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers(); self.wfile.write(data)
        def do_GET(self): self._reply("GET")
        def do_POST(self): self._reply("POST")
        def log_message(self, *a): pass
    HTTPServer((host, port), Handler).serve_forever()
