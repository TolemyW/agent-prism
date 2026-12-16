#!/usr/bin/env python3
"""Prints one JSON object describing the router's agents and the screens they use,
for the board mod.

Reads:
- `hc ls --label router=1` and `hc get <t>`: only status, timing, the foreground
  pid and the task / thread / screen labels;
- the bottom of each agent's screen: only the `ctx:NN%` figure;
- TASKS.md: status and the latest result;
- tasks/<name>/prompt-NN.md: the highest NN is the turn;
- `bash-screen --host <h> board`, once per host: who acted last on each session.
  It is a read on the host that does not take a turn or mark the caller as seen.

It never prints the terminals' `title` or `foreground.argv`: those fields can
hold passwords typed on a command line.

Usage: board-data.py [records-dir]
Without the argument, the records directory comes from AGENT_PRISM_RECORDS or the
agent-prism config (prism_config.py, installed beside this script).
Tasks named in AGENT_PRISM_BOARD_HIDE (comma-separated, env or config) are left out,
as are terminals labelled board=hide.
"""
import glob
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.realpath(__file__))
# Installed: prism_config.py sits beside this file; in the repository it is in lib/.
sys.path[:0] = [HERE, os.path.join(os.path.dirname(os.path.dirname(HERE)), "lib")]
import prism_config  # noqa: E402

ROUTER = sys.argv[1] if len(sys.argv) > 1 else prism_config.records()
LABELS_KEPT = ("task", "thread", "screen", "board")
HIDDEN = {n.strip() for n in prism_config.value("AGENT_PRISM_BOARD_HIDE").split(",") if n.strip()}
CTX = re.compile(r"ctx:\s*(\d+)%")
# The task table of TASKS.md, and what ends the latest result in it; the second
# form of each is for records written before the project turned to English.
TASKS_HEADINGS = ("## Tasks", "## 任务")
EARLIER = re.compile(r"Earlier:|此前[：:]")
PROMPT = re.compile(r"prompt-(\d+)\.md$")


def run(args, timeout=10, env=None):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout, env=env)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return r.stdout if r.returncode == 0 else ""


def hc(*args):
    return run(["hc", *args])


def safe_get(address):
    """The few fields of `hc get` the board uses; everything else is dropped here."""
    try:
        d = json.loads(hc("get", address, "--json") or "{}")
    except ValueError:
        return {}
    status = d.get("status") or {}
    labels = d.get("labels") or {}
    fg = d.get("foreground") or {}
    return {
        "msg": status.get("msg") if isinstance(status, dict) else None,
        "status_ms": d.get("status_ms"),
        "pid": fg.get("pid") if isinstance(fg, dict) else None,
        "labels": {k: labels[k] for k in LABELS_KEPT if k in labels},
    }


def context_used(address):
    """The `ctx:NN%` of a Claude Code status line on the screen, or None."""
    try:
        text = json.loads(hc("read", address, "--json") or "{}").get("text") or ""
    except ValueError:
        return None
    found = None
    for line in text.splitlines()[-8:]:
        m = CTX.search(line)
        if m:
            found = int(m.group(1))
    return found


def prompt_turn(name):
    """The number of the last instruction sent to the task (prompt-NN.md), or None."""
    numbers = [int(m.group(1)) for p in glob.glob(os.path.join(ROUTER, "tasks", name, "prompt-*.md"))
               if (m := PROMPT.search(p))]
    return max(numbers) if numbers else None


def tasks_md():
    """name -> {status, result} from the task table of TASKS.md."""
    rows = {}
    try:
        lines = open(os.path.join(ROUTER, "TASKS.md"), encoding="utf-8").read().splitlines()
    except OSError:
        return rows
    in_tasks = False
    for line in lines:
        if line.startswith("## "):
            in_tasks = line.strip() in TASKS_HEADINGS
            continue
        if not in_tasks or not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 7 or cells[2] in ("name", "") or set(cells[0]) <= set("-: "):
            continue
        result = "|".join(cells[6:]).strip()
        latest = EARLIER.split(result)[0].strip().rstrip(".;。；")
        rows[cells[2]] = {"status": cells[5], "result": latest}
    return rows


def board_state(hc_state, hc_status, recorded):
    """What the person sees: blocked, waiting, unread, running, done, failed, ended."""
    if hc_state != "live":
        return "ended"
    if hc_status == "blocked":
        return "blocked"
    if hc_status == "working":
        return "running"
    if recorded == "waiting-user":
        return "waiting"
    if recorded == "failed":
        return "failed"
    if recorded in ("done", "closed"):
        return "done"
    # The turn ended but the router has not written the outcome down yet.
    return "unread"


def split_screen(label):
    host, _, session = label.partition("/")
    return (host, session) if session else ("", host)


def host_board(host):
    """session -> rows of `bash-screen board` for one host; None when it fails."""
    env = dict(os.environ, BASH_SCREEN_NO_PREVIEW="1", BASH_SCREEN_AGENT="agent-prism-board")
    args = ["bash-screen"] + (["--host", host] if host else []) + ["--json", "board"]
    try:
        reply = json.loads(run(args, timeout=8, env=env) or "{}")
    except ValueError:
        return None
    if not reply.get("ok"):
        return None
    by_session = {}
    for row in reply.get("board") or []:
        by_session.setdefault(row.get("session"), []).append(row)
    return by_session


def screen_info(rows, pid_names):
    """The latest action on a session and whether someone is acting now."""
    if rows is None:
        return {"error": "bash-screen board failed"}
    agents = [r for r in rows if not r.get("viewer")]
    last = None
    for r in agents:
        if r.get("last") and (last is None or r["last"].get("ago", 1e12) < last["ago"]):
            last = {"what": r["last"].get("what"), "ok": r["last"].get("ok"), "ago": r["last"].get("ago"),
                    "who": named(r.get("agent"), pid_names)}
    busy = next((r.get("busy") for r in rows if r.get("busy")), None)
    running = all(r.get("running", True) for r in rows) if rows else None
    return {"last": last, "busy": busy, "running": running}


def named(agent, pid_names):
    """`claude-44831` -> the task whose terminal runs pid 44831, else the name as is."""
    m = re.fullmatch(r"[\w.]+-(\d+)", agent or "")
    return pid_names.get(int(m.group(1)), agent) if m else agent


def main():
    if not ROUTER:
        raise RuntimeError("no records directory: set AGENT_PRISM_RECORDS or ~/.config/agent-prism/config")
    try:
        listed = json.loads(hc("ls", "--label", "router=1", "--json") or "{}").get("terminals") or []
    except ValueError:
        listed = []
    recorded = tasks_md()
    tasks = []
    for t in listed:
        address = t.get("address")
        name = t.get("name") or address
        if not address or name in HIDDEN:
            continue
        extra = safe_get(address)
        labels = extra.get("labels") or {}
        if labels.get("board") == "hide":
            continue
        task = labels.get("task") or name
        rec = recorded.get(task, {})
        tasks.append({
            "address": address,
            "name": name,
            "thread": labels.get("thread"),
            "screen": labels.get("screen"),
            "state": board_state(t.get("state"), t.get("status"), rec.get("status")),
            "doing": extra.get("msg"),
            "turn": prompt_turn(task),
            "since_ms": extra.get("status_ms"),
            "ctx": context_used(address) if t.get("agent") else None,
            "result": rec.get("result") or "",
            "_pid": extra.get("pid"),
        })
    pid_names = {t["_pid"]: t["name"] for t in tasks if t.get("_pid")}
    for t in tasks:
        del t["_pid"]
    # One entry per screen label, with the agents that carry it.
    screens = {}
    for t in tasks:
        if t["screen"]:
            screens.setdefault(t["screen"], {"users": []})["users"].append(t["name"])
    boards = {}
    for label in screens:
        host, session = split_screen(label)
        if host not in boards:
            boards[host] = host_board(host)
        by_session = boards[host]
        host_rows = None if by_session is None else by_session.get(session, [])
        screens[label].update(host=host, session=session, **screen_info(host_rows, pid_names))
    # bash-screen names an agent after its program and pid (claude-44831): the board shows task names instead.
    pids = {str(pid): name for pid, name in pid_names.items()}
    print(json.dumps({"ok": True, "now_ms": int(time.time() * 1000), "tasks": tasks, "screens": screens, "pids": pids},
                     ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # the board shows this instead of a list
        print(json.dumps({"ok": False, "error": f"{type(e).__name__}: {e}"}))
