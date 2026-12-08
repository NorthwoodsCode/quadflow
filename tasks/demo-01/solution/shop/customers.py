"""Customer-facing names."""
from __future__ import annotations


def display_name(name: str | None) -> str:
    """The name to greet a customer by. Blank or missing names are greeted as Guest."""
    cleaned = (name or "").strip()
    return cleaned or "Guest"
