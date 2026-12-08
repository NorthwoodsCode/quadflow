"""Call one function of the checked project in its own process and print the result as JSON.

Usage: python3 -I -B call.py ROOT module.path:function JSON_ARGS
Prints {"value": ..., "type": ..., "args_after": [...]} or {"error": "<ExceptionName>", "message": "..."};
exit 0 either way, exit 3 on a usage problem. `args_after` is the argument list after the call, so a
checker can see whether the function changed what it was given. Acceptance checkers spawn this so the
checked code never runs in their process.
"""
import importlib
import json
import sys

try:
    root, target, raw = sys.argv[1], sys.argv[2], sys.argv[3]
    module_name, function_name = target.split(":")
    args = json.loads(raw)
except (IndexError, ValueError):
    print(json.dumps({"error": "Usage", "message": "ROOT module:function JSON_ARGS"}))
    sys.exit(3)
sys.path.insert(0, root)
try:
    value = getattr(importlib.import_module(module_name), function_name)(*args)
    print(json.dumps({"value": value, "type": type(value).__name__, "args_after": args}, default=str))
except BaseException as error:  # noqa: BLE001 - the caller judges the error by name
    print(json.dumps({"error": type(error).__name__, "message": str(error)[:500]}))
