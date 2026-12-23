#!/usr/bin/env python3
"""Shell colours reach the screen whatever terminal the server was started from.

A pane is koshi's own terminal, not the one the first client ran in, so a
program inside it asks terminfo for colour and gets it even when the server was
started with TERM=dumb, with a terminal that has no colour, or with one this
machine has no terminfo entry for.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import (  # noqa: E402
    RUNTIME_DIR,
    Client,
    Result,
    clean_runtime,
    cleanup,
    pump_until,
    status_line,
)

# Printed as two words so the command line the shell echoes never matches.
RED_TEXT = "TERMINFO-RED"
LS_DIR = "koshi-colour-dir"


def begin(name):
    cleanup()
    clean_runtime()
    print("scenario: %s" % name)


def output_fg(client, needle):
    """Foreground of the first cell of the row that reads exactly `needle`."""
    screen = client.screen
    for row in range(screen.rows):
        if screen.line(row) == needle:
            return True, screen.fg_at(row, 0)
    return False, None


def scenario_outer_term(res, term):
    begin("a server started with TERM=%s still gives the shell colour" % term)
    client = Client(env={"TERM": term})
    try:
        res.check("the session is up", pump_until(
            client, lambda c: "[NORMAL] main" in status_line(c)), status_line(client))
        client.send(
            "cd %s && mkdir -p %s && clear && "
            "tput setaf 1; printf '%%s-%%s\\n' TERMINFO RED; tput sgr0; "
            "ls --color=auto -d koshi-colour-*\r" % (RUNTIME_DIR, LS_DIR))

        printed = pump_until(
            client, lambda c: output_fg(c, RED_TEXT)[0] and output_fg(c, LS_DIR)[0])
        res.check("the test output is printed", printed,
                  "" if printed else client.screen.text())
        _, red = output_fg(client, RED_TEXT)
        res.check("tput setaf 1 paints the text red", red == 1, "fg=%r" % (red,))
        _, directory = output_fg(client, LS_DIR)
        res.check("ls --color=auto paints a directory in colour",
                  directory is not None, "fg=%r" % (directory,))
    finally:
        client.close()


def main():
    res = Result()
    try:
        for term in ("xterm-256color", "dumb", "vt100", "koshi-no-such-terminal"):
            scenario_outer_term(res, term)
    finally:
        cleanup()
    return res.report("colours: the pane advertises a colour terminal")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
