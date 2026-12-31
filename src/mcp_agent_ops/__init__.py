"""mcp-agent-ops: guarded MCP agent + automation operations toolkit."""
from .agent import AgentRunner, AgentResult
from .automation import Step, Workflow, WorkflowRunner
from .evaluation import evaluate, regression_gate
from .guardrails import GuardrailEngine, Policy
from .mcp_server import MCPServer
from .registry import ToolRegistry, ToolSpec
from .tools_builtin import default_registry

__version__ = "1.0.0"
__all__ = ["AgentRunner", "AgentResult", "Step", "Workflow", "WorkflowRunner",
           "evaluate", "regression_gate", "GuardrailEngine", "Policy",
           "MCPServer", "ToolRegistry", "ToolSpec", "default_registry"]
