"""
Food-ordering flow — a multi-step A2UI experience driven by shared state.

Builds on the two-step cart in cart.py and extends it into a full ordering
journey:

  Step 1 (`RestaurantList` on `restaurant-list`):  pick a restaurant.
  Step 2 (`RestaurantMenu` on `restaurant-menu`):  add/remove menu items.
  Step 3 (`CartSummary`   on `order-checkout`):    review order + pay.

Everything is carried across steps purely through shared state:
  • `selected_restaurant_id` — which restaurant the user is browsing.
  • `food_cart`              — items added so far, as {id, name, price, qty}.

The checkout step reuses the generic `CartSummary` widget (cart_summary.dart)
via the cart_summary_schema.json fixed schema — it just feeds it items that
carry a `qty` and sets `payAction` to "payOrder" so its Pay button routes
back here instead of to the simple-cart flow.

  Flutter widgets:  example/lib/restaurant_list.dart, restaurant_menu.dart,
                    cart_summary.dart
  Fixed schemas:    a2ui/schemas/restaurant_list_schema.json,
                    restaurant_menu_schema.json, cart_summary_schema.json
  Action routing:   action_middleware.py (selectRestaurant / addToCart /
                    removeFromCart / viewCheckout / listRestaurants / payOrder)
"""

from __future__ import annotations

from pathlib import Path

from copilotkit import a2ui
from langchain.tools import ToolRuntime, tool
from langchain.messages import ToolMessage
from langgraph.types import Command

CATALOG_ID = "copilotkit://app-dashboard-catalog"
LIST_SURFACE_ID = "restaurant-list"
MENU_SURFACE_ID = "restaurant-menu"
CHECKOUT_SURFACE_ID = "order-checkout"

_SCHEMAS = Path(__file__).parent / "a2ui" / "schemas"
LIST_SCHEMA = a2ui.load_schema(_SCHEMAS / "restaurant_list_schema.json")
MENU_SCHEMA = a2ui.load_schema(_SCHEMAS / "restaurant_menu_schema.json")
SUMMARY_SCHEMA = a2ui.load_schema(_SCHEMAS / "cart_summary_schema.json")

# ── Fixed catalog of restaurants and their menus ───────────────────────────
_RESTAURANTS: list[dict] = [
    {"id": "r1", "name": "Burger Barn", "cuisine": "American · Burgers", "rating": "4.5"},
    {"id": "r2", "name": "Sakura Sushi", "cuisine": "Japanese · Sushi", "rating": "4.8"},
    {"id": "r3", "name": "Pasta Palace", "cuisine": "Italian · Pasta", "rating": "4.3"},
]

_MENUS: dict[str, list[dict]] = {
    "r1": [
        {"id": "r1-1", "name": "Classic Cheeseburger", "price": 9.99},
        {"id": "r1-2", "name": "Bacon Deluxe Burger", "price": 12.49},
        {"id": "r1-3", "name": "Crispy Fries", "price": 4.50},
        {"id": "r1-4", "name": "Chocolate Milkshake", "price": 5.25},
    ],
    "r2": [
        {"id": "r2-1", "name": "Salmon Nigiri (2 pc)", "price": 6.50},
        {"id": "r2-2", "name": "California Roll", "price": 8.00},
        {"id": "r2-3", "name": "Spicy Tuna Roll", "price": 9.50},
        {"id": "r2-4", "name": "Miso Soup", "price": 3.25},
    ],
    "r3": [
        {"id": "r3-1", "name": "Spaghetti Carbonara", "price": 13.00},
        {"id": "r3-2", "name": "Margherita Pizza", "price": 11.50},
        {"id": "r3-3", "name": "Garlic Bread", "price": 5.00},
        {"id": "r3-4", "name": "Tiramisu", "price": 6.75},
    ],
}


# ── Small helpers ──────────────────────────────────────────────────────────
def _restaurant(restaurant_id: str | None) -> dict | None:
    return next((r for r in _RESTAURANTS if r["id"] == restaurant_id), None)


def _menu(restaurant_id: str | None) -> list[dict]:
    return _MENUS.get(restaurant_id or "", [])


def _cart(runtime: ToolRuntime) -> list[dict]:
    """Current food cart, copied so we can mutate freely."""
    return [dict(item) for item in runtime.state.get("food_cart", [])]


def _cart_count(cart: list[dict]) -> int:
    return sum(int(item.get("qty", 0)) for item in cart)


def _cart_total(cart: list[dict]) -> float:
    return sum(float(item["price"]) * int(item.get("qty", 0)) for item in cart)


def _money(value: float) -> str:
    return f"${value:.2f}"


def _menu_view(restaurant_id: str | None, cart: list[dict]) -> list[dict]:
    """Menu items annotated with their current quantity in the cart."""
    qty_by_id = {item["id"]: int(item.get("qty", 0)) for item in cart}
    return [{**item, "qty": qty_by_id.get(item["id"], 0)} for item in _menu(restaurant_id)]


def _menu_data_model(restaurant_id: str | None, cart: list[dict]) -> dict:
    restaurant = _restaurant(restaurant_id)
    return {
        "restaurantName": restaurant["name"] if restaurant else "",
        "items": _menu_view(restaurant_id, cart),
        "cartCount": str(_cart_count(cart)),
        "cartTotal": _money(_cart_total(cart)),
    }


def _checkout_items(cart: list[dict]) -> list[dict]:
    return [
        {"id": c["id"], "name": c["name"], "price": c["price"], "qty": int(c.get("qty", 0))}
        for c in cart
    ]


def _tool_message(operations: list[dict], runtime: ToolRuntime, name: str) -> ToolMessage:
    return ToolMessage(
        content=a2ui.render(operations=operations),
        tool_call_id=runtime.tool_call_id,
        name=name,
    )


# ── Tools ──────────────────────────────────────────────────────────────────
@tool
def list_restaurants(runtime: ToolRuntime) -> Command:
    """
    Start the food-ordering flow. Renders step 1 — a `RestaurantList` of the
    available restaurants — and resets the order (clears `food_cart` and the
    selected restaurant). Call this when the user wants to order food, browse
    restaurants, or start over. Also fired by the menu's back button.
    """
    return Command(
        update={
            "selected_restaurant_id": None,
            "food_cart": [],
            "messages": [
                _tool_message(
                    [
                        a2ui.create_surface(LIST_SURFACE_ID, catalog_id=CATALOG_ID),
                        a2ui.update_components(LIST_SURFACE_ID, LIST_SCHEMA),
                        a2ui.update_data_model(LIST_SURFACE_ID, {"restaurants": _RESTAURANTS}),
                    ],
                    runtime,
                    "list_restaurants",
                )
            ],
        }
    )


@tool
def select_restaurant(restaurant_id: str, runtime: ToolRuntime) -> Command:
    """
    INTERNAL — invoked by ActionMiddleware when the user taps a restaurant in
    the `RestaurantList`. Renders step 2: that restaurant's `RestaurantMenu`.
    Switching to a different restaurant starts a fresh cart.
    """
    restaurant = _restaurant(restaurant_id)
    if restaurant is None:
        return Command(
            update={
                "messages": [
                    ToolMessage(
                        content=f"Unknown restaurant: {restaurant_id}",
                        tool_call_id=runtime.tool_call_id,
                        name="select_restaurant",
                    )
                ]
            }
        )

    previous = runtime.state.get("selected_restaurant_id")
    cart = _cart(runtime) if previous == restaurant_id else []

    return Command(
        update={
            "selected_restaurant_id": restaurant_id,
            "food_cart": cart,
            "messages": [
                _tool_message(
                    [
                        a2ui.create_surface(MENU_SURFACE_ID, catalog_id=CATALOG_ID),
                        a2ui.update_components(MENU_SURFACE_ID, MENU_SCHEMA),
                        a2ui.update_data_model(MENU_SURFACE_ID, _menu_data_model(restaurant_id, cart)),
                    ],
                    runtime,
                    "select_restaurant",
                )
            ],
        }
    )


@tool
def add_to_cart(item_id: str, runtime: ToolRuntime) -> Command:
    """
    INTERNAL — invoked when the user taps "Add" / "+" on a menu item. Adds the
    item to the shared `food_cart` (incrementing quantity if already present)
    and refreshes the menu's data model so the stepper and totals update.
    """
    restaurant_id = runtime.state.get("selected_restaurant_id")
    cart = _cart(runtime)
    menu_item = next((i for i in _menu(restaurant_id) if i["id"] == item_id), None)

    if menu_item is not None:
        existing = next((c for c in cart if c["id"] == item_id), None)
        if existing is not None:
            existing["qty"] = int(existing.get("qty", 0)) + 1
        else:
            cart.append({**menu_item, "qty": 1})

    return Command(
        update={
            "food_cart": cart,
            "messages": [
                _tool_message(
                    [a2ui.update_data_model(MENU_SURFACE_ID, _menu_data_model(restaurant_id, cart))],
                    runtime,
                    "add_to_cart",
                )
            ],
        }
    )


@tool
def remove_from_cart(item_id: str, runtime: ToolRuntime) -> Command:
    """
    INTERNAL — invoked when the user taps "−" on a menu item. Decrements that
    item's quantity in the shared `food_cart`, dropping it when it hits zero,
    and refreshes the menu's data model.
    """
    restaurant_id = runtime.state.get("selected_restaurant_id")
    cart = _cart(runtime)
    existing = next((c for c in cart if c["id"] == item_id), None)

    if existing is not None:
        existing["qty"] = int(existing.get("qty", 0)) - 1
        if existing["qty"] <= 0:
            cart = [c for c in cart if c["id"] != item_id]

    return Command(
        update={
            "food_cart": cart,
            "messages": [
                _tool_message(
                    [a2ui.update_data_model(MENU_SURFACE_ID, _menu_data_model(restaurant_id, cart))],
                    runtime,
                    "remove_from_cart",
                )
            ],
        }
    )


@tool
def view_checkout(runtime: ToolRuntime) -> Command:
    """
    INTERNAL — invoked when the user taps "View Cart" / "Checkout" on the menu.
    Renders step 3: the `CartSummary` order review (with quantities) on the
    `order-checkout` surface, with a Pay button wired to `payOrder`.
    """
    cart = _cart(runtime)
    return Command(
        update={
            "messages": [
                _tool_message(
                    [
                        a2ui.create_surface(CHECKOUT_SURFACE_ID, catalog_id=CATALOG_ID),
                        a2ui.update_components(CHECKOUT_SURFACE_ID, SUMMARY_SCHEMA),
                        a2ui.update_data_model(
                            CHECKOUT_SURFACE_ID,
                            {
                                "items": _checkout_items(cart),
                                "total": _money(_cart_total(cart)),
                                "status": "pending",
                                "payAction": "payOrder",
                            },
                        ),
                    ],
                    runtime,
                    "view_checkout",
                )
            ],
        }
    )


@tool
def pay_order(runtime: ToolRuntime) -> Command:
    """
    INTERNAL — invoked when the user taps "Pay" on the order checkout. Sample
    no-op payment: flips the checkout's data model to `status: "paid"` for the
    confirmation UI and clears the shared `food_cart`.
    """
    cart = _cart(runtime)
    return Command(
        update={
            "food_cart": [],
            "messages": [
                _tool_message(
                    [
                        a2ui.update_data_model(
                            CHECKOUT_SURFACE_ID,
                            {
                                "items": _checkout_items(cart),
                                "total": _money(_cart_total(cart)),
                                "status": "paid",
                                "payAction": "payOrder",
                            },
                        )
                    ],
                    runtime,
                    "pay_order",
                )
            ],
        }
    )


food_tools = [
    list_restaurants,
    select_restaurant,
    add_to_cart,
    remove_from_cart,
    view_checkout,
    pay_order,
]
