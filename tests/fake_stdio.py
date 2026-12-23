"""A small MCP server as a command, for the tests. `die` ends it in the middle of a call."""

import json
import os
import sys
import time

if "--broken" in sys.argv:
    sys.exit("cannot find the module soup")
TOOLS = [{"name": n, "description": n, "inputSchema": {"type": "object"}, "annotations": {"readOnlyHint": True}} for n in ("pid", "die", "env", "slow")]
print("a line that isn't JSON", flush=True)
for line in sys.stdin:
    m = json.loads(line)
    if "id" not in m:
        continue
    result = {}
    if m["method"] == "initialize":
        result = {"protocolVersion": m["params"]["protocolVersion"], "capabilities": {}, "serverInfo": {"name": "pipes", "version": "1"},
                  "instructions": "Pipes and more."}
    elif m["method"] == "tools/list":
        result = {"tools": TOOLS}
    elif m["method"] == "tools/call":
        name = m["params"]["name"]
        if name == "die":
            sys.exit(3)
        if name == "slow":
            time.sleep(20)
        result = {"content": [{"type": "text", "text": str(os.getpid()) if name == "pid" else os.environ.get("PIPES_TOKEN", "none")}]}
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": result}), flush=True)
