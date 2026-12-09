#!/usr/bin/env python3
"""
Attempt to clear a latched error state, then re-read status.

    sg lp -c 'python3 tools/recover.py'
"""
import os
import select
import sys
import time

DEV = "/dev/usb/lp0"
DLE = b"\x10"
ESC = b"\x1b"


def read_avail(fd, window=0.6, cap=32):
    out = b""
    deadline = time.time() + window
    while time.time() < deadline and len(out) < cap:
        r, _, _ = select.select([fd], [], [], max(0, deadline - time.time()))
        if not r:
            break
        c = os.read(fd, cap - len(out))
        if not c:
            break
        out += c
    return out


def flush(fd):
    while True:
        r, _, _ = select.select([fd], [], [], 0)
        if not r:
            return
        if not os.read(fd, 64):
            return


def status(fd):
    flush(fd)
    os.write(fd, DLE + b"\x04\x01")
    d = read_avail(fd, 0.6)
    return d.hex() or "none"


def main():
    fd = os.open(DEV, os.O_RDWR)

    attempts = [
        ("baseline",              b""),
        ("ESC @ (init)",          ESC + b"@"),
        ("DLE ENQ 1 (restore)",   DLE + b"\x05\x01"),
        ("ESC @ + DLE ENQ 1",     ESC + b"@" + DLE + b"\x05\x01"),
        ("GS r 1 (alt status)",   b"\x1d\x72\x01"),
        ("ESC = 1 then 0",        ESC + b"=" + b"\x01" + ESC + b"=" + b"\x00"),
        ("ESC @ + feed 50mm",     ESC + b"@" + ESC + b"d" + bytes([50])),
    ]

    for label, payload in attempts:
        if payload:
            os.write(fd, payload)
            time.sleep(0.5)
        print(f"  {label:22s} -> printer status = {status(fd)}")

    os.close(fd)
    print("\nEach line is byte 1 of DLE EOT. 0x16 = offline+cover open+paper end.")
    print("If every attempt returns 0x16, no software command will clear it.")


if __name__ == "__main__":
    sys.exit(main())
