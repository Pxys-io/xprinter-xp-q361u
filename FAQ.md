# FAQ

Real questions, answered from the hardware. If an answer says "on this unit",
it means behaviour verified on one physical XP-Q361U and may differ across
firmware revisions.

---

## Getting started

### Do I need a driver?

No. The unit is a USB Printer Class device (`07/01/02`), so the kernel's `usblp`
module gives you `/dev/usb/lp0` and everything after that is raw bytes. CUPS
works too, but only as a pass-through — see [Printing through CUPS](../README.md#printing-through-cups).

### It's plugged in. How do I know Linux sees it?

```console
$ lsusb -d 1fc9:2016
Bus 001 Device 007: ID 1fc9:2016 NXP Semiconductors Printer-80
$ ls -l /dev/usb/lp0
crw-rw---- 1 root lp 180, 0 ... /dev/usb/lp0
```

If `lsusb` shows nothing, it is not a Linux problem — check the cable and the
**24 V barrel jack**. This printer cannot run off USB power.

### Nothing prints at all. Where do I start?

In this order, because each step eliminates a whole layer:

1. **Does FEED move paper?** If no → power or mechanism. If yes → motor, power and
   MCU are fine.
2. **Does `tspl.py burn` produce a black band?** If no → head latch or head
   ribbon (see below). If yes → the print engine works and the problem is data.
3. **Are you sending ESC/POS?** If so, stop. This unit wants TSPL. See
   [Does ESC/POS work?](#does-escpos-work)

---

## The blank-paper problem

### It prints correctly but after a metre of blank paper. Why?

Your `SIZE` is in bare numbers, and this firmware reads those as **millimetres**.

```
SIZE 575,500        <- 575 mm x 500 mm page
SIZE 71.9 mm,52 mm  <- correct
```

The content lands correctly in the top-left of a giant page, so the print looks
fine — it just arrives late. Add `mm` to every `SIZE` and `GAP`. Both `Label`
and `Receipt` already do this in `tspl.py`.

### `GAPDETECT` feeds forever and never stops. Why?

`GAPDETECT` hunts for a gap between labels. If you have **continuous receipt
paper** there is no gap, so it feeds until it gives up. Only run it with real
label stock. For continuous media use `GAP 0 mm,0 mm`, which switches off gap
hunting entirely.

### My receipt has huge blank space at the bottom.

The page height is `self.y + 12` dots where `self.y` is the last text baseline.
If you `pad()` a lot, or set `fixed_height` higher than the content, you get
trailing blank. Drop the padding or the `fixed_height` override.

---

## Mode and dialect

### Does ESC/POS work?

**Not on this unit.** The spec sheet promises TSPL in label mode and ESC/POS in
receipt mode, but loading continuous paper does not make it accept ESC/POS.
Receipt jobs are accepted, silently dropped, and nothing prints.

The tell: TSPL `GAPDETECT` moves paper, while an ESC/POS `ESC @` + feed does
nothing at all.

`escpos.py` in this repo is kept for other printer models. For the XP-Q361U use
`tspl.py` and render receipts as TSPL pages.

### Can I force it into ESC/POS mode?

Not from Linux in a way this repo supports. On these 2-in-1 units the mode is
normally a DIP switch or a setting written by the vendor's Windows utility. If
you find a documented method, a PR would be welcome.

### It answers `DLE EOT` — doesn't that prove ESC/POS mode?

No. It answers status queries in label mode too, which is exactly what makes
this so confusing. The status bytes are also **wrong** (see next question).

---

## Status readback

### Status says `paper end` and `cover open`, but it's printing fine.

Known and expected. In label mode the ESC/POS status channel reports a stale,
fictional picture. Do not trust `DLE EOT` on this unit, and do not build
monitoring on it.

Trustworthy signals instead:

- **black burn test** → head and latch are good
- **FEED physically moves paper** → motor and power are good
- **`LPGETSTATUS` ioctl** → the driver's own paper-out line

### So I can't detect paper out programmatically at all?

Not reliably through ESC/POS. If you need it, test `LPGETSTATUS` (`0x060b`) and
treat `LP_POUTPA` as a hint — but verify it against your own unit, since ours
asserted paper-out while printing happily.

---

## Paper and labels

### Can I use both receipt paper and label stock?

Yes, with different settings:

| Media | Setting |
|---|---|
| Continuous receipt paper | `GAP 0 mm,0 mm` |
| Label stock with gaps | `GAP 2 mm,0 mm` (your actual gap) |

### How wide can the paper be?

20–80 mm, adjustable guides. Printable width is 76 mm max, so 72 mm is a safe
choice on 80 mm stock. On 58 mm stock use `width_mm=48`.

### How do I know which side of the thermal paper goes up?

**Scratch it with a fingernail.** The side that darkens is the coated side and
must face the print head. Loaded upside down you get perfectly blank output
while everything else looks healthy.

### The cutter doesn't work.

Correct — this model has **no auto-cutter**. The spec says "tearing off". A
`GS V` cut command is harmless but does nothing.

### How do I print a logo?

Generate a packed 1-bit bitmap and hand it to `BITMAP`. No Pillow required —
`pharmacy_logo()` in `tspl.py` draws a cross-in-ring in pure Python:

```python
r = Receipt()
r.logo(*pharmacy_logo(112))       # 112 dots = 14 mm
```

For arbitrary images install Pillow, convert to 1-bit, and pack rows MSB-first.

---

## Permissions and paths

### `Permission denied` opening `/dev/usb/lp0`

The node is `root:lp` mode `0660`. Either join the group permanently:

```bash
sudo usermod -aG lp "$USER"     # then log out and back in
```

or borrow it per command, which works immediately without a re-login:

```bash
sg lp -c 'python3 tspl.py receipt'
```

### `Device or resource busy`

Something else has the device open — often a leftover script, or `cupsd`
mid-job.

```bash
fuser -v /dev/usb/lp0
```

Kill the holder, or wait for the job to finish.

### I moved the cable and now nothing prints.

The device re-enumerates on a new port (`1-2` → `1-3`), but the **CUPS queue is
bound to the serial number**, so it keeps working. Direct `/dev/usb/lp0` access
also keeps working since the node name is stable. If the node disappeared
entirely, re-plug.

### Can I print without root or the `lp` group?

Yes — create the raw CUPS queue. `cupsd` is in `lp` and opens the device for
you:

```python
Receipt(dev="@cups:Xprinter-Q361U").center("hi").send()
```

---

## Usage

### Can I call this from a web app or POS system?

Yes. `tspl.py` is a single stdlib-only module. Generate the bytes, write them to
`/dev/usb/lp0`, or `lp -d <queue> -o raw file.bin`. There is no daemon and no
state.

Be aware there is no concurrency control — two processes writing at once will
interleave bytes and produce garbage. Put a lock or a queue in front of it if
you have multiple writers.

### Do I need CUPS at all?

No. It is optional convenience. Everything works by writing to the device node.

### Is there a pip package?

No — copy `tspl.py` into your project. It has no dependencies.

### How do I print several copies?

`r.send(copies=3)` maps to TSPL `PRINT 3,1`.

### Text runs off the right edge. Why?

You are over 48 columns in font `"2"`. Either shorten the text or drop to
font `"1"` (72 columns). `cols()` does not wrap — it right-aligns and will
collide if the left string is too long.

---

## Garbage collection

### "Raw queues are deprecated in CUPS" — should I care?

Not on CUPS 2.x. If a future CUPS removes them, write to `/dev/usb/lp0`
directly, which is the primary path anyway.

### Why does `tspl.py` say `DOTS_PER_MM = DPI / 25.4`?

203 dpi ÷ 25.4 = 7.99 dots per mm, effectively 8. Rounding to exactly 8 keeps
72 mm = 576 dots and 48 columns of font `"2"` cleanly aligned.
