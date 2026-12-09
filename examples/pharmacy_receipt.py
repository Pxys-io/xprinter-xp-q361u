#!/usr/bin/env python3
"""
Custom pharmacy receipt — shows the library rather than the built-in sample.

    python3 examples/pharmacy_receipt.py                  # -> /dev/usb/lp0
    python3 examples/pharmacy_receipt.py --cups           # -> CUPS default queue
    python3 examples/pharmacy_receipt.py --dry out.bin    # write bytes, print nothing
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tspl import Receipt, pharmacy_logo  # noqa: E402

# name, dosage/pack, price
ITEMS = [
    ("Amoxicillin", "500mg x21", "12.40"),
    ("Ibuprofen", "400mg x30", "6.80"),
    ("Omeprazole", "20mg x14", "9.15"),
]

NAME_LINES = [
    "MEDPLUS PHARMACY",
    "Est. 1998",
    "12 Rue de la Sante, Tunis",
    "Tel 71 234 567",
]


def build(dev):
    r = Receipt(width_mm=72, dev=dev, density=11)

    r.logo(*pharmacy_logo(112))
    for i, line in enumerate(NAME_LINES):
        r.center(line, font="3" if i == 0 else "1")

    r.rule("=")
    r.left("Rx #4821-09        2026-12-10")
    r.rule("-")

    total = 0.0
    for name, pack, price in ITEMS:
        r.left(f"{name} {pack}")
        r.right(price)          # wrap the name rather than collide
        total += float(price)

    r.rule("-")
    r.cols("TOTAL", f"{total:.2f}")
    r.pad()
    r.left("Take as directed. Finish the")
    r.left("full course even if you feel")
    r.left("better. Keep out of reach of")
    r.left("children.")
    r.pad()
    r.center("Thank you, get well soon", font="1")
    r.pad()
    r.qr("https://example.com/rx/4821-09", cell=5)
    return r


def main(argv):
    dev = "/dev/usb/lp0"
    if "--cups" in argv:
        dev = "@cups:Xprinter-Q361U"
    if "--dry" in argv:
        out = argv[argv.index("--dry") + 1]
        build(dev).to_file(out)
        print(f"wrote {out}")
        return 0
    n, h = build(dev).send()
    print(f"sent {n} bytes, page {h} dots ({h / 8:.0f} mm)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
