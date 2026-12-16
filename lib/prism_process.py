"""The services a task started (a development server, a database), as task.json lists them:

  {"name": "web", "port": 5173, "start": "npm run dev", "stop": "npm run stop", "dir": "~/work/app"}

`port` or `check` tells whether it is alive: something accepts connections on that port of
this machine, or the command `check` succeeds. Commands run with sh in `dir`.
The router never starts a service by itself.
"""
import os
import socket
import subprocess
import tempfile
import time

from prism_runtime import Problem


def alive(p):
    if p.get("check"):
        try:
            return _sh(p, p["check"], 10).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False
    for host in ("127.0.0.1", "::1"):
        try:
            socket.create_connection((host, int(p["port"])), 0.5).close()
            return True
        except (OSError, TypeError, ValueError):
            pass
    return False


def _sh(p, command, seconds, err=subprocess.DEVNULL):
    return subprocess.run(["sh", "-c", command], cwd=os.path.expanduser(p["dir"]), stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL, stderr=err, timeout=seconds)


def stop(p, patience=10):
    """Run its stop command and see that it is gone."""
    try:
        with tempfile.TemporaryFile() as err:  # not a pipe: something left running would hold it open
            _sh(p, p["stop"], 60, err)
            err.seek(0)
            said = err.read().decode(errors="replace").strip()[-200:]
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Problem("could not stop %s: %s" % (p["name"], e))
    deadline = time.time() + patience
    while alive(p):
        if time.time() > deadline:
            raise Problem("%s is still alive after `%s`%s" % (p["name"], p["stop"], "; it said: " + said if said else ""))
        time.sleep(0.3)


def where(p):
    return "port %s" % p["port"] if p.get("port") else "check `%s`" % p.get("check")
