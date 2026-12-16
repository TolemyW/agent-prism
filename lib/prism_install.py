"""What install.sh does: connect agent-prism's tools to a records directory.

It copies the tools as a fixed version (prism_version.py), makes the records directory use it,
and writes the wrappers and the settings. It first works out everything it would write, prints
that plan, and stops there with --dry-run. Running it again changes only what is out of date.
doctor.py uses `wrappers()` and `wrapper_state()` to tell whether the wrappers are current.
"""
import argparse
import os
import shlex
import shutil
import stat
import subprocess
import sys
import time

import prism_config
import prism_runtime
import prism_version
from prism_runtime import Problem, tilde

PRISM = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
MARKER = "agent-prism wrapper"
EPILOG = """\
Settings go to ~/.config/agent-prism/config (or $AGENT_PRISM_CONFIG). AGENT_PRISM_RECORDS is
added when it is missing and never replaced: the wrappers name their own records directory.
The runtime and the proxy are written only when given here.

The records directory uses a copy of the tools, not this checkout: the last commit, or without
Git the files as they are. To upgrade, update the checkout and run this again; --back returns to
the version used before, and once more --back undoes that. Records are not changed by either.

A file of yours that has a wrapper's name is kept: bin/ is copied to bin.bak-<date>/ first, and
a board/ with an open.sh or close.sh of yours is moved to board.bak-<date>/. Files are written
beside and then renamed, so a tool in use never goes missing. bin/doctor.py checks the result at
the end; run it at any time."""

PY_WRAPPER = """#!/usr/bin/env python3
# %(marker)s (made by install.sh). Runs the version that .version beside it links to.
# Records: the directory above this bin/.
import os, sys
here = os.path.dirname(os.path.realpath(__file__))
os.environ["AGENT_PRISM_RECORDS"] = os.path.dirname(here)
tool = os.path.join(here, ".version", "bin", "%(name)s")
os.execv(sys.executable, [sys.executable, tool] + sys.argv[1:])
"""
SH_WRAPPER = """#!/bin/sh
# %(marker)s (made by install.sh). Runs the version that .version in bin/ links to.
# Records: the directory above this %(folder)s/.
AGENT_PRISM_RECORDS=$(cd "$(dirname "$0")/.." && pwd -P)
export AGENT_PRISM_RECORDS
exec "$AGENT_PRISM_RECORDS/bin/.version/%(folder)s/%(name)s" "$@"
"""


def wrappers(folder, root=PRISM):
    """name -> text, for the tools of the version in root; folder is `bin` or `board`."""
    if folder == "board":
        names = ("open.sh", "close.sh")
    else:
        names = sorted(n for n in os.listdir(os.path.join(root, "bin"))
                       if not n.startswith(".") and os.path.isfile(os.path.join(root, "bin", n)))
    return {n: (PY_WRAPPER if n.endswith(".py") else SH_WRAPPER) % {"marker": MARKER, "folder": folder, "name": n}
            for n in names}


def wrapper_state(path, text):
    """missing, same, outdated (ours, but different) or foreign (not ours)."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            found = f.read()
    except FileNotFoundError:
        return "missing"
    except OSError:
        return "foreign"
    if found == text:
        return "same"
    return "outdated" if MARKER in found else "foreign"


def gone(target, texts):
    """Wrappers in target for tools that are not in texts."""
    return [n for n in (sorted(os.listdir(target)) if os.path.isdir(target) else ())
            if n not in texts and os.path.isfile(os.path.join(target, n))
            and wrapper_state(os.path.join(target, n), "") == "outdated"]


def write(path, text, mode):
    path = os.path.realpath(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = os.path.join(os.path.dirname(path), ".%s.tmp.%d" % (os.path.basename(path), os.getpid()))
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def free_backup(folder):
    base = path = "%s.bak-%s" % (folder, time.strftime("%Y-%m-%d"))
    n = 2
    while os.path.lexists(path):
        path, n = "%s-%d" % (base, n), n + 1
    return path


def config_text(old, changes):
    lines = old.splitlines()
    for key, value in changes.items():
        line = "%s=%s" % (key, shlex.quote(value) if value else "")
        at = [i for i, l in enumerate(lines) if l.partition("=")[0].strip() == key]
        for i in at:
            lines[i] = line
        if not at:
            lines.append(line)
    return "\n".join(lines) + "\n"


class Plan:
    """The steps, as (what to print, what to do or None)."""

    def __init__(self):
        self.steps = []

    def add(self, verb, path, note="", do=None):
        self.steps.append(("  %-8s %s%s" % (verb, tilde(path), "  (%s)" % note if note else ""), do))

    def carry_out(self):
        for _, do in self.steps:
            if do:
                do()

    def version(self, records, target, note, make=None):
        """Use the version in target; `make` puts it there, or repairs it."""
        if prism_version.intact(target):
            self.add("same", target + os.sep, note)
        else:
            self.add("replace" if os.path.isdir(target) else "create", target + os.sep, note, make)
        link = os.path.join(records, "bin", prism_version.IN_USE)
        old = prism_version.linked(records)
        if old == target:
            self.add("same", link)
        else:
            self.add("change" if old else "create", link, "%s -> %s" % (os.path.basename(old) if old else "none",
                                                                      os.path.basename(target)),
                     lambda: prism_version.use(records, target))

    def wrappers(self, records, folder, root=PRISM):
        target = os.path.join(records, folder)
        texts = wrappers(folder, root)
        found = {n: (t, wrapper_state(os.path.join(target, n), t)) for n, t in texts.items()}
        for name in gone(target, texts):
            path = os.path.join(target, name)
            self.add("remove", path, "this version has no such tool", lambda path=path: os.remove(path))
        foreign = [n for n, (_, s) in found.items() if s == "foreign"]
        if foreign:
            backup = free_backup(target)
            if folder == "bin":
                self.add("back up", target, "copied to %s/: %s not made by agent-prism"
                         % (os.path.basename(backup), ", ".join(foreign)),
                         lambda: shutil.copytree(target, backup, symlinks=True))
            else:
                self.add("move", target, "to %s/: not made by agent-prism" % os.path.basename(backup),
                         lambda: os.rename(target, backup))
        for name, (text, s) in found.items():
            path = os.path.join(target, name)
            if s == "same":
                self.add("same", path)
            else:
                self.add("create" if s == "missing" else "replace", path, "wrapper",
                         lambda path=path, text=text: write(path, text, 0o755))


def settings(a, records):
    """(changes to the config file, lines that say each setting's value and where it comes from)"""
    have = prism_config.file_values()
    changes, lines = {}, []

    def line(key, value, origin):
        lines.append("  %-20s %-28s  %s" % (key, value, origin))

    if have.get("AGENT_PRISM_RECORDS"):
        line("AGENT_PRISM_RECORDS", tilde(have["AGENT_PRISM_RECORDS"]), "already in the config file, kept")
    else:
        changes["AGENT_PRISM_RECORDS"] = records
        line("AGENT_PRISM_RECORDS", tilde(records), "this directory; will be written")
    for key, given, shown in (("AGENT_PRISM_RUNTIME", a.runtime, lambda v: v),
                              ("AGENT_PRISM_PROXY", a.proxy, lambda v: "set (not shown)" if v else "none")):
        if given is not None and (key not in have or have[key] != given):
            changes[key] = given
            line(key, shown(given), "from the command line; will be written")
        elif given is not None:
            line(key, shown(given), "from the command line; already in the config file")
        else:
            value = prism_config.runtime() if key == "AGENT_PRISM_RUNTIME" else prism_config.proxy()
            line(key, shown(value), prism_config.source(key))
        if key in os.environ and given not in (None, os.environ[key]):
            lines.append("    note: $%s is set in this shell and wins over the config file" % key)
    return changes, lines


def board_preview(env):
    """What board/install.sh would do; a Problem when it cannot."""
    r = subprocess.run([os.path.join(PRISM, "board", "install.sh"), "--dry-run"],
                       capture_output=True, text=True, env=env)
    if r.returncode != 0:
        raise Problem("--board: " + r.stderr.strip().removeprefix("agent-prism: "))
    return r.stdout.splitlines() + r.stderr.splitlines()


def main(args):
    ap = argparse.ArgumentParser(prog="install.sh", description="Connect agent-prism's tools to a records directory.",
                                 epilog=EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("records", metavar="records-dir", help="where TASKS.md and tasks/ live; outside agent-prism")
    ap.add_argument("--init", action="store_true",
                    help="create the directory, TASKS.md, tasks/ and CLAUDE.md (the router's rules) where missing")
    ap.add_argument("--runtime", metavar="KEY", help="what runs the agents' terminals: %s (default: %s)"
                    % (", ".join(sorted(prism_runtime.RUNTIMES)), prism_config.DEFAULT_RUNTIME))
    ap.add_argument("--proxy", metavar="URL", help="http(s) proxy for the agents; '' for none")
    ap.add_argument("--board", action="store_true", help="also install the task board in the Herdr app")
    ap.add_argument("--back", action="store_true", help="use the version used before this one; nothing else changes")
    ap.add_argument("--dry-run", action="store_true", help="print the plan, write nothing")
    a = ap.parse_args(args)

    # Everything that can be wrong is found here, before the first write.
    records = os.path.realpath(os.path.expanduser(a.records))
    if records == PRISM or records.startswith(PRISM + os.sep):
        raise Problem("the records directory must be outside agent-prism")
    if not os.path.isdir(records) and (not a.init or os.path.lexists(records)):
        raise Problem("no such directory: %s (--init creates it)" % tilde(records))
    if a.back:
        if a.init or a.board or a.runtime or a.proxy is not None:
            raise Problem("--back goes with --dry-run only")
        return back(a, records)
    a.runtime = a.runtime or None
    rt = prism_runtime.load(a.runtime)
    if a.board:
        rt.need("board")
    board_env = dict(os.environ, AGENT_PRISM_RUNTIME=rt.key)  # the config file is not written yet

    changes, setting_lines = settings(a, records)
    plan = Plan()
    if a.init:
        if not os.path.isdir(records):
            plan.add("create", records + os.sep, "", lambda: os.makedirs(records))
        for name in ("TASKS.md", "CLAUDE.md"):
            path = os.path.join(records, name)
            if os.path.exists(path):
                plan.add("keep", path)
                continue
            with open(os.path.join(PRISM, "templates", name), encoding="utf-8") as f:
                text = f.read().replace("<records-dir-name>", os.path.basename(records))
            plan.add("create", path, "from templates/", lambda path=path, text=text: write(path, text, 0o644))
        if not os.path.isdir(os.path.join(records, "tasks")):
            plan.add("create", os.path.join(records, "tasks") + os.sep, "",
                     lambda: os.makedirs(os.path.join(records, "tasks")))
    what, uncommitted = prism_version.describe(PRISM)
    target = os.path.join(prism_version.home(), what["id"])
    plan.version(records, target, what.get("subject") or "", lambda: prism_version.make(PRISM, what))
    plan.wrappers(records, "bin")
    board_lines = []
    if a.board:
        board_lines = board_preview(board_env)
        plan.wrappers(records, "board")
    conf = prism_config.config_path()
    old = ""
    if os.path.exists(conf):
        with open(conf, encoding="utf-8") as f:
            old = f.read()
    if changes:
        mode = stat.S_IMODE(os.stat(conf).st_mode) if os.path.exists(conf) else 0o600
        plan.add("change" if old else "create", conf, ", ".join(changes),
                 lambda: write(conf, config_text(old, changes), mode))
    else:
        plan.add("same", conf)

    print("agent-prism: %s, version %s\nrecords:     %s" % (tilde(PRISM), what["id"], tilde(records)))
    if uncommitted:
        print("note: %d uncommitted change%s in the checkout will not be in this version"
              % (uncommitted, "s" * (uncommitted > 1)))
    print("\nSettings")
    print("\n".join(setting_lines))
    print("\nFiles")
    for text, _ in plan.steps:
        print(text)
    for text in board_lines:
        print("  board: " + text)
    if a.dry_run:
        print("\nNothing was written (--dry-run).")
        return 0
    plan.carry_out()
    if a.board:
        subprocess.run([os.path.join(target, "board", "install.sh")], check=True, env=board_env)
    check(target, records)
    return 0


def check(version, records):
    print("\nWritten. Checking with bin/doctor.py:\n")
    sys.stdout.flush()
    r = subprocess.run([sys.executable, os.path.join(version, "bin", "doctor.py"), records])
    if r.returncode:
        print("\nThe files are in place; fix the lines marked FAIL before dispatching.")


def back(a, records):
    now, before = prism_version.linked(records), prism_version.linked(records, prism_version.BEFORE)
    if not before:
        raise Problem("no version was used here before %s" % (os.path.basename(now) if now else "this"))
    if not prism_version.intact(before):
        raise Problem("the version used before is gone, or was changed: " + tilde(before))
    plan = Plan()
    plan.version(records, before, (prism_version.info(before) or {}).get("subject") or "")
    plan.wrappers(records, "bin", before)
    print("records:     %s\n\nFiles" % tilde(records))
    for text, _ in plan.steps:
        print(text)
    if a.dry_run:
        print("\nNothing was written (--dry-run).")
        return 0
    plan.carry_out()
    check(before, records)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (Problem, OSError, subprocess.CalledProcessError) as problem:
        sys.exit("install: %s" % problem)
