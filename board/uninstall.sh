#!/bin/sh
# Removes the board's mods from the Herdr app, after closing an open board.
# bash-screen's own mod stays.
set -eu
home=${HERDR_APP_HOME:-$HOME/.config/herdr-app}
herdr-app do agent-prism-board.close >/dev/null 2>&1 || true
for name in agent-prism-board agent-prism-preview router-board router-board-preview router-board-frame; do
  rm -rf "${home:?}/mods/$name"
done
rm -rf "${home:?}/data/router-board"
echo "Removed the board mods from $home."
