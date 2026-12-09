#!/usr/bin/env python3
"""
Minimal, dependency-free ESC/POS driver for the Xprinter XP-Q361U (80mm thermal).

Why hand-rolled: python-escpos isn't installed, and this keeps the whole
surface area visible. Everything is raw bytes to /dev/usb/lp0.

    from escpos import Printer
    p = Printer()
    p.init().align("center").bold().double().text("HELLO").bold().feed(3).cut()

CLI:
    python3 escpos.py status          # query printer status bytes
    python3 escpos.py demo            # small test receipt
    python3 escpos.py text "hi there" # print a line
"""

import os
import sys
import time

DEFAULT_DEV = "/dev/usb/lp0"
ENC = "cp437"  # XP-Q361U default code page. Use "gb18030" for Chinese.

# --- control constants -------------------------------------------------------
ESC = b"\x1b"
GS = b"\x1d"
DLE = b"\x10"
FS = b"\x1c"


class _CupsSink:
    """Buffers ESC/POS bytes and submits them as a raw job to a CUPS queue.

    Lets you drive the printer without membership in the 'lp' group, since
    cupsd (a member of 'lp') writes to /dev/usb/lp0 on your behalf.
    """

    def __init__(self, queue):
        import tempfile
        self.queue = queue
        self._tmp = tempfile.NamedTemporaryFile(prefix="escpos-", suffix=".bin", delete=False)
        self._path = self._tmp.name

    def write(self, data):
        self._tmp.write(data)

    def read(self, n=1):
        return b""

    def close(self):
        import subprocess
        self._tmp.close()
        subprocess.run(["lp", "-d", self.queue, "-o", "raw", self._path], check=True)
        os.unlink(self._path)


class Printer:
    def __init__(self, dev=DEFAULT_DEV, timeout=0.0):
        self.dev = dev
        self.timeout = timeout
        self._f = None

    # -- lifecycle ------------------------------------------------------------
    def open(self):
        if self._f is None:
            # "@file:path" renders bytes to a file instead of the device, so the
            # same code can feed a CUPS raw queue:  lp -d <queue> -o raw out.bin
            if self.dev.startswith("@file:"):
                self._f = open(self.dev[6:], "wb", buffering=0)
            elif self.dev.startswith("@cups:"):
                self._f = _CupsSink(self.dev[6:])
            else:
                self._f = open(self.dev, "r+b", buffering=0)
        return self

    def close(self):
        if self._f:
            self._f.close()
            self._f = None
        return self

    def __enter__(self):
        return self.open()

    def __exit__(self, *a):
        self.close()

    # -- raw io ---------------------------------------------------------------
    def write(self, data: bytes):
        self.open()
        for i in range(0, len(data), 4096):  # chunk: some USB stacks choke on big writes
            self._f.write(data[i:i + 4096])
        return self

    def read(self, n=1):
        self.open()
        try:
            return self._f.read(n)
        except (OSError, ValueError):
            return b""  # file sink is write-only

    # -- init / formatting ----------------------------------------------------
    def init(self):
        return self.write(ESC + b"@")

    def codepage(self, n=0):
        """n: 0=CP437, 2=CP850, 3=CP860, 16=WPC1252, 255=CP437... vendor-specific."""
        return self.write(ESC + b"t" + bytes([n]))

    def align(self, mode="left"):
        code = {"left": 0, "center": 1, "right": 2}[mode]
        return self.write(ESC + b"a" + bytes([code]))

    def bold(self, on=True):
        return self.write(ESC + b"E" + bytes([1 if on else 0]))

    def underline(self, on=True):
        return self.write(ESC + b"-" + bytes([1 if on else 0]))

    def invert(self, on=True):
        return self.write(GS + b"B" + bytes([1 if on else 0]))

    def double(self, on=True):
        """Double width + height."""
        return self.write(GS + b"!" + bytes([0x11 if on else 0x00]))

    def size(self, w=1, h=1):
        """w,h in 1..8"""
        w = max(1, min(8, w)) - 1
        h = max(1, min(8, h)) - 1
        return self.write(GS + b"!" + bytes([(w << 4) | h]))

    def font(self, b=True):
        return self.write(ESC + b"M" + bytes([0 if b else 1]))

    def rotate(self, on=True):
        return self.write(ESC + b"V" + bytes([1 if on else 0]))

    # -- content --------------------------------------------------------------
    def text(self, s, enc=ENC):
        if isinstance(s, str):
            s = s.encode(enc, "replace")
        return self.write(s)

    def line(self, s="", enc=ENC):
        return self.text(s, enc).text("\n", enc)

    def feed(self, n=1):
        return self.write(ESC + b"d" + bytes([max(0, min(255, n))]))

    def lf(self, n=1):
        return self.write(b"\n" * n)

    def hr(self, ch="-", width=48):
        return self.line(ch * width)

    def cols(self, *cells, width=48, pad=" "):
        """Print left/center/right columns across receipt width."""
        cells = [str(c) for c in cells]
        if len(cells) == 2:
            left, right = cells
            gap = max(1, width - len(left) - len(right))
            return self.line(left + pad * gap + right)
        if len(cells) == 3:
            left, mid, right = cells
            gap = max(1, width - len(left) - len(mid) - len(right))
            return self.line(left + pad * (gap // 2) + mid + pad * (gap - gap // 2) + right)
        return self.line(pad.join(cells))

    def barcode(self, data, kind="CODE128"):
        """kind: UPC-A, UPC-E, EAN13, EAN8, CODE39, ITF, CODABAR, CODE93, CODE128"""
        codes = {"UPC-A": 65, "UPC-E": 66, "EAN13": 67, "EAN8": 68,
                 "CODE39": 69, "ITF": 70, "CODABAR": 71, "CODE93": 72, "CODE128": 73}
        self.write(GS + b"h" + bytes([80]))       # height
        self.write(GS + b"w" + bytes([3]))        # module width
        self.write(GS + b"H" + bytes([0]))        # below text
        self.write(FS * 1 + b"k" + bytes([codes[kind]]) + data.encode() + b"\x00")
        return self

    def qr(self, data, size=6, ec="M"):
        """Native QR via GS ( k. size 1..16, ec = L/M/Q/H."""
        ecs = {"L": 48, "M": 49, "Q": 50, "H": 51}
        d = data.encode() if isinstance(data, str) else data
        self.write(GS + b"(k" + bytes([4, 0, 49, 65, 50, 0]))          # model 2
        self.write(GS + b"(k" + bytes([3, 0, 49, 67, size]))          # module size
        self.write(GS + b"(k" + bytes([3, 0, 49, 69, ecs[ec]]))       # ecc
        n = len(d) + 3
        self.write(GS + b"(k" + bytes([n & 0xFF, n >> 8, 49, 80, 48]) + d)
        self.write(GS + b"(k" + bytes([3, 0, 49, 81, 48]))            # print
        return self

    def image(self, path_or_bytes, width=576, dither=True):
        """1-bit raster print (GS v 0). Grayscale images are dithered."""
        data = path_or_bytes
        if isinstance(path_or_bytes, str):
            with open(path_or_bytes, "rb") as fh:
                data = fh.read()
        try:
            from PIL import Image  # optional
        except ImportError:
            raise SystemExit("Pillow not installed: pacman -S python-pillow  (or 'pip install pillow')")
        import io
        img = Image.open(io.BytesIO(data)).convert("L")
        if img.width > width:
            img = img.resize((width, int(img.height * width / img.width)))
        if dither:
            img = img.convert("1")
        else:
            img = img.point(lambda x: 255 if x > 128 else 0).convert("1")
        w = img.width
        h = img.height
        wb = (w + 7) // 8
        px = img.load()
        raster = bytearray()
        for y in range(h):
            for xb in range(wb):
                byte = 0
                for bit in range(8):
                    x = xb * 8 + bit
                    if x < w and px[x, y] == 0:  # black
                        byte |= 0x80 >> bit
                raster.append(byte)
        self.write(GS + b"v0" + bytes([0]) + bytes([wb & 0xFF, wb >> 8, h & 0xFF, h >> 8]))
        return self.write(bytes(raster))

    # -- paper ----------------------------------------------------------------
    def cut(self, partial=True):
        """GS V 66 n: feed then cut."""
        return self.write(GS + b"V" + bytes([66 if partial else 65, 0]))

    def kick(self, pin=0, on_ms=50, off_ms=50):
        """Pulse the cash drawer connector (RJ11)."""
        return self.write(ESC + b"p" + bytes([pin, on_ms // 2, off_ms // 2]))

    # -- status ---------------------------------------------------------------
    # DLE EOT bit assignments per the ESC/POS command reference. Bit 0 is fixed
    # at 0 on all four queries -- a decoder that names bit 0 is shifted by one
    # and every label after it is wrong. (It was; that is why this now prints
    # raw bits alongside names.)
    STATUS_BITS = {
        1: ("printer", {1: "offline", 2: "cover open", 3: "feed key pressed",
                        4: "paper end", 5: "error"}),
        2: ("offline_cause", {1: "cover open", 2: "feed key pressed",
                              3: "paper end", 5: "auto-recoverable error"}),
        3: ("error", {1: "autocutter error", 2: "unrecoverable error",
                      3: "auto-recoverable error"}),
        4: ("paper", {1: "paper near end", 3: "paper end"}),
    }

    def flush_input(self):
        """Discard stale bytes so a status reply can't be read off-by-one."""
        self.open()
        import select
        dropped = 0
        while True:
            r, _, _ = select.select([self._f], [], [], 0)
            if not r:
                break
            chunk = os.read(self._f.fileno(), 64) if hasattr(self._f, "fileno") else b""
            if not chunk:
                break
            dropped += len(chunk)
            if dropped > 1024:
                break
        return dropped

    def status(self, n=1, flush=True):
        """DLE EOT n -> 1 byte. n=1 printer, 2 offline cause, 3 error, 4 paper."""
        if flush:
            self.flush_input()
        self.write(DLE + b"\x04" + bytes([n]))
        import select
        r, _, _ = select.select([self._f], [], [], 1.0)
        if not r:
            return None
        b = os.read(self._f.fileno(), 1)
        return b[0] if b else None

    def describe(self):
        out = {}
        for n in (1, 2, 3, 4):
            label, names = self.STATUS_BITS[n]
            val = self.status(n, flush=True)
            if val is None:
                out[label] = {"raw": None, "flags": ["<no response>"], "bitmap": None}
                continue
            flags = [names[i] for i in sorted(names) if val & (1 << i)]
            unknown = [i for i in range(8) if val & (1 << i) and i not in names]
            if unknown:
                flags.append("unnamed bits " + ",".join(str(i) for i in unknown))
            out[label] = {
                "raw": val,
                "bitmap": f"0b{val:08b}",
                "flags": flags or ["clean"],
            }
        return out


# --- CLI ---------------------------------------------------------------------
def demo(path=DEFAULT_DEV):
    with Printer(path) as p:
        p.init()
        p.align("center").bold().size(2, 2).line("XPRINTER")
        p.size(1, 1).bold(False).line("XP-Q361U / 80mm")
        p.align("left").hr()
        p.cols("Item", "Total")
        p.hr()
        p.cols("Espresso", "2.50")
        p.cols("Croissant", "3.25")
        p.hr()
        p.bold().cols("TOTAL", "5.75").bold(False)
        p.feed(1).align("center").line("Hello from Linux")
        p.qr("https://example.com/xprinter", size=5)
        p.feed(3).cut()


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 0
    args = argv[1:]
    queue = os.environ.get("PRINTER_QUEUE", "Xprinter-Q361U")
    via_cups = False
    for flag in ("--cups", "--queue"):
        if flag in args:
            i = args.index(flag)
            if flag == "--queue" and i + 1 < len(args):
                queue = args.pop(i + 1)
                i = args.index(flag)
            args.pop(i)
            via_cups = True
    dev = f"@cups:{queue}" if via_cups else os.environ.get("PRINTER_DEV", DEFAULT_DEV)

    cmd, rest = args[0], args[1:]

    if cmd == "status":
        if dev.startswith("@cups:"):
            print("status needs the raw device; run: sudo usermod -aG lp $USER  (then re-login)")
            return 1
        with Printer(dev) as p:
            st = p.describe()
        import json
        print(json.dumps(st, indent=2))
    elif cmd == "demo":
        demo(dev)
        print("sent demo receipt")
    elif cmd == "text":
        with Printer(dev) as p:
            p.init()
            payload = " ".join(rest) if rest else sys.stdin.read()
            for ln in payload.splitlines() or [""]:
                p.line(ln)
            p.feed(3).cut()
        print("printed")
    else:
        print(f"unknown command: {cmd}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
