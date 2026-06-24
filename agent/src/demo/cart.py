"""
Two-step cart flow — a multi-step A2UI experience driven by shared state.

Step 1 (`CartSelector` on the `cart-select` surface): a checklist of items.
Tapping a row fires a "toggleCartItem" UserActionEvent carrying the item id;
ActionMiddleware routes it to `toggle_cart_item`, which flips `selected` in
the shared `cart` state and refreshes the surface data model.

Step 2 (`CartSummary` on the `cart-summary` surface): a DIFFERENT UI rendered
by `cart_checkout`, summarising the items that are still `selected` in shared
state plus a sample Pay button. `cart_pay` marks the summary as paid.

The two steps never re-emit each other's components — selection is carried
across the step boundary purely through `state["cart"]`, exactly like the
counter carries its value through `state["counter"]`.

  Flutter widgets:  example/lib/cart_selector.dart, example/lib/cart_summary.dart
  Fixed schemas:    a2ui/schemas/cart_select_schema.json, cart_summary_schema.json
  Action routing:   action_middleware.py (toggleCartItem / cartCheckout / cartPay)
"""

from __future__ import annotations

from pathlib import Path

from copilotkit import a2ui
from langchain.tools import ToolRuntime, tool
from langchain.messages import ToolMessage
from langgraph.types import Command

CATALOG_ID = "copilotkit://app-dashboard-catalog"
SELECT_SURFACE_ID = "cart-select"
SUMMARY_SURFACE_ID = "cart-summary"

_SCHEMAS = Path(__file__).parent / "a2ui" / "schemas"
SELECT_SCHEMA = a2ui.load_schema(_SCHEMAS / "cart_select_schema.json")
SUMMARY_SCHEMA = a2ui.load_schema(_SCHEMAS / "cart_summary_schema.json")

# Fixed catalog of purchasable items. Each item gets a `selected` flag that
# lives in shared state and survives across both steps of the flow.
_DEFAULT_ITEMS: list[dict] = [
    {"id": "p1", "name": "Coffee Mug", "price": 12.99, "selected": False},
    {"id": "p2", "name": "Notebook", "price": 8.49, "selected": False},
    {"id": "p3", "name": "Headphones", "price": 59.00, "selected": False},
    {"id": "p4", "name": "Water Bottle", "price": 18.00, "selected": False},
]


def _fresh_items() -> list[dict]:
    """A deep-enough copy of the default catalog (defaults aren't mutated)."""
    return [dict(item) for item in _DEFAULT_ITEMS]


def _current_items(runtime: ToolRuntime) -> list[dict]:
    """Selection state from the shared `cart`, copied so we can mutate freely."""
    return [dict(item) for item in runtime.state.get("cart", _DEFAULT_ITEMS)]


def _total_str(items: list[dict]) -> str:
    """Formatted total of the *selected* items, e.g. "$71.99"."""
    total = sum(float(item["price"]) for item in items if item.get("selected"))
    return f"${total:.2f}"


@tool
def build_cart(runtime: ToolRuntime) -> Command:
    """
    Start the two-step shopping flow. Renders step 1 — an interactive
    `CartSelector` checklist on the `cart-select` surface — and seeds the
    shared `cart` state with the default item catalog (nothing selected).
    Call this when the user wants to shop, build a cart, or buy items.
    """
    items = _fresh_items()
    return Command(
        update={
            "cart": items,
            "messages": [
                ToolMessage(
                    content=a2ui.render(
                        operations=[
                            a2ui.create_surface(SELECT_SURFACE_ID, catalog_id=CATALOG_ID),
                            a2ui.update_components(SELECT_SURFACE_ID, SELECT_SCHEMA),
                            a2ui.update_data_model(
                                SELECT_SURFACE_ID,
                                {"items": items, "total": _total_str(items)},
                            ),
                        ]
                    ),
                    tool_call_id=runtime.tool_call_id,
                    name="build_cart",
                )
            ],
        }
    )


@tool
def toggle_cart_item(item_id: str, runtime: ToolRuntime) -> Command:
    """
    INTERNAL — invoked by ActionMiddleware when the user taps an item row on
    the `cart-select` surface. Flips that item's `selected` flag in shared
    state and refreshes the selector's data model (so the checkbox and the
    running total update) via the same TOOL_CALL_RESULT path the counter uses.
    """
    items = _current_items(runtime)
    for item in items:
        if item["id"] == item_id:
            item["selected"] = not item.get("selected", False)

    return Command(
        update={
            "cart": items,
            "messages": [
                ToolMessage(
                    content=a2ui.render(
                        operations=[
                            a2ui.update_data_model(
                                SELECT_SURFACE_ID,
                                {"items": items, "total": _total_str(items)},
                            ),
                        ]
                    ),
                    tool_call_id=runtime.tool_call_id,
                    name="toggle_cart_item",
                )
            ],
        }
    )


@tool
def cart_checkout(runtime: ToolRuntime) -> Command:
    """
    INTERNAL — invoked by ActionMiddleware when the user taps "Proceed to
    Checkout" on the `cart-select` surface. Reads the items still `selected`
    in shared state and renders step 2: a DIFFERENT `CartSummary` UI on the
    `cart-summary` surface with the order summary and a sample Pay button.
    """
    selected = [item for item in _current_items(runtime) if item.get("selected")]
    return Command(
        update={
            "messages": [
                ToolMessage(
                    content=a2ui.render(
                        operations=[
                            a2ui.create_surface(SUMMARY_SURFACE_ID, catalog_id=CATALOG_ID),
                            a2ui.update_components(SUMMARY_SURFACE_ID, SUMMARY_SCHEMA),
                            a2ui.update_data_model(
                                SUMMARY_SURFACE_ID,
                                {
                                    "items": selected,
                                    "total": _total_str(selected),
                                    "status": "pending",
                                },
                            ),
                        ]
                    ),
                    tool_call_id=runtime.tool_call_id,
                    name="cart_checkout",
                )
            ],
        }
    )


@tool
def cart_pay(runtime: ToolRuntime) -> Command:
    """
    INTERNAL — invoked by ActionMiddleware when the user taps "Pay" on the
    `cart-summary` surface. This is a sample/no-op payment: it just flips the
    summary's data model to `status: "paid"` so the UI shows a confirmation.
    """
    selected = [item for item in _current_items(runtime) if item.get("selected")]
    return Command(
        update={
            "messages": [
                ToolMessage(
                    content=a2ui.render(
                        operations=[
                            a2ui.update_data_model(
                                SUMMARY_SURFACE_ID,
                                {
                                    "items": selected,
                                    "total": _total_str(selected),
                                    "status": "paid",
                                },
                            ),
                        ]
                    ),
                    tool_call_id=runtime.tool_call_id,
                    name="cart_pay",
                )
            ],
        }
    )


cart_tools = [
    build_cart,
    toggle_cart_item,
    cart_checkout,
    cart_pay,
]
