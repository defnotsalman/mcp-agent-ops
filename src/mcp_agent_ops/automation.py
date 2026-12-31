"""Automation workflows: DAG steps, webhook triggers, idempotency.

Designed to sit behind n8n (or any webhook caller): n8n POSTs a payload,
the workflow runs guarded agent/tool steps, and the result JSON goes back
for the next n8n node. See examples/n8n-workflow.json.
"""
from __future__ import annotations
import hashlib, json
from dataclasses import dataclass, field
from .agent import AgentRunner
from .registry import ToolRegistry, validate_args

@dataclass
class Step:
    id: str
    kind: str                       # tool | agent
    tool: str | None = None
    arguments: dict = field(default_factory=dict)
    goal_template: str = ""
    depends_on: tuple = ()

@dataclass
class Workflow:
    name: str
    steps: list
    def validate(self):
        ids = [s.id for s in self.steps]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate step ids")
        for s in self.steps:
            for dep in s.depends_on:
                if dep not in ids:
                    raise ValueError(f"step {s.id} depends on unknown {dep}")
        # cycle check (Kahn)
        remaining, done = list(self.steps), set()
        while remaining:
            ready = [s for s in remaining if set(s.depends_on) <= done]
            if not ready:
                raise ValueError("workflow has a dependency cycle")
            for s in ready:
                done.add(s.id); remaining.remove(s)
        return self
    def order(self) -> list:
        done, out, remaining = set(), [], list(self.steps)
        while remaining:
            for s in list(remaining):
                if set(s.depends_on) <= done:
                    out.append(s); done.add(s.id); remaining.remove(s)
        return out

class WorkflowRunner:
    def __init__(self, registry: ToolRegistry, agent: AgentRunner | None = None):
        self.registry = registry
        self.agent = agent or AgentRunner(registry)
        self._seen_keys: dict[str, dict] = {}

    @staticmethod
    def idempotency_key(workflow: str, payload: dict) -> str:
        raw = workflow + json.dumps(payload, sort_keys=True)
        return hashlib.sha256(raw.encode()).hexdigest()[:16]

    def run(self, workflow: Workflow, payload: dict | None = None,
            idempotent: bool = True) -> dict:
        payload = payload or {}
        key = self.idempotency_key(workflow.name, payload)
        if idempotent and key in self._seen_keys:
            return {**self._seen_keys[key], "deduplicated": True}
        workflow.validate()
        results: dict[str, dict] = {}
        status = "completed"
        for step in workflow.order():
            try:
                if step.kind == "tool":
                    spec = self.registry.get(step.tool)
                    args = {k: (v.format(**payload) if isinstance(v, str) else v)
                            for k, v in step.arguments.items()}
                    validate_args(spec.input_schema, args)
                    results[step.id] = {"status": "ok", "output": spec.handler(**args)}
                elif step.kind == "agent":
                    goal = step.goal_template.format(**payload)
                    r = self.agent.run(goal)
                    results[step.id] = {"status": r.status, "output": r.answer,
                                        "run_id": r.run_id}
                    if r.status != "completed":
                        status = "partial"
                else:
                    raise ValueError(f"unknown step kind: {step.kind}")
            except Exception as exc:
                results[step.id] = {"status": "error", "error": str(exc)}
                status = "partial"
        out = {"workflow": workflow.name, "status": status,
               "idempotency_key": key, "steps": results, "deduplicated": False}
        if idempotent:
            self._seen_keys[key] = out
        return out

def webhook_workflow() -> Workflow:
    """Default n8n-facing automation: summarize + ticket from a payload."""
    return Workflow("inbound-request", [
        Step("count", "tool", tool="word_count",
             arguments={"text": "{message}"}),
        Step("triage", "agent", goal_template="create a ticket for: {message}",
             depends_on=("count",)),
    ])
