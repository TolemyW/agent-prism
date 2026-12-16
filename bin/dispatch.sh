#!/bin/sh
# Start an agent in a terminal of its own and open its task record.
# usage: bin/dispatch.sh <name> <project-dir> <prompt-file> --thread <slug> [--goal <text>]
#                        [--kind claude|codex] [--queue] [--dry-run]
# It stores the prompt as tasks/<name>/prompt-NN.md, writes the facts to task.json and brings
# TASKS.md up to date. The agent gets the labels router=1, task and thread, the configured
# proxy, and a session ID chosen here, so the record can bring it back from the first minute.
# --queue only opens the record, with status `queued`; run it again without --queue to start.
# Refused when a live terminal has that name.
exec python3 "$(dirname "$0")/../lib/prism_dispatch.py" dispatch "$@"
