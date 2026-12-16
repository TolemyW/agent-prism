#!/bin/zsh
# One line per router-owned terminal: name, thread, address, status, turn, current activity.
set -eu
source "${0:A:h:h}/lib/config.zsh"
PYTHONPATH=$PRISM_LIB exec python3 -c '
import sys
import prism_runtime
try:
    rows = prism_runtime.load().need("status.sh").find({"router": "1"})
except prism_runtime.Problem as e:
    sys.exit("status: %s" % e)
if not rows:
    print("no router terminals")
for t in rows:
    print("%-22s %-14s %-6s %-8s %-7s %s" % (
        t["name"] or "-", t["labels"].get("thread", "-"), t["address"],
        t["state"] or ("live" if t["live"] else "ended"), "turn %s" % t["turn"], (t["msg"] or "")[:70]))
'
