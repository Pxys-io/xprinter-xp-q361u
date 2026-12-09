#!/usr/bin/env python3
"""
TSPL driver for the XP-Q361U in LABEL mode.

This unit is a 2-in-1: TSPL in label mode, ESC/POS in receipt mode. It is
answering TSPL (GAPDETECT feeds paper), so this is the dialect that matters --
the ESC/POS DLE EOT bytes we were reading earlier were from the wrong mode and
can be ignored.

203 dpi => 8 dots per mm.

    from tspl import Label
    L = Label(width_mm=72, height_mm=45)
    L.text(24, 24, "Hello", size=3)
    L.barcode(24, 120, "0020446A82AD")
    L.send()

CLI:
    sg lp -c 'python3 tspl.py calibrate'        # learn gap position (feeds ~2 labels)
    sg lp -c 'python3 tspl.py test'             # print a test label
    sg lp -c 'python3 tspl.py text "hi there"'  # one line
    sg lp -c 'python3 tspl.py raw "SIZE 576,360\\r\\nCLS\\r\\nPRINT 1,1\\r\\n"'
"""

import os
import sys
import time

DEV = "/dev/usb/lp0"
DPI = 203
DOTS_PER_MM = DPI / 25.4           # 7.99 ~ 8


def mm(v):
    return int(round(v * DOTS_PER_MM))


class Label:
    def __init__(self, width_mm=72, height_mm=45, gap_mm=2.0, dev=DEV):
        self.width = mm(width_mm)
        self.height = mm(height_mm)
        self.gap = mm(gap_mm)
        self.dev = dev
        self._body = b""

    # -- framing -------------------------------------------------------------
    def header(self):
        # Explicit mm everywhere: this firmware scales bare SIZE values as
        # millimetres, which silently turns a 45mm label into a 575mm page.
        w = self.width / DOTS_PER_MM
        h = self.height / DOTS_PER_MM
        gp = self.gap / DOTS_PER_MM
        return (
            f"SIZE {w:.1f} mm,{h:.1f} mm\r\n"
            f"GAP {gp:.1f} mm,0 mm\r\n"
            "DIRECTION 1\r\n"
            "REFERENCE 0,0\r\n"
            "CLS\r\n"
        ).encode()

    def raw(self, s):
        self._body += s.encode() if isinstance(s, str) else s
        return self

    # -- content -------------------------------------------------------------
    def text(self, x, y, s, size=2, font="3", rot=0):
        """x,y in dots. size scales both axes."""
        self._body += f'TEXT {x},{y},"{font}",{rot},{size},{size},"{s}"\r\n'.encode()
        return self

    def bar(self, x, y, w, h):
        self._body += f"BAR {x},{y},{w},{h}\r\n".encode()
        return self

    def barcode(self, x, y, data, kind="128", height=90, human=1, narrow=2):
        self._body += f'BARCODE {x},{y},"{kind}",{height},{human},0,{narrow},{narrow},"{data}"\r\n'.encode()
        return self

    def qrcode(self, x, y, data, cell=4, ecc="M"):
        self._body += f'QRCODE {x},{y},{ecc},{cell},A,0,"{data}"\r\n'.encode()
        return self

    def box(self, x, y, x2, y2, thickness=2):
        self._body += f"BOX {x},{y},{x2},{y2},{thickness}\r\n".encode()
        return self

    # -- output --------------------------------------------------------------
    def job(self, copies=1):
        return self.header() + self._body + f"PRINT {copies},1\r\n".encode()

    def send(self, copies=1, dev=None):
        path = dev or self.dev
        data = self.job(copies)
        if path.startswith("@cups:"):
            import subprocess
            import tempfile
            with tempfile.NamedTemporaryFile(prefix="tspl-", suffix=".bin", delete=False) as fh:
                fh.write(data)
                tmp = fh.name
            subprocess.run(["lp", "-d", path[6:], "-o", "raw", tmp], check=True)
            os.unlink(tmp)
            return len(data)
        fd = open(path, "wb", buffering=0)
        try:
            for i in range(0, len(data), 4096):
                fd.write(data[i:i + 4096])
            time.sleep(0.2)
        finally:
            fd.close()
        return len(data)

    def to_file(self, path, copies=1):
        with open(path, "wb") as fh:
            fh.write(self.job(copies))
        return path


def calibrate(dev=DEV):
    """GAPDETECT: the printer feeds a couple of labels to learn the gap."""
    fd = open(dev, "wb", buffering=0)
    try:
        fd.write(b"SIZE 72.0 mm,45.0 mm\r\nGAP 2.0 mm,0 mm\r\nGAPDETECT\r\n")
        time.sleep(3.0)
    finally:
        fd.close()
    print("calibration sent - the printer should have fed 1-2 labels.")


def test_label(dev=DEV, width=72, height=45):
    L = Label(width, height, dev=dev)
    L.box(8, 8, L.width - 8, L.height - 8)
    L.text(24, 24, "XP-Q361U", size=3)
    L.text(24, 68, "TSPL label mode", size=2)
    L.barcode(24, 130, "0020446A82AD", height=70)
    L.text(24, 230, "if you can read this", size=1)
    L.text(24, 250, "the printer works", size=1)
    n = L.send()
    print(f"sent test label ({n} bytes, {width}x{height}mm)")


def burn_test(dev=DEV, width=72):
    """Solid black block: the heaviest burn the head can produce.

    If this comes out blank, the print head is not being driven at all -- which
    is a head-latch / head-cable problem, not a data or density problem.
    """
    L = Label(width, 24, dev=dev)
    L.bar(0, 0, L.width, 160)                 # solid black 20mm band
    L.text(8, 170, "BURN TEST", size=2)
    n = L.send()
    print(f"sent burn test ({n} bytes): expect a solid black band")


def continuous_burn(dev=DEV, width=72):
    """Burn test in CONTINUOUS mode (GAP 0,0), max density.

    Removes gap-hunting from the equation. If the printer cannot find a gap it
    will feed forever, which looks like "a ton of paper". With GAP 0,0 it just
    prints at the requested length and stops. Max density means a working head
    must produce a solid black band.
    """
    data = (
        f"SIZE {width:.1f} mm,25 mm\r\n"
        "GAP 0 mm,0 mm\r\n"
        "DIRECTION 1\r\n"
        "SPEED 2\r\n"
        "DENSITY 12\r\n"
        "CLS\r\n"
        f"BAR 0,0,{mm(width)},96\r\n"
        'TEXT 8,110,"3",0,1,1,"CONTINUOUS OK"\r\n'
        "PRINT 1,1\r\n"
    ).encode()
    with open(dev, "wb", buffering=0) as fh:
        fh.write(data)
    print(f"sent continuous-mode burn test ({len(data)} bytes)")
    print("expect: 12mm solid black band + 'CONTINUOUS OK'")


def sequence(dev=DEV, width=72, height=45, count=3, pause=2.5):
    """Send `count` identical small jobs, pausing between each.

    If job 1 overfeeds but 2 and 3 land precisely, the excess was a backlog /
    resync artefact (e.g. leftover GAPDETECT still feeding). If every job
    overfeeds, the printer's stored label pitch is wrong.
    """
    for i in range(1, count + 1):
        L = Label(width, height, dev=dev)
        L.text(24, 24, f"JOB {i} of {count}", size=3)
        L.text(24, 80, "top-of-label marker", size=1)
        L.bar(24, 110, 60, 20)          # small black tick to gauge offset
        n = L.send()
        print(f"  job {i} sent ({n} bytes) - watch how far it feeds before printing")
        time.sleep(pause)


# --- TSPL receipt renderer ---------------------------------------------------
# TSPL is page-oriented: SIZE sets a page, PRINT emits one page and advances by
# that page's height. With GAP 0,0 on continuous receipt paper, one page = one
# receipt, so the paper feed is exactly the content height.
#
# Font dot widths at 203 dpi (TSPL built-in fonts):
FONTS = {"1": (8, 12), "2": (12, 20), "3": (16, 24), "4": (24, 32), "5": (32, 48)}


class Receipt:
    """Build a receipt page and print it on continuous media.

        r = Receipt(width_mm=72)
        r.center("COFFEE BAR", font="3")
        r.rule()
        r.cols("Espresso", "2.50")
        r.cols("TOTAL", "5.75")
        r.qr("https://example.com/r/42")
        r.send()
    """

    def __init__(self, width_mm=72, dev=DEV, font="2", density=10, speed=3, fixed_height=None):
        self.width = mm(width_mm)
        self.dev = dev
        self.font = font
        self.density = density
        self.speed = speed
        self.fixed_height = fixed_height      # dots; pins SIZE so the printer
        self.y = 6                            # never re-homes between jobs
        self._body = b""

    # -- primitives ----------------------------------------------------------
    def _esc(self, s):
        return str(s).replace('"', "'")

    def text(self, x, s, font=None, xmul=1, ymul=1):
        f = font or self.font
        self._body += (
            f'TEXT {int(x)},{int(self.y)},"{f}",0,{xmul},{ymul},"{self._esc(s)}"\r\n'
        ).encode()

    def _advance(self, font, ymul=1):
        h = FONTS.get(font or self.font, (12, 20))[1]
        self.y += h * ymul + 4

    # -- layout --------------------------------------------------------------
    def center(self, s, font=None, xmul=1, ymul=1):
        f = font or self.font
        cw = FONTS[f][0] * xmul
        self.text((self.width - len(s) * cw) // 2, s, font=f, xmul=xmul, ymul=ymul)
        self._advance(f, ymul)
        return self

    def left(self, s, font=None, xmul=1, ymul=1):
        self.text(8, s, font=font, xmul=xmul, ymul=ymul)
        self._advance(font, ymul)
        return self

    def right(self, s, font=None, xmul=1, ymul=1):
        f = font or self.font
        cw = FONTS[f][0] * xmul
        self.text(self.width - len(s) * cw - 8, s, font=f, xmul=xmul, ymul=ymul)
        self._advance(f, ymul)
        return self

    def pad(self, extra=1):
        self.y += 20 * extra
        return self

    def rule(self, ch="-"):
        n = max(1, self.width // FONTS[self.font][0] - 1)
        self.left(ch * n)
        return self

    def cols(self, left_s, right_s, font=None):
        """Left text at the margin, right text flush right, on one line."""
        f = font or self.font
        cw = FONTS[f][0]
        self.text(8, left_s, font=f)
        self.text(self.width - len(right_s) * cw - 8, right_s, font=f)
        self._advance(f)
        return self

    def three_col(self, a, b, c, font=None):
        f = font or self.font
        cw = FONTS[f][0]
        self.text(8, a, font=f)
        mid_x = self.width // 2 - len(b) * cw // 2
        self.text(mid_x, b, font=f)
        self.text(self.width - len(c) * cw - 8, c, font=f)
        self._advance(f)
        return self

    def qr(self, data, cell=5):
        size = cell * 21
        x = (self.width - size) // 2
        self._body += f'QRCODE {x},{int(self.y)},M,{cell},A,0,"{self._esc(data)}"\r\n'.encode()
        self.y += size + 8
        return self

    def barcode(self, data, height=70, kind="128"):
        self._body += (
            f'BARCODE 8,{int(self.y)},"{kind}",{height},1,0,2,2,"{self._esc(data)}"\r\n'
        ).encode()
        self.y += height + 24
        return self

    def bar(self, w=None, h=6):
        w = w or self.width
        self._body += f"BAR 0,{int(self.y)},{w},{h}\r\n".encode()
        self.y += h + 4
        return self

    def bitmap(self, x, y, data, w_bytes, h, mode=0):
        """Raw 1-bit bitmap via TSPL BITMAP. data = packed rows, MSB first."""
        self._body += f"BITMAP {int(x)},{int(y)},{w_bytes},{h},{mode},".encode()
        self._body += data + b"\r\n"
        return self

    def logo(self, data, w_bytes, h):
        """Centre a generated bitmap horizontally at the current cursor."""
        x = (self.width - w_bytes * 8) // 2
        self.bitmap(x, int(self.y), data, w_bytes, h)
        self.y += h + 6
        return self

    # -- output --------------------------------------------------------------
    def render(self, copies=1):
        height = self.fixed_height or (self.y + 12)
        # Explicit mm units on every dimension. Bare numbers are supposed to be
        # dots, but this firmware scales them as millimetres, which turns a
        # 52mm receipt into a 575mm x 500mm page and dumps metres of blank paper.
        w_mm = self.width / DOTS_PER_MM
        h_mm = height / DOTS_PER_MM
        head = (
            f"SIZE {w_mm:.1f} mm,{h_mm:.1f} mm\r\n"
            "GAP 0 mm,0 mm\r\n"
            "DIRECTION 1\r\n"
            "REFERENCE 0,0\r\n"
            f"SPEED {self.speed}\r\n"
            f"DENSITY {self.density}\r\n"
            "CLS\r\n"
        ).encode()
        return head + self._body + f"PRINT {copies},1\r\n".encode()

    def to_file(self, path, copies=1):
        with open(path, "wb") as fh:
            fh.write(self.render(copies))
        return path

    def send(self, copies=1):
        data = self.render(copies)
        if self.dev.startswith("@cups:"):
            import subprocess
            import tempfile
            with tempfile.NamedTemporaryFile(prefix="rcpt-", suffix=".bin", delete=False) as fh:
                fh.write(data)
                tmp = fh.name
            subprocess.run(["lp", "-d", self.dev[6:], "-o", "raw", tmp], check=True)
            os.unlink(tmp)
            return len(data), self.y + 12
        with open(self.dev, "wb", buffering=0) as fh:
            fh.write(data)
        return len(data), (self.fixed_height or (self.y + 12))


def sample_receipt(dev=DEV, width_mm=72):
    r = Receipt(width_mm=width_mm, dev=dev)
    r.center("COFFEE BAR", font="3")
    r.center("123 Main Street")
    r.center("Tel 555-0100")
    r.rule("=")
    r.cols("Espresso", "2.50")
    r.cols("Croissant", "3.25")
    r.cols("Flat white", "3.10")
    r.rule("-")
    r.cols("TOTAL", "8.85")
    r.pad()
    r.center("Thank you!")
    r.pad()
    r.qr("https://example.com/receipt/42", cell=5)
    n, h = r.send()
    print(f"sent receipt: {n} bytes, page height {h} dots ({h/DOTS_PER_MM:.0f} mm)")


def fixed_sequence(dev=DEV, width_mm=72, height=500, count=3, pause=3.0):
    """Send `count` receipts with an IDENTICAL SIZE.

    If the printer re-homes on every size change, job 1 pays the blank lead-in
    and jobs 2..n print immediately. That would prove the fix is to pin SIZE.
    """
    for i in range(1, count + 1):
        r = Receipt(width_mm, dev=dev, fixed_height=height)
        r.center(f"FIXED {i}/{count}", font="3")
        r.cols("pinned page size", f"{height} dots")
        r.rule()
        n, h = r.send()
        print(f"  job {i}: {n} bytes, SIZE pinned to {h} dots ({h/DOTS_PER_MM:.0f} mm)")
        time.sleep(pause)


def pharmacy_logo(size=120, ring=7, arm_long=0.36, arm_short=0.11):
    """Draw a pharmacy cross-in-a-ring logo as a packed 1-bit bitmap.

    Pure integer/float maths -- no Pillow needed, which keeps this dependency
    free like the rest of the driver.
    """
    w = (size + 7) // 8 * 8
    h = size
    cx = cy = size / 2 - 0.5
    r_out = size / 2 - 2
    r_in = r_out - ring
    lng = size * arm_long
    sht = size * arm_short
    rows = []
    for y in range(h):
        row = bytearray(w // 8)
        dy = y - cy
        for x in range(w):
            dx = x - cx
            d2 = dx * dx + dy * dy
            hit = r_in * r_in <= d2 <= r_out * r_out
            if not hit:
                hit = (abs(dx) <= sht and abs(dy) <= lng) or (abs(dy) <= sht and abs(dx) <= lng)
            if hit:
                row[x // 8] |= 0x80 >> (x & 7)
        rows.append(bytes(row))
    return b"".join(rows), w // 8, h


def sample_pharmacy(dev=DEV, width_mm=72):
    r = Receipt(width_mm=width_mm, dev=dev, density=11)
    r.logo(*pharmacy_logo(112))
    r.center("MEDPLUS PHARMACY", font="3")
    r.center("Est. 1998", font="1")
    r.center("12 Rue de la Sante, Tunis")
    r.center("Tel 71 234 567")
    r.rule("=")
    r.left("Rx #4821-09        2026-12-10")
    r.rule("-")
    r.cols("Amoxicillin 500mg x21", "12.40")
    r.cols("Ibuprofen 400mg x30", "6.80")
    r.cols("Omeprazole 20mg x14", "9.15")
    r.cols("Vitamin D3 1000IU x60", "8.50")
    r.rule("-")
    r.cols("TOTAL", "36.85")
    r.pad()
    r.left("Take as directed. Finish the")
    r.left("full course even if you feel")
    r.left("better. Keep out of reach of")
    r.left("children.")
    r.pad()
    r.center("Thank you, get well soon", font="1")
    r.pad()
    r.qr("https://example.com/rx/4821-09", cell=5)
    n, h = r.send()
    print(f"sent pharmacy receipt: {n} bytes, page {h} dots ({h/DOTS_PER_MM:.0f} mm)")


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 0
    cmd = argv[1]
    if cmd == "calibrate":
        calibrate()
    elif cmd == "burn":
        burn_test()
    elif cmd == "cont":
        continuous_burn()
    elif cmd == "seq":
        sequence()
    elif cmd == "receipt":
        sample_receipt()
    elif cmd == "fixed":
        fixed_sequence()
    elif cmd == "pharmacy":
        sample_pharmacy()
    elif cmd == "test":
        test_label()
    elif cmd == "text":
        payload = " ".join(argv[2:]) if len(argv) > 2 else sys.stdin.read()
        L = Label()
        L.text(24, 24, payload[:40], size=2)
        L.send()
        print("sent")
    elif cmd == "raw":
        data = argv[2].encode().decode("unicode_escape").encode("latin-1")
        with open(DEV, "wb", buffering=0) as fh:
            fh.write(data)
        print(f"sent {len(data)} raw bytes")
    else:
        print(f"unknown command: {cmd}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
