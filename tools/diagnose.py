#!/usr/bin/env python3
"""
One-shot diagnostic for the Xprinter XP-Q361U.

Needs raw device access, so run it with sudo:

    sudo python3 diagnose.py

It does three things:
  1. reads DLE EOT status bytes (paper, cover, offline, error)
  2. feeds ~40mm and prints one line directly to /dev/usb/lp0  (bypasses CUPS)
  3. re-reads status afterwards

The direct write in step 2 is the important one: if this prints but jobs through
the CUPS queue do not, the problem is the spooler, not the printer.
"""

import sys
import time

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))
from escpos import Printer  # noqa: E402


def show(label, p):
    st = p.describe()
    print(f"\n--- {label} ---")
    for k, v in st.items():
        raw = v["raw"]
        if raw is None:
            print(f"  {k:14s} <no response>")
            continue
        print(f"  {k:14s} {v['bitmap']}  0x{raw:02x}  {', '.join(v['flags'])}")


def main():
    p = Printer()
    show("status BEFORE", p)

    print("\n--- direct write test (~40mm feed + one line) ---")
    p.init()
    p.align("center").line("DIRECT WRITE OK")
    p.align("left").line("bypassing CUPS via /dev/usb/lp0")
    p.feed(6)
    print("  bytes sent. Watch the printer now.")

    time.sleep(1.0)
    show("status AFTER", p)

    print("""
Reading the result:
  * 'DIRECT WRITE OK' printed  -> printer is fine; CUPS queue was the problem.
  * nothing moves at all       -> no paper / cover open / DC adapter unplugged.
  * 'paper end' or 'offline'   -> load a roll and close the cover.
  * 'cutter error'             -> cutter jammed; clear it or the cut command
                                  will be ignored.
""")


if __name__ == "__main__":
    main()
