#!/usr/bin/env python3
"""Stop a bash-screen session the board may be showing, so that it stays stopped.

usage: bin/screen-stop.py [--forget] [--dry-run] [--wait <s>] [--settle <s>] <host>/<session>

A bash-screen pane in the Herdr app asks for a fresh picture every 1.5 s, and
bash-screen starts a stopped session for any such look. So while the board still
shows a session under itself, `bash-screen stop` is undone within seconds. In order:

1. removes the label `screen=<host>/<session>` from the live terminals that carry it,
   so the board drops the screen row;
2. waits (up to --wait seconds, default 60) until the board's published panes
   (shared key `agent-prism-board.panes`) no longer show that screen; gives up
   without stopping if they still do;
3. `bash-screen --host <host> --session <session> stop [--forget]`;
4. waits --settle seconds (default 6) and checks `bash-screen sessions` that the
   session has not come back.

Exits 0 when the session is stopped and stayed stopped, 1 otherwise.
A label without a host (`screen=<session>`) means bash-screen's default host.
"""
import argparse
import json
import os
import subprocess
import sys
import time

BOARD_PANES = "agent-prism-board.panes"


def hc(*args):
    r = subprocess.run(["hc", *args], capture_output=True, text=True)
    return r.returncode, r.stdout, r.stderr.strip()


def bash_screen(host, *args):
    env = dict(os.environ, BASH_SCREEN_NO_PREVIEW="1", BASH_SCREEN_AGENT=os.environ.get("BASH_SCREEN_AGENT", "agent-prism"))
    cmd = ["bash-screen"] + (["--host", host] if host else []) + list(args)
    r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    return r.returncode, r.stdout, r.stderr.strip()


def app_home():
    return os.environ.get("AGENT_PRISM_APP_HOME") or os.path.expanduser("~/.config/herdr-app")


def board_screens():
    """The screens the board shows under itself, from its published panes; None without a board."""
    try:
        shared = json.load(open(os.path.join(app_home(), "shared.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return None
    value = shared.get(BOARD_PANES)
    if not isinstance(value, dict):
        return None
    return {p["screen"] for p in value.get("panes", []) if p.get("screen")}


def session_state(host, session):
    """`running`, `stopped`, None when bash-screen does not list it, or `?` when it cannot tell."""
    rc, out, _ = bash_screen(host, "sessions")
    if rc != 0:
        return "?"
    for line in out.splitlines():
        words = line.split()
        if words and words[0] == session:
            return words[1] if len(words) > 1 else "?"
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("screen", help="<host>/<session>, as in the screen label")
    ap.add_argument("--forget", action="store_true", help="also drop what the session saved")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--wait", type=float, default=60.0)
    ap.add_argument("--settle", type=float, default=6.0)
    a = ap.parse_args()
    label = a.screen
    host, _, session = label.rpartition("/")
    if not session:
        sys.exit("screen-stop: give <host>/<session>")

    rc, out, err = hc("ls", "--label", "screen=" + label, "--json")
    if rc != 0:
        sys.exit("screen-stop: hc ls: " + (err or out.strip()))
    carriers = [t["address"] for t in json.loads(out)["terminals"] if "/" not in t["address"]]
    stop = ["stop"] + (["--forget"] if a.forget else [])
    if a.dry_run:
        for addr in carriers:
            print("would run: hc label %s screen=" % addr)
        print("would wait for the board to drop %s, then run: bash-screen%s --session %s %s"
              % (label, " --host " + host if host else "", session, " ".join(stop)))
        return 0

    for addr in carriers:
        rc, out, err = hc("label", addr, "screen=")
        if rc != 0:
            sys.exit("screen-stop: hc label %s: %s" % (addr, err or out.strip()))
        print("label removed: %s screen=%s" % (addr, label))

    deadline = time.time() + a.wait
    while True:
        shown = board_screens()
        if not shown or label not in shown:
            break
        if time.time() >= deadline:
            print("not stopped: the board still shows %s under itself after %gs" % (label, a.wait))
            print("(its tab may be hidden; show it, or close the board, and run this again)")
            return 1
        time.sleep(0.5)

    rc, out, err = bash_screen(host, "--session", session, *stop)
    print((out.strip() or err) if rc == 0 else "bash-screen stop failed: " + (err or out.strip()))
    if rc != 0:
        return 1
    time.sleep(a.settle)
    state = session_state(host, session)
    if state == "running":
        print("came back: %s is running again %gs after stop (another bash-screen pane or agent is using it)"
              % (label, a.settle))
        return 1
    print("still stopped after %gs: %s" % (a.settle, "not listed" if state is None else state))
    return 0


if __name__ == "__main__":
    sys.exit(main())
