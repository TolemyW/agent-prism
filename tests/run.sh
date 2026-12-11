#!/bin/zsh
# Tests against a fake hc (tests/fake-hc) and a throwaway records directory.
# Nothing here reaches a real terminal: PATH puts the fake hc first.
# usage: tests/run.sh
set -eu
root=${0:A:h:h}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/path" "$tmp/records/tasks" "$tmp/project"
ln -s "$root/tests/fake-hc" "$tmp/path/hc"
export PATH="$tmp/path:$PATH" FAKE_HC_STATE="$tmp/hc.json" FAKE_HC_LOG="$tmp/hc.log"
export AGENT_PRISM_CONFIG="$tmp/none" AGENT_PRISM_RECORDS="$tmp/records" AGENT_PRISM_PROXY=http://proxy.example:3128
cp "$root/templates/TASKS.md" "$tmp/records/TASKS.md"
fails=0
ok()   { print -r -- "ok    $1"; }
bad()  { print -r -- "FAIL  $1"; fails=$((fails + 1)); }
check() { local what=$1; shift; if "$@"; then ok "$what"; else bad "$what"; fi; }
state() { print -r -- "$1" > "$FAKE_HC_STATE"; : > "$FAKE_HC_LOG"; }
term() {  # address name state status [extra json]
  print -r -- "\"$1\": {\"address\": \"$1\", \"name\": \"$2\", \"state\": \"$3\", \"cwd\": \"$tmp/project\", \"parent\": \"t1\", \"created_ms\": ${6:-1}, \"status\": {\"app\": \"claude-code\", \"state\": \"$4\"}, \"labels\": {\"router\": \"1\", \"task\": \"$2\", \"thread\": \"demo\", \"claude.session\": \"sid-$2\"}${5:-}}"
}

# --- dispatch
print 'do the thing' > "$tmp/p.txt"
state "{\"terminals\": {}}"
out=$("$root/bin/dispatch.sh" alpha "$tmp/project" "$tmp/p.txt" --thread demo --dry-run)
check "dispatch --dry-run puts the proxy and the task name in the command" grep -q 'env http_proxy=http://proxy.example:3128 https_proxy=http://proxy.example:3128 BASH_SCREEN_AGENT=alpha claude <prompt 13 bytes>' <<<"$out"
check "dispatch --dry-run names the record in the records dir" grep -q "record: ${tmp:A}/records/tasks/alpha" <<<"$out"
out=$(AGENT_PRISM_PROXY= "$root/bin/dispatch.sh" alpha "$tmp/project" "$tmp/p.txt" --thread demo --dry-run)
check "dispatch without a proxy sets only the task name" grep -q -- '--label thread=demo env BASH_SCREEN_AGENT=alpha claude <prompt' <<<"$out"
"$root/bin/dispatch.sh" alpha "$tmp/project" "$tmp/p.txt" --thread demo >/dev/null
check "dispatch saves prompt-01.md" cmp -s "$tmp/p.txt" "$tmp/records/tasks/alpha/prompt-01.md"
check "dispatch logs the start in task.md" grep -q '启动（prompt-01.md），hc t91' "$tmp/records/tasks/alpha/task.md"
check "dispatch adds a TASKS.md row" grep -q '| demo | alpha |.*| t91 | running |' "$tmp/records/TASKS.md"
if "$root/bin/dispatch.sh" alpha "$tmp/project" "$tmp/p.txt" --thread demo >/dev/null 2>&1; then bad "dispatch refuses a live name"; else ok "dispatch refuses a live name"; fi

# --- send: refusals must not reach `hc send`
print 'next step' > "$tmp/m.txt"
mkdir -p "$tmp/records/tasks/busy" "$tmp/records/tasks/stuck" "$tmp/records/tasks/ghost"
for name st in busy working stuck blocked; do
  state "{\"terminals\": {$(term t5 $name live $st)}}"
  if "$root/bin/send.sh" $name "$tmp/m.txt" 2>/dev/null; then bad "send refuses $st"; else
    check "send refuses $st and sends nothing" sh -c "! grep -q '^send' '$FAKE_HC_LOG'"; fi
done
state "{\"terminals\": {}}"
if "$root/bin/send.sh" ghost "$tmp/m.txt" 2>/dev/null; then bad "send refuses a missing terminal"; else ok "send refuses a missing terminal"; fi
if "$root/bin/send.sh" nobody "$tmp/m.txt" 2>/dev/null; then bad "send refuses a missing record"; else ok "send refuses a missing record"; fi
state "{\"terminals\": {$(term t91 alpha live idle)}}"
"$root/bin/send.sh" alpha "$tmp/m.txt" >/dev/null
check "send saves prompt-02.md and logs it" grep -q '追加指令（prompt-02.md）' "$tmp/records/tasks/alpha/task.md"
check "send calls hc send" grep -q '^send alpha next step' "$FAKE_HC_LOG"

# --- resume
state "{\"terminals\": {
  $(term t2 old-run finished '' ', "reason": "stopped_by_restart"' 1),
  $(term t3 killed finished '' ', "reason": "killed"' 1),
  $(term t4 dup finished '' ', "reason": "stopped_by_restart"' 1),
  $(term t6 dup live idle '' 2),
  $(term t7 busy live working),
  $(term t8 mine live idle ', "parent": "t0"'),
  $(term t0 router live working)}}"
out=$(HC_TERMINAL_ID=t0 "$root/bin/resume.py" --dry-run)
check "resume plans a restart-ended terminal" grep -q '^resume old-run .*finished/stopped_by_restart' <<<"$out"
check "resume skips one killed on purpose" grep -q '^skip   killed .*not by a restart' <<<"$out"
check "resume takes the newest terminal of a name" grep -q '^resume dup .*t6 live/idle' <<<"$out"
check "resume skips working" grep -q '^skip   busy .*state working' <<<"$out"
check "resume skips one already under the parent" grep -q '^skip   mine .*already under t0' <<<"$out"
check "resume skips the parent itself" grep -q '^skip   router .*parent terminal itself' <<<"$out"
check "resume keeps labels, adds the proxy and the task name" grep -q -- '--label thread=demo env http_proxy=http://proxy.example:3128 https_proxy=http://proxy.example:3128 BASH_SCREEN_AGENT=old-run claude --resume sid-old-run' <<<"$out"
check "resume --dry-run calls nothing that changes state" sh -c "! grep -qE '^(kill|rm|run|send|keys)' '$FAKE_HC_LOG'"
HC_TERMINAL_ID=t0 "$root/bin/resume.py" old-run dup >/dev/null
check "resume: live one killed and removed before the new run" sh -c "grep -n -E '^(kill t6|rm t6|run .*--name dup)' '$FAKE_HC_LOG' | cut -d: -f1 | tr '\n' ' ' | grep -qE '^[0-9]+ [0-9]+ [0-9]+ $' && grep -q '^kill t6' '$FAKE_HC_LOG'"
check "resume: finished one started first, removed after" sh -c "awk '/^run .*--name old-run/{r=NR} /^rm t2/{m=NR} END{exit !(r && m > r)}' '$FAKE_HC_LOG'"
print "| 启动 | thread | name | 项目 | hc | 状态 | 结果 |\n|---|---|---|---|---|---|---|\n| x | demo | gone | p | t2 | closed | |" >> "$tmp/records/TASKS.md"
state "{\"terminals\": {$(term t2 gone finished '' ', "reason": "stopped_by_restart"')}}"
out=$(HC_TERMINAL_ID=t0 "$root/bin/resume.py" --dry-run)
check "resume skips a task closed in TASKS.md" grep -q '^skip   gone .*closed in TASKS.md' <<<"$out"

# --- compact
state "{\"terminals\": {$(term t5 agent live idle ', "screen_text": "x\n ctx:52% ", "on_keys": {"status": {"app": "claude-code", "state": "working"}}, "on_wait": {"status": {"app": "claude-code", "state": "idle"}, "screen_text": "y\n ctx:9% "}')}}"
out=$("$root/bin/compact.py" agent --dry-run)
check "compact --dry-run reads ctx and sends nothing" sh -c "grep -q 'ctx before: 52%' <<'X'
$out
X
! grep -qE '^(keys|send)' '$FAKE_HC_LOG'"
out=$("$root/bin/compact.py" agent)
check "compact types /compact key by key" grep -q '^keys t5 / c o m p a c t enter' "$FAKE_HC_LOG"
check "compact waits and reports before and after" grep -q 'ctx after: 9% (before: 52%)' <<<"$out"
state "{\"terminals\": {$(term t5 agent live working)}}"
if "$root/bin/compact.py" agent 2>/dev/null; then bad "compact refuses working"; else ok "compact refuses working"; fi

# --- screen-stop
ln -s "$root/tests/fake-bash-screen" "$tmp/path/bash-screen"
mkdir -p "$tmp/app"
export FAKE_BS_STATE="$tmp/bs.json" FAKE_BS_LOG="$tmp/bs.log" AGENT_PRISM_APP_HOME="$tmp/app"
shown() { print -r -- "{\"agent-prism-board.panes\": {\"count\": 3, \"panes\": [{\"pane\": \"p1\", \"mod\": null, \"focused\": true}, {\"pane\": \"p3\", \"mod\": \"$1\", \"focused\": false${2:+, \"screen\": \"$2\"}}]}}" > "$tmp/app/shared.json"; }
sstate() {
  state "{\"terminals\": {$(term t5 agent live idle ', "labels": {"router": "1", "screen": "host-x/sess-1"}'), $(term t6 other live idle)}}"
  print -r -- "{\"sessions\": {\"sess-1\": \"running\", \"keep\": \"running\"}, \"come_back\": ${1:-false}}" > "$FAKE_BS_STATE"; : > "$FAKE_BS_LOG"
}
sstate; shown bash-screen host-x/sess-1
out=$("$root/bin/screen-stop.py" host-x/sess-1 --forget --dry-run)
check "screen-stop --dry-run names the label and the stop" grep -q 'bash-screen --host host-x --session sess-1 stop --forget' <<<"$out"
check "screen-stop --dry-run changes nothing" sh -c "! grep -q '^label' '$FAKE_HC_LOG' && ! grep -q stop '$FAKE_BS_LOG'"
if "$root/bin/screen-stop.py" host-x/sess-1 --wait 1 --settle 0 >"$tmp/out" 2>&1; then bad "screen-stop refuses while the board shows it"; else ok "screen-stop refuses while the board shows it"; fi
check "screen-stop removed only that terminal's label" sh -c "grep -qx 'label t5 screen=' '$FAKE_HC_LOG' && ! grep -q 'label t6' '$FAKE_HC_LOG'"
check "screen-stop does not stop a session the board still shows" sh -c "! grep -q stop '$FAKE_BS_LOG' && grep -q 'board still shows host-x/sess-1' '$tmp/out'"
sstate; shown bash-screen host-x/sess-1
( sleep 1; shown agent-prism-preview ) &
out=$("$root/bin/screen-stop.py" host-x/sess-1 --forget --wait 10 --settle 0)
wait
check "screen-stop waits for the board, then stops with --forget" sh -c "grep -qx -- '--host host-x --session sess-1 stop --forget' '$FAKE_BS_LOG'"
check "screen-stop checks it stayed stopped" grep -q 'still stopped after 0s: stopped' <<<"$out"
check "screen-stop leaves other sessions alone" sh -c "! grep -q keep '$FAKE_BS_LOG' && grep -q '\"keep\": \"running\"' '$FAKE_BS_STATE'"
sstate true; shown agent-prism-preview
if out=$("$root/bin/screen-stop.py" host-x/sess-1 --settle 0); then bad "screen-stop reports a session that came back"; else check "screen-stop reports a session that came back" grep -q 'came back' <<<"$out"; fi
sstate; rm -f "$tmp/app/shared.json"
if "$root/bin/screen-stop.py" host-x/sess-1 --wait 0 --settle 0 >/dev/null; then ok "screen-stop without a board stops at once"; else bad "screen-stop without a board stops at once"; fi
unset AGENT_PRISM_APP_HOME

# --- tlog
printf '# x\n\n## 时间线\n- a\n\n## 结果\n\nr\n' > "$tmp/t.md"
python3 "$root/bin/tlog.py" "$tmp/t.md" "- b"
check "tlog inserts at the end of 时间线" cmp -s "$tmp/t.md" =(printf '# x\n\n## 时间线\n- a\n- b\n\n## 结果\n\nr\n')

print "\n$fails failed"
(( fails == 0 ))
