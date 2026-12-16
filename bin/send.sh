#!/bin/zsh
# Send a follow-up to a worker and log it in its task record.
# usage: bin/send.sh <name> <message-file> [--force-busy]
# Records come from $AGENT_PRISM_RECORDS (see lib/prism_config.py).
set -eu
source "${0:A:h:h}/lib/config.zsh"
name=${1:?name}; msg=${2:?message file}; busy=0
[[ ${3:-} == --force-busy ]] && busy=1
prism_need_records
rec="$PRISM_RECORDS/tasks/$name"
[[ -d $rec ]] || { echo "no task record: $rec" >&2; exit 2; }
[[ -s $msg ]] || { echo "empty or missing message: $msg" >&2; exit 2; }
$prism_rt need send.sh >/dev/null
rc=0; state=$($prism_rt state "$name") || rc=$?
(( rc != 1 )) || { echo "no live terminal named $name" >&2; exit 1; }
(( rc == 0 )) || exit $rc
case $state in
  blocked) echo "$name is blocked on a dialog: read it and ask the user, do not type into it" >&2; exit 1 ;;
  working) (( busy )) || { echo "$name is working; wait for it, or pass --force-busy to queue the message" >&2; exit 1; } ;;
esac
p=("$rec"/prompt-*.md(N)); n=$(( ${#p} + 1 ))
f="prompt-$(printf %02d $n).md"
cp "$msg" "$rec/$f"
$prism_rt send "$name" "$(<"$msg")"
# Insert the log line at the end of the Timeline section (before the next "## " heading), not at end of file.
python3 "$PRISM_BIN/tlog.py" "$rec/task.md" "- $(date '+%Y-%m-%d %H:%M') follow-up sent ($f)"
