#!/usr/bin/env python3
"""Check that agent-prism is set up and can reach its runtime. Changes nothing.

usage: bin/doctor.py [records-dir]

Each line is `ok`, `note` (works, but worth knowing) or `FAIL`, with how to fix it.
Exits 1 when anything failed. The proxy's address is never printed.
"""
import argparse
import os
import shutil
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "lib"))
import prism_config  # noqa: E402
import prism_facts  # noqa: E402
import prism_install  # noqa: E402
import prism_runtime  # noqa: E402
import prism_version  # noqa: E402
from prism_runtime import tilde  # noqa: E402

SHELL_PROXY = ("https_proxy", "http_proxy", "all_proxy", "HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY")


def check_config():
    path = prism_config.config_path()
    if not os.path.exists(path):
        yield "note", "config", "%s does not exist; defaults are used" % tilde(path), "install.sh <records-dir> writes it"
        return
    yield "ok", "config", tilde(path), None
    for key in prism_config.file_values():
        if key not in prism_config.KEYS:
            yield "note", "config", "unknown key " + key, "known keys: " + ", ".join(prism_config.KEYS)


def check_runtime():
    try:
        rt = prism_runtime.load()
    except prism_runtime.Problem as e:
        yield "fail", "runtime", str(e), "correct AGENT_PRISM_RUNTIME (%s)" % prism_config.source("AGENT_PRISM_RUNTIME")
        return
    yield "ok", "runtime", "%s (%s)" % (rt.key, prism_config.source("AGENT_PRISM_RUNTIME")), None
    for tool in prism_runtime.TOOL_NEEDS:
        try:
            rt.need(tool)
        except prism_runtime.Problem as e:
            yield "note", "runtime", str(e), None
    yield from rt.check()


def checkout(records):
    """Where install.sh is run from: the checkout the version in use came from, else this one."""
    for root in (prism_version.linked(records) or "", prism_install.PRISM):
        source = (prism_version.info(root) or {}).get("source") if root else None
        if source and os.path.isdir(source):
            return source
    return prism_install.PRISM


def check_version(records, install):
    """The version in use, how it compares with the checkout, and the one to go back to."""
    used = prism_version.linked(records)
    if not used:
        yield "fail", "version", "the tools are not installed as a version", install
        return
    what = prism_version.info(used)
    if not what:
        yield "fail", "version", "%s is gone or broken" % tilde(used), install
        return
    if prism_version.fingerprint(used) != what.get("files"):
        yield "fail", "version", "%s was changed after it was installed" % what["id"], \
            install + "   (puts a clean copy there, and keeps the changed one beside it)"
    else:
        yield "ok", "version", "%s, installed %s" % (what["id"], what.get("installed")), None
    level, text = prism_version.distance(what)
    yield level, "checkout", text, (install + "   (installs its last commit)") if "newer" in text or "changed" in text else None
    before = prism_version.linked(records, prism_version.BEFORE)
    if before and os.path.isdir(before):
        yield "ok", "version before", "%s (%s --back)" % (os.path.basename(before), install), None


def check_facts(records):
    if not os.path.isfile(os.path.join(records, "TASKS.md")):
        return
    try:
        prism_facts.need(records)
    except prism_runtime.Problem as e:
        yield "fail", "task records", str(e).split(";")[0], str(e).split("look at: ")[-1]
        return
    facts, problems = prism_facts.read_all(records)
    for p in problems:
        yield "fail", "task records", p, "correct it by hand"
    if problems:
        return
    old, new = prism_facts.rendered(records)
    if old != new:
        yield "note", "task records", "the tables in TASKS.md differ from the task.json files", "bin/task.py render"
    else:
        yield "ok", "task records", "%d, TASKS.md is up to date" % len(facts), None


def check_records(records):
    if not records:
        yield "fail", "records", "no records directory", "install.sh <records-dir> --init"
        return
    install = "%s %s" % (tilde(os.path.join(checkout(records), "install.sh")), tilde(records))
    if not os.path.isdir(records):
        yield "fail", "records", "%s does not exist" % tilde(records), install + " --init"
        return
    if not os.access(records, os.W_OK):
        yield "fail", "records", "%s is not writable" % tilde(records), "fix its permissions"
    elif not os.path.isfile(os.path.join(records, "TASKS.md")):
        yield "fail", "records", "%s has no TASKS.md" % tilde(records), install + " --init"
    else:
        yield "ok", "records", tilde(records), None
    if not os.path.isfile(os.path.join(records, "CLAUDE.md")):
        yield "note", "records", "no CLAUDE.md, the rules the router session follows", install + " --init"

    yield from check_version(records, install)
    yield from check_facts(records)

    used = prism_version.linked(records)
    root = used if used and os.path.isdir(used) else prism_install.PRISM
    for folder in ("bin", "board"):
        target = os.path.join(records, folder)
        if folder == "board" and not os.path.isdir(target):
            continue  # the board is optional
        texts = prism_install.wrappers(folder, root)
        states = {}
        for name, text in texts.items():
            states.setdefault(prism_install.wrapper_state(os.path.join(target, name), text), []).append(name)
        what = folder + "/ wrappers"
        for state, detail in (("missing", "missing"), ("outdated", "outdated"),
                              ("foreign", "not made by agent-prism")):
            if state in states:
                yield "fail", what, "%s: %s" % (detail, ", ".join(states[state])), \
                    install + (" --board" if folder == "board" else "")
        if set(states) == {"same"}:
            yield "ok", what, "current (%d)" % len(texts), None
        for name in prism_install.gone(target, texts):
            yield "note", what, "%s runs a tool that is gone" % name, install


def check_proxy():
    proxy = prism_config.proxy()
    where = prism_config.source("AGENT_PRISM_PROXY")
    if not proxy:
        if any(os.environ.get(k) for k in SHELL_PROXY):
            yield "note", "proxy", "none, but this shell uses one; the agents do not inherit it", \
                "set AGENT_PRISM_PROXY if the agents need it (install.sh <records-dir> --proxy <url>)"
        else:
            yield "ok", "proxy", "none", None
    elif "proxy.example" in proxy or "://" not in proxy:
        yield "fail", "proxy", "set (%s), but it is the example or has no http://" % where, \
            "install.sh <records-dir> --proxy <url>, or --proxy '' for none"
    else:
        yield "ok", "proxy", "set (%s)" % where, None


def check_programs():
    login = "install it, and have it on the PATH of your login shell: the agents' terminals use that one"
    for name, level, use in (("claude", "fail", "the agents and the router run it"),
                             ("codex", "note", "only for dispatch.sh --kind codex"),
                             ("git", "note", "without it, versions cannot be named and compared"),
                             ("bash-screen", "note", "only for remote screens and screen-stop.py")):
        path = shutil.which(name)
        yield ("ok", name, tilde(path), None) if path else (level, name, "not on PATH; " + use, login)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("records", nargs="?", help="records directory (default: the configured one)")
    a = ap.parse_args()
    records = os.path.realpath(os.path.expanduser(a.records)) if a.records else prism_config.records()
    failed = 0
    for rows in (check_config(), check_runtime(), check_records(records), check_proxy(), check_programs()):
        for level, what, detail, fix in rows:
            failed += level == "fail"
            print("%-5s %-16s %s" % ("FAIL" if level == "fail" else level, what, detail))
            if fix:
                print("      %-16s fix: %s" % ("", fix))
    print("\n%s" % ("%d to fix" % failed if failed else "nothing to fix"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
