"""Tool registry with JSON-Schema-lite argument validation."""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Callable

class ToolError(Exception): pass
class ValidationError(ToolError): pass

_TYPES = {"string": str, "number": (int, float), "integer": int,
          "boolean": bool, "object": dict, "array": list}

def validate_args(schema: dict, args: dict) -> None:
    if not isinstance(args, dict):
        raise ValidationError("arguments must be an object")
    props = schema.get("properties", {})
    for req in schema.get("required", []):
        if req not in args:
            raise ValidationError(f"missing required argument: {req}")
    if schema.get("additionalProperties") is False:
        extra = set(args) - set(props)
        if extra:
            raise ValidationError(f"unknown arguments: {sorted(extra)}")
    for key, value in args.items():
        spec = props.get(key, {})
        t = spec.get("type")
        if t and t in _TYPES:
            if t == "boolean" and not isinstance(value, bool):
                raise ValidationError(f"{key} must be boolean")
            if t in ("number", "integer") and isinstance(value, bool):
                raise ValidationError(f"{key} must be {t}")
            if not isinstance(value, _TYPES[t]):
                raise ValidationError(f"{key} must be {t}")
        if "enum" in spec and value not in spec["enum"]:
            raise ValidationError(f"{key} must be one of {spec['enum']}")
        if t == "string" and "minLength" in spec and len(value) < spec["minLength"]:
            raise ValidationError(f"{key} is too short")
        if t in ("number", "integer"):
            if "minimum" in spec and value < spec["minimum"]:
                raise ValidationError(f"{key} below minimum {spec['minimum']}")
            if "maximum" in spec and value > spec["maximum"]:
                raise ValidationError(f"{key} above maximum {spec['maximum']}")

@dataclass
class ToolSpec:
    name: str
    description: str
    handler: Callable[..., Any]
    input_schema: dict = field(default_factory=lambda: {"type": "object", "properties": {}})
    risk: str = "read"          # read | write | destructive
    timeout_s: float = 10.0
    tags: tuple = ()

    def public(self) -> dict:
        return {"name": self.name, "description": self.description,
                "inputSchema": self.input_schema, "risk": self.risk,
                "tags": list(self.tags)}

class ToolRegistry:
    def __init__(self): self._tools: dict[str, ToolSpec] = {}
    def register(self, spec: ToolSpec) -> ToolSpec:
        if spec.name in self._tools:
            raise ToolError(f"duplicate tool: {spec.name}")
        if spec.risk not in ("read", "write", "destructive"):
            raise ToolError(f"invalid risk level: {spec.risk}")
        self._tools[spec.name] = spec
        return spec
    def tool(self, name, description, input_schema=None, risk="read", tags=()):
        def deco(fn):
            self.register(ToolSpec(name, description, fn,
                                   input_schema or {"type": "object", "properties": {}},
                                   risk, tags=tuple(tags)))
            return fn
        return deco
    def get(self, name: str) -> ToolSpec:
        if name not in self._tools:
            raise ToolError(f"unknown tool: {name}")
        return self._tools[name]
    def list(self, tag: str | None = None) -> list[dict]:
        return [t.public() for t in self._tools.values()
                if tag is None or tag in t.tags]
    def names(self) -> list[str]: return sorted(self._tools)
    def __len__(self): return len(self._tools)
    def __contains__(self, name): return name in self._tools
