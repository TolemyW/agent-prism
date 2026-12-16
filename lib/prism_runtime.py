"""The runtime: what keeps the agents' terminals alive, and how the tools talk to it.

Every tool in bin/ reaches terminals through this file only, so a runtime's commands and
field names appear nowhere else. The Python tools call `load()`; the zsh tools run this
file (see `main` at the end), so there is one implementation for both.

`Runtime` lists the operations, which are the ones the tools use today and no more.
A runtime is a subclass that implements them and is listed in RUNTIMES. It may leave some
out: each tool first calls `need("<tool>")`, which names what is missing and stops the
tool before it changes anything. docs/runtimes.md says what each operation is for.

The runtime is AGENT_PRISM_RUNTIME (environment, then config file, then `herdr-core`).

A terminal is described by a dict with these keys; None when the runtime cannot tell:
  address     how to refer to it from now on
  name        its name, unique among live terminals
  live        True until its program has ended
  state       the agent's state: working, blocked, idle, done; None without an agent
  app         the agent program, e.g. claude-code
  msg         what it is doing now, one line
  turn        how many turns it has had
  labels      dict of text to text
  cwd, parent, created_ms
  end_reason  why it ended
  lost        True when it ended because the runtime restarted, not on purpose
  session     the Claude Code session ID, for `claude --resume`
"""
import argparse
import json
import os
import re
import socket
import subprocess
import sys

import prism_config

# What each tool needs: operations of Runtime, or one of FEATURES.
TOOL_NEEDS = {
    "dispatch.sh": ("get", "launch"),
    "send.sh": ("get", "send"),
    "status.sh": ("find",),
    "resume.py": ("find", "get", "launch", "kill", "remove", "parent", "session"),
    "compact.py": ("get", "read", "keys", "wait"),
    "screen-stop.py": ("find", "set_label"),
    "board": ("herdr-app",),
}
FEATURES = {
    "parent": "terminals have a parent terminal that can be chosen at launch",
    "session": "it knows each agent's Claude Code session ID, also after the terminal ended",
    "herdr-app": "its terminals can be shown in the Herdr app, where the board lives",
}


class Problem(Exception):
    """Something to tell the user in one line; not a bug."""


class Runtime:
    key = ""                 # the value of AGENT_PRISM_RUNTIME
    title = ""               # its name in messages
    short = ""               # its name in task records, before an address
    features = frozenset()   # keys of FEATURES it has

    def __init__(self):
        self._shown = None

    # --- reading
    def find(self, labels, ended=False):
        """The terminals carrying all these labels; with `ended`, also the ended ones it remembers."""
        raise self._lacks("find")

    def get(self, ref):
        """One terminal by address or name, or None when there is none."""
        raise self._lacks("get")

    def read(self, ref):
        """The text on its screen."""
        raise self._lacks("read")

    def wait(self, ref, seconds):
        """Return when its agent stops working, or after this many seconds."""
        raise self._lacks("wait")

    def check(self):
        """For doctor.py, changing nothing: a list of (level, what, detail, fix)."""
        raise self._lacks("check")

    def self_address(self):
        """The terminal this process runs in, or None."""
        return None

    # --- changing
    def launch(self, name, cwd, argv, labels, env, parent=None):
        """Start argv in a new terminal that outlives its parent; return a dict with its `address`."""
        raise self._lacks("launch")

    def send(self, ref, text):
        """Give the agent a message and submit it; return the runtime's reply as text."""
        raise self._lacks("send")

    def keys(self, ref, keys):
        """Press keys, in order: single characters, or names such as enter and esc."""
        raise self._lacks("keys")

    def set_label(self, ref, key, value):
        """Set a label; an empty value removes it."""
        raise self._lacks("set_label")

    def kill(self, ref):
        """End its program."""
        raise self._lacks("kill")

    def remove(self, ref):
        """Forget an ended terminal."""
        raise self._lacks("remove")

    # --- the same for every runtime
    def supports(self, need):
        if need in FEATURES:
            return need in self.features
        return getattr(type(self), need) is not getattr(Runtime, need)

    def need(self, tool):
        """Stop the tool, before it changes anything, when this runtime lacks what it uses."""
        missing = [n for n in TOOL_NEEDS[tool] if not self.supports(n)]
        if missing:
            raise Problem("the runtime %s does not support %s; missing: %s (see docs/runtimes.md)"
                          % (self.key, tool, ", ".join(missing)))
        return self

    def would_run(self, act):
        """The command lines that act() would run; nothing is changed."""
        self._shown = []
        try:
            act()
            return self._shown
        finally:
            self._shown = None

    def _lacks(self, op):
        return Problem("the runtime %s does not support: %s" % (self.key, op))


class HerdrCore(Runtime):
    """Herdr Core, the `hc` command. Not `herdr`, the terminal multiplexer."""
    key, title, short = "herdr-core", "Herdr Core", "hc"
    features = frozenset(FEATURES)
    TESTED = (0, 1, 23)
    INSTALL = "install it, see https://herdr.dev/core/ (then open a new shell, so that `hc` is on PATH)"

    def _hc(self, *args):
        try:
            r = subprocess.run(["hc", *args], capture_output=True, text=True, errors="replace")
        except OSError:
            raise Problem("`hc` (Herdr Core) is not on PATH; " + self.INSTALL)
        if r.returncode == 0:
            return r.stdout
        text = r.stderr.strip() or r.stdout.strip()
        kind = None
        try:
            error = json.loads(text)["error"]
            text, kind = error["message"], error.get("kind")
        except (ValueError, KeyError, TypeError):
            pass
        e = Problem("hc %s: %s" % (args[0], text))
        e.kind = kind
        raise e

    def _change(self, *args):
        """Run a command that changes something, or only note it down for would_run()."""
        if self._shown is not None:
            self._shown.append(" ".join(("hc",) + args))
            return ""
        return self._hc(*args)

    @staticmethod
    def _terminal(d):
        status = d.get("status") if isinstance(d.get("status"), dict) else {}
        labels = d.get("labels") or {}
        live = d.get("state") == "live"
        return {
            "address": d["address"], "name": d.get("name"), "live": live,
            "state": status.get("state"), "app": status.get("app"), "msg": status.get("msg"),
            "turn": d.get("turn"), "labels": labels, "cwd": d.get("cwd"), "parent": d.get("parent"),
            "created_ms": d.get("created_ms") or 0,
            "end_reason": None if live else d.get("reason") or d.get("state"),
            "lost": not live and d.get("reason") == "stopped_by_restart",
            "session": labels.get("claude.session"),
        }

    def find(self, labels, ended=False):
        args = ["ls"] + (["--all"] if ended else [])
        for k, v in labels.items():
            args += ["--label", "%s=%s" % (k, v)]
        # `hc ls` gives neither labels nor the current activity, so each one is looked up.
        found = [self.get(t["address"]) for t in json.loads(self._hc(*args, "--json"))["terminals"]]
        return [t for t in found if t]

    def get(self, ref):
        try:
            return self._terminal(json.loads(self._hc("get", ref, "--json")))
        except Problem as e:
            if getattr(e, "kind", None) == "not_found":
                return None
            raise

    def read(self, ref):
        return self._hc("read", ref)

    def wait(self, ref, seconds):
        self._hc("wait", ref, "--timeout", str(seconds), "--json")

    def self_address(self):
        return os.environ.get("HC_TERMINAL_ID") or None

    def launch(self, name, cwd, argv, labels, env, parent=None):
        args = ["run", "--bg", "--json", "--name", name, "--cwd", cwd]
        if parent:
            args += ["--parent", parent]
        args.append("--outlive-parent")
        for k, v in labels.items():
            args += ["--label", "%s=%s" % (k, v)]
        # `hc run` has no option for the environment, and does not read ~/.zshrc.
        out = self._change(*args, "env", *("%s=%s" % kv for kv in env.items()), *argv)
        return json.loads(out) if out else {"address": None}

    def send(self, ref, text):
        return self._change("send", ref, text, "--json")

    def keys(self, ref, keys):
        self._change("keys", ref, *keys)

    def set_label(self, ref, key, value):
        self._change("label", ref, "%s=%s" % (key, value))

    def kill(self, ref):
        self._change("kill", ref)

    def remove(self, ref):
        self._change("rm", ref)

    def _socket(self):
        session = os.environ.get("HC_SESSION") or "default"
        base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
        return os.path.join(base, "herdr-core", session, session + ".sock")

    def check(self):
        try:
            version = self._hc("--version").split()[-1]
        except Problem as e:
            return [("fail", "hc", str(e).split(";")[0], self.INSTALL)]
        rows = []
        number = tuple(int(n) for n in re.findall(r"\d+", version)[:3])
        tested = ".".join(map(str, self.TESTED))
        if number < self.TESTED:
            rows.append(("note", "hc version", "%s; agent-prism was tested with %s" % (version, tested), "hc update"))
        else:
            rows.append(("ok", "hc version", version, None))
        # Every other hc command, `hc server status` too, starts a core that is not running.
        # So look whether its socket answers.
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(3)
        try:
            s.connect(self._socket())
            up = True
        except OSError:
            up = bool(self.self_address())
        finally:
            s.close()
        if up:
            rows.append(("ok", "hc server", "running", None))
        else:
            rows.append(("fail", "hc server", "not running (no answer at %s)" % tilde(self._socket()),
                         "hc server start   (ignore this if Herdr Core's config.toml sets its own `socket`)"))
        if self.self_address():
            rows.append(("ok", "this terminal", self.self_address(), None))
        else:
            rows.append(("note", "this terminal", "not a Herdr Core terminal",
                         "start the router session inside one (`hc run claude` in the records directory): "
                         "agents report to the terminal that started them"))
        return rows


RUNTIMES = {r.key: r for r in (HerdrCore,)}


def tilde(path):
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if path.startswith(home + os.sep) else path


def load(key=None):
    """The configured runtime."""
    key = key or prism_config.runtime()
    if key not in RUNTIMES:
        raise Problem("unknown runtime: %s; AGENT_PRISM_RUNTIME can be: %s (see docs/runtimes.md)"
                      % (key, ", ".join(sorted(RUNTIMES))))
    return RUNTIMES[key]()


def launch_agent(rt, name, cwd, argv, labels, parent=None):
    """Start an agent the way the router does: its labels, the configured proxy, and its task name.

    bash-screen calls its user BASH_SCREEN_AGENT, so its action log names the task.
    """
    proxy = prism_config.proxy()
    env = {"http_proxy": proxy, "https_proxy": proxy} if proxy else {}
    env["BASH_SCREEN_AGENT"] = name
    return rt.launch(name, cwd, argv, {"router": "1", "task": name, **labels}, env, parent)


def main(args):
    """The zsh tools' way in.

      need <tool>                 print the runtime's short name, or fail when it lacks something
      state <terminal>            print its agent's state; exit 1 when no live terminal has that name
      send <terminal> <text>      print the runtime's reply
      launch [--dry-run] --name <n> --cwd <dir> --thread <slug> -- <program> [args]
                                  print the reply, JSON with `address`; dry: the command line
    Exit 1: no such terminal. Exit 3: the runtime cannot do it, or failed.
    """
    op, rest = args[0], args[1:]
    rt = load()
    if op == "need":
        print(rt.need(rest[0]).short)
    elif op == "state":
        t = rt.get(rest[0])
        if not t or not t["live"]:
            return 1
        print(t["state"] or "")
    elif op == "send":
        sys.stdout.write(rt.send(rest[0], rest[1]))
    elif op == "launch":
        split = rest.index("--")
        ap = argparse.ArgumentParser()
        ap.add_argument("--dry-run", action="store_true")
        for option in ("--name", "--cwd", "--thread"):
            ap.add_argument(option, required=True)
        a = ap.parse_args(rest[:split])

        def act():
            return launch_agent(rt, a.name, a.cwd, rest[split + 1:], {"thread": a.thread})
        if a.dry_run:
            print("\n".join(rt.would_run(act)))
        else:
            print(json.dumps(act(), ensure_ascii=False, separators=(",", ":")))
    else:
        raise SystemExit("prism_runtime: unknown operation " + op)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Problem as problem:
        print("agent-prism: %s" % problem, file=sys.stderr)
        sys.exit(3)
