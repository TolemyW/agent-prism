#!/bin/sh
# Connect agent-prism's tools to a records directory.
# usage: install.sh <records-dir> [--init] [--runtime <key>] [--proxy <url>] [--board] [--dry-run]
# `install.sh --help` explains the options; the work is in lib/prism_install.py.
command -v python3 >/dev/null || { echo "install: python3 is needed" >&2; exit 1; }
exec python3 "$(cd "$(dirname "$0")" && pwd -P)/lib/prism_install.py" "$@"
