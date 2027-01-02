#!/usr/bin/env python3
"""Patch the Bluetooth identity of the Cyclone 2 stock V3.52 to SInput.

Data-only: the SDP records already have a HID descriptor slot, so the
158-byte SInput descriptor fits with HID Push/Pop padding and no SDP length
changes. The PnP record's VID/PID/bcdDevice are rewritten to 2E8A:10C6 /
0x0100.

Modes:
  --ds4  mode 5 (DS4/SInput over BT): 442/356-byte descriptor slots. This is
         what the BT SInput firmware uses (tools/build-sinput-bt.sh).
  (none) mode 4 (NS): 170-byte slot, 12 B of padding.

This does NOT change what the pad sends over Bluetooth: the stock BT path
still encodes its own per-mode reports (that is tools/sinput/patch-bt-state.py).
See docs/steam-input.md.

Base: an image that already has the USB SInput skeleton
(tools/build-sinput-skeleton.sh); checked structurally (SInput device and
report descriptors), not by whole-image sha256.

Usage:
  c2fw/fw-re/.jlpy/bin/python tools/sinput/patch-bt-identity.py [--ds4] [BASE.flash.bin] [OUT.flash.bin]

Defaults: c2fw/backups/stock-bt-ns-v2-sinput.flash.bin ->
          c2fw/backups/stock-bt-ns-v2-sinput-btid.flash.bin (or -btid-ds4)
"""

from __future__ import annotations

import hashlib
import pathlib
import struct
import shutil
import subprocess
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parents[2]
FW = REPO / "c2fw" / "fw-re"
BASE_DEFAULT = REPO / "c2fw" / "backups" / "stock-bt-ns-v2-sinput.flash.bin"
OUT_DEFAULT = REPO / "c2fw" / "backups" / "stock-bt-ns-v2-sinput-btid.flash.bin"
APP_OUT_DEFAULT = REPO / "c2fw" / "backups" / "app-bt-ns-v2-sinput-btid.bin"

APP_BASE = 0x1E00120

# The base must already carry the USB SInput skeleton
# (tools/build-sinput-skeleton.sh). The skeleton's code bytes change with
# sinput.c, so the guard is structural (SInput device descriptor + report
# descriptor), not a pinned whole-image sha256: the historical base
# 801a5925... was built before the IMU fields were added to sinput.c.
DEVICE_DESC_ADDR = 0x1E5AC8C
DEVICE_DESC_SINPUT = bytes.fromhex("12010002000000408a2ec610000101020001")

# SInput descriptor, copied from the USB patch already present in the base.
DESC_ADDR = 0x1E71A38
DESC_LEN = 158
DESC_HEAD = bytes.fromhex("05010905a10185010600ff0920")

# 0x1E3E3A8 switches on 0xA420: 2 = Xbox, 3 = GameSir, 4 = NS, 5 = DS4, 6 = HORI.
# NS has the only 170-byte HID descriptor slot (SInput 158 fits with padding).
PAD = bytes.fromhex("a4b4") * 6  # HID Push/Pop pairs: valid items, no reports

NAME = b"Cyclone 2 SInput"          # 16 bytes, the NS record's slot
DS4_NAME = b"Cyclone 2 SInput BT"   # 19 bytes, the DS4 record's slot
PNP_NAME = b"Cyclone 2 SInput PnP Server"  # 27 bytes
PROVIDER = b"GameSir "              # 8 bytes

# The identity patch targets the NS (mode 4) records by default: their
# 170-byte descriptor slot takes SInput (158 B) with 12 B of HID padding.
# Mode 5 (DS4) is also supported: 356/442-byte slots, 19-byte ServiceName.
EDITS: dict[str, list[tuple[int, object, object]]] = {
    "ns": [
        # NS full SDP record (0x1E62229): ServiceName and HID descriptor.
        (0x1E6228D, b"Wireless Gamepad", NAME),
        (0x1E622DB, None, None),
        # NS short SDP record (0x1E62DA5), the UUID 0x0100 answer.
        (0x1E62E09, b"Wireless Gamepad", NAME),
        (0x1E62E57, None, None),
        # PnP record (0x1E61756): VID/PID/bcdDevice are big-endian in SDP.
        (0x1E617D0, bytes.fromhex("057e"), bytes.fromhex("2e8a")),
        (0x1E617D6, bytes.fromhex("2009"), bytes.fromhex("10c6")),
        (0x1E617DC, bytes.fromhex("0001"), bytes.fromhex("0100")),
        # PnP ServiceName (27 B; the 0x25 0x1b header sits at 0x1E6179D).
        (0x1E6179F, b"Wireless Gamepad PnP Server", PNP_NAME),
        # Provider name, full and short NS records.
        (0x1E622AE, b"Nintendo", PROVIDER),
        (0x1E62E2A, b"Nintendo", PROVIDER),
    ],
    "ds4": [
        # DS4 full record, short record and the extra 356-byte copy.
        (0x1E639F6, b"Wireless Controller", DS4_NAME),
        (0x1E63A6E, None, None),
        (0x1E63FA3, b"Wireless Controller", DS4_NAME),
        (0x1E6401B, None, None),
        (0x1E6373A, b"Wireless Controller", DS4_NAME),
        (0x1E637AF, None, None),
        # PnP record 0x1E61000 (VID/PID/bcdDevice, big-endian).
        (0x1E6103F, bytes.fromhex("054c"), bytes.fromhex("2e8a")),
        (0x1E61045, bytes.fromhex("05c4"), bytes.fromhex("10c6")),
        (0x1E6104B, bytes.fromhex("0100"), bytes.fromhex("0100")),
    ],
}


FORCE = {
    4: [(0x1E3B47E, bytes.fromhex("dce90c10"), bytes.fromhex("41240000")),
        (0x1E3B48E, bytes.fromhex("4021"), bytes.fromhex("4024"))],
    5: [(0x1E3B47E, bytes.fromhex("dce90c10"), bytes.fromhex("41250000")),
        (0x1E3B48E, bytes.fromhex("4021"), bytes.fromhex("4025"))],
}


def patch_app(app: bytearray, mode: str, force: bool = False) -> None:
    def off(addr: int) -> int:
        return addr - APP_BASE

    desc = bytes(app[off(DESC_ADDR) : off(DESC_ADDR) + DESC_LEN])
    if desc[: len(DESC_HEAD)] != DESC_HEAD:
        sys.exit(f"no SInput descriptor at {DESC_ADDR:#x}: {desc[:12].hex()} "
                 "(build the USB SInput skeleton first)")
    dev = bytes(app[off(DEVICE_DESC_ADDR) : off(DEVICE_DESC_ADDR) + len(DEVICE_DESC_SINPUT)])
    if dev != DEVICE_DESC_SINPUT:
        sys.exit(f"{DEVICE_DESC_ADDR:#x}: device descriptor is {dev.hex()}, expected the SInput 2e8a:10c6 one "
                 "(build the USB SInput skeleton first)")

    edits = []
    if force:
        edits.extend((addr, orig, new) for addr, orig, new in FORCE[4 if mode == "ns" else 5])
    for addr, orig, new in EDITS[mode]:
        if orig is None:
            # The slot length is encoded in the SDP record; read it back and
            # fill the whole slot so no length field changes.
            slot = 170 if mode == "ns" else struct.unpack("<H", bytes(app[off(addr) - 3 : off(addr) - 1]))[0]
            if mode == "ds4":
                slot = int.from_bytes(bytes(app[off(addr) - 2 : off(addr)]), "big") & 0xFFFF
            orig = bytes(app[off(addr) : off(addr) + slot])
            pad = (b"\xa4\xb4" * ((slot - len(desc)) // 2))
            new = desc + pad
            if len(new) != slot:
                sys.exit(f"{addr:#x}: slot {slot} does not fit the descriptor")
        if new is None:
            sys.exit("internal: empty replacement")
        edits.append((addr, orig, new))

    for addr, orig, new in edits:
        got = bytes(app[off(addr) : off(addr) + len(orig)])
        if got != orig:
            sys.exit(f"{addr:#x}: expected {orig.hex()}, got {got.hex()}")
        if len(new) != len(orig):
            sys.exit(f"{addr:#x}: length {len(new)} != {len(orig)}")
        app[off(addr) : off(addr) + len(new)] = new
        print(f"  {addr:#010x} {len(new):3d} B  {orig[:16].hex()} -> {new[:16].hex()}")

    # Descriptor length prefixes must be unchanged.
    if mode == "ns":
        for de in (0x1E622D9, 0x1E62E55):
            if app[off(de) : off(de) + 2] != bytes.fromhex("25aa"):
                sys.exit(f"{de:#x}: descriptor length prefix changed")
    else:
        for desc_addr in (0x1E63A6E, 0x1E6401B, 0x1E637AF):
            if app[off(desc_addr) - 3] != 0x26:
                sys.exit(f"{desc_addr:#x}: HID descriptor is not a long string")
            if int.from_bytes(app[off(desc_addr) - 2 : off(desc_addr)], "big") != {
                0x1E63A6E: 442, 0x1E6401B: 442, 0x1E637AF: 356,
            }[desc_addr]:
                sys.exit(f"{desc_addr:#x}: descriptor length changed")


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    mode = "ds4" if "--ds4" in sys.argv else "ns"
    force = "--force-mode" in sys.argv
    base = pathlib.Path(args[0]) if args else BASE_DEFAULT
    suffix = ("btid" if mode == "ns" else "btid-ds4") + ("-forced" if force else "")
    default_out = BASE_DEFAULT.with_name(f"stock-bt-ns-v2-sinput-{suffix}.flash.bin")
    out = pathlib.Path(args[1]) if len(args) > 1 else default_out
    app_out = (APP_OUT_DEFAULT.with_name(f"app-bt-ns-v2-sinput-{suffix}.bin") if out == default_out
               else out.with_name(out.name.replace(".flash.bin", ".bin")))

    with tempfile.TemporaryDirectory() as tmp:
        work = pathlib.Path(tmp)
        subprocess.run([sys.executable, str(FW / "flash.py"), str(base), str(work)], check=True, stdout=subprocess.DEVNULL)
        app = bytearray((work / "app.bin").read_bytes())
        patch_app(app, mode, force)
        (work / "app-btid.bin").write_bytes(app)
        print(f"  app.bin patched: {hashlib.sha256(app).hexdigest()}")

        py = str(FW / ".jlpy" / "bin" / "python")
        subprocess.run([py, str(FW / "mkufw.py"), "build", str(base), str(work / "app-btid.bin"), str(out)], check=True)
        subprocess.run([py, str(FW / "mkufw.py"), "verify", str(out), str(work / "app-btid.bin")], check=True)
        shutil.copyfile(work / "app-btid.bin", app_out)

    print()
    print(f"image: {out}")
    print(f"app:   {app_out}")
    subprocess.run(["sha256sum", str(out), str(app_out)], check=True)
    print()
    print("flash (pad on cable in XInput):")
    print(f"  pkexec c2fw/fw-re/jlflash.sh write {out}")


if __name__ == "__main__":
    main()
