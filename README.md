# Xprinter XP-Q361U on Linux

Userspace driver and field notes for the **Xprinter XP-Q361U** — a 2-in-1 80 mm
thermal printer that does both label stock and continuous receipt paper — over
plain USB on Linux, with no vendor driver, no CUPS filter, and no dependencies
outside the Python standard library.

If you got here because your XP-Q361U "prints nothing", "feeds metres of blank
paper", or "prints but a metre late", jump to [The three traps](#the-three-traps).
Each one cost hours and none are documented anywhere official.

```python
from tspl import Receipt

r = Receipt(width_mm=72)
r.center("COFFEE BAR", font="3")
r.cols("Espresso", "2.50")
r.qr("https://example.com/receipt/42")
r.send()
```

```console
$ sg lp -c 'python3 tspl.py receipt'
sent receipt: 707 bytes, page height 415 dots (52 mm)
```

## Contents

- [Status](#status)
- [Hardware](#hardware)
- [Quick start](#quick-start)
- [The three traps](#the-three-traps)
- [Library](#library)
- [CLI](#cli)
- [Printing through CUPS](#printing-through-cups)
- [Permissions](#permissions)
- [Diagnostic tools](#diagnostic-tools)
- [Troubleshooting](#troubleshooting)
- [Protocol notes](#protocol-notes)
- [FAQ](FAQ.md)
- [License](#license)

## Status

What is verified working on real hardware:

| Capability | State | Notes |
|---|---|---|
| Text, fonts, sizing | works | TSPL built-in fonts `1`–`5` |
| Right-aligned columns | works | `cols()` |
| Barcodes | works | Code128 etc. via `BARCODE` |
| QR codes | works | via `QRCODE` |
| Raster logos / images | works | packed 1-bit `BITMAP` |
| Continuous receipt paper | works | `GAP 0 mm,0 mm` |
| Label stock with gaps | works | needs a correct `GAP` |
| Escaping the blank-feed trap | works | explicit `mm` units — see below |
| ESC/POS (receipt mode) | **not on this unit** | firmware stays in TSPL |
| Status readback | **unreliable** | see trap 3 |
| Auto-cutter | absent | spec: "tearing off" |

## Hardware

| | |
|---|---|
| Model | Xprinter XP-Q361U |
| USB ID | `1fc9:2016` (NXP), manufacturer `Printer`, product `Printer-80` |
| Device node | `/dev/usb/lp0`, kernel driver `usblp`, USB class 07/01/02 |
| Print method | direct thermal, 203 dpi — **8 dots per mm** |
| Print width | 76 mm max on 80 mm media |
| Media width | 20–80 mm, adjustable guides |
| Media | thermal label stock *or* continuous receipt paper |
| Paper exit | tearing off — **no auto-cutter** |
| Power | **DC 24 V / 2.5 A** barrel jack (USB cannot drive the motor) |
| Emulation | **TSPL** (label mode) / **ESC/POS** (receipt mode) |
| Roll | 80 mm OD max, 25–38 mm core |

Identify it:

```console
$ lsusb -d 1fc9:2016
Bus 001 Device 007: ID 1fc9:2016 NXP Semiconductors Printer-80

$ ls -l /dev/usb/lp0
crw-rw---- 1 root lp 180, 0 ... /dev/usb/lp0
```

## Quick start

```bash
git clone https://github.com/Pxys-io/xprinter-xp-q361u.git
cd xprinter-xp-q361u
```

No install step, no dependencies. Either join the `lp` group (see
[Permissions](#permissions)), or use `sg` to borrow it per command:

```bash
# print a sample receipt
sg lp -c 'python3 tspl.py receipt'

# print a pharmacy receipt with a generated logo
sg lp -c 'python3 tspl.py pharmacy'

# is the print head alive? solid black band
sg lp -c 'python3 tspl.py burn'
```

## The three traps

### Trap 1 — `SIZE` numbers are millimetres, not dots

TSPL's `SIZE` command is documented as taking **dots**. This firmware scales
bare integers as **millimetres**:

```
SIZE 575,500          -> 575 mm x 500 mm page   = metres of blank paper per job
SIZE 71.9 mm,52 mm    -> correct 72 x 52 mm page
```

The symptom is brutal to diagnose because **the content is correct**. It
renders in the top-left corner of an enormous page, so you get a perfectly
legible receipt preceded by a metre of blank paper. It looks like a
calibration or feed problem. It is a units problem.

Always write units explicitly:

```
SIZE 71.9 mm,52.0 mm
GAP 0 mm,0 mm
```

Both `Label.header()` and `Receipt.render()` in `tspl.py` do this. Don't undo it.

### Trap 2 — this unit is a label printer that will not switch to ESC/POS

The spec sheet lists two emulations: TSPL for labels, ESC/POS for receipts.
Loading continuous receipt paper does **not** make it accept ESC/POS. Status
queries (`DLE EOT`) are answered, which fools you into thinking receipt mode is
live, but print jobs are silently dropped.

The tell: a TSPL-only command like `GAPDETECT` makes paper move, while an
ESC/POS `ESC @` + feed does nothing.

**Consequence:** receipts are printed as TSPL pages with `GAP 0 mm,0 mm`. One
page = one receipt, and the paper advance equals the content height. That works
perfectly well; it just is not ESC/POS.

### Trap 3 — the status bytes lie

In label mode the ESC/POS status channel keeps reporting a plausible but
**completely false** picture:

```
printer       0b00010110 0x16   offline, cover open, paper end
offline_cause 0b00010010 0x12
error         0b00010010 0x12
paper         0b00010010 0x12
```

...on a printer that is feeding paper and printing black. Do not build
monitoring on `DLE EOT` for this unit, and do not trust it while debugging. The
trustworthy signals are:

- a **solid black burn test** (proves the head and the latch)
- whether **FEED moves paper** (proves the motor and power)
- whether the **parallel port status** asserts paper-out (`LPGETSTATUS`)

## Library

```python
import sys
sys.path.insert(0, "path/to/repo")
from tspl import Receipt, Label
```

### `Receipt` — continuous paper

Cursor-based, one page per receipt, feed equals content height.

```python
r = Receipt(width_mm=72, density=10, speed=3)

r.center("COFFEE BAR", font="3")     # font "3" = 16x24 dots
r.center("123 Main Street")
r.rule("=")                          # full-width separator
r.cols("Espresso", "2.50")           # left + flush-right
r.three_col("A", "B", "C")           # left / centre / right
r.rule("-")
r.cols("TOTAL", "8.85")
r.pad()                              # blank line
r.qr("https://example.com/r/42", cell=5)
r.barcode("0020446A82AD", height=70)
r.bar(w=576, h=6)                    # solid black band
r.send()                             # or r.to_file("receipt.bin")
```

| Method | Purpose |
|---|---|
| `left/center/right(s, font, xmul, ymul)` | text at a known position |
| `cols(l, r)` | left text + right-aligned price |
| `three_col(a, b, c)` | left / centre / right |
| `rule(ch="-")` | separator line, auto-width |
| `pad(n=1)` | vertical whitespace |
| `qr(data, cell=5)` | centred QR, ECC M |
| `barcode(data, height, kind)` | `"128"`, `"39"`, `"EAN13"`, … |
| `bar(w, h)` | solid black rectangle (burn tests) |
| `logo(data, w_bytes, h)` | centred generated bitmap |
| `bitmap(x, y, data, w_bytes, h)` | raw packed 1-bit bitmap |
| `render() / send() / to_file()` | emit |

### `Label` — label stock with gaps

```python
from tspl import Label, pharmacy_logo

L = Label(width_mm=72, height_mm=45, gap_mm=2)
L.text(24, 24, "XP-Q361U", size=3)
L.barcode(24, 130, "0020446A82AD")
L.send()
```

### `pharmacy_logo()`

Generates a cross-in-ring bitmap in pure Python — no Pillow:

```python
from tspl import Receipt, pharmacy_logo
r = Receipt()
r.logo(*pharmacy_logo(112))     # 112 dots = 14 mm tall
r.center("MEDPLUS PHARMACY", font="3")
```

## CLI

```bash
sg lp -c 'python3 tspl.py <command>'
```

| Command | Result |
|---|---|
| `receipt` | sample itemised receipt + QR |
| `pharmacy` | pharmacy receipt with logo, Rx lines, counselling footer |
| `text "hello"` | one-line print |
| `burn` | solid black band — head/latch health check |
| `cont` | continuous-mode burn test (no gap hunting) |
| `test` | label-mode test label |
| `seq` | three jobs, checks feed sync |
| `fixed` | three jobs with pinned `SIZE` |
| `calibrate` | `GAPDETECT` — only with real label stock |
| `raw "SIZE 72 mm,40 mm\r\nCLS\r\nPRINT 1,1\r\n"` | raw TSPL |

## Printing through CUPS

A raw queue passes TSPL bytes through untouched, and lets you print without the
`lp` group — `cupsd` is in `lp` and opens the device for you.

```bash
lpadmin -p Xprinter-Q361U -E \
  -v "usb://Xprinter/XP-Q361U?serial=0020446A82AD" \
  -m raw -o printer-is-shared=false

lpoptions -d Xprinter-Q361U

# send generated bytes
lp -d Xprinter-Q361U -o raw receipt.bin
```

Or straight from Python:

```python
Receipt(dev="@cups:Xprinter-Q361U").center("hi").send()
```

The queue is bound to the **serial**, so moving the cable to another USB port
does not break it.

> CUPS warns that raw queues are deprecated. Still fine on CUPS 2.x.

## Permissions

`/dev/usb/lp0` is `root:lp` mode `0660`. Two options:

```bash
# persistent: join lp, then log out/in
sudo usermod -aG lp "$USER"

# per-command, no re-login needed
sg lp -c 'python3 tspl.py receipt'
```

Direct device access is only needed for the CLI and status queries. The CUPS
queue path never needs it.

## Diagnostic tools

Run from the repo root. All take the raw device, so use `sg lp` or `sudo`.

| Tool | Answers |
|---|---|
| `tools/probe.py` | reverse-channel framing: 1 byte or 2? does it answer invalid queries? what is `LPGETSTATUS`? how fast are writes? |
| `tools/watch.py` | live bit-by-bit status with timestamps — map bits to physical causes empirically |
| `tools/mode.py` | does it honour ESC/POS or TSPL? which commands provoke a reaction? |
| `tools/diagnose.py` | status before/after a direct write, bypassing CUPS |
| `tools/recover.py` | try every error-clear path (`ESC @`, `DLE ENQ`, `GS r`, power-cycle equivalents) |

```bash
sg lp -c 'python3 tools/probe.py'
sg lp -c 'python3 tools/watch.py'
```

`watch.py` is the useful one when a status bit is unclear: it prints a line only
when a byte changes, tagging which bit flipped (`bit2^` = 0→1). Open the lid,
press FEED, move the paper, and read off the truth for *your* unit instead of
trusting a generic table.

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| Metres of blank paper, then correct print | `SIZE` in bare numbers | add `mm` units everywhere |
| Prints nothing, paper feeds | ESC/POS job sent to a TSPL unit | use `tspl.py`, not `escpos.py` |
| Prints once, then never again | stale jobs in a CUPS queue | `cancel -a`, re-plug USB |
| Status says paper end / cover open but it prints | trap 3 | ignore `DLE EOT` |
| `Device or resource busy` on open | another process holds the device | `fuser -v /dev/usb/lp0`, kill it |
| Nothing at all, FEED also dead | no 24 V supply | check the barrel jack |
| FEED works, nothing burns | head not latched, or ribbon unseated | press the head latch until it clicks |
| Blank output, everything else healthy | paper loaded upside down | scratch test: coated side faces the head |
| `GAPDETECT` feeds forever | continuous media with no gaps | use `GAP 0 mm,0 mm`, or load label stock |
| Device vanished from `/dev/usb/` | USB dropped | re-plug; the CUPS queue survives via serial |

## Protocol notes

TSPL commands this repo uses:

```
SIZE <w> mm,<h> mm        page size          (units are NOT optional here)
GAP <gap> mm,<offset> mm  0,0 = continuous media
DIRECTION 1               print orientation
REFERENCE 0,0             origin
CLS                       clear page buffer
SPEED n / DENSITY n       2-3 / 8-15
TEXT x,y,"font",rot,xmul,ymul,"string"
BAR x,y,width,height      solid black rectangle
BOX x,y,x2,y2,thickness   outline
BARCODE x,y,"128",h,human,rot,narrow,wide,"data"
QRCODE x,y,ecc,cell,mode,rot,"data"
BITMAP x,y,width_bytes,height,mode,<binary rows>
PRINT copies,sets
GAPDETECT                 calibrate gap sensor (label stock only)
FORMFEED
SELFTEST
```

Font metrics at 203 dpi (width × height in dots):

| Font | Size | Columns across 72 mm |
|---|---|---|
| `"1"` | 8 × 12 | 72 |
| `"2"` | 12 × 20 | 48 |
| `"3"` | 16 × 24 | 36 |
| `"4"` | 24 × 32 | 24 |
| `"5"` | 32 × 48 | 18 |

ESC/POS (`escpos.py`) is retained for other printer models but **does not drive
this one**. See trap 2.

## License

MIT — see [LICENSE](LICENSE).

Not affiliated with Xprinter. Everything here was determined empirically against
one physical unit; behaviour may differ across firmware revisions.
