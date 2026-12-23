#!/usr/bin/env python3
"""A long paste into a program that is not reading must not stop koshi (#9).

The program owns the alternate screen in raw mode and leaves its input unread
until the test lets it go, so the paste is larger than the PTY can hold. koshi
has to keep taking keys meanwhile, and the program has to get every byte in
order once it reads.
"""

import fcntl
import hashlib
import os
import sys
import time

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

SESSION = b"\x0f"
TAB = b"\x14"

PROGRAM = r"""
import hashlib, os, sys, termios, time, tty
gate, total = sys.argv[1], int(sys.argv[2])
old = termios.tcgetattr(0)
tty.setraw(0)
os.write(1, b"\x1b[?1049h\x1b[H\x1b[2JALT-WAITING\r\n")
while not os.path.exists(gate):
    time.sleep(0.05)
digest, got = hashlib.sha256(), 0
while got < total:
    data = os.read(0, 65536)
    if not data:
        break
    digest.update(data)
    got += len(data)
    os.write(1, b"\x1b[2;1HGOT=%d   " % got)
os.write(1, b"\x1b[3;1HDONE %d %s" % (got, digest.hexdigest()[:16].encode()))
termios.tcsetattr(0, termios.TCSADRAIN, old)
os.read(0, 1)
"""


def begin(name):
    cleanup()
    clean_runtime()
    print("scenario: %s" % name)


def wait_text(client, needle, timeout=10.0):
    return pump_until(client, lambda c: needle in c.screen.text(), timeout)


def wait_status(client, needle, timeout=10.0):
    return pump_until(client, lambda c: needle in status_line(c), timeout)


def paste(client, data, timeout=10.0):
    """Write data the way a terminal delivers a paste, draining the screen meanwhile.

    Returns the number of bytes the client accepted before the timeout.
    """
    flags = fcntl.fcntl(client.fd, fcntl.F_GETFL)
    fcntl.fcntl(client.fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)
    offset = 0
    deadline = time.time() + timeout
    try:
        while offset < len(data) and time.time() < deadline:
            try:
                offset += os.write(client.fd, data[offset:offset + 4096])
            except BlockingIOError:
                client.pump(0.02)
    finally:
        fcntl.fcntl(client.fd, fcntl.F_SETFL, flags)
    return offset


def scenario_unread_paste(res):
    begin("a paste the program does not read yet leaves koshi responsive")
    script = os.path.join(RUNTIME_DIR, "slow_reader.py")
    gate = os.path.join(RUNTIME_DIR, "gate")
    with open(script, "w", encoding="utf-8") as handle:
        handle.write(PROGRAM)
    data = b"".join(b"pasted line %05d %s\n" % (index, b"x" * 60) for index in range(1000))
    expected = "DONE %d %s" % (len(data), hashlib.sha256(data).hexdigest()[:16])

    client = Client()
    try:
        res.check("the shell is ready", wait_status(client, "[NORMAL] main"), status_line(client))
        client.send("python3 %s %s %d\n" % (script, gate, len(data)))
        res.check("the program owns the alternate screen", wait_text(client, "ALT-WAITING"))

        sent = paste(client, data)
        res.check("the client accepted the whole paste", sent == len(data),
                  "%d of %d bytes" % (sent, len(data)))

        client.send(TAB + b"n")
        res.check("a new tab opens while the paste is unread",
                  wait_status(client, "2:shell*", timeout=5.0), status_line(client))
        client.send("echo OTHER-TAB\n")
        res.check("the new tab's shell answers", wait_text(client, "OTHER-TAB", timeout=5.0))

        client.send(SESSION + b"d")
        res.check("detach works while the paste is unread",
                  client.wait_exit(5.0) is not None, status_line(client))
    finally:
        client.close()

    client = Client()
    try:
        res.check("reattach works", wait_status(client, "2:shell*"), status_line(client))
        client.send(TAB + b"1")
        res.check("back on the program's tab", wait_status(client, "1:shell*"), status_line(client))
        with open(gate, "w", encoding="utf-8"):
            pass
        res.check("the program gets the whole paste in order",
                  wait_text(client, expected, timeout=20.0),
                  client.screen.line(1) + " | " + client.screen.line(2))
        client.send(b"q")
        client.send("echo AFTER-PASTE\n")
        res.check("the shell answers after the program exits",
                  wait_text(client, "AFTER-PASTE"))
    finally:
        client.close()


def main():
    res = Result()
    try:
        scenario_unread_paste(res)
    finally:
        cleanup()
    return res.report("A long paste into a program that is not reading")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
