#!/usr/bin/env python3
"""
Live status watcher with timestamps. Maps status bits to physical causes.

    sg lp -c 'python3 tools/watch.py'

Every 0.4s it reads all four DLE EOT queries. Prints a line when a byte
changes, plus a heartbeat every 5s so you can tell it is still alive.

While it runs:
  1. OPEN the cover, wait, CLOSE it            -> which bit = cover open
  2. Press FEED                                -> which bit = feed key
  3. Lift the paper roll out, put it back      -> which bit = paper end
"""

import os
import select
import sys
import time

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))
DEV = "/dev/usb/lp0"
DLE = b"\x10"
NAMES = {1: "printer", 2: "offline", 3: "error", 4: "paper"}


def read1(fd, window=0.5):
    r, _, _ = select.select([fd], [], [], window)
    if not r:
        return None
    b = os.read(fd, 1)
    return b[0] if b else None


def flush(fd):
    while True:
        r, _, _ = select.select([fd], [], [], 0)
        if not r:
            return
        if not os.read(fd, 64):
            return


def query(fd, n):
    flush(fd)
    os.write(fd, DLE + b"\x04" + bytes([n]))
    return read1(fd)


def main():
    fd = os.open(DEV, os.O_RDWR)
    prev = {}
    print(f"# watching {DEV}  {time.strftime('%H:%M:%S')}", flush=True)
    print("# bit2^ = went 0->1, bit2v = went 1->0", flush=True)
    last_beat = time.time()
    try:
        while True:
            for n in (1, 2, 3, 4):
                v = query(fd, n)
                if prev.get(n, "unset") != v:
                    ts = time.strftime("%H:%M:%S")
                    if v is None:
                        print(f"{ts}  {NAMES[n]:8s} --        <no response>", flush=True)
                    else:
                        old = prev.get(n)
                        d = ""
                        if isinstance(old, int):
                            f = old ^ v
                            d = "  <<< " + " ".join(
                                f"bit{i}{'^' if v & (1 << i) else 'v'}"
                                for i in range(8) if f & (1 << i))
                        print(f"{ts}  {NAMES[n]:8s} 0b{v:08b} 0x{v:02x}{d}", flush=True)
                    prev[n] = v
            now = time.time()
            if now - last_beat > 5:
                last_beat = now
                cur = " ".join(f"{NAMES[n]}={('--' if prev.get(n) is None else format(prev.get(n), '02x'))}"
                               for n in (1, 2, 3, 4))
                print(f"{time.strftime('%H:%M:%S')}  . heartbeat {cur}", flush=True)
            time.sleep(0.4)
    except KeyboardInterrupt:
        print("# stopped", flush=True)
    finally:
        os.close(fd)


if __name__ == "__main__":
    sys.exit(main())
