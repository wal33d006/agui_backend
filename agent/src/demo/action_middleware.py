"""Middleware that maps client-side A2UI action events to internal tool calls.

When the user taps a Button (or any interactive component) in the Flutter
client, the action is forwarded via `forwarded_props.pending_action`. The
AGUI agent override in `serve.py` promotes it into the graph state as
`state["pending_action"]`.

This middleware's `before_model` hook runs before every LLM call and:

  • If `state["action_tool_pending"]` is set, the tools node has just
    finished executing the action tool we injected — clear the flag and
    `jump_to: "end"` so the model is never called.

  • Otherwise, looks at `state["pending_action"]`. For known action
    names (e.g. "increment", "decrement") it:
      1. Injects a synthetic `AIMessage` carrying a `tool_call` to the
         matching internal tool (e.g. `increment_counter`).
      2. Sets `action_tool_pending=True` so the next `before_model` tick
         knows to short-circuit.
      3. Clears `pending_action` so it doesn't replay.
      4. Returns `jump_to: "tools"` so LangGraph routes straight to the
         tools node, executes the tool, and the tool's returned
         `Command` carries both the state update AND the A2UI
         `updateDataModel` envelope in its `ToolMessage` content.

Why this is the "right" shape
─────────────────────────────
Routing through the real tools node means `ag_ui_langgraph` emits the
standard `TOOL_CALL_START` / `TOOL_CALL_ARGS` / `TOOL_CALL_END` /
`TOOL_CALL_RESULT` events automatically — no `dispatch_custom_event`,
no synthetic event manufacturing. The Flutter transport already parses
`TOOL_CALL_RESULT.content` for the `a2ui_operations` envelope, so the
on-surface counter `Text` refreshes for free through the existing path.

State mutation + UI refresh + AG-UI event emission are all one
`Command` — defined once in the tool body, reused from chat ("set the
counter to 7" still goes through `manage_counter`) and from clicks
(through `increment_counter` / `decrement_counter`).
"""

from __future__ import annotations

import uuid
from typing import Any

from langchain.agents.middleware import AgentMiddleware, hook_config
from langchain_core.messages import AIMessage


# Maps "name" emitted by the Flutter UserActionEvent to the internal
# action tool registered in `agent.py`. New silent UI actions become a
# new entry here plus a new `@tool` in the corresponding module.
ACTION_TOOL_MAP: dict[str, str] = {
    "increment": "increment_counter",
    "decrement": "decrement_counter",
    # Two-step cart flow (see cart.py). `toggleCartItem` carries the tapped
    # item id in its action `context`, which is forwarded as the tool's args.
    "toggleCartItem": "toggle_cart_item",
    "cartCheckout": "cart_checkout",
    "cartPay": "cart_pay",
    # Food-ordering flow (see food.py). `selectRestaurant` / `addToCart` /
    # `removeFromCart` carry an id in their action `context`.
    "selectRestaurant": "select_restaurant",
    "addToCart": "add_to_cart",
    "removeFromCart": "remove_from_cart",
    "viewCheckout": "view_checkout",
    "listRestaurants": "list_restaurants",
    "payOrder": "pay_order",
}


class ActionMiddleware(AgentMiddleware):
    """Routes deterministic UI action events to internal tool calls."""

    @property
    def name(self) -> str:
        return "ActionMiddleware"

    @hook_config(can_jump_to=["tools", "end"])
    def before_model(self, state, runtime) -> dict[str, Any] | None:
        # Returning from the tools node we just routed ourselves to.
        # Don't call the model — the click is fully handled.
        if state.get("action_tool_pending"):
            return {"action_tool_pending": False, "jump_to": "end"}

        action = state.get("pending_action")
        if not action:
            return None

        name = action.get("name")
        tool_name = ACTION_TOOL_MAP.get(name)
        if tool_name is None:
            # Unknown action — clear it and stop so the model doesn't
            # loop on a no-op turn.
            return {"pending_action": None, "jump_to": "end"}

        # Inject the synthetic AIMessage with a tool_call. The tools
        # node executes by matching `name` against the registered tool
        # list, so the tool MUST be registered in agent.py's `tools=[…]`.
        #
        # The action's `context` becomes the tool args, so an action like
        # toggleCartItem with context {"item_id": "p1"} calls
        # toggle_cart_item(item_id="p1"). Counter actions carry an empty
        # context, so their tools are called with no args — unchanged.
        tool_args = action.get("context") or {}
        tool_call_id = f"action-{uuid.uuid4().hex[:8]}"
        return {
            "pending_action": None,
            "action_tool_pending": True,
            "messages": [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": tool_call_id,
                            "name": tool_name,
                            "args": tool_args,
                        }
                    ],
                )
            ],
            "jump_to": "tools",
        }
