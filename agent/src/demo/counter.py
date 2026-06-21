from copilotkit import a2ui
from langchain.tools import ToolRuntime, tool
from langchain.messages import ToolMessage
from langgraph.types import Command

# Flutter `MyCounter` renders on this surface (see
# `a2ui/counter_fixed_schema.py`) and binds its display to `/count`.
_COUNTER_SURFACE_ID = "counter-result"
_COUNTER_PATH = "/count"


def _ui_update_op(value: int) -> dict:
    """A2UI op that refreshes the bound `Text` on the counter surface."""
    return {
        "version": "v0.9",
        "updateDataModel": {
            "surfaceId": _COUNTER_SURFACE_ID,
            "path": _COUNTER_PATH,
            # MyCounter's schema declares `count` as a stringReference,
            # so the data-model value must be a string.
            "value": str(value),
        },
    }


@tool
def manage_counter(counter: int, runtime: ToolRuntime) -> Command:
    """
    Set the current counter to a new value (text-driven entry point —
    e.g. "set the counter to 7"). Returns a friendly status message;
    no on-surface UI update is emitted from this path.
    """
    return Command(
        update={
            "counter": counter,
            "messages": [
                ToolMessage(
                    content=f"Counter set to {counter}",
                    tool_call_id=runtime.tool_call_id,
                )
            ],
        }
    )


@tool
def get_counter(runtime: ToolRuntime) -> int:
    """
    Get the current counter value.
    """
    return runtime.state.get("counter", 0)


@tool
def increment_counter(runtime: ToolRuntime) -> Command:
    """
    INTERNAL — invoked by ActionMiddleware when the user taps `+` on a
    counter surface. Reads current counter, returns a Command that bumps
    state AND ships an A2UI `updateDataModel` op in the ToolMessage
    content, so the bound `Text` on the surface refreshes via the same
    `TOOL_CALL_RESULT` path used for all generated UI.
    """
    new_value = runtime.state.get("counter", 0) + 1
    return Command(
        update={
            "counter": new_value,
            "messages": [
                ToolMessage(
                    content=a2ui.render(operations=[_ui_update_op(new_value)]),
                    tool_call_id=runtime.tool_call_id,
                    name="increment_counter",
                )
            ],
        }
    )


@tool
def decrement_counter(runtime: ToolRuntime) -> Command:
    """
    INTERNAL — invoked by ActionMiddleware when the user taps `−` on a
    counter surface. Clamps at zero. Same Command shape as
    increment_counter.
    """
    new_value = max(0, runtime.state.get("counter", 0) - 1)
    return Command(
        update={
            "counter": new_value,
            "messages": [
                ToolMessage(
                    content=a2ui.render(operations=[_ui_update_op(new_value)]),
                    tool_call_id=runtime.tool_call_id,
                    name="decrement_counter",
                )
            ],
        }
    )


counter_tools = [
    manage_counter,
    get_counter,
    increment_counter,
    decrement_counter,
]
