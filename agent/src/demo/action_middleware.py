"""Middleware that handles client-side A2UI action events.

When the user clicks a Button (or any interactive A2UI component) in the
Flutter client, the action is forwarded via `forwarded_props.pending_action`.
The AGUI agent override in `serve.py` promotes that into the graph state
as `state["pending_action"]`.

This middleware's `before_model` hook runs before every LLM call and:

  • For **silent** actions (e.g. "increment", "decrement", "toggleTodo")
    mutates state, emits an A2UI `updateDataModel` op so the on-surface
    binding refreshes, and short-circuits the graph with `jump_to: "end"`.
    The LLM is not invoked. Result: fast, deterministic, no token cost.

  • For **chatty** actions (e.g. "buy") injects a synthetic `HumanMessage`
    describing what happened and falls through to the model so the LLM
    responds in the chat.

In every branch the action is cleared (`pending_action: None`) so the
next turn doesn't replay it.

How `updateDataModel` reaches the client without an LLM call
────────────────────────────────────────────────────────────
The middleware uses LangChain's `dispatch_custom_event` to fire
`manually_emit_tool_call` — a bridge `ag_ui_langgraph` translates into
`TOOL_CALL_START` + `TOOL_CALL_ARGS` + `TOOL_CALL_END` events on the AG-UI
wire (see `ag_ui_langgraph/agent.py` line 914).

The `args` field carries our A2UI ops as a JSON-encoded
`{"a2ui_operations": [...]}` envelope. The Flutter client recognises the
tool name `emit_ui_update` via `AguiChat(uiRenderToolNames: {'emit_ui_update'})`
and unwraps the envelope from the streamed args, applying the op to the
surface's data model. Components with `{"path": "/..."}` bindings then
re-render automatically.

Why not synthesise AIMessage + ToolMessage in state instead?
`ag_ui_langgraph` only emits `TOOL_CALL_*` AG-UI events from real
`OnToolEnd` ticks (when the tools node actually executes a tool). Messages
injected by middleware never trigger those events, so the client never
sees them. The `manually_emit_tool_call` bridge is the supported path for
emitting tool calls from outside the tools node.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

from langchain.agents.middleware import AgentMiddleware, hook_config
from langchain_core.callbacks import dispatch_custom_event
from langchain_core.messages import HumanMessage

UI_UPDATE_TOOL_NAME = "emit_ui_update"


def _emit_ui_update(*, surface_id: str, path: str, value: Any) -> None:
    """Emit an A2UI `updateDataModel` op via `manually_emit_tool_call`.

    Wraps the op in the same `a2ui_operations` envelope the LLM's
    `render_a2ui` tool returns, so the client unwraps it identically.
    """
    op = {
        "version": "v0.9",
        "updateDataModel": {
            "surfaceId": surface_id,
            "path": path,
            "value": value,
        },
    }
    dispatch_custom_event(
        "manually_emit_tool_call",
        {
            "id": f"ui-update-{uuid.uuid4().hex[:8]}",
            "name": UI_UPDATE_TOOL_NAME,
            # `args` can be a string or object — ag_ui_langgraph will
            # json.dumps an object before streaming it as TOOL_CALL_ARGS.
            # We pre-encode so the client sees one self-contained chunk.
            "args": json.dumps({"a2ui_operations": [op]}),
        },
    )


class ActionMiddleware(AgentMiddleware):
    """Routes UI action events to either silent state mutation or LLM chat."""

    @property
    def name(self) -> str:
        return "ActionMiddleware"

    @hook_config(can_jump_to=["end"])
    def before_model(self, state, runtime) -> dict[str, Any] | None:
        action = state.get("pending_action")
        if not action:
            return None

        name = action.get("name")
        ctx = action.get("context") or {}
        # genUI's Surface widget injects the surfaceId into every action it
        # dispatches, so we know which surface to refresh.
        surface_id = action.get("surfaceId") or ctx.get("surfaceId") or "counter"

        # ─── Silent: mutate state, refresh the bound UI, skip the LLM ──────
        if name == "increment":
            new_counter = state.get("counter", 0) + 1
            _emit_ui_update(surface_id=surface_id, path="/count", value=new_counter)
            return {
                "counter": new_counter,
                "pending_action": None,
                "jump_to": "end",
            }

        if name == "decrement":
            new_counter = max(0, state.get("counter", 0) - 1)
            _emit_ui_update(surface_id=surface_id, path="/count", value=new_counter)
            return {
                "counter": new_counter,
                "pending_action": None,
                "jump_to": "end",
            }

        if name == "toggleTodo":
            todos = state.get("todos") or []
            target_id = ctx.get("id")
            return {
                "todos": [
                    {**t, "done": not t.get("done", False)}
                    if t.get("id") == target_id
                    else t
                    for t in todos
                ],
                "pending_action": None,
                "jump_to": "end",
            }

        # ─── Chatty: inject a HumanMessage so the LLM responds ─────────────
        if name == "buy":
            item = ctx.get("item") or "an item"
            return {
                "pending_action": None,
                "messages": [
                    HumanMessage(
                        f"The user just clicked Buy on {item!r}. "
                        "Confirm the order in a friendly tone."
                    )
                ],
            }

        # ─── Unknown action: clear and exit silently ───────────────────────
        return {"pending_action": None, "jump_to": "end"}
