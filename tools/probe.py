#!/usr/bin/env python3
"""
Probe the raw USB printer channel to answer two questions:

  1. Is the reverse channel framing one byte per query, or more?
  2. Is the status coming from live printer firmware at all?

Run:  sg lp -c 'python3 tools/probe.py'
"""

import fcntl
import os
import select
import struct
import sys
import time

DEV = "/dev/usb/lp0"
DLE = b"\x10"

# usblp ioctls (from linux/usblp.h)
LPGETSTATUS = 0x060B
LPGETIRQ = 0x060A


def read_avail(fd, window=0.6, cap=64):
    """Collect everything the printer sends within `window` seconds."""
    out = b""
    deadline = time.time() + window
    while time.time() < deadline and len(out) < cap:
        r, _, _ = select.select([fd], [], [], max(0, deadline - time.time()))
        if not r:
            break
        chunk = os.read(fd, cap - len(out))
        if not chunk:
            break
        out += chunk
    return out


def flush(fd):
    n = 0
    while True:
        r, _, _ = select.select([fd], [], [], 0)
        if not r:
            break
        c = os.read(fd, 64)
        if not c:
            break
        n += len(c)
    return n


def main():
    fd = os.open(DEV, os.O_RDWR)
    print(f"opened {DEV}")

    # --- 1. usblp's own idea of the port status -----------------------------
    try:
        st = fcntl.ioctl(fd, LPGETSTATUS, struct.pack("i", 0))
        val = struct.unpack("i", st)[0]
        print(f"\nLPGETSTATUS = 0x{val:04x}")
        names = {0x01: "LP_PBUSY", 0x02: "LP_PACK", 0x04: "LP_POUTPA",
                 0x08: "LP_PERRORP", 0x10: "LP_PRESELECT", 0x20: "LP_PSELECT",
                 0x40: "LP_PFEED", 0x80: "LP_PSTROBE"}
        on = [n for b, n in names.items() if val & b]
        print("  set:", ", ".join(on) or "(none)")
    except OSError as e:
        print(f"\nLPGETSTATUS failed: {e}")

    # --- 2. one query, read everything --------------------------------------
    print("\nper-query full response (0.6s read window):")
    for n in (1, 2, 3, 4):
        flush(fd)
        os.write(fd, DLE + b"\x04" + bytes([n]))
        data = read_avail(fd, 0.6)
        print(f"  DLE EOT {n}: {len(data)} byte(s)  {data.hex(' ') or '(nothing)'}")

    # --- 3. all four back-to-back, then drain -------------------------------
    flush(fd)
    for n in (1, 2, 3, 4):
        os.write(fd, DLE + b"\x04" + bytes([n]))
    data = read_avail(fd, 1.0, cap=64)
    print(f"\n4 queries pipelined -> {len(data)} byte(s): {data.hex(' ') or '(nothing)'}")

    # --- 4. does a nonsense query differ from a valid one? ------------------
    flush(fd)
    os.write(fd, DLE + b"\x04\x09")  # invalid n
    data = read_avail(fd, 0.6)
    print(f"invalid query n=9   -> {len(data)} byte(s): {data.hex(' ') or '(nothing)'}")

    # --- 5. real print data, then status, several times ---------------------
    print("\nsending a real print job, sampling status between repeats:")
    for i in range(3):
        os.write(fd, b"\x1b@PROBE LINE %d\n\n" % i)
        time.sleep(0.4)
        flush(fd)
        os.write(fd, DLE + b"\x04\x01")
        data = read_avail(fd, 0.6)
        print(f"  after write {i}: printer status = {data.hex(' ') or '(nothing)'}")

    # --- 6. is the buffer actually draining? -------------------------------
    try:
        blob = b"\x1b@" + b"X" * 4096
        t0 = time.time()
        os.write(fd, blob)
        dt = time.time() - t0
        print(f"\nwrote 4098 bytes in {dt*1000:.1f} ms ({len(blob)/(dt or 1e-9)/1024:.0f} KB/s)")
    except OSError as e:
        print(f"\nwrite failed: {e}")

    os.close(fd)


if __name__ == "__main__":
    sys.exit(main())
