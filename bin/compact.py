#!/usr/bin/env python3
"""Run /compact in a Claude Code agent and report its context use before and after.

usage: bin/compact.py <terminal> [--dry-run] [--timeout <seconds>]

`hc send` pastes text, and a pasted "/compact" reaches Claude Code as a plain message.
So the command is typed key by key: `hc keys <t> / c o m p a c t enter`.
Then it waits (`hc wait <t>`, again and again) until the agent is no longer working.
The context use is the `ctx:NN%` in Claude Code's status line at the bottom of the screen.

It refuses when the agent is working or blocked. It does not check for a draft the
user may have typed into the agent's input box: the keys would add to that draft.
"""
import argparse
import json
import re
import subprocess
import sys
import time

KEYS = ["/", "c", "o", "m", "p", "a", "c", "t", "enter"]
CTX = re.compile(r"ctx:\s*(\d+(?:\.\d+)?%)")


def hc(*args, check=True):
    r = subprocess.run(["hc", *args], capture_output=True, text=True)
    if check and r.returncode != 0:
        sys.exit("compact: hc %s failed: %s" % (" ".join(args), (r.stderr or r.stdout).strip()))
    return r


def state(t):
    r = hc("get", t, "--json", check=False)
    if r.returncode != 0:
        return None, None
    d = json.loads(r.stdout)
    return d, (d.get("status") or {}).get("state")


def ctx(t):
    """The last ctx:NN% on the screen, or None. Only that number is kept."""
    found = CTX.findall(hc("read", t).stdout)
    return found[-1] if found else None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("terminal", help="address or name, e.g. t7 or my-task")
    ap.add_argument("--dry-run", action="store_true", help="show state, context and the command; send nothing")
    ap.add_argument("--timeout", type=int, default=900, help="give up waiting after this many seconds (default 900)")
    a = ap.parse_args()

    d, st = state(a.terminal)
    if d is None:
        sys.exit("compact: no live terminal %s" % a.terminal)
    if d.get("state") != "live":
        sys.exit("compact: %s is not live (%s)" % (a.terminal, d.get("state")))
    app = (d.get("status") or {}).get("app")
    if app != "claude-code":
        sys.exit("compact: %s runs %s, not Claude Code" % (a.terminal, app or "a program with no agent status"))
    if st in ("working", "blocked"):
        sys.exit("compact: %s is %s; wait until it is idle or done" % (a.terminal, st))

    before = ctx(a.terminal)
    print("%s (%s) state %s, ctx before: %s" % (d.get("name") or "-", d["address"], st, before or "not on screen"))
    if a.dry_run:
        print("would run: hc keys %s %s" % (d["address"], " ".join(KEYS)))
        print("then: hc wait %s, repeated until it is no longer working" % d["address"])
        return 0

    hc("keys", d["address"], *KEYS)
    deadline = time.time() + a.timeout
    # The keys arrive before the agent reports working; give it up to 20 s to start.
    start_by = min(deadline, time.time() + 20)
    started = False
    while not started and time.time() < start_by:
        _, st = state(d["address"])
        started = st == "working"
        if not started:
            time.sleep(1)
    while time.time() < deadline:
        _, st = state(d["address"])
        if st != "working":
            break
        left = max(1, int(deadline - time.time()))
        hc("wait", d["address"], "--timeout", str(min(left, 120)), "--json", check=False)
    _, st = state(d["address"])
    after = ctx(d["address"])
    note = "" if started else " (never saw it working; check the screen: hc read %s)" % d["address"]
    if st == "working":
        print("still working after %ss; ctx now: %s" % (a.timeout, after or "not on screen"))
        return 1
    print("state %s, ctx after: %s (before: %s)%s" % (st, after or "not on screen", before or "not on screen", note))
    return 0


if __name__ == "__main__":
    sys.exit(main())
