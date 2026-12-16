#!/usr/bin/env python3
"""Run /compact in a Claude Code agent and report its context use before and after.

usage: bin/compact.py <terminal> [--dry-run] [--timeout <seconds>]

Sent text is pasted, and a pasted "/compact" reaches Claude Code as a plain message.
So the command is typed key by key: / c o m p a c t enter.
Then it waits until the agent is no longer working.
The context use is the `ctx:NN%` in Claude Code's status line at the bottom of the screen.

It refuses when the agent is working or blocked. It does not check for a draft the
user may have typed into the agent's input box: the keys would add to that draft.
"""
import argparse
import os
import re
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "lib"))
import prism_runtime  # noqa: E402

KEYS = ["/", "c", "o", "m", "p", "a", "c", "t", "enter"]
CTX = re.compile(r"ctx:\s*(\d+(?:\.\d+)?%)")


def ctx(rt, t):
    """The last ctx:NN% on the screen, or None. Only that number is kept."""
    found = CTX.findall(rt.read(t))
    return found[-1] if found else None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("terminal", help="address or name, e.g. t7 or my-task")
    ap.add_argument("--dry-run", action="store_true", help="show state, context and the command; send nothing")
    ap.add_argument("--timeout", type=int, default=900, help="give up waiting after this many seconds (default 900)")
    a = ap.parse_args()

    rt = prism_runtime.load().need("compact.py")

    def state(t):
        return (rt.get(t) or {}).get("state")

    d = rt.get(a.terminal)
    if d is None:
        sys.exit("compact: no live terminal %s" % a.terminal)
    if not d["live"]:
        sys.exit("compact: %s is not live (%s)" % (a.terminal, d["end_reason"]))
    if d["app"] != "claude-code":
        sys.exit("compact: %s runs %s, not Claude Code" % (a.terminal, d["app"] or "a program with no agent status"))
    st, address = d["state"], d["address"]
    if st in ("working", "blocked"):
        sys.exit("compact: %s is %s; wait until it is idle or done" % (a.terminal, st))

    before = ctx(rt, address)
    print("%s (%s) state %s, ctx before: %s" % (d["name"] or "-", address, st, before or "not on screen"))
    if a.dry_run:
        print("would run: " + rt.would_run(lambda: rt.keys(address, KEYS))[0])
        print("then: wait until %s is no longer working" % address)
        return 0

    rt.keys(address, KEYS)
    deadline = time.time() + a.timeout
    # The keys arrive before the agent reports working; give it up to 20 s to start.
    start_by = min(deadline, time.time() + 20)
    started = False
    while not started and time.time() < start_by:
        started = state(address) == "working"
        if not started:
            time.sleep(1)
    while time.time() < deadline:
        if state(address) != "working":
            break
        left = max(1, int(deadline - time.time()))
        try:
            rt.wait(address, min(left, 120))
        except prism_runtime.Problem:  # the state, read again above, decides
            time.sleep(1)
    st = state(address)
    after = ctx(rt, address)
    note = "" if started else " (never saw it working; look at the screen of %s)" % address
    if st == "working":
        print("still working after %ss; ctx now: %s" % (a.timeout, after or "not on screen"))
        return 1
    print("state %s, ctx after: %s (before: %s)%s" % (st, after or "not on screen", before or "not on screen", note))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except prism_runtime.Problem as problem:
        sys.exit("compact: %s" % problem)
