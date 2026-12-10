#!/usr/bin/env python3
"""Guided axis measurement for the Cyclone 2.

Prompts one step at a time, counts down, captures, and prints min/max and
zero-plateau stats. Saves a CSV.

  SInput (2E8A:10C6, hidraw; no root if the udev rule is installed):
    tools/sinput/measure_axes.py

  XInput (stock Xbox mode, evdev):
    tools/sinput/measure_axes.py --xinput

The SInput path measures the **processed** report (the converter's output),
so a profile deadzone shows up as a zero plateau / early saturation. The raw
counts and the exact outer-deadzone boundary need the vendor 0x12 stream or
a raw-vs-processed comparison (XInput mode).
"""
import argparse
import glob
import os
import select
import struct
import sys
import time

AXES = ("LX", "LY", "RX", "RY")


def find_sinput():
    for h in glob.glob("/sys/class/hidraw/hidraw*"):
        try:
            u = open(h + "/device/uevent").read()
        except OSError:
            continue
        if "00002E8A:000010C6" in u.upper():
            return "/dev/" + os.path.basename(h)
    return None


def find_xinput_event():
    """event node of an Xbox/XInput pad (xpad)."""
    try:
        text = open("/proc/bus/input/devices").read()
    except OSError:
        return None
    for block in text.split("\n\n"):
        low = block.lower()
        if "xbox" not in low and "x-box" not in low:
            continue
        if "abs_x" not in low or "abs_rx" not in low:
            continue
        for line in block.splitlines():
            if line.startswith("H: Handlers="):
                for tok in line.split("=", 1)[1].split():
                    if tok.startswith("event"):
                        return "/dev/input/" + tok
    return None


def capture_sinput(node, seconds, stick):
    fd = os.open(node, os.O_RDONLY | os.O_NONBLOCK)
    t0 = time.time()
    end = t0 + seconds
    buf = b""
    samples = []
    while time.time() < end:
        r, _, _ = select.select([fd], [], [], 0.05)
        if r:
            try:
                d = os.read(fd, 8192)
            except BlockingIOError:
                d = b""
            buf += d
            while len(buf) >= 64:
                rep, buf = buf[:64], buf[64:]
                if rep[0] != 1:
                    continue
                vals = [struct.unpack_from("<h", rep, i)[0] for i in (7, 9, 11, 13)]
                samples.append((time.time() - t0, vals))
                print(f"\r{time.time()-t0:4.1f}s  " +
                      "  ".join(f"{n}={v:+6d}" for n, v in zip(AXES, vals)), end="", flush=True)
        else:
            time.sleep(0.01)
    os.close(fd)
    print()
    return samples


def capture_xinput(node, seconds, stick):
    fd = os.open(node, os.O_RDONLY | os.O_NONBLOCK)
    ev = struct.Struct("llHHi")
    # xpad: ABS_X 0, ABS_Y 1, ABS_RX 3, ABS_RY 4 (Linux input codes).
    codes = {0: 0, 1: 1, 3: 2, 4: 3}
    vals = [0, 0, 0, 0]
    t0 = time.time()
    end = t0 + seconds
    buf = b""
    samples = []
    while time.time() < end:
        r, _, _ = select.select([fd], [], [], 0.05)
        if r:
            try:
                d = os.read(fd, 4096)
            except BlockingIOError:
                d = b""
            buf += d
            while len(buf) >= ev.size:
                chunk, buf = buf[:ev.size], buf[ev.size:]
                _s, _us, typ, code, value = ev.unpack(chunk)
                if typ == 3 and code in codes:
                    vals[codes[code]] = value
                    samples.append((time.time() - t0, list(vals)))
                    print(f"\r{time.time()-t0:4.1f}s  " +
                          "  ".join(f"{n}={v:+6d}" for n, v in zip(AXES, vals)), end="", flush=True)
        else:
            time.sleep(0.01)
    os.close(fd)
    print()
    return samples


def stats(samples, idx):
    vals = [s[1][idx] for s in samples]
    if not vals:
        return "нет данных"
    zeros = sum(1 for v in vals if v == 0)
    return (f"min {min(vals):+6d}  max {max(vals):+6d}  "
            f"zero {zeros}/{len(vals)} ({100.0*zeros/len(vals):.0f}%)")


def phase(title, seconds, prompt, capture, stick):
    print(f"\n=== {title}")
    print(prompt)
    try:
        input("Enter, когда готов… ")
    except EOFError:
        print()
    for n in (3, 2, 1):
        print(f"  {n}…", end="", flush=True)
        time.sleep(1)
    print(" поехали")
    samples = capture(seconds, stick)
    idx = AXES.index(stick + "X")
    print(f"  {stick} X: {stats(samples, idx)}")
    print(f"  {stick} Y: {stats(samples, AXES.index(stick + 'Y'))}")
    return samples


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--xinput", action="store_true", help="measure the stock XInput evdev node")
    ap.add_argument("--stick", choices=("L", "R"), default="L")
    ap.add_argument("--out", default="/tmp/opencode/sinput/axes.csv")
    args = ap.parse_args()

    if args.xinput:
        node = find_xinput_event()
        capture = capture_xinput
    else:
        node = find_sinput()
        capture = capture_sinput
    if not node:
        sys.exit("device not found (SInput 2e8a:10c6 / XInput xpad)")

    print(f"device: {node}; stick: {args.stick}; raw-save: {args.out}")
    print("Скрипт ведёт по шагам: центр, влево, вправо, вверх, вниз, круг.")

    all_samples = []
    for name, sec, prompt in (
        ("центр", 3, "Не трогай стик."),
        ("влево", 5, "Медленно веди стик ВЛЕВО до упора."),
        ("центр", 2, "Отпусти стик (центр)."),
        ("вправо", 5, "Медленно веди стик ВПРАВО до упора."),
        ("центр", 2, "Отпусти стик (центр)."),
        ("вверх", 5, "Медленно веди стик ВВЕРХ до упора."),
        ("центр", 2, "Отпусти стик (центр)."),
        ("вниз", 5, "Медленно веди стик ВНИЗ до упора."),
        ("центр", 2, "Отпусти стик (центр)."),
        ("круг", 6, "Медленно опиши стиком полный круг 2–3 раза."),
    ):
        all_samples += phase(name, sec, prompt, capture, args.stick)

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as f:
        f.write("t,lx,ly,rx,ry\n")
        for t, vals in all_samples:
            f.write(f"{t:.3f}," + ",".join(map(str, vals)) + "\n")
    print(f"\nCSV: {args.out}")


if __name__ == "__main__":
    main()
