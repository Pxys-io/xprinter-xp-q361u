#!/usr/bin/env python3
"""
Is this unit running ESC/POS (receipt) or TSPL (label) firmware?

    sg lp -c 'python3 tools/mode.py'

The XP-Q361U is a 2-in-1 label/receipt printer. In label mode it expects TSPL
and a gap/black-mark sensor; fed continuous receipt paper it can sit forever in
"paper end" and refuse to drive the motor -- which is exactly our symptom.

Each probe sends a command and then samples status for changes. A command that
provokes a reaction proves the firmware is listening in that dialect.
"""
import os
import select
import sys
import time

DEV = "/dev/usb/lp0"
DLE = b"\x10"
ESC = b"\x1b"


def flush(fd):
    while True:
        r, _, _ = select.select([fd], [], [], 0)
        if not r:
            return
        if not os.read(fd, 64):
            return


def read1(fd, window=0.5):
    r, _, _ = select.select([fd], [], [], window)
    if not r:
        return None
    b = os.read(fd, 1)
    return b[0] if b else None


def sample(fd, seconds=3.0):
    """Watch status for `seconds`, return set of distinct printer-status bytes."""
    seen = []
    end = time.time() + seconds
    while time.time() < end:
        flush(fd)
        os.write(fd, DLE + b"\x04\x01")
        v = read1(fd)
        if v is not None and (not seen or seen[-1] != v):
            seen.append(v)
        time.sleep(0.3)
    return seen


def main():
    fd = os.open(DEV, os.O_RDWR)
    print(f"baseline printer status: {sample(fd, 1.0)}")

    probes = [
        ("ESC/POS  ESC @ (init)",            ESC + b"@", 2.0),
        ("TSPL     GAPDETECT",               b"GAPDETECT\r\n", 6.0),
        ("TSPL     SET TEAR / FORMFEED",     b"FORMFEED\r\n", 4.0),
        ("TSPL     SELFTEST (prints page)",  b"SELFTEST\r\n", 6.0),
        ("ESC/POS  feed 20mm",               ESC + b"@" + ESC + b"d" + bytes([20]), 3.0),
    ]

    for label, payload, window in probes:
        before = sample(fd, 0.5)
        try:
            os.write(fd, payload)
        except OSError as e:
            print(f"  {label:32s} write failed: {e}")
            continue
        after = sample(fd, window)
        changed = "CHANGED" if before != after else "no change"
        print(f"  {label:32s} {before} -> {after}   [{changed}]")

    os.close(fd)
    print("""
How to read this:
  * 'SELFTEST' printing a page  -> firmware + motor + head are fine; only media
                                   detection is blocking normal jobs.
  * GAPDETECT printing/feeding  -> unit is in TSPL label mode. Either load label
                                   stock, or switch it to receipt mode.
  * nothing prints at all, yet  -> the print engine is not being driven; the
    status bytes changed            fault is hardware, not command dialect.""")


if __name__ == "__main__":
    sys.exit(main())
