#!/bin/zsh
# Tests against a fake hc (tests/fake-hc), a throwaway records directory, home and config.
# Nothing here reaches a real terminal: PATH puts the fake hc first.
# usage: tests/run.sh
set -eu
root=${0:A:h:h}
tmp=$(mktemp -d)
short=$(mktemp -d /tmp/prism.XXXXXX)  # for a socket: its path must stay under about 100 bytes
listener=
trap '[[ -z $listener ]] || kill $listener; rm -rf "$tmp" "$short"' EXIT
mkdir -p "$tmp/path" "$tmp/records/tasks" "$tmp/project"
ln -s "$root/tests/fake-hc" "$tmp/path/hc"
export PATH="$tmp/path:$PATH" FAKE_HC_STATE="$tmp/hc.json" FAKE_HC_LOG="$tmp/hc.log"
export AGENT_PRISM_CONFIG="$tmp/none" AGENT_PRISM_RECORDS="$tmp/records" AGENT_PRISM_PROXY=http://proxy.example:3128
export CLAUDE_CONFIG_DIR="$tmp/claude"; mkdir -p "$CLAUDE_CONFIG_DIR/projects/p"
cp "$root/templates/TASKS.md" "$tmp/records/TASKS.md"
fails=0
run() { "$@" >"$tmp/out" 2>&1; }
ok()   { print -r -- "ok    $1"; }
bad()  { print -r -- "FAIL  $1"; fails=$((fails + 1)); }
check() { local what=$1; shift; if "$@"; then ok "$what"; else bad "$what"; fi; }
state() { print -r -- "$1" > "$FAKE_HC_STATE"; : > "$FAKE_HC_LOG"; }
term() {  # address name state status [extra json]
  print -r -- "\"$1\": {\"address\": \"$1\", \"name\": \"$2\", \"state\": \"$3\", \"cwd\": \"$tmp/project\", \"parent\": \"t1\", \"created_ms\": ${6:-1}, \"status\": {\"app\": \"claude-code\", \"state\": \"$4\"}, \"labels\": {\"router\": \"1\", \"task\": \"$2\", \"thread\": \"demo\", \"claude.session\": \"sid-$2\"}${5:-}}"
}

talk() {  # session, then human messages: a session file as Claude Code writes it
  local f="$CLAUDE_CONFIG_DIR/projects/p/$1.jsonl"; shift
  python3 - "$f" "$@" <<'PY'
import json, sys
path, texts = sys.argv[1], sys.argv[2:]
with open(path, "w", encoding="utf-8") as f:
    for n, text in enumerate(texts, 1):
        row = {"type": "user", "timestamp": "2026-01-0%dT10:00:00.000Z" % n, "isSidechain": False,
               "origin": {"kind": "human"}, "message": {"role": "user", "content": text}}
        if text.startswith("QUEUED "):
            row = {"type": "attachment", "timestamp": row["timestamp"], "isSidechain": False,
                   "attachment": {"type": "queued_command", "commandMode": "prompt", "origin": {"kind": "human"}, "prompt": text[7:]}}
        if text.startswith("NOTE "):
            row["origin"] = {"kind": "task-notification"}
        f.write(json.dumps(row) + "\n")
    f.write(json.dumps({"type": "user", "timestamp": "2026-01-09T10:00:00.000Z", "message": {"content": [
        {"type": "tool_result", "tool_use_id": "x", "content": "\"human\""}]}}) + "\n")
PY
}
fact() {  # task, python expression on its facts f: true?
  python3 -c 'import json,sys; f = json.load(open(sys.argv[1])); sys.exit(not eval(sys.argv[2]))' "$AGENT_PRISM_RECORDS/tasks/$1/task.json" "$2"
}
record() {  # task [status] [extra json]: a record without a terminal, session sid-<task>
  mkdir -p "$AGENT_PRISM_RECORDS/tasks/$1"
  print -r -- "{\"name\": \"$1\", \"thread\": \"demo\", \"project\": \"$tmp/project\", \"session\": \"sid-$1\", \"created\": \"2026-01-01 10:00\", \"status\": \"${2:-running}\"${3:-}}" > "$AGENT_PRISM_RECORDS/tasks/$1/task.json"
  talk sid-$1 hello
}
fresh() { rm -rf "$tmp/records/tasks"; mkdir -p "$tmp/records/tasks"; cp "$root/templates/TASKS.md" "$tmp/records/TASKS.md"; }

# --- dispatch
print 'do the thing' > "$tmp/p.txt"
state "{\"terminals\": {}}"
out=$("$root/bin/dispatch.sh" alpha "$tmp/project" "$tmp/p.txt" --thread demo --dry-run)
check "dispatch --dry-run puts the proxy and the task name in the command" grep -q 'env http_proxy=http://proxy.example:3128 https_proxy=http://proxy.example:3128 BASH_SCREEN_AGENT=alpha claude --session-id <new session> <prompt 13 bytes>' <<<"$out"
check "dispatch --dry-run names the record in the records dir" grep -q "record: ${tmp:A}/records/tasks/alpha" <<<"$out"
out=$(AGENT_PRISM_PROXY= "$root/bin/dispatch.sh" alpha "$tmp/project" "$tmp/p.txt" --thread demo --dry-run)
check "dispatch without a proxy sets only the task name" grep -q -- '--label thread=demo env BASH_SCREEN_AGENT=alpha claude --session-id <new session> <prompt' <<<"$out"
"$root/bin/dispatch.sh" alpha "$tmp/project" "$tmp/p.txt" --thread demo --goal 'a | b' >/dev/null
check "dispatch saves prompt-01.md" cmp -s "$tmp/p.txt" "$tmp/records/tasks/alpha/prompt-01.md"
check "dispatch logs the start in task.md" grep -q 'started (prompt-01.md), hc t91' "$tmp/records/tasks/alpha/task.md"
check "dispatch adds a TASKS.md row" grep -q '| demo | alpha |.*|  | running |  |' "$tmp/records/TASKS.md"
check "dispatch writes the facts, with the session it started and without the address" sh -c "grep -q -- '--session-id '\$(sed -n 's/.*\"session\": \"\(.*\)\".*/\\1/p' '$tmp/records/tasks/alpha/task.json')' do the thing' '$FAKE_HC_LOG' && ! grep -q t91 '$tmp/records/tasks/alpha/task.json'"
"$root/bin/dispatch.sh" later "$tmp/project" "$tmp/p.txt" --thread demo --queue >/dev/null
check "dispatch --queue opens a record and starts nothing" sh -c "grep -q '| later |.*| queued |' '$tmp/records/TASKS.md' && ! grep -q 'name later' '$FAKE_HC_LOG'"
check "dispatch keeps the goal" fact alpha 'f["goal"] == "a | b" and f["status"] == "running"'
if "$root/bin/dispatch.sh" alpha "$tmp/project" "$tmp/p.txt" --thread demo >/dev/null 2>&1; then bad "dispatch refuses a live name"; else ok "dispatch refuses a live name"; fi

# --- send: refusals must not reach `hc send`
print 'next step' > "$tmp/m.txt"
record busy; record stuck; record ghost
for name st in busy working stuck blocked; do
  state "{\"terminals\": {$(term t5 $name live $st)}}"
  if "$root/bin/send.sh" $name "$tmp/m.txt" 2>/dev/null; then bad "send refuses $st"; else
    check "send refuses $st and sends nothing" sh -c "! grep -q '^send' '$FAKE_HC_LOG'"; fi
done
state "{\"terminals\": {}}"
if "$root/bin/send.sh" ghost "$tmp/m.txt" 2>/dev/null; then bad "send refuses a missing terminal"; else ok "send refuses a missing terminal"; fi
if "$root/bin/send.sh" nobody "$tmp/m.txt" 2>/dev/null; then bad "send refuses a missing record"; else ok "send refuses a missing record"; fi
state "{\"terminals\": {$(term t91 alpha live idle ', "labels": {"router": "1", "task": "alpha", "claude.session": "sid-2", "screen": "h/s"}')}}"
"$root/bin/task.py" set alpha --status waiting-user --waiting 'the user: yes or no' --result 'a | pipe' >/dev/null
check "set shows up in TASKS.md" grep -q '| the user: yes or no | waiting-user | a .| pipe |' "$tmp/records/TASKS.md"
"$root/bin/send.sh" alpha "$tmp/m.txt" >/dev/null
check "send ends the waiting, and keeps a session and screen that changed" fact alpha 'f["status"] == "running" and f["waiting"] is None and f["session"] == "sid-2" and f["labels"] == {"screen": "h/s"}'
check "send saves prompt-02.md and logs it" grep -q 'follow-up sent (prompt-02.md)' "$tmp/records/tasks/alpha/task.md"
check "send calls hc send" grep -q '^send alpha next step' "$FAKE_HC_LOG"

# --- resume
fresh; for n in old-run killed dup busy mine router nofile vanished finished-task put-away; do record $n; done
record finished-task done; record put-away closed ', "archived": "2026-01-02", "labels": {"screen": "h/s"}, "processes": [{"name": "web", "port": 1, "start": "run-web", "stop": "true", "dir": "/"}]'
rm "$CLAUDE_CONFIG_DIR/projects/p/sid-nofile.jsonl"
old_terminals="$(term t2 old-run finished '' ', "reason": "stopped_by_restart"' 1),
  $(term t3 killed finished '' ', "reason": "killed"' 1),
  $(term t4 dup finished '' ', "reason": "stopped_by_restart"' 1),
  $(term t6 dup live idle '' 2),
  $(term t7 busy live working),
  $(term t8 mine live idle ', "parent": "t0"'),
  $(term t9 nofile finished '' ', "reason": "stopped_by_restart"' 1),
  $(term t0 router live working)"
state "{\"terminals\": {$old_terminals}}"
out=$(HC_TERMINAL_ID=t0 "$root/bin/resume.py" --dry-run)
check "resume plans a restart-ended terminal" grep -q '^resume old-run .*finished/stopped_by_restart' <<<"$out"
check "resume plans an open task the runtime forgot" grep -q '^resume vanished .*no terminal' <<<"$out"
check "resume skips one killed on purpose" grep -q '^skip   killed .*not by a restart' <<<"$out"
check "resume takes the newest terminal of a name" grep -q '^resume dup .*t6 live/idle' <<<"$out"
check "resume skips working" grep -q '^skip   busy .*state working' <<<"$out"
check "resume skips one already under the parent" grep -q '^skip   mine .*already under t0' <<<"$out"
check "resume skips the parent itself" grep -q '^skip   router .*parent terminal itself' <<<"$out"
check "resume skips one whose session file is gone" grep -q '^skip   nofile .*file of session sid-nofile is gone' <<<"$out"
check "resume leaves finished and archived tasks alone unless named" sh -c "grep -q '^skip   finished-task' <<'X' && ! grep -q 'resume put-away' <<'X'
$out
X
$out
X"
check "resume keeps labels, adds the proxy and the task name" grep -q -- '--label thread=demo env http_proxy=http://proxy.example:3128 https_proxy=http://proxy.example:3128 BASH_SCREEN_AGENT=old-run claude --resume sid-old-run' <<<"$out"
check "resume --dry-run calls nothing that changes state" sh -c "! grep -qE '^(kill|rm|run|send|keys)' '$FAKE_HC_LOG'"
HC_TERMINAL_ID=t0 "$root/bin/resume.py" old-run dup >/dev/null
check "resume: live one killed and removed before the new run" sh -c "grep -n -E '^(kill t6|rm t6|run .*--name dup)' '$FAKE_HC_LOG' | cut -d: -f1 | tr '\n' ' ' | grep -qE '^[0-9]+ [0-9]+ [0-9]+ $' && grep -q '^kill t6' '$FAKE_HC_LOG'"
check "resume: finished one started first, removed after" sh -c "awk '/^run .*--name old-run/{r=NR} /^rm t2/{m=NR} END{exit !(r && m > r)}' '$FAKE_HC_LOG'"
out=$(HC_TERMINAL_ID=t0 "$root/bin/resume.py" put-away)
check "resume brings an archived task back by name, with its labels" grep -q -- '--name put-away .*--label task=put-away --label thread=demo --label screen=h/s env .*claude --resume sid-put-away' "$FAKE_HC_LOG"
check "resume: it is no longer archived" fact put-away 'f["archived"] is None and f["status"] == "done"'
check "resume says which service is not running, and starts none" grep -q 'not running: web .*cd / && run-web' <<<"$out"

# --- archive
port=$(python3 -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')
fresh; record job
serve() { python3 -m http.server $port --bind 127.0.0.1 >/dev/null 2>&1 & echo $! > "$tmp/web.pid"; for i in {1..50}; do nc -z 127.0.0.1 $port 2>/dev/null && break; sleep 0.1; done; }
serve
"$root/bin/task.py" proc-add job web --port $port --start 'run it' --stop 'false' >"$tmp/out"
check "proc-add says whether it is alive" grep -q 'alive now' "$tmp/out"
check "procs lists it" sh -c "'$root/bin/task.py' procs | grep -q '^alive job .*web .*port $port'"
state "{\"terminals\": {$(term t5 job live working)}}"
if run "$root/bin/task.py" archive job; then bad "archive refuses a working agent"; else check "archive refuses a working agent" grep -q 'is working' "$tmp/out"; fi
state "{\"terminals\": {$(term t5 job live idle ', "labels": {"router": "1", "task": "job", "claude.session": "sid-job", "screen": "h/s"}')}}"
run "$root/bin/task.py" archive job --dry-run
check "archive --dry-run changes nothing" sh -c "grep -q 'end and remove' '$tmp/out' && ! grep -qE '^(kill|rm)' '$FAKE_HC_LOG' && nc -z 127.0.0.1 $port 2>/dev/null"
if run "$root/bin/task.py" archive job; then bad "archive: a process that does not stop"; else
  check "archive: a process that does not stop keeps the terminal" sh -c "grep -q 'web is still alive' '$tmp/out' && ! grep -q '^kill' '$FAKE_HC_LOG'"; fi
"$root/bin/task.py" proc-add job web --port $port --start 'run it' --stop "kill $(<$tmp/web.pid)" >/dev/null
mv "$CLAUDE_CONFIG_DIR/projects/p/sid-job.jsonl" "$tmp/aside"
if run "$root/bin/task.py" archive job; then bad "archive refuses without a session file"; else
  check "archive refuses without a session file, before stopping anything" sh -c "grep -q 'no file for session' '$tmp/out' && nc -z 127.0.0.1 $port 2>/dev/null && ! grep -q '^kill' '$FAKE_HC_LOG'"; fi
mv "$tmp/aside" "$CLAUDE_CONFIG_DIR/projects/p/sid-job.jsonl"
run "$root/bin/task.py" archive job
check "archive stops the process, ends and removes the terminal" sh -c "! nc -z 127.0.0.1 $port 2>/dev/null && grep -q '^kill t5' '$FAKE_HC_LOG' && grep -q '^rm t5' '$FAKE_HC_LOG'"
check "archive keeps what brings it back" fact job 'f["archived"] and f["status"] == "closed" and f["session"] == "sid-job" and f["labels"] == {"screen": "h/s"}'
check "archive moves the row" sh -c "sed -n '/^### Archived/,\$p' '$tmp/records/TASKS.md' | grep -q '| job |'"
record asking waiting-user ', "waiting": "the user: ok?"'; run "$root/bin/task.py" archive asking
check "archive: a task that waits for the user still does" fact asking 'f["archived"] and f["status"] == "waiting-user" and f["waiting"]'

# --- what the user typed directly
fresh; record chat; print 'the first  job' > "$tmp/records/tasks/chat/prompt-01.md"; print 'go on' > "$tmp/records/tasks/chat/prompt-02.md"
talk sid-chat $'the first job\n' $'<pasted_content id="1">\n<hc from="t0">go on</hc>\n</pasted_content id="1">' 'NOTE a task ended' '<hc from="t7">another agent</hc>' $'use port 80\n<hc from="t0">go on</hc>' 'QUEUED stop that'
state "{\"terminals\": {$(term t5 chat live idle)}}"
run "$root/bin/status.sh"
check "status shows what did not come from the router" sh -c "grep -q 'told it directly, 2 not noted' '$tmp/out' && grep -q 'use port 80\$' '$tmp/out' && grep -q 'stop that' '$tmp/out'"
run "$root/bin/task.py" said chat --noted; run "$root/bin/status.sh"
check "status is quiet once it is noted" sh -c "! grep -q directly '$tmp/out'"
record lost; run "$root/bin/status.sh"
check "status names an open task without a terminal" grep -q '^demo  *lost .*no terminal' "$tmp/out"
print '{' > "$tmp/records/tasks/lost/task.json"; run "$root/bin/status.sh"
check "a broken record is named and the others still show" sh -c "grep -q '^demo  *chat ' '$tmp/out' && grep -q 'broken record: .*lost/task.json' '$tmp/out'"
cp "$tmp/records/TASKS.md" "$tmp/before.md"
if run "$root/bin/task.py" set chat --result x; then bad "TASKS.md is not made from broken records"; else check "TASKS.md is not made from broken records" cmp -s "$tmp/before.md" "$tmp/records/TASKS.md"; fi
fresh; record a; print '# Mine\n\nkeep this' > "$tmp/x"; cat "$tmp/records/TASKS.md" >> "$tmp/x"; print 'and this' >> "$tmp/x"; cp "$tmp/x" "$tmp/records/TASKS.md"
run "$root/bin/task.py" render
check "render leaves the rest of TASKS.md alone" sh -c "grep -q '| a |' '$tmp/records/TASKS.md' && ! diff '$tmp/x' '$tmp/records/TASKS.md' | grep -q '^<'"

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
for heading in Timeline 时间线; do
  printf '# x\n\n## %s\n- a\n\n## Result\n\nr\n' $heading > "$tmp/t.md"
  python3 "$root/bin/tlog.py" "$tmp/t.md" "- b"
  check "tlog inserts at the end of $heading" cmp -s "$tmp/t.md" =(printf '# x\n\n## %s\n- a\n- b\n\n## Result\n\nr\n' $heading)
done

# --- board-data: the task table, in English and in older records
state "{\"terminals\": {$(term t5 alpha live idle)}}"
for heading earlier in "## Tasks" "Earlier:" "## 任务" "此前："; do
  mkdir -p "$tmp/board-rec"
  print "$heading\n\n| a | b | name | d | e | f | g |\n|---|---|---|---|---|---|---|\n| x | demo | alpha | p | t5 | waiting-user | newest. $earlier older |" > "$tmp/board-rec/TASKS.md"
  check "board-data reads the result under '$heading'" sh -c "python3 '$root/board/bin/board-data.py' '$tmp/board-rec' | grep -q '\"state\": \"waiting\".*\"result\": \"newest\"'"
done

# --- runtime: choosing it, and one that cannot do everything
state "{\"terminals\": {$(term t5 agent live idle)}}"
record agent
try() {  # try <root> <tool>: run it as it would be used; output in $tmp/out
  local root=$1
  case $2 in
    dispatch.sh) set -- fresh "$tmp/project" "$tmp/p.txt" --thread demo; set -- "$root/bin/dispatch.sh" "$@" ;;
    send.sh) set -- "$root/bin/send.sh" agent "$tmp/m.txt" ;;
    resume.py) set -- "$root/bin/resume.py" --parent t0 ;;
    compact.py) set -- "$root/bin/compact.py" agent ;;
    screen-stop.py) set -- "$root/bin/screen-stop.py" host-x/sess-1 --wait 0 --settle 0 ;;
    *) set -- "$root/bin/$2" ;;
  esac
  "$@" >"$tmp/out" 2>&1
}
tools=(dispatch.sh send.sh status.sh resume.py compact.py screen-stop.py)
untouched() { [[ ! -e $tmp/records/tasks/fresh && ! -e $tmp/records/tasks/agent/prompt-01.md ]] && ! grep -qE '^(run|send|keys|kill|rm|label)' "$FAKE_HC_LOG"; }
for tool in $tools; do
  if AGENT_PRISM_RUNTIME=herdr try "$root" $tool; then bad "$tool refuses an unknown runtime"; else
    check "$tool refuses an unknown runtime" grep -q 'unknown runtime: herdr; .*herdr-core' "$tmp/out"; fi
done
check "an unknown runtime changes nothing" untouched
# A runtime with get and read only, in a copy of the repository.
mkdir "$tmp/partial"; cp -R "$root"/{bin,lib,board,templates,tools,install.sh,LICENSE} "$tmp/partial/"
python3 - "$tmp/partial/lib/prism_runtime.py" <<'PY'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
partial = """class Partial(HerdrCore):
    key = "partial"
    features = frozenset()
    find, send, keys, wait, launch, kill = Runtime.find, Runtime.send, Runtime.keys, Runtime.wait, Runtime.launch, Runtime.kill


"""
text = text.replace("RUNTIMES = {", partial + "RUNTIMES = {").replace("(HerdrCore,)", "(HerdrCore, Partial)")
open(path, "w", encoding="utf-8").write(text)
PY
for tool missing in dispatch.sh launch send.sh send status.sh find resume.py "find, launch, kill, parent, session" compact.py "keys, wait" screen-stop.py find; do
  if AGENT_PRISM_RUNTIME=partial try "$tmp/partial" $tool; then bad "$tool names what the runtime lacks"; else
    check "$tool names what the runtime lacks" grep -q "the runtime partial does not support $tool; missing: $missing " "$tmp/out"; fi
done
check "a lacking runtime changes nothing" untouched
dry() { "$root/bin/dispatch.sh" fresh "$tmp/project" "$tmp/p.txt" --thread demo --dry-run; }
check "AGENT_PRISM_RUNTIME=herdr-core is the same as no key" cmp -s =(dry) =(AGENT_PRISM_RUNTIME=herdr-core dry)
print 'AGENT_PRISM_RUNTIME=nothing\nAGENT_PRISM_RECORDS="'$tmp'/with space"' > "$tmp/conf"; mkdir -p "$tmp/with space/tasks"; cp "$root/templates/TASKS.md" "$tmp/with space/"
if AGENT_PRISM_CONFIG="$tmp/conf" dry >"$tmp/out" 2>&1; then bad "the config file chooses the runtime"; else
  check "the config file chooses the runtime" grep -q 'unknown runtime: nothing' "$tmp/out"; fi
check "the environment wins over the config file" run env AGENT_PRISM_CONFIG="$tmp/conf" AGENT_PRISM_RUNTIME=herdr-core "$root/bin/status.sh"
out=$(unset AGENT_PRISM_RECORDS; AGENT_PRISM_CONFIG="$tmp/conf" AGENT_PRISM_RUNTIME=herdr-core dry)
check "a quoted records directory is read whole" grep -q "record: ${tmp:A}/with space/tasks/fresh" <<<"$out"
if PATH=/usr/bin:/bin try "$root" dispatch.sh; then bad "dispatch without hc says so and writes nothing"; else
  check "dispatch without hc says so and writes nothing" sh -c "grep -q 'not on PATH' '$tmp/out' && [ ! -e '$tmp/records/tasks/fresh' ]"; fi

# --- install and doctor, in a throwaway home
unset AGENT_PRISM_CONFIG AGENT_PRISM_RECORDS AGENT_PRISM_PROXY HC_TERMINAL_ID HC_SESSION http_proxy https_proxy all_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY
export HOME="$tmp/home" XDG_CONFIG_HOME="$tmp/home/.config" XDG_STATE_HOME="$short"
unset HERDR_APP_HOME XDG_DATA_HOME
mkdir "$HOME" "$tmp/checkout"
cp -R "$root"/{bin,lib,board,templates,tools,install.sh,LICENSE} "$tmp/checkout/"; here=$root root=$tmp/checkout
for p in claude codex; do print '#!/bin/sh' > "$tmp/path/$p"; chmod 755 "$tmp/path/$p"; done
rec=$tmp/my-router conf=$XDG_CONFIG_HOME/agent-prism/config
snap() { (cd "$tmp" && find my-router home -type f -exec ls -lT {} + 2>/dev/null || find my-router home -type f -exec ls -l --full-time {} +) | sort; }
empty() { [[ ! -e $rec && ! -e $XDG_CONFIG_HOME && ! -e $HOME/.local ]]; }
if run "$root/install.sh" "$rec"; then bad "install without --init refuses a missing directory"; else check "install without --init refuses a missing directory" empty; fi
run "$root/install.sh" "$rec" --init --proxy http://proxy.test:3128 --dry-run
check "install --dry-run lists the files" grep -q 'create .*/my-router/bin/dispatch.sh' "$tmp/out"
check "install --dry-run writes nothing" empty
check "install shows where each setting comes from" sh -c "grep -q 'AGENT_PRISM_RUNTIME  *herdr-core  *default' '$tmp/out' && grep -q 'AGENT_PRISM_PROXY  *set (not shown)  *from the command line' '$tmp/out'"
for args in "--runtime herdr" "--board"; do
  if run "$root/install.sh" "$rec" --init ${=args}; then bad "install $args stops before writing"; else check "install $args stops before writing" empty; fi
done
check "install --board says what is missing" grep -q 'No Herdr app folder' "$tmp/out"
if run "$tmp/partial/install.sh" "$rec" --init --runtime partial --board; then bad "install --board refuses another runtime"; else
  check "install --board refuses another runtime" sh -c "grep -q 'does not support board; missing: herdr-app' '$tmp/out' && [ ! -e '$rec' ]"; fi
run "$root/install.sh" "$rec" --init --proxy http://proxy.test:3128
check "install --init creates the records directory" sh -c "cd '$rec' && test -f TASKS.md -a -d tasks -a -x bin/doctor.py && grep -q '^# my-router' CLAUDE.md"
check "install does not write a runtime that was not asked for" sh -c "grep -q '^AGENT_PRISM_RECORDS=.*/my-router' '$conf' && ! grep -q RUNTIME '$conf'"
check "install and doctor never print the proxy" sh -c "! grep -q proxy.test '$tmp/out' && grep -q 'proxy .*set (config file)' '$tmp/out'"
: > "$FAKE_HC_LOG"
if run "$rec/bin/doctor.py"; then bad "doctor: a server that is not running"; else check "doctor: a server that is not running" grep -q 'FAIL  hc server .*not running' "$tmp/out"; fi
check "doctor does not call hc commands that would start the server" sh -c "! grep -qvx -- --version '$FAKE_HC_LOG'"
mkdir -p "$short/herdr-core/default"
python3 -c '
import socket, sys, time
s = socket.socket(socket.AF_UNIX); s.bind(sys.argv[1]); s.listen(); time.sleep(600)' "$short/herdr-core/default/default.sock" &
listener=$!
for i in {1..50}; do [[ -S $short/herdr-core/default/default.sock ]] && break; sleep 0.1; done
check "doctor: all good" run "$rec/bin/doctor.py"
before=$(snap)
run "$root/install.sh" "$rec" --init --proxy http://proxy.test:3128
check "install again changes nothing" test "$before" = "$(snap)"
print 'mine' > "$rec/bin/my-tool"; run "$root/install.sh" "$rec"
check "install leaves another file in bin/ alone, without a backup" sh -c "grep -q mine '$rec/bin/my-tool' && ! ls -d '$rec'/bin.bak-* 2>/dev/null"
for i in 1 2; do print "mine $i" > "$rec/bin/send.sh"; run "$rec/bin/doctor.py" || true; run "$root/install.sh" "$rec"; done
baks=("$rec"/bin.bak-*(N)); check "install backs up a tool that is not its own, twice a day too" sh -c "[ ${#baks} = 2 ] && grep -q 'mine 1' '${baks[1]}/send.sh' && grep -q 'mine 2' '${baks[2]}/send.sh' && grep -q 'agent-prism wrapper' '$rec/bin/send.sh'"
print '# note\nOTHER=1' >> "$conf"; run "$root/install.sh" "$rec" --proxy 'http://u:p a@proxy.test:1' --runtime herdr-core
check "install changes one key and keeps the rest" sh -c "grep -qx OTHER=1 '$conf' && grep -qx '# note' '$conf' && grep -qx AGENT_PRISM_RUNTIME=herdr-core '$conf' && [ \$(grep -c PROXY '$conf') = 1 ]"
check "a proxy with a space is read back whole" test "$(PYTHONPATH="$root/lib" python3 -c 'import prism_config; print(prism_config.records()); print(prism_config.proxy())')" = "${rec:A}
http://u:p a@proxy.test:1"
run "$rec/bin/doctor.py" || true
check "doctor names an unknown key" grep -q 'note  config .*unknown key OTHER' "$tmp/out"
print '# agent-prism wrapper, old' > "$rec/bin/status.sh"; print '# agent-prism wrapper, old' > "$rec/bin/gone.sh"
if run "$rec/bin/doctor.py"; then bad "doctor: wrappers that are out of date"; else
  check "doctor: wrappers that are out of date" sh -c "grep -q 'FAIL  bin/ wrappers .*outdated.*: status.sh' '$tmp/out' && grep -q 'gone.sh runs a tool that is gone' '$tmp/out' && grep -q 'fix: .*install.sh .*my-router' '$tmp/out'"; fi
run "$root/install.sh" "$rec"; check "install removes a wrapper whose tool is gone" test ! -e "$rec/bin/gone.sh"
if AGENT_PRISM_PROXY=http://proxy.example:3128 run "$rec/bin/doctor.py"; then bad "doctor: the example proxy"; else check "doctor: the example proxy" grep -q 'FAIL  proxy .*environment.*example' "$tmp/out"; fi
if AGENT_PRISM_RUNTIME=herdr run "$rec/bin/doctor.py"; then bad "doctor: an unknown runtime"; else check "doctor: an unknown runtime" grep -q 'FAIL  runtime .*unknown runtime' "$tmp/out"; fi
if PATH=/usr/bin:/bin run "$rec/bin/doctor.py"; then bad "doctor: no hc, no claude"; else check "doctor: no hc, no claude" sh -c "grep -q 'FAIL  hc .*not on PATH' '$tmp/out' && grep -q 'FAIL  claude' '$tmp/out' && grep -q 'note  codex' '$tmp/out'"; fi
FAKE_HC_VERSION=0.1.9 run "$rec/bin/doctor.py" || true
check "doctor notes an older hc" grep -q 'note  hc version .*0.1.9; .*0.1.23' "$tmp/out"

# --- versions: the checkout and what is in use do not affect each other
used() { readlink "$rec/bin/.version"; }
first=$(used)
check "the records directory uses a copy" sh -c "[ '${first:h}' = '$HOME/.local/share/agent-prism/versions' ] && '$rec/bin/task.py' procs >/dev/null"
check "doctor: same as the checkout" sh -c "'$rec/bin/doctor.py' | grep -q 'ok .*checkout .*same as'"
print 'raise SystemExit("broken")' > "$root/lib/prism_facts.py"
check "a broken checkout breaks nothing in use" run "$rec/bin/doctor.py"
check "doctor: the checkout has changed" grep -q 'note  checkout .*has changed since' "$tmp/out"
cp "$here/lib/prism_facts.py" "$root/lib/"
g() { git -C "$root" -c user.name=t -c user.email=t@example.com "$@" >/dev/null; }
g init -q; g add .; g commit -qm one; run "$root/install.sh" "$rec"; one=$(used)
check "from Git, a version is named after its commit" test "${one:t}" = "$(git -C "$root" show -s --format=%cs-%h --abbrev=7)"
print '# two' >> "$root/bin/status.sh"
run "$root/install.sh" "$rec"
check "uncommitted changes stay out, and are mentioned" sh -c "grep -q '1 uncommitted change ' '$tmp/out' && [ '$(used)' = '$one' ]"
print '#!/bin/sh\necho new' > "$root/bin/new.sh"; chmod 755 "$root/bin/new.sh"; g add .; g commit -qm two
run "$rec/bin/doctor.py"; check "doctor: newer commits in the checkout" grep -q 'note  checkout .*1 newer commit$' "$tmp/out"
run "$root/install.sh" "$rec"; two=$(used)
check "upgrading switches, and adds a new tool" sh -c "[ '$two' != '$one' ] && [ \$('$rec/bin/new.sh') = new ]"
print 'mine' > "$rec/bin/send.sh.x"; print '# agent-prism wrapper, old' > "$rec/bin/send.sh"
fix() { run "$rec/bin/doctor.py"; grep -q "fix: $1/install.sh " "$tmp/out"; }
t() { print -r -- "${1/#$HOME/~}"; }
g worktree add -q -b dev "$tmp/dev"; print '# dev' >> "$tmp/dev/bin/status.sh"; git -C "$tmp/dev" -c user.name=t -c user.email=t@example.com commit -qam dev
check "doctor: the fix is the checkout this version came from" fix "$(t "${root:A}")"
run "$tmp/dev/install.sh" "$rec"; print '# agent-prism wrapper, old' > "$rec/bin/send.sh"
check "doctor: also when that is a linked worktree" fix "$(t "${tmp:A}/dev")"
git -C "$tmp/dev" reset -q --hard HEAD~1
check "doctor: never a checkout that lacks this version" fix "$(t "$(used)")"
run "$root/install.sh" "$rec"; rm "$rec/bin/send.sh.x"; ln -sfn "$one" "$rec/bin/.version-before"
run "$root/install.sh" "$rec" --back --dry-run; check "--back --dry-run changes nothing" test "$(used)" = "$two"
check "--back works" run "$root/install.sh" "$rec" --back
check "--back: the version before, without the new tool" sh -c "[ '$(used)' = '$one' ] && [ ! -e '$rec/bin/new.sh' ]"
check "--back works from the version in use" run "$rec/bin/.version/install.sh" "$rec" --back
check "--back twice is where it was" test "$(used)" = "$two"
print '# x' >> "$two/bin/status.sh"
if run "$rec/bin/doctor.py"; then bad "doctor: a version that was changed"; else check "doctor: a version that was changed" grep -q 'FAIL  version .*was changed after' "$tmp/out"; fi
run "$root/install.sh" "$rec"; check "installing again repairs it and keeps the changed one" sh -c "'$rec/bin/doctor.py' >/dev/null && ls -d '$two'.changed-* >/dev/null"
root=$here

# --- migration
old=$tmp/old-records; mkdir -p "$old/tasks/one" "$old/tasks/two" "$old/tasks/notes"
id=11111111-2222-3333-4444-555555555555
print "# 索引\n\n## 线程\n\n| thread | 目标 |\n|---|---|\n| t-a | x |\n\n## 任务\n\n| 启动 | thread | name | 项目 | hc | 状态 | 结果 |\n|---|---|---|---|---|---|---|\n| 2026-01-01 10:00 | t-a | one | \`$tmp/project\` | t1 | waiting-user | 新的；等用户答 2 问。此前：旧的 a|b |\n| 2026-01-02 10:00 | t-a | two | \`$tmp/project\` | t2 | closed | 完了 |" > "$old/TASKS.md"
print "# one\n\n- thread: t-a（备注）\n- project: \`$tmp/project\`\n- agent: claude · hc \`t1\`\n- created: 2026-01-01 10:00\n- status: running\n\n## 目标\n\n第一段\n\n第二段\n\n## 时间线\n- 启动\n会话 $id，另见 http://x/99999999-2222-3333-4444-555555555555\n\n## 结果\n\n- r" > "$old/tasks/one/task.md"
print "# two\n\n- thread: t-a\n- status: closed\n\n## 时间线\n- x" > "$old/tasks/two/task.md"
print 'the job' > "$old/tasks/one/prompt-01.md"; talk $id 'the job'; cp -R "$old" "$tmp/old-copy"; state '{"terminals": {}}'
export AGENT_PRISM_RECORDS=$old
if run "$root/bin/send.sh" one "$tmp/m.txt"; then bad "older records: send says to migrate"; else check "older records: send says to migrate" grep -q 'tools/migrate.py' "$tmp/out"; fi
run "$root/tools/migrate.py" "$old"
check "migrate shows what to look at, and writes nothing" sh -c "grep -q 'LOOK: status: ' '$tmp/out' && diff -r '$old' '$tmp/old-copy'"
run "$root/tools/migrate.py" "$old" --write
check "migrate takes the facts" fact one "f['thread'] == 't-a' and f['session'] == '$id' and f['status'] == 'waiting-user' and f['waiting'] == '等用户答 2 问' and f['result'] == '新的；等用户答 2 问。' and f['goal'] == '第一段\n\n第二段' and f['archived']"
check "migrate keeps the old text" sh -c "grep -q '此前：旧的 a|b' '$old/tasks/one/task.md' && grep -q '^- thread: t-a（备注）' '$old/tasks/one/task.md' && grep -q '^| t-a | x |' '$old/TASKS.md'"
check "migrate keeps the files as they were" sh -c "cmp '$old'/before-migration-*/TASKS.md '$tmp/old-copy/TASKS.md' && cmp '$old'/before-migration-*/tasks/one/task.md '$tmp/old-copy/tasks/one/task.md'"
run "$root/tools/migrate.py" "$old" --write; check "migrate again does nothing" grep -q 'nothing to do' "$tmp/out"
unset AGENT_PRISM_RECORDS; root=$tmp/checkout

# the board, with a stand-in for the Herdr app
mkdir -p "$XDG_CONFIG_HOME/herdr-app/mods"; print '#!/bin/sh' > "$tmp/path/herdr-app"; chmod 755 "$tmp/path/herdr-app"
export HERDR_APP_HOME="$XDG_CONFIG_HOME/herdr-app"
run "$root/install.sh" "$rec" --board
check "install --board installs the mods and the wrappers" sh -c "test -f '$HERDR_APP_HOME/mods/agent-prism-board/board-data.py' -a -x '$rec/board/open.sh' && grep -q 'board/ wrappers .*current' '$tmp/out'"
if AGENT_PRISM_RUNTIME=herdr run "$rec/board/open.sh" t1; then bad "board/open.sh refuses another runtime"; else check "board/open.sh refuses another runtime" grep -q 'unknown runtime' "$tmp/out"; fi

print "\n$fails failed"
(( fails == 0 ))
