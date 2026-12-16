#!/bin/sh
# Installs the board's two mods into the Herdr app; the app loads them at once, no restart.
# Run again after editing anything under board/.
#   board/install.sh [--dry-run]
# - agent-prism-board gets main.js, mod.json, board-data.py and prism_config.py (the
#   data script reads the records directory from its config), so the installed mod does
#   not depend on where this repository lives.
# - Only with a runtime whose terminals the Herdr app can show (AGENT_PRISM_RUNTIME).
# A screen row is shown by bash-screen's own mod, which bash-screen's Herdr setup installs.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
prism=$(dirname "$here")
home=${HERDR_APP_HOME:-$HOME/.config/herdr-app}
dry=0
[ "${1:-}" = --dry-run ] && dry=1
do_() { if [ $dry = 1 ]; then echo "would: $*"; else "$@"; fi; }

python3 "$prism/lib/prism_runtime.py" need board >/dev/null
[ -d "$home/mods" ] || { echo "No Herdr app folder at $home. Install the Herdr app (https://herdr.dev) and open it once." >&2; exit 1; }
command -v herdr-app >/dev/null || { echo "herdr-app is not on PATH; it comes with the Herdr app." >&2; exit 1; }
[ -f "$home/mods/bash-screen/main.js" ] || echo "Note: the bash-screen mod is not installed; screen rows will show nothing under the board." >&2

for name in agent-prism-board agent-prism-preview; do
  do_ mkdir -p "$home/mods/$name"
  do_ cp "$here/mods/$name/main.js" "$here/mods/$name/mod.json" "$home/mods/$name/"
done
do_ cp "$here/bin/board-data.py" "$prism/lib/prism_config.py" "$home/mods/agent-prism-board/"
[ $dry = 1 ] && exit 0
for name in agent-prism-board agent-prism-preview; do
  herdr-app check "$home/mods/$name" >/dev/null || { echo "check failed: $name" >&2; exit 1; }
done
echo "Installed agent-prism-board and agent-prism-preview in $home/mods."
echo "Open beside a terminal: $here/open.sh"
