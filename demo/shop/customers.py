"""Customer-facing names."""
from __future__ import annotations


def display_name(name: str | None) -> str:
    """The name to greet a customer by. Anonymous customers are greeted as Guest."""
    return name or "Guest"
