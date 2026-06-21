"""
Fixed-schema A2UI tool: counter widget.

Schema is loaded from a JSON file. Only the data changes per invocation.
The Flutter side renders this surface with `MyCounter` (see
example/lib/counter.dart) — a row with `−` / `+` buttons and the current
value in between, bound to `/count` in the surface data model.
"""

from __future__ import annotations

from pathlib import Path
from typing import TypedDict

from copilotkit import a2ui
from langchain.tools import tool

CATALOG_ID = "copilotkit://app-dashboard-catalog"
SURFACE_ID = "counter-result"
COUNTER_SCHEMA = a2ui.load_schema(
    Path(__file__).parent / "schemas" / "counter_schema.json"
)


class Counter(TypedDict):
    count: str


@tool
def build_counter(counter: Counter) -> str:
    """
    Render an interactive counter UI. Pass the initial value as a string
    in `counter.count` (e.g. {"count": "0"}). The `−` / `+` buttons fire
    "decrement" / "increment" UserActionEvents on the client, which are
    forwarded to the backend via `forwarded_props.pending_action`.
    """
    return a2ui.render(
        operations=[
            a2ui.create_surface(SURFACE_ID, catalog_id=CATALOG_ID),
            a2ui.update_components(SURFACE_ID, COUNTER_SCHEMA),
            a2ui.update_data_model(SURFACE_ID, counter),
        ],
    )
