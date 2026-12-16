"""Installed versions: fixed copies of the tools, which the records directories use.

A records directory never runs the checkout: changing that, or breaking it, has no effect until
install.sh is run again. The copies are in ~/.local/share/agent-prism/versions/<id>/
($XDG_DATA_HOME is respected), and two links in the records directory's bin/ choose one:

  .version         the one in use
  .version-before  the one `install.sh <records-dir> --back` goes back to

From a Git checkout a version is the last commit, so it can be named and compared; changes that
are not committed stay out. Without Git (a downloaded archive) it is the files as they are.
"""
import hashlib
import io
import json
import os
import shutil
import subprocess
import tarfile
import time

from prism_runtime import Problem, tilde

PARTS = ("bin", "lib", "board", "templates", "tools", "install.sh", "LICENSE")
INFO = "VERSION.json"
IN_USE, BEFORE = ".version", ".version-before"


def home():
    return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "agent-prism", "versions")


def git(folder, *args, text=True):
    try:
        r = subprocess.run(["git", "-C", folder, *args], capture_output=True, text=text)
    except OSError:
        return None
    return (r.stdout.strip() if text else r.stdout) if r.returncode == 0 else None


def fingerprint(root):
    """Of the files that make a version, so that a changed copy is noticed."""
    h = hashlib.sha256()
    for part in PARTS:
        top = os.path.join(root, part)
        files = [top] if os.path.isfile(top) else sorted(
            os.path.join(d, n) for d, _, names in os.walk(top) for n in names)
        for path in files:
            if "__pycache__" in path or path.endswith((".pyc", ".DS_Store")):
                continue
            h.update(("%s\0%d\0" % (os.path.relpath(path, root), os.access(path, os.X_OK))).encode())
            with open(path, "rb") as f:
                h.update(hashlib.sha256(f.read()).digest())
    return h.hexdigest()[:16]


def info(root):
    """What VERSION.json says, or None: root is not an installed version."""
    try:
        with open(os.path.join(root, INFO), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def intact(root):
    """Is this an installed version, with its files as they were installed?"""
    what = info(root)
    return bool(what) and what.get("files") == fingerprint(root)


def describe(source):
    """What installing from this checkout would give: the content of VERSION.json, and the number of uncommitted changes."""
    if info(source):  # run from an installed version: that one
        return info(source), 0
    top = git(source, "rev-parse", "--show-toplevel")
    commit = git(source, "rev-parse", "HEAD") if top and os.path.realpath(top) == source else None
    if not commit:
        return {"id": "files-" + fingerprint(source)[:8], "source": source}, 0
    day = git(source, "show", "-s", "--format=%cs", commit)
    changes = git(source, "status", "--porcelain", "--", *PARTS) or ""
    return ({"id": "%s-%s" % (day, commit[:7]), "commit": commit, "subject": git(source, "show", "-s", "--format=%s", commit),
             "source": source}, len(changes.splitlines()))


def make(source, what):
    """Put the version `what` (from describe) in place, unless it is there; returns its directory."""
    target = os.path.join(home(), what["id"])
    if intact(target):
        return target
    if os.path.realpath(target) == source:
        raise Problem("%s was changed after it was installed; run install.sh from the checkout" % tilde(target))
    os.makedirs(home(), exist_ok=True)
    tmp = os.path.join(home(), ".new.%d" % os.getpid())
    shutil.rmtree(tmp, ignore_errors=True)
    os.mkdir(tmp)
    try:
        if what.get("commit"):
            there = git(source, "ls-tree", "--name-only", what["commit"]).splitlines()
            data = git(source, "archive", what["commit"], "--", *(p for p in PARTS if p in there), text=False)
            if data is None:
                raise Problem("git archive failed in " + tilde(source))
            with tarfile.open(fileobj=io.BytesIO(data)) as tar:
                tar.extractall(tmp)
        else:
            for part in PARTS:
                path = os.path.join(source, part)
                if os.path.isdir(path):
                    shutil.copytree(path, os.path.join(tmp, part), ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"))
                elif os.path.exists(path):
                    shutil.copy2(path, tmp)
        with open(os.path.join(tmp, INFO), "w", encoding="utf-8") as f:
            json.dump({**what, "installed": time.strftime("%Y-%m-%d %H:%M"), "files": fingerprint(tmp)}, f,
                      ensure_ascii=False, indent=2)
        if os.path.lexists(target):  # someone changed it: keep that aside
            os.rename(target, "%s.changed-%s" % (target, time.strftime("%Y%m%d-%H%M%S")))
        os.rename(tmp, target)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return target


def linked(records, which=IN_USE):
    """The version directory this link names (it may be gone), or None without the link."""
    path = os.path.join(records, "bin", which)
    return os.readlink(path) if os.path.islink(path) else None


def link(records, which, target):
    path = os.path.join(records, "bin", which)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.tmp.%d" % (path, os.getpid())
    os.symlink(target, tmp)
    os.replace(tmp, path)


def use(records, target):
    """Switch to this version, in one step for all tools; the one used until now becomes `before`."""
    old = linked(records)
    if old == target:
        return
    if old:
        link(records, BEFORE, old)
    link(records, IN_USE, target)


def checkout(root):
    """Where to run install.sh to get this version or a newer one: the checkout it came from, else
    the version itself. Not a checkout that lacks its commit: that would install an older one."""
    what = info(root)
    if not what:
        return root
    source = what.get("source") or ""
    if not os.path.isfile(os.path.join(source, "install.sh")):
        return root
    if what.get("commit") and git(source, "merge-base", "--is-ancestor", what["commit"], "HEAD") is None:
        return root
    return source


def distance(what):
    """(level, text): how the installed version compares with the checkout it came from."""
    source, commit = what.get("source") or "", what.get("commit")
    if not os.path.isdir(source):
        return "note", "the checkout it came from is gone: " + tilde(source)
    if not commit:
        same = "files-" + fingerprint(source)[:8] == what["id"]
        return ("ok", "same as " + tilde(source)) if same else ("note", "%s has changed since" % tilde(source))
    counts = git(source, "rev-list", "--left-right", "--count", "%s...HEAD" % commit)
    if counts is None:
        return "note", "%s does not have its commit %s" % (tilde(source), commit[:7])
    only_here, only_there = map(int, counts.split())
    changes = len((git(source, "status", "--porcelain", "--", *PARTS) or "").splitlines())
    parts = []
    if only_there:
        parts.append("%d newer commit%s" % (only_there, "s" * (only_there > 1)))
    if only_here:
        parts.append("lacks %d commit%s of this version" % (only_here, "s" * (only_here > 1)))
    if changes:
        parts.append("%d uncommitted change%s" % (changes, "s" * (changes > 1)))
    return ("note", "%s: %s" % (tilde(source), ", ".join(parts))) if parts else ("ok", "same as " + tilde(source))
