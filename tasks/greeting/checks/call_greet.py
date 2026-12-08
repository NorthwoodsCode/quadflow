"""Run one callable case in its own process. Used by acceptance.py; never imported by it."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(sys.argv[1])))
from app.greeting import greet  # noqa: E402

print(json.dumps(greet(*json.loads(sys.argv[2]))))
