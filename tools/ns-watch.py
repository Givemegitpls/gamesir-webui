#!/usr/bin/env python3
"""Print gamepad button events with their Linux codes.

Used for the ABXY acceptance matrix in docs/stock-bt-abxy-patch.md: press one
button at a time (lower, right, upper, left) and compare the code with the
expected table. The kernel's Nintendo/DS4 names are shown next to the code so a
positional layout is easy to tell from a lettered one.

  tools/ns-watch.py [/dev/input/eventN] [seconds]

Without a path the first event device whose name contains "Pro Controller",
"Wireless Controller", "Xbox" or "Nintendo" is used; otherwise pass the node
from `ls /dev/input/by-id/`.
"""

from __future__ import annotations

import glob
import struct
import sys
import time

NAMES = {
    304: "BTN_SOUTH (Nintendo B / Cross / A)",
    305: "BTN_EAST (Nintendo A / Circle / B)",
    307: "BTN_NORTH (Nintendo X / Triangle / Y)",
    308: "BTN_WEST (Nintendo Y / Square / X)",
    310: "BTN_TL (L)",
    311: "BTN_TR (R)",
    312: "BTN_TL2 (ZL)",
    313: "BTN_TR2 (ZR)",
    314: "BTN_SELECT (Minus)",
    315: "BTN_START (Plus)",
    316: "BTN_MODE (Home)",
    317: "BTN_THUMBL",
    318: "BTN_THUMBR",
    704: "BTN_TRIGGER_HAPPY1 (Capture)",
}


def find_device() -> str:
    for path in sorted(glob.glob("/dev/input/event*")):
        try:
            name = open(f"/sys/class/input/{path.rsplit('/', 1)[1]}/device/name").read().strip()
        except OSError:
            continue
        if any(word in name for word in ("Pro Controller", "Wireless Controller", "Xbox", "Nintendo")):
            print(f"using {path} ({name})", flush=True)
            return path
    raise SystemExit("no gamepad event node found; pass one explicitly")


def main() -> None:
    path = sys.argv[1] if len(sys.argv) > 1 else find_device()
    secs = float(sys.argv[2]) if len(sys.argv) > 2 else 40.0
    fd = open(path, "rb")
    end = time.time() + secs
    start = time.time()
    print(f"listening {path} for {secs:.0f} s", flush=True)
    while time.time() < end:
        data = fd.read(24)
        if len(data) != 24:
            break
        _, _, kind, code, value = struct.unpack("<qqHHi", data)
        if kind == 1 and value == 1:
            print(f"{time.time() - start:6.2f}s code {code:3d} {NAMES.get(code, '?')}", flush=True)


if __name__ == "__main__":
    main()
