#!/bin/sh
# Closes the task board and the pane under it (the board mod closes both).
# Without a shown board, nothing happens.
set -eu
herdr-app do agent-prism-board.close
