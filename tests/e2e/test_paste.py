#!/usr/bin/env python3
"""Issue #14: a paste keeps its indentation in an application on the alternate screen.

The test plays the user's terminal. A terminal brackets a paste with ESC [ 200 ~ and
ESC [ 201 ~ only after the program on it (koshi) has turned on mode 2004; otherwise
the paste arrives as if it were typed, with each newline sent as CR.

vim with autoindent turns typed text into a staircase, because it indents every new
line and the pasted spaces come on top. vim asks for bracketed paste itself, so a
paste that reaches it bracketed is inserted as is.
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

BRACKET_ON = b"\x1b[?2004h"
BRACKET_OFF = b"\x1b[?2004l"

SNIPPET = (
    "def outer():\n"
    "    if True:\n"
    "        for i in range(3):\n"
    "\t\tprint(i)\n"
    "    return 0"
)


def begin(name):
    cleanup()
    clean_runtime()
    print("scenario: %s" % name)


def brackets_paste(client):
    """Whether the terminal side has mode 2004 on, judged by the last toggle seen."""
    return client.raw.rfind(BRACKET_ON) > client.raw.rfind(BRACKET_OFF)


def paste(client, text):
    body = text.replace("\n", "\r").encode()
    if brackets_paste(client):
        body = b"\x1b[200~" + body + b"\x1b[201~"
    client.send(body)


def read(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except FileNotFoundError:
        return None


def shell_ready(client):
    return pump_until(client, lambda c: "[NORMAL] main" in status_line(c))


def scenario_vim_autoindent(res):
    begin("vim with autoindent: a paste keeps its indentation")
    path = os.path.join(RUNTIME_DIR, "paste.py")
    client = Client()
    try:
        res.check("the shell is ready", shell_ready(client))
        client.send("vim -u NONE -N -i NONE -c 'set autoindent' %s\n" % path)
        res.check("vim opens the new file", pump_until(
            client, lambda c: "[New]" in c.screen.text()), client.screen.text())
        client.send("i")
        res.check("vim is in insert mode", pump_until(
            client, lambda c: "-- INSERT --" in c.screen.text()), client.screen.text())
        res.check("the terminal is asked to bracket pastes", pump_until(
            client, brackets_paste, 5))

        paste(client, SNIPPET)
        res.check("the pasted lines are on screen", pump_until(
            client, lambda c: "return 0" in c.screen.text()), client.screen.text())
        client.send(b"\x1b")
        client.send(":wq\r")
        res.check("vim writes the file", pump_until(
            client, lambda c: read(path) is not None and "[NORMAL]" in status_line(c)))

        res.check("the file holds the paste unchanged", read(path) == SNIPPET + "\n",
                  "file=%r" % read(path))
        client.send("exit\n")
        client.wait_exit(10)
    finally:
        client.close()


def scenario_plain_reader(res):
    begin("a program without bracketed paste gets the bare text")
    path = os.path.join(RUNTIME_DIR, "cat.txt")
    client = Client()
    try:
        res.check("the shell is ready", shell_ready(client))
        client.send("printf 'CAT-%%s\\n' READY; cat > %s\n" % path)
        res.check("cat is about to read", pump_until(
            client, lambda c: "CAT-READY" in c.screen.text()), client.screen.text())

        paste(client, "alpha\n\tbeta\n")
        client.send(b"\x04")
        res.check("the shell is back", pump_until(
            client, lambda c: read(path) is not None and "beta" in (read(path) or "")))
        res.check("the paste carries no bracket markers",
                  read(path) == "alpha\n\tbeta\n", "file=%r" % read(path))
        client.send("exit\n")
        client.wait_exit(10)
    finally:
        client.close()


def main():
    res = Result()
    try:
        scenario_vim_autoindent(res)
        scenario_plain_reader(res)
    finally:
        cleanup()
    return res.report("paste: indentation on the alternate screen")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
