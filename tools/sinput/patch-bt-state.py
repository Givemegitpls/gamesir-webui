#!/usr/bin/env python3
"""Build bt33: SInput BT state converter (C) + features reply (asm).

Base: an image with the USB SInput skeleton, the DS4-mode SInput BT identity
(patch-bt-identity.py --ds4) and the bonding fix (patch-bt-bonding.py).
The base is checked structurally (bonding bytes at 0x1E416DE + SInput
descriptor), not by whole-image sha256. The output is byte-identical to the
flashed stock-btid-ds4-bond3-state-imu.flash.bin (sha eda4a4ec...).

Layout:
  .bthook  0x1E48C26  call bt_state
  .bthook2 0x1E404C2  goto feat (report-id 3 branch)
  .btfeat  0x1E43F3A  features reply (overwrites unused DS4-BT encoder)
  .btstate 0x1E72B22  C state converter (above boot-RAM copy ..0x1E72B20)
  .btimu   0x1E71DF0  sticks/triggers + IMU block (timestamp/accel/gyro)
  .btfeat2 0x1E71EB0  callable features reply (periodic unasked reply)
both in the stock zero gap after the USB SInput converter (0x1E71DEB..
0x1E72020 is zero in stock, no pointers into it; below 0x1E71DB2..0x1E71DEB
stock data lives)
  .conv    0x1E71AE8  USB SInput state converter, rebuilt from sinput.c
Also nops 0x1E481B0 (the only call of the overwritten DS4-BT encoder).
"""
from __future__ import annotations

import hashlib
import os
import pathlib
import subprocess
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parents[2]
FW = REPO / "c2fw" / "fw-re"
TC = FW / "jl-toolchain"
APP_BASE = 0x1E00120

# The base is checked structurally, not by whole-image sha256: the USB SInput
# skeleton it was built on is regenerated from sinput.c, so its bytes (and the
# image sha) change whenever that file changes. What this patch needs is:
# the USB skeleton + SInput identity + the BT bonding fix. The historical base
# was 99027a0a...
BOND_ADDR = 0x1E416DE
BOND_BYTES = bytes.fromhex("d4e901c0")
DESC_ADDR = 0x1E71A38
DESC_HEAD = bytes.fromhex("05010905a10185010600ff0920")

HOOK1, HOOK1_ORIG = 0x1E48C26, bytes.fromhex("bdea3bd3")
HOOK2, HOOK2_ORIG = 0x1E404C2, bytes.fromhex("40f01c01")
GUARD, GUARD_ORIG = 0x1E481B0, bytes.fromhex("bfeac3de")
FEAT, FEAT_ORIG = 0x1E43F3A, bytes.fromhex("7704bfea")
STATE = 0x1E72B22
# Stock zero gap 0x1E71C8E..0x1E71DB2 after the USB SInput converter, and
# 0x1E71DEB..0x1E72020 (stock data sits at 0x1E71DB2..0x1E71DEB; the zero
# bytes have no pointers into them in the stock image).
CAVE, CAVE_END = 0x1E71DF0, 0x1E72020
FEAT2 = 0x1E71EB0
CONV = 0x1E71AE8


def sha(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> None:
    args = sys.argv[1:]
    base = pathlib.Path(args[0]) if args else REPO / "c2fw/backups/stock-btid-ds4-bond3.flash.bin"
    out = pathlib.Path(args[1]) if len(args) > 1 else REPO / "c2fw/backups/stock-btid-ds4-bond3-state.flash.bin"
    app_out = pathlib.Path(os.environ.get("BT_APP_OUT", str(out).replace(".flash.bin", ".bin")))

    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        ld_script = tmp / "bt.ld"
        ld_script.write_text(
            "SECTIONS {\n"
            f"  . = {HOOK1:#x}; .bthook : {{ *(.bthook) }}\n"
            f"  . = {HOOK2:#x}; .bthook2 : {{ *(.bthook2) }}\n"
            f"  . = {FEAT:#x}; .btfeat : {{ *(.btfeat) }}\n"
            f"  . = {STATE:#x}; .btstate : {{ *(.btstate) }}\n"
            f"  . = {CAVE:#x}; .btimu : {{ *(.btimu) }}\n"
            f"  . = {FEAT2:#x}; .btfeat2 : {{ *(.btfeat2) }}\n"
            "}\n"
        )
        subprocess.run([str(TC / "common/bin/clang"), "--target=pi32v2", "-mcpu=r3", "-Oz",
                        "-ffreestanding", "-fno-builtin", "-fno-stack-protector",
                        "-ffunction-sections", "-c", str(REPO / "tools/sinput/sinput.c"),
                        "-o", str(tmp / "usb.o")], check=True)
        subprocess.run([str(TC / "common/bin/clang"), "--target=pi32v2", "-mcpu=r3", "-Oz",
                        "-ffreestanding", "-fno-builtin", "-fno-stack-protector",
                        "-ffunction-sections", "-c", str(REPO / "tools/sinput/sinput_bt.c"),
                        "-o", str(tmp / "state.o")], check=True)
        subprocess.run([str(TC / "common/bin/clang"), "--target=pi32v2", "-mcpu=r3", "-Oz",
                        "-c", str(REPO / "tools/sinput/bt33-state.s"), "-o", str(tmp / "feat.o")],
                       check=True)
        elf = tmp / "bt.elf"
        subprocess.run([str(TC / "pi32v2/bin/ld"), "-T", str(ld_script),
                        str(tmp / "state.o"), str(tmp / "feat.o"), str(tmp / "usb.o"),
                        "-o", str(elf)], check=True)
        blobs = {}
        for sec in ("bthook", "bthook2", "btfeat", "btstate", "btimu", "btfeat2", "conv"):
            p = tmp / f"{sec}.bin"
            subprocess.run([str(TC / "common/bin/objcopy"), "-O", "binary", "-j", f".{sec}",
                            str(elf), str(p)], check=True)
            blobs[sec] = p.read_bytes()
        if len(blobs["bthook"]) != 4 or len(blobs["bthook2"]) != 4:
            sys.exit(f"hook sizes {len(blobs['bthook'])}, {len(blobs['bthook2'])}")

        subprocess.run([sys.executable, str(FW / "flash.py"), str(base), str(tmp)],
                       check=True, stdout=subprocess.DEVNULL)
        app = bytearray((tmp / "app.bin").read_bytes())

        def off(a: int) -> int:
            return a - APP_BASE

        if bytes(app[off(BOND_ADDR):off(BOND_ADDR) + len(BOND_BYTES)]) != BOND_BYTES:
            sys.exit(f"{BOND_ADDR:#x}: no Bluetooth bonding patch in the base "
                     "(run tools/sinput/patch-bt-bonding.py first)")
        if bytes(app[off(DESC_ADDR):off(DESC_ADDR) + len(DESC_HEAD)]) != DESC_HEAD:
            sys.exit(f"{DESC_ADDR:#x}: no SInput descriptor in the base "
                     "(build the USB SInput skeleton first)")

        for addr, orig, data, name in (
            (HOOK1, HOOK1_ORIG, blobs["bthook"], "hook1"),
            (HOOK2, HOOK2_ORIG, blobs["bthook2"], "hook2"),
            (GUARD, GUARD_ORIG, bytes(4), "guard"),
        ):
            if bytes(app[off(addr):off(addr) + len(orig)]) != orig:
                sys.exit(f"{addr:#x}: unexpected bytes for {name}")
            app[off(addr):off(addr) + len(data)] = data
        if bytes(app[off(FEAT):off(FEAT) + len(FEAT_ORIG)]) != FEAT_ORIG:
            sys.exit(f"{FEAT:#x}: unexpected bytes for feat")
        app[off(FEAT):off(FEAT) + len(blobs["btfeat"])] = blobs["btfeat"]
        if CONV + len(blobs["conv"]) > CAVE:
            sys.exit(f"USB converter {len(blobs['conv'])} B runs into the IMU cave at {CAVE:#x}")
        app[off(CONV):off(CONV) + len(blobs["conv"])] = blobs["conv"]
        if CAVE + len(blobs["btimu"]) > FEAT2 or FEAT2 + len(blobs["btfeat2"]) > CAVE_END:
            sys.exit(f"cave blobs run past {CAVE_END:#x}")
        app[off(CAVE):off(CAVE) + len(blobs["btimu"])] = blobs["btimu"]
        app[off(FEAT2):off(FEAT2) + len(blobs["btfeat2"])] = blobs["btfeat2"]
        need = off(STATE) + len(blobs["btstate"])
        if len(app) < need:
            app.extend(b"\xff" * (need - len(app)))
        app[off(STATE):off(STATE) + len(blobs["btstate"])] = blobs["btstate"]

        app_bin = tmp / "app-bt3.bin"
        app_bin.write_bytes(app)
        print(f"  hook1  {HOOK1:#010x} {blobs['bthook'].hex()}")
        print(f"  hook2  {HOOK2:#010x} {blobs['bthook2'].hex()}")
        print(f"  feat   {FEAT:#010x} {len(blobs['btfeat'])} B")
        print(f"  state  {STATE:#010x} {len(blobs['btstate'])} B (app {len(app)} B)")
        print(f"  imu    {CAVE:#010x} {len(blobs['btimu'])} B")
        print(f"  feat2  {FEAT2:#010x} {len(blobs['btfeat2'])} B")
        print(f"  conv   {CONV:#010x} {len(blobs['conv'])} B (ends {CONV + len(blobs['conv']):#x})")
        py = str(FW / ".jlpy/bin/python")
        subprocess.run([py, str(FW / "mkufw.py"), "build", str(base), str(app_bin),
                        str(out), "--resize"], check=True)
        subprocess.run([py, str(FW / "mkufw.py"), "verify", str(out), str(app_bin)], check=True)
        app_out.write_bytes(app)
    print(f"image: {out}\napp:   {app_out}\nSHA: {sha(out)}")
    print("NOT FLASHED")


if __name__ == "__main__":
    main()
