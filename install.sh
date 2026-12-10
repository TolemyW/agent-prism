#!/bin/zsh
# Connect agent-prism's tools to a records directory.
# usage: install.sh <records-dir> [--proxy <url>] [--init] [--board] [--dry-run]
#
# - Writes thin wrappers into <records-dir>/bin/, one per tool in this checkout's bin/,
#   with the same file names. Each wrapper sets AGENT_PRISM_RECORDS to <records-dir> and
#   runs the tool from here, so `bin/dispatch.sh ...` keeps working from <records-dir>.
#   Before replacing a bin/ that holds anything else, copies it to bin.bak-<YYYY-MM-DD>/.
#   Files are replaced one by one (write, then rename), so bin/ never goes missing.
# - Config ~/.config/agent-prism/config (or $AGENT_PRISM_CONFIG): adds AGENT_PRISM_RECORDS
#   if it has none, and sets AGENT_PRISM_PROXY when --proxy is given.
# - --init: creates TASKS.md and tasks/ from templates/ when they are missing.
# - --board: installs the board mods in the Herdr app (board/install.sh), and puts
#   board/open.sh and board/close.sh wrappers in <records-dir>. A board/ there holding
#   anything else is first moved aside whole to board.bak-<YYYY-MM-DD>/.
# Run it again after adding a tool; wrappers it made before are replaced without a new backup.
set -eu
prism=${0:A:h}
marker="agent-prism wrapper"
records="" proxy="" set_proxy=0 init=0 board=0 dry=0
while (( $# )); do
  case $1 in
    --proxy) proxy=$2; set_proxy=1; shift 2 ;;
    --init) init=1; shift ;;
    --board) board=1; shift ;;
    --dry-run) dry=1; shift ;;
    -h|--help) sed -n '2,17p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    -*) print -u2 "unknown option: $1"; exit 2 ;;
    *) [[ -z $records ]] || { print -u2 "one records directory only"; exit 2; }; records=$1; shift ;;
  esac
done
[[ -n $records ]] || { print -u2 "usage: install.sh <records-dir> [--proxy <url>] [--init] [--board] [--dry-run]"; exit 2; }
[[ -d $records ]] || { print -u2 "no such directory: $records"; exit 2; }
records=${records:A}
[[ $records != $prism && $records != $prism/* ]] || { print -u2 "the records directory must be outside agent-prism"; exit 2; }

do_() { if (( dry )); then print -r -- "would: $*"; else "$@"; fi; }

# --- records skeleton
if (( init )); then
  [[ -f $records/TASKS.md ]] || do_ cp "$prism/templates/TASKS.md" "$records/TASKS.md"
  [[ -d $records/tasks ]] || do_ mkdir "$records/tasks"
fi
[[ -f $records/TASKS.md ]] || print -u2 "note: $records has no TASKS.md (add one, or run with --init)"

# --- config
conf=${AGENT_PRISM_CONFIG:-${XDG_CONFIG_HOME:-$HOME/.config}/agent-prism/config}
set_key() {  # set_key KEY value [only-if-missing]
  local key=$1 value=$2 keep=${3:-0}
  if [[ -f $conf ]] && grep -q "^$key=" "$conf"; then
    (( keep )) && { print -r -- "config: keeping $(grep "^$key=" "$conf")"; return; }
    if (( dry )); then print -r -- "would: set $key in $conf"; return; fi
    python3 - "$conf" "$key" "$value" <<'PY'
import sys
path, key, value = sys.argv[1:]
lines = open(path, encoding="utf-8").read().splitlines()
lines = [key + "=" + value if l.startswith(key + "=") else l for l in lines]
open(path, "w", encoding="utf-8").write("\n".join(lines) + "\n")
PY
  else
    if (( dry )); then print -r -- "would: add $key to $conf"; return; fi
    mkdir -p "${conf:h}"
    print -r -- "$key=$value" >> "$conf"
  fi
  print -r -- "config: $key set in $conf"
}
set_key AGENT_PRISM_RECORDS "$records" 1
(( set_proxy )) && set_key AGENT_PRISM_PROXY "$proxy"

# --- wrappers
bin=$records/bin
foreign=()
if [[ -d $bin ]]; then
  for f in "$bin"/*(N); do
    grep -q "$marker" "$f" 2>/dev/null || foreign+=("${f:t}")
  done
fi
if (( ${#foreign} )); then
  backup=$records/bin.bak-$(date +%Y-%m-%d)
  [[ ! -e $backup ]] || { print -u2 "backup $backup already exists; move it away first"; exit 1; }
  print -r -- "backup: ${foreign[*]} -> $backup/"
  do_ cp -pR "$bin" "$backup"
fi
do_ mkdir -p "$bin"
for tool in "$prism"/bin/*(N.); do
  name=${tool:t}
  case $name in
    *.py) body="#!/usr/bin/env python3
# $marker (made by install.sh). Tools: $prism. Records: the directory above this bin/.
import os, sys
os.environ[\"AGENT_PRISM_RECORDS\"] = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
tool = \"$prism/bin/$name\"
os.execv(sys.executable, [sys.executable, tool] + sys.argv[1:])" ;;
    *) body="#!/bin/zsh
# $marker (made by install.sh). Tools: $prism. Records: the directory above this bin/.
export AGENT_PRISM_RECORDS=\"\${0:A:h:h}\"
exec \"$prism/bin/$name\" \"\$@\"" ;;
  esac
  if (( dry )); then print -r -- "would: write $bin/$name"; continue; fi
  tmp=$bin/.$name.tmp.$$
  print -r -- "$body" > "$tmp"
  chmod 755 "$tmp"
  mv -f "$tmp" "$bin/$name"
  print -r -- "wrapper: $bin/$name"
done
# --- board
if (( board )); then
  if (( dry )); then "$prism/board/install.sh" --dry-run; else "$prism/board/install.sh"; fi
  bdir=$records/board
  bforeign=()
  if [[ -d $bdir ]]; then
    for f in "$bdir"/*(ND); do
      grep -q "$marker" "$f" 2>/dev/null || bforeign+=("${f:t}")
    done
  fi
  if (( ${#bforeign} )); then
    bbackup=$records/board.bak-$(date +%Y-%m-%d)
    [[ ! -e $bbackup ]] || { print -u2 "backup $bbackup already exists; move it away first"; exit 1; }
    print -r -- "backup: board/ -> $bbackup/"
    do_ mv "$bdir" "$bbackup"
  fi
  do_ mkdir -p "$bdir"
  for name in open.sh close.sh; do
    body="#!/bin/sh
# $marker (made by install.sh). Tools: $prism. Records: the directory above this board/.
AGENT_PRISM_RECORDS=\$(cd \"\$(dirname \"\$0\")/..\" && pwd -P)
export AGENT_PRISM_RECORDS
exec \"$prism/board/$name\" \"\$@\""
    if (( dry )); then print -r -- "would: write $bdir/$name"; continue; fi
    print -r -- "$body" > "$bdir/.$name.tmp.$$"
    chmod 755 "$bdir/.$name.tmp.$$"
    mv -f "$bdir/.$name.tmp.$$" "$bdir/$name"
    print -r -- "wrapper: $bdir/$name"
  done
fi
(( dry )) || print -r -- "done. Try: (cd ${(q)records} && bin/status.sh)"
