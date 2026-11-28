"""Shared by the local and Claude agents: live plans and talking to the user mid-task."""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Set

_S = {"type": "string"}


def _spec(name: str, description: str, properties: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "input_schema": {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False},
    }


CORE_SPECS: List[Dict[str, Any]] = [
    _spec("set_plan", "For any task with 3 or more steps, first write a short plan (2-8 steps). It is shown to the user as a live checklist.",
          {"steps": {"type": "array", "items": _S}}),
    _spec("complete_step", "Mark a plan step as done (1-based) right after finishing it.", {"step": {"type": "integer"}}),
    _spec("notify_user", "Tell the user something right away, out loud (progress on a long task, or a watcher condition that came true).",
          {"text": _S}),
]
CORE_NAMES = {spec["name"] for spec in CORE_SPECS}


class AgentCore:
    """Mixin: plan tracking and notify_user on top of the shared ToolBox."""

    toolbox: Any

    def _init_core(self) -> None:
        self.plan: List[str] = []
        self.done: Set[int] = set()
        self.notified = False
        self.on_plan: Callable[[List[str], Set[int]], None] = lambda steps, done: None

    def _reset_task(self) -> None:
        self.plan, self.done, self.notified = [], set(), False

    def run_tool(self, name: str, args: Dict[str, Any]) -> str:
        if name == "set_plan":
            self.plan = [str(step).strip() for step in args.get("steps", []) if str(step).strip()][:10]
            self.done = set()
            self.on_plan(self.plan, self.done)
            return "Plan saved and shown to the user. Work through it and call complete_step after each step."
        if name == "complete_step":
            step = int(args["step"])
            self.done.add(step)
            self.on_plan(self.plan, self.done)
            remaining = [i + 1 for i in range(len(self.plan)) if i + 1 not in self.done]
            return f"Step {step} done." + (f" Next: step {remaining[0]}." if remaining else " All steps done: give the final answer.")
        if name == "notify_user":
            self.notified = True
            self.toolbox.on_notify(str(args["text"]))
            return "Told the user."
        return self.toolbox.run(name, args)
