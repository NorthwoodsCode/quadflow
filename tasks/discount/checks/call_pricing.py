"""Run one callable case in its own process. Used by acceptance.py; never imported by it."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(sys.argv[1])))
from shop.pricing import discounted_total  # noqa: E402

value = discounted_total(json.loads(sys.argv[2]))
print(json.dumps({"value": value, "type": type(value).__name__}))
