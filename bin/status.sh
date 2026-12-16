#!/bin/sh
# One line per terminal the router started: thread, name, address, state, turn, current activity.
# Under it: what the user typed into that terminal directly and nobody noted yet (a message
# that did not come from dispatch.sh or send.sh; an unsent draft does not count), and what the
# task waits for. Then the tasks that should have a terminal and have none. Changes nothing.
exec python3 "$(dirname "$0")/../lib/prism_status.py"
