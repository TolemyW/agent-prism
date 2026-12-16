#!/usr/bin/env python3
"""Insert a line at the end of the "## Timeline" section of a task.md (append if the section is missing).
usage: bin/tlog.py <task.md> <line>"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "lib"))
import prism_facts  # noqa: E402

if len(sys.argv) != 3 or not os.path.isfile(sys.argv[1]):
    sys.exit(__doc__)
prism_facts.add_line(sys.argv[1], sys.argv[2])
