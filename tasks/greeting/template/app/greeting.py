"""A deliberately buggy starting point. Keep this saved template unchanged."""
import sys


def greet(name=None):
    return f"Hello, {name or 'World'}!"


if __name__ == "__main__":
    print(greet(sys.argv[1] if len(sys.argv) > 1 else None))
