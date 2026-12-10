#!/usr/bin/env python3
"""Restart router agents under this terminal, resuming their Claude Code sessions.

usage: bin/resume.py [--dry-run] [--parent <t>] [name ...]

For each task name carried by a `router=1` terminal (all of them, or the names given),
it looks at the newest terminal of that name:

- live, idle or done, parent is another terminal: `hc kill` + `hc rm` it, then start
  `claude --resume <claude.session>` again in the same directory, under <t>;
- finished with reason `stopped_by_restart` (the Herdr Core server restarted): start the
  resumed session under <t> first, then `hc rm` the dead terminal;
- skipped: working or blocked, already under <t>, <t> itself, no `claude.session` label,
  finished for another reason (killed or exited on purpose), or closed in TASKS.md.

The new terminal keeps the name and the `task`, `thread` and `screen` labels, gets
`router=1` and `--outlive-parent`, and gets the proxy from the config and
BASH_SCREEN_AGENT=<name>, as dispatch.sh gives.
<t> defaults to $HC_TERMINAL_ID, the terminal this runs in.

The session ID comes from the old terminal's `claude.session` label (`hc get <address>`),
which Herdr Core keeps on finished terminals too. `hc ls --all --json` has no labels,
and task.md only mentions session IDs in free text, so neither is used.
"""
import argparse
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "lib"))
import prism_config  # noqa: E402

KEEP_LABELS = ("task", "thread", "screen")


def hc(*args):
    r = subprocess.run(["hc", *args], capture_output=True, text=True)
    return r.returncode, r.stdout, r.stderr.strip()


def hc_json(*args):
    rc, out, err = hc(*args, "--json")
    if rc != 0:
        raise RuntimeError("hc %s: %s" % (" ".join(args), err or out.strip()))
    return json.loads(out)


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
        if "name" in cols and ("状态" in cols or "status" in cols):
            row = dict(zip(cols, cells))
            status[row.get("name", "")] = row.get("状态", row.get("status", ""))
    return {n for n, s in status.items() if s == "closed"}


def plan(parent, names, records):
    terminals = [t for t in hc_json("ls", "--all", "--label", "router=1")["terminals"] if "/" not in t["address"]]
    newest = {}
    for t in terminals:
        d = hc_json("get", t["address"])
        name = d.get("name") or (d.get("labels") or {}).get("task")
        if not name or (names and name not in names):
            continue
        if name not in newest or d.get("created_ms", 0) > newest[name].get("created_ms", 0):
            newest[name] = d
    closed = closed_tasks(records)
    steps = []
    for name in sorted(newest, key=lambda n: newest[n].get("created_ms", 0)):
        d = newest[name]
        labels = d.get("labels") or {}
        state = (d.get("status") or {}).get("state")
        sid = labels.get("claude.session")
        skip = None
        if d["address"] == parent:
            skip = "this is the parent terminal itself"
        elif name in closed:
            skip = "closed in TASKS.md"
        elif d["state"] == "live" and state in ("working", "blocked"):
            skip = "state " + state
        elif d["state"] == "live" and d.get("parent") == parent:
            skip = "already under " + parent
        elif d["state"] != "live" and d.get("reason") != "stopped_by_restart":
            skip = "finished (%s), not by a restart" % (d.get("reason") or d["state"])
        elif not sid:
            skip = "no claude.session label"
        steps.append({"name": name, "old": d, "sid": sid, "skip": skip, "live": d["state"] == "live"})
    for name in names:
        if name not in newest:
            steps.append({"name": name, "old": None, "sid": None, "skip": "no router=1 terminal with this name", "live": False})
    return steps


def run_cmd(step, parent, proxy):
    d, labels = step["old"], step["old"].get("labels") or {}
    cmd = ["hc", "run", "--bg", "--json", "--name", step["name"], "--cwd", d["cwd"], "--parent", parent,
           "--outlive-parent", "--label", "router=1"]
    for key in KEEP_LABELS:
        value = labels.get(key) or (step["name"] if key == "task" else None)
        if value:
            cmd += ["--label", "%s=%s" % (key, value)]
    return cmd + prism_config.launch_env(proxy, step["name"]) + ["claude", "--resume", step["sid"]]


def wait_finished(address, seconds=15):
    deadline = time.time() + seconds
    while time.time() < deadline:
        rc, out, _ = hc("get", address, "--json")
        if rc != 0 or json.loads(out).get("state") != "live":
            return True
        time.sleep(0.5)
    return False


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("names", nargs="*", help="task names (default: every router=1 agent)")
    ap.add_argument("--parent", default=os.environ.get("HC_TERMINAL_ID"),
                    help="new parent terminal (default: $HC_TERMINAL_ID)")
    ap.add_argument("--dry-run", action="store_true", help="print the plan and commands, change nothing")
    a = ap.parse_args()
    if not a.parent:
        sys.exit("resume: no parent terminal; run inside an hc terminal or pass --parent <t>")
    proxy = prism_config.proxy()
    steps = plan(a.parent, a.names, prism_config.records())
    if not steps:
        print("no router=1 terminals")
        return 0
    failed = 0
    for s in steps:
        d = s["old"]
        where = "%s %s" % (d["address"], "live/" + str((d.get("status") or {}).get("state")) if s["live"]
                           else "finished/" + str(d.get("reason"))) if d else "-"
        if s["skip"]:
            print("skip   %-22s %-28s %s" % (s["name"], where, s["skip"]))
            continue
        cmd = run_cmd(s, a.parent, proxy)
        pre = [["hc", "kill", d["address"]], ["hc", "rm", d["address"]]] if s["live"] else []
        post = [] if s["live"] else [["hc", "rm", d["address"]]]
        print("resume %-22s %-28s session %s" % (s["name"], where, s["sid"]))
        if a.dry_run:
            for c in pre + [cmd] + post:
                print("  " + " ".join(c))
            continue
        try:
            if s["live"]:
                rc, out, err = hc("kill", d["address"])
                if rc != 0:
                    raise RuntimeError("kill: " + (err or out))
                if not wait_finished(d["address"]):
                    raise RuntimeError("still live after kill")
                hc("rm", d["address"])
            r = subprocess.run(cmd, capture_output=True, text=True)
            if r.returncode != 0:
                raise RuntimeError("run: " + (r.stderr.strip() or r.stdout.strip()))
            new = json.loads(r.stdout)["address"]
            if not s["live"]:
                hc("rm", d["address"])
            print("  -> %s" % new)
        except Exception as e:  # report and go on with the others
            failed += 1
            print("  FAILED: %s" % e, file=sys.stderr)
            print("  by hand: " + " ".join(cmd), file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
