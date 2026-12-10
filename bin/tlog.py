#!/usr/bin/env python3
"""Insert a line at the end of the "## 时间线" section of a task.md (append if the section is missing).
usage: bin/tlog.py <task.md> <line>"""
import sys

path, line = sys.argv[1], sys.argv[2]
lines = open(path, encoding="utf-8").read().split("\n")
try:
    i = next(k for k, x in enumerate(lines) if x.strip() == "## 时间线")
    j = next((k for k in range(i + 1, len(lines)) if lines[k].startswith("## ")), len(lines))
    while j > i + 1 and lines[j - 1].strip() == "":
        j -= 1
    lines.insert(j, line)
except StopIteration:
    if lines and lines[-1] == "":
        lines.insert(len(lines) - 1, line)
    else:
        lines.append(line)
open(path, "w", encoding="utf-8").write("\n".join(lines))
