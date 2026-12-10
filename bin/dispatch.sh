#!/bin/zsh
# Launch a worker agent in a Herdr Core terminal and open its task record.
# usage: bin/dispatch.sh <name> <project-dir> <prompt-file> --thread <slug> [--kind claude|codex] [--dry-run]
# Records go to $AGENT_PRISM_RECORDS (see lib/config.zsh); the proxy comes from the config.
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
if hc get "$name" >/dev/null 2>&1; then echo "a live terminal is already named $name" >&2; exit 1; fi

rec="$PRISM_RECORDS/tasks/$name"
now=$(date '+%Y-%m-%d %H:%M')
# The agent's environment: the proxy (hc run does not go through ~/.zshrc), and its task
# name for bash-screen, whose action log then names the task instead of claude-<pid>.
launch_env=(env)
[[ -n $PRISM_PROXY ]] && launch_env+=("http_proxy=$PRISM_PROXY" "https_proxy=$PRISM_PROXY")
launch_env+=("BASH_SCREEN_AGENT=$name")
cmd=(hc run --bg --json --name "$name" --cwd "$cwd" --outlive-parent
     --label router=1 --label "task=$name" --label "thread=$thread"
     $launch_env "$kind" "$(<"$prompt")")

if (( dry )); then
  print -r -- "record: $rec"; print -r -- "${cmd[1,-2]} <prompt $(wc -c <"$prompt" | tr -d ' ') bytes>"; exit 0
fi

mkdir -p "$rec"
p=("$rec"/prompt-*.md(N)); n=$(( ${#p} + 1 ))
cp "$prompt" "$rec/prompt-$(printf %02d $n).md"

out=$("${cmd[@]}")
addr=$(print -r -- "$out" | python3 -c 'import json,sys;print(json.load(sys.stdin)["address"])')

# The head of a task record; templates/task.md shows the whole layout.
if [[ ! -f $rec/task.md ]]; then
  cat > "$rec/task.md" <<MD
# $name

- thread: $thread
- project: \`${cwd/#$HOME/~}\`
- agent: $kind · hc \`$addr\`
- created: $now
- status: running

## 目标

（一两句：用户要什么、验收标准）

## 时间线

MD
fi
python3 "$PRISM_BIN/tlog.py" "$rec/task.md" "- $now 启动（prompt-$(printf %02d $n).md），hc $addr"
print -r -- "| $now | $thread | $name | \`${cwd/#$HOME/~}\` | $addr | running | |" >> "$PRISM_RECORDS/TASKS.md"
print -r -- "$out"
