#!/usr/bin/env python3
"""Restart router agents under this terminal, resuming their Claude Code sessions.

usage: bin/resume.py [--dry-run] [--parent <t>] [name ...]

For each task name carried by a `router=1` terminal (all of them, or the names given),
it looks at the newest terminal of that name:

- live, idle or done, parent is another terminal: end and remove it, then start
  `claude --resume <session ID>` again in the same directory, under <t>;
- ended because the runtime restarted: start the resumed session under <t> first, then
  remove the dead terminal;
- skipped: working or blocked, already under <t>, <t> itself, no known session ID,
  ended for another reason (killed or exited on purpose), or closed in TASKS.md.

The new terminal keeps the name and the `task`, `thread` and `screen` labels, gets
`router=1`, outlives its parent, and gets the proxy from the config and
BASH_SCREEN_AGENT=<name>, as dispatch.sh gives.
<t> defaults to the terminal this runs in.

The session ID comes from the runtime, which must still know it after the terminal
ended. task.md only mentions session IDs in free text, so it is not used.
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "lib"))
import prism_config  # noqa: E402
import prism_runtime  # noqa: E402

KEEP_LABELS = ("task", "thread", "screen")


def closed_tasks(records):
    """Names whose status is `closed` in the task table of TASKS.md (last row wins)."""
    if not records:
        return set()
    try:
        lines = open(os.path.join(records, "TASKS.md"), encoding="utf-8").read().splitlines()
    except FileNotFoundError:
        return set()
    status, cols = {}, None
    for line in lines:
        if not line.startswith("|"):
            cols = None
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cols is None:
            cols = cells
            continue
        if set(line) <= set("|-: "):
            continue
        column = next((c for c in ("status", "状态") if c in cols), None)  # the second: older records
        if "name" in cols and column:
            row = dict(zip(cols, cells))
            status[row.get("name", "")] = row.get(column, "")
    return {n for n, s in status.items() if s == "closed"}


def plan(rt, parent, names, records):
    newest = {}
    for d in rt.find({"router": "1"}, ended=True):
        if "/" in d["address"]:  # on another machine
            continue
        name = d["name"] or d["labels"].get("task")
        if not name or (names and name not in names):
            continue
        if name not in newest or d["created_ms"] > newest[name]["created_ms"]:
            newest[name] = d
    closed = closed_tasks(records)
    steps = []
    for name in sorted(newest, key=lambda n: newest[n]["created_ms"]):
        d = newest[name]
        skip = None
        if d["address"] == parent:
            skip = "this is the parent terminal itself"
        elif name in closed:
            skip = "closed in TASKS.md"
        elif d["live"] and d["state"] in ("working", "blocked"):
            skip = "state " + d["state"]
        elif d["live"] and d["parent"] == parent:
            skip = "already under " + parent
        elif not d["live"] and not d["lost"]:
            skip = "finished (%s), not by a restart" % d["end_reason"]
        elif not d["session"]:
            skip = "no known Claude Code session"
        steps.append({"name": name, "old": d, "skip": skip})
    for name in names:
        if name not in newest:
            steps.append({"name": name, "old": None, "skip": "no router=1 terminal with this name"})
    return steps


def relaunch(rt, step, parent):
    d = step["old"]
    labels = {k: d["labels"][k] for k in KEEP_LABELS if d["labels"].get(k)}
    return prism_runtime.launch_agent(rt, step["name"], d["cwd"], ["claude", "--resume", d["session"]], labels, parent)


def wait_ended(rt, address, seconds=15):
    deadline = time.time() + seconds
    while time.time() < deadline:
        d = rt.get(address)
        if not d or not d["live"]:
            return
        time.sleep(0.5)
    raise prism_runtime.Problem("still live after ending it")


def forget(rt, address):
    """Remove an ended terminal; a leftover record is no reason to stop."""
    try:
        rt.remove(address)
    except prism_runtime.Problem as e:
        print("  note: %s stays listed: %s" % (address, e), file=sys.stderr)


def resume(rt, step, parent, dry=False):
    """Replace the old terminal; returns the new address."""
    d = step["old"]
    if d["live"]:  # the name is taken until it is gone
        rt.kill(d["address"])
        if not dry:
            wait_ended(rt, d["address"])
        forget(rt, d["address"])
        return relaunch(rt, step, parent)["address"]
    new = relaunch(rt, step, parent)["address"]
    forget(rt, d["address"])
    return new


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("names", nargs="*", help="task names (default: every router=1 agent)")
    ap.add_argument("--parent", help="new parent terminal (default: the one this runs in)")
    ap.add_argument("--dry-run", action="store_true", help="print the plan and commands, change nothing")
    a = ap.parse_args()
    rt = prism_runtime.load().need("resume.py")
    parent = a.parent or rt.self_address()
    if not parent:
        sys.exit("resume: no parent terminal; run inside a %s terminal or pass --parent <t>" % rt.title)
    steps = plan(rt, parent, a.names, prism_config.records())
    if not steps:
        print("no router=1 terminals")
        return 0
    failed = 0
    for s in steps:
        d = s["old"]
        where = "%s %s" % (d["address"], "live/" + str(d["state"]) if d["live"]
                           else "finished/" + str(d["end_reason"])) if d else "-"
        if s["skip"]:
            print("skip   %-22s %-28s %s" % (s["name"], where, s["skip"]))
            continue
        print("resume %-22s %-28s session %s" % (s["name"], where, d["session"]))
        if a.dry_run:
            for line in rt.would_run(lambda: resume(rt, s, parent, dry=True)):
                print("  " + line)
            continue
        try:
            print("  -> %s" % resume(rt, s, parent))
        except Exception as e:  # report and go on with the others
            failed += 1
            print("  FAILED: %s" % e, file=sys.stderr)
            print("  by hand: " + rt.would_run(lambda: relaunch(rt, s, parent))[0], file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except prism_runtime.Problem as problem:
        sys.exit("resume: %s" % problem)
