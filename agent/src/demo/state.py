# Demo agent state schema.
#
# Lives alongside the demo agent's tools so the contract is one folder.
# This state is independent of any other agent's state — the food discovery
# agent has its own state schema in src/food_discovery/state.py.

from typing import Any, Optional

from langchain.agents import AgentState as BaseAgentState
from typing_extensions import NotRequired

from src.demo.todos import Todo


class DemoAgentState(BaseAgentState):
    todos: list[Todo]

    # Mirrored to the Flutter client via STATE_SNAPSHOT / STATE_DELTA. The
    # client is read-only on its mirror and echoes the value back on every
    # turn as SimpleRunAgentInput.state, so the backend stays the source of
    # truth across stateless runs. Marked NotRequired so a fresh thread
    # without a counter doesn't fail input-schema filtering.
    counter: NotRequired[int]

    # Shared source of truth for the two-step cart flow (see cart.py). Holds
    # the item catalog with a per-item `selected` flag. Mirrored to the client
    # like `counter`; selection set in step 1 is read back in step 2 from here.
    cart: NotRequired[list[dict[str, Any]]]

    # Shared state for the food-ordering flow (see food.py). `selected_restaurant_id`
    # tracks which restaurant's menu is open; `food_cart` holds the added items as
    # {id, name, price, qty}. Both are carried across the list → menu → checkout
    # steps and mirrored to the client like `counter` / `cart`.
    selected_restaurant_id: NotRequired[Optional[str]]
    food_cart: NotRequired[list[dict[str, Any]]]

    # Out-of-band channel for UI action events. The Flutter client packs
    # button taps into `forwarded_props.pending_action`; the AGUI agent
    # override in `serve.py` promotes that into this slot so ActionMiddleware
    # can consume it. Always cleared back to None after handling so the
    # action doesn't replay on the next turn.
    pending_action: NotRequired[Optional[dict[str, Any]]]

    # Sentinel that tells ActionMiddleware "the tools node just ran the
    # action tool you injected — skip the model and end the run."
    # Set by the middleware when it injects an AIMessage with tool_calls
    # and jumps to "tools"; checked + cleared on the next before_model
    # tick (which runs after the tool node finishes). Without this, the
    # graph loops back into the LLM after every click.
    action_tool_pending: NotRequired[bool]
