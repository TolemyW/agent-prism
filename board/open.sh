#!/bin/sh
# Opens the task board to the right of a terminal, with the preview under it
# (the board splits its own pane for that).
#   open.sh [terminal]   default: $HC_TERMINAL_ID, the terminal this runs in
# The records directory goes to the board as its prop `records`: $AGENT_PRISM_RECORDS
# when set (a records directory's own board/open.sh sets it), else the board reads
# the agent-prism config.
set -eu
python3 "$(cd "$(dirname "$0")" && pwd -P)/../lib/prism_runtime.py" need board >/dev/null
terminal=${1:-${HC_TERMINAL_ID:-}}
if [ -z "$terminal" ]; then
  echo "usage: open.sh <terminal>   (not inside an hc terminal)" >&2
  exit 1
fi

pane=$(herdr-app ls | python3 -c '
import json, sys
want = sys.argv[1]
for s in json.load(sys.stdin)["spaces"]:
    for t in s["tabs"]:
        for x in t.get("terminals", []):
            if x.get("terminal") == want and x.get("pane"):
                print(x["pane"]); sys.exit()
' "$terminal")
if [ -z "$pane" ]; then
  echo "Terminal $terminal has no pane in the Herdr app window." >&2
  exit 1
fi

args=$(python3 -c '
import json, os, sys
props = {"preview": True}
if os.environ.get("AGENT_PRISM_RECORDS"):
    props["records"] = os.environ["AGENT_PRISM_RECORDS"]
print(json.dumps({"direction": "right", "pane": sys.argv[1], "mod": "agent-prism-board", "props": props}))
' "$pane")
herdr-app do pane.split "$args"
echo "Opened the board beside $terminal. Close it with: $(dirname "$0")/close.sh"
