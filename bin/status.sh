#!/bin/zsh
# One line per router-owned terminal: name, thread, address, status, turn, current activity.
set -eu
code='
import json, subprocess, sys
rows = json.load(sys.stdin)["terminals"]
if not rows:
    print("no router terminals"); sys.exit()
for t in rows:
    d = json.loads(subprocess.run(["hc", "get", t["address"], "--json"], capture_output=True, text=True).stdout or "{}")
    s = d.get("status") or {}
    cols = (t.get("name") or "-", d.get("labels", {}).get("thread", "-"), t["address"],
            t.get("status") or t["state"], "turn %s" % t.get("turn"), (s.get("msg") or "")[:70])
    print("%-22s %-14s %-6s %-8s %-7s %s" % cols)
'
hc ls --label router=1 --json | python3 -c "$code"
