#!/bin/zsh
# Launch a worker agent in a terminal of the runtime and open its task record.
# usage: bin/dispatch.sh <name> <project-dir> <prompt-file> --thread <slug> [--kind claude|codex] [--dry-run]
# Records go to $AGENT_PRISM_RECORDS; the runtime and the proxy come from the config too
# (lib/prism_config.py). lib/prism_runtime.py adds the labels and the agent's environment.
set -eu
source "${0:A:h:h}/lib/config.zsh"

name=${1:?name}; cwd=${2:?project dir}; prompt=${3:?prompt file}; shift 3
thread="" kind=claude dry=0
while (( $# )); do
  case $1 in
    --thread) thread=$2; shift 2 ;;
    --kind) kind=$2; shift 2 ;;
    --dry-run) dry=1; shift ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

[[ $name =~ '^[a-z0-9_-]{1,32}$' ]] || { echo "bad name (a-z 0-9 _ -, max 32): $name" >&2; exit 2; }
[[ $thread =~ '^[a-z0-9_-]{1,32}$' ]] || { echo "--thread <slug> is required (a-z 0-9 _ -)" >&2; exit 2; }
[[ -d $cwd ]] || { echo "no such dir: $cwd" >&2; exit 2; }
[[ -s $prompt ]] || { echo "empty or missing prompt: $prompt" >&2; exit 2; }
prism_need_records
cwd=${cwd:A}
rt_name=$($prism_rt need dispatch.sh)
rc=0; $prism_rt state "$name" >/dev/null || rc=$?
case $rc in
  0) echo "a live terminal is already named $name" >&2; exit 1 ;;
  1) ;;  # the name is free
  *) exit $rc ;;
esac

rec="$PRISM_RECORDS/tasks/$name"
now=$(date '+%Y-%m-%d %H:%M')
launch=(launch --name "$name" --cwd "$cwd" --thread "$thread")

if (( dry )); then
  print -r -- "record: $rec"
  $prism_rt $launch --dry-run -- "$kind" "<prompt $(wc -c <"$prompt" | tr -d ' ') bytes>"
  exit 0
fi

mkdir -p "$rec"
p=("$rec"/prompt-*.md(N)); n=$(( ${#p} + 1 ))
cp "$prompt" "$rec/prompt-$(printf %02d $n).md"

out=$($prism_rt $launch -- "$kind" "$(<"$prompt")")
addr=$(print -r -- "$out" | python3 -c 'import json,sys;print(json.load(sys.stdin)["address"])')

# The head of a task record; templates/task.md shows the whole layout.
if [[ ! -f $rec/task.md ]]; then
  cat > "$rec/task.md" <<MD
# $name

- thread: $thread
- project: \`${cwd/#$HOME/~}\`
- agent: $kind · $rt_name \`$addr\`
- created: $now
- status: running

## Goal

(One or two sentences: what the user wants, and how to tell it is done.)

## Timeline

MD
fi
python3 "$PRISM_BIN/tlog.py" "$rec/task.md" "- $now started (prompt-$(printf %02d $n).md), $rt_name $addr"
print -r -- "| $now | $thread | $name | \`${cwd/#$HOME/~}\` | $addr | running | |" >> "$PRISM_RECORDS/TASKS.md"
print -r -- "$out"
