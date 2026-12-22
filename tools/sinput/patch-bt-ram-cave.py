#!/usr/bin/env python3
"""Build a stock V3.52 image whose short-HID SInput cave lives INSIDE the
boot-RAM block (executed from RAM 0, no XIP stall).

Why: bisection (13.12) showed any cave appended at 0x1E72B60 (XIP from flash)
kills the pad when hooked on the short-report path 0x1E3FFEC — even a pure
passthrough cave (bt19). The USB-SInput cave (0x1E71A38..0x1E71C8D) works
because it is inside the boot-RAM copy 0x1E67430..0x1E72B21, which the
startup copies to RAM 0 and executes from there.

Cave site: 0x1E71DB8 — a 616-byte zero run in the stock code area between
the two USB-SInput patches (0x1E71A38..0x1E71C8D and 0x1E7205C..0x1E72090).
Listed as usable in docs/incident-20261210-bt-hook.md. The builder refuses
to run if the base image bytes in the cave range are not all zero.

Hook: 0x1E3FFEC (`call 0x1E032A0` of the short-report builder, buffer
0x12D28). Cave: warm-up gate (first 400 frames pass through untouched) then
a 65-byte SInput report (A1 01 + 63, plug 4, battery 80) — ASM from
tools/sinput/bt-gate-short.s with the counter in 0x1213E/0x1213F.

Usage:
  c2fw/fw-re/.jlpy/bin/python tools/sinput/patch-bt-ram-cave.py \
      [BASE.flash.bin] [OUT.flash.bin]
Defaults: btid-ds4 base -> stock-bt-ns-v2-bt20-ramcave.flash.bin
"""

from __future__ import annotations

import hashlib
import pathlib
import subprocess
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parents[2]
FW = REPO / "c2fw" / "fw-re"

BASE_DEFAULT = REPO / "c2fw" / "backups" / "stock-bt-ns-v2-sinput-btid-ds4.flash.bin"
OUT_DEFAULT = REPO / "c2fw" / "backups" / "stock-bt-ns-v2-bt20-ramcave.flash.bin"
APP_OUT_DEFAULT = REPO / "c2fw" / "backups" / "app-bt20-ramcave.bin"
ASM = REPO / "tools" / "sinput" / "bt-gate-short.s"

BASE_SHA = "b43a110950b68685523a1a9f4b070e54487ff7c28bf2072d190957b5c9b0dcdc"
APP_BASE = 0x1E00120
HOOK_ADDR = 0x1E3FFEC
HOOK_ORIG = bytes.fromhex("beea5819")
CAVE_ADDR = 0x1E71DB8
USB_PATCH1 = (0x1E71A38, 0x1E71C8D)   # USB SInput code (must not overlap)
USB_PATCH2 = (0x1E7205C, 0x1E72090)


def sha256(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def build_bins(tmp: pathlib.Path) -> tuple[bytes, bytes]:
    tc = FW / "jl-toolchain"
    clang = tc / "common" / "bin" / "clang"
    ld = tc / "pi32v2" / "bin" / "ld"
    objcopy = tc / "common" / "bin" / "objcopy"
    ld_script = tmp / "ram.ld"
    ld_script.write_text(
        f"SECTIONS {{\n"
        f"  . = {HOOK_ADDR:#x}; .bthook : {{ *(.bthook) }}\n"
        f"  . = {CAVE_ADDR:#x}; .btcave : {{ *(.btcave) }}\n"
        f"}}\n"
    )
    subprocess.run([str(clang), "--target=pi32v2", "-mcpu=r3", "-Oz", "-c",
                    str(ASM), "-o", str(tmp / "ram.o")], check=True)
    subprocess.run([str(ld), "-T", str(ld_script), str(tmp / "ram.o"),
                    "-o", str(tmp / "ram.elf")], check=True)
    out = []
    for sec in (".bthook", ".btcave"):
        subprocess.run([str(objcopy), "-O", "binary", "-j", sec,
                        str(tmp / "ram.elf"), str(tmp / f"{sec}.bin")], check=True)
        out.append((tmp / f"{sec}.bin").read_bytes())
    return out[0], out[1]


def main() -> None:
    args = sys.argv[1:]
    base = pathlib.Path(args[0]) if args else BASE_DEFAULT
    out = pathlib.Path(args[1]) if len(args) > 1 else OUT_DEFAULT
    if sha256(base) != BASE_SHA:
        sys.exit(f"base sha256 is {sha256(base)}, expected {BASE_SHA}")

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = pathlib.Path(tmpdir)
        hook, cave = build_bins(tmp)

        cave_off = CAVE_ADDR - APP_BASE
        if cave_off + len(cave) > USB_PATCH2[0] - APP_BASE:
            sys.exit("cave would run into the second USB patch")
        if CAVE_ADDR < USB_PATCH1[1]:
            sys.exit("cave overlaps the first USB patch")
        base_zero = (tmp / "base.bin")
        subprocess.run([sys.executable, str(FW / "flash.py"), str(base), str(tmp)],
                       check=True, stdout=subprocess.DEVNULL)
        base_app = (tmp / "app.bin").read_bytes()
        zone = base_app[cave_off:cave_off + len(cave)]
        if any(zone):
            sys.exit(f"cave area {CAVE_ADDR:#x}..{CAVE_ADDR + len(cave):#x} "
                     f"is not zero in the base: {zone[:16].hex()}")

        app = bytearray(base_app)
        if bytes(app[HOOK_ADDR - APP_BASE:HOOK_ADDR - APP_BASE + len(HOOK_ORIG)]) != HOOK_ORIG:
            sys.exit(f"{HOOK_ADDR:#x}: unexpected bytes")
        app[HOOK_ADDR - APP_BASE:HOOK_ADDR - APP_BASE + len(hook)] = hook
        app[cave_off:cave_off + len(cave)] = cave

        patched = tmp / "app-bt20.bin"
        patched.write_bytes(app)
        print(f"  hook  {HOOK_ADDR:#010x} {hook.hex()}")
        print(f"  cave  {CAVE_ADDR:#010x} {len(cave)} B (RAM-executed, zero-run verified)")
        print(f"  app.bin patched: {hashlib.sha256(app).hexdigest()}")

        py = str(FW / ".jlpy" / "bin" / "python")
        subprocess.run([py, str(FW / "mkufw.py"), "build", str(base),
                        str(patched), str(out)], check=True)
        subprocess.run([py, str(FW / "mkufw.py"), "verify", str(out),
                        str(patched)], check=True)
        app_out = pathlib.Path(args[2]) if len(args) > 2 else APP_OUT_DEFAULT
        app_out.write_bytes(app)

    print()
    print(f"image: {out}")
    subprocess.run(["sha256sum", str(out)], check=True)


if __name__ == "__main__":
    main()
