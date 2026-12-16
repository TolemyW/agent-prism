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
check "dispatch logs the start in task.md" grep -q 'started (prompt-01.md), hc t91' "$tmp/records/tasks/alpha/task.md"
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
check "send saves prompt-02.md and logs it" grep -q 'follow-up sent (prompt-02.md)' "$tmp/records/tasks/alpha/task.md"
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
state "{\"terminals\": {$(term t2 gone finished '' ', "reason": "stopped_by_restart"')}}"
for column in status 状态; do  # 状态: records from before the project turned to English
  mkdir -p "$tmp/closed-$column"
  print "| started | thread | name | project | terminal | $column | result |\n|---|---|---|---|---|---|---|\n| x | demo | gone | p | t2 | closed | |" > "$tmp/closed-$column/TASKS.md"
  out=$(AGENT_PRISM_RECORDS="$tmp/closed-$column" HC_TERMINAL_ID=t0 "$root/bin/resume.py" --dry-run)
  check "resume skips a task closed in TASKS.md ($column)" grep -q '^skip   gone .*closed in TASKS.md' <<<"$out"
done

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
mkdir -p "$tmp/records/tasks/agent"
run() { "$@" >"$tmp/out" 2>&1; }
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
mkdir "$tmp/partial"; cp -R "$root"/{bin,lib,board,templates,install.sh} "$tmp/partial/"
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
print 'AGENT_PRISM_RUNTIME=nothing\nAGENT_PRISM_RECORDS="'$tmp'/with space"' > "$tmp/conf"; mkdir "$tmp/with space"
if AGENT_PRISM_CONFIG="$tmp/conf" dry >"$tmp/out" 2>&1; then bad "the config file chooses the runtime"; else
  check "the config file chooses the runtime" grep -q 'unknown runtime: nothing' "$tmp/out"; fi
check "the environment wins over the config file" run env AGENT_PRISM_CONFIG="$tmp/conf" AGENT_PRISM_RUNTIME=herdr-core "$root/bin/status.sh"
out=$(unset AGENT_PRISM_RECORDS; AGENT_PRISM_CONFIG="$tmp/conf" AGENT_PRISM_RUNTIME=herdr-core dry)
check "a quoted records directory is read the same by the zsh tools" grep -q "record: ${tmp:A}/with space/tasks/fresh" <<<"$out"
if PATH=/usr/bin:/bin try "$root" dispatch.sh; then bad "dispatch without hc says so and writes nothing"; else
  check "dispatch without hc says so and writes nothing" sh -c "grep -q 'not on PATH' '$tmp/out' && [ ! -e '$tmp/records/tasks/fresh' ]"; fi

# --- install and doctor, in a throwaway home
unset AGENT_PRISM_CONFIG AGENT_PRISM_RECORDS AGENT_PRISM_PROXY HC_TERMINAL_ID HC_SESSION http_proxy https_proxy all_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY
export HOME="$tmp/home" XDG_CONFIG_HOME="$tmp/home/.config" XDG_STATE_HOME="$short"
unset HERDR_APP_HOME
mkdir "$HOME"
for p in claude codex; do print '#!/bin/sh' > "$tmp/path/$p"; chmod 755 "$tmp/path/$p"; done
rec=$tmp/my-router conf=$XDG_CONFIG_HOME/agent-prism/config
snap() { (cd "$tmp" && find my-router home -type f -exec ls -lT {} + 2>/dev/null || find my-router home -type f -exec ls -l --full-time {} +) | sort; }
empty() { [[ ! -e $rec && ! -e $XDG_CONFIG_HOME ]]; }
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
check "a proxy with a space is read back whole" test "$(python3 "$root/lib/prism_config.py" records; PYTHONPATH="$root/lib" python3 -c 'import prism_config; print(prism_config.proxy())')" = "${rec:A}
http://u:p a@proxy.test:1"
run "$rec/bin/doctor.py" || true
check "doctor names an unknown key" grep -q 'note  config .*unknown key OTHER' "$tmp/out"
print '# agent-prism wrapper, old' > "$rec/bin/status.sh"; print '# agent-prism wrapper, old' > "$rec/bin/gone.sh"
if run "$rec/bin/doctor.py"; then bad "doctor: wrappers that are out of date"; else
  check "doctor: wrappers that are out of date" sh -c "grep -q 'FAIL  bin/ wrappers .*outdated.*: status.sh' '$tmp/out' && grep -q 'gone.sh runs a tool that is gone' '$tmp/out' && grep -q 'fix: .*install.sh .*my-router' '$tmp/out'"; fi
if AGENT_PRISM_PROXY=http://proxy.example:3128 run "$rec/bin/doctor.py"; then bad "doctor: the example proxy"; else check "doctor: the example proxy" grep -q 'FAIL  proxy .*environment.*example' "$tmp/out"; fi
if AGENT_PRISM_RUNTIME=herdr run "$rec/bin/doctor.py"; then bad "doctor: an unknown runtime"; else check "doctor: an unknown runtime" grep -q 'FAIL  runtime .*unknown runtime' "$tmp/out"; fi
if PATH=/usr/bin:/bin run "$rec/bin/doctor.py"; then bad "doctor: no hc, no claude"; else check "doctor: no hc, no claude" sh -c "grep -q 'FAIL  hc .*not on PATH' '$tmp/out' && grep -q 'FAIL  claude' '$tmp/out' && grep -q 'note  codex' '$tmp/out'"; fi
FAKE_HC_VERSION=0.1.9 run "$rec/bin/doctor.py" || true
check "doctor notes an older hc" grep -q 'note  hc version .*0.1.9; .*0.1.23' "$tmp/out"
# the board, with a stand-in for the Herdr app
mkdir -p "$XDG_CONFIG_HOME/herdr-app/mods"; print '#!/bin/sh' > "$tmp/path/herdr-app"; chmod 755 "$tmp/path/herdr-app"
export HERDR_APP_HOME="$XDG_CONFIG_HOME/herdr-app"
run "$root/install.sh" "$rec" --board
check "install --board installs the mods and the wrappers" sh -c "test -f '$HERDR_APP_HOME/mods/agent-prism-board/board-data.py' -a -x '$rec/board/open.sh' && grep -q 'board/ wrappers .*current' '$tmp/out'"
if AGENT_PRISM_RUNTIME=herdr run "$rec/board/open.sh" t1; then bad "board/open.sh refuses another runtime"; else check "board/open.sh refuses another runtime" grep -q 'unknown runtime' "$tmp/out"; fi

print "\n$fails failed"
(( fails == 0 ))
