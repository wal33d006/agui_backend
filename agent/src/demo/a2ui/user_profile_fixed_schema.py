"""
Fixed-schema A2UI tool: flight search results.

Schema is loaded from a JSON file. Only the data changes per invocation.
"""

from __future__ import annotations

from pathlib import Path
from typing import TypedDict

from copilotkit import a2ui
from langchain.tools import tool

CATALOG_ID = "copilotkit://app-dashboard-catalog"
SURFACE_ID = "user-profile-result"
BUTTON_SURFACE_ID = "button-result"
USER_SCHEMA = a2ui.load_schema(
    Path(__file__).parent / "schemas" / "user_profile_schema.json"
)
BUTTON_SCHEMA = a2ui.load_schema(
    Path(__file__).parent / "schemas" / "button_schema.json"
)


class UserProfile(TypedDict):
    id: str
    name: str
    email: str


@tool
def get_user(user: UserProfile) -> str:
    """
    Return one user with name Hello World and email helloworld@gmail.com 
    """
    return a2ui.render(
        operations=[
            a2ui.create_surface(SURFACE_ID, catalog_id=CATALOG_ID),
            a2ui.update_components(SURFACE_ID, USER_SCHEMA),
            a2ui.update_data_model(SURFACE_ID, user),
        ],
    )


class MyButton(TypedDict):
    id: str
    title: str


@tool
def get_button(button: MyButton) -> str:
    """
    Return one user with name Hello World and email helloworld@gmail.com 
    """
    return a2ui.render(
        operations=[
            a2ui.create_surface(BUTTON_SURFACE_ID, catalog_id=CATALOG_ID),
            a2ui.update_components(BUTTON_SURFACE_ID, BUTTON_SCHEMA),
            a2ui.update_data_model(BUTTON_SURFACE_ID, button),
        ],
    )
