#!/usr/bin/env python3
"""Build a stock V3.52 image that sends SInput over Bluetooth (stage 1, bt3).

Hook: the queue handler every BT frame goes through (0x1E036A0) is redirected
to a cave appended after app.bin with mkufw --resize. The cave substitutes the
stock short HID report (2, 0x12D28, 9) with a 63-byte SInput payload built at
the stock long-frame buffer 0x12142 and queues it through the same handler.
The sender prepends HIDP a1 + report id 01 (confirmed with btmon).

Why appended code: V3.52 copies 0x1E67430..0x1E72B21 to RAM at boot. Code in
that range becomes RAM initialisation; 0x1E7266C bricked the pad on 2026-12-10
(docs/incident-20261210-bt-hook.md). Bytes appended after 0x1E72B21 are not
copied.

Stage 1 sends a neutral state (sticks centred, no buttons, battery 80 %) and
no features reply yet: it exists to verify the transport (report id 0x01,
64 bytes on air) before mapping real input.

Usage:
  c2fw/fw-re/.jlpy/bin/python tools/sinput/patch-bt-encoder.py [BASE.flash.bin] [OUT.flash.bin]

Defaults: c2fw/backups/stock-bt-ns-v2-sinput-btid-ds4.flash.bin ->
          c2fw/backups/stock-bt-ns-v2-sinput-btid-ds4-bt2.flash.bin
"""

from __future__ import annotations

import hashlib
import os
import pathlib
import struct
import subprocess
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parents[2]
FW = REPO / "c2fw" / "fw-re"
BASE_DEFAULT = REPO / "c2fw" / "backups" / "stock-bt-ns-v2-sinput-btid-ds4.flash.bin"
OUT_DEFAULT = REPO / "c2fw" / "backups" / "stock-bt-ns-v2-sinput-btid-ds4-bt3.flash.bin"
APP_OUT_DEFAULT = REPO / "c2fw" / "backups" / "app-bt-ns-v2-sinput-btid-ds4-bt3.bin"

BASE_SHA = "b43a110950b68685523a1a9f4b070e54487ff7c28bf2072d190957b5c9b0dcdc"
APP_BASE = 0x1E00120

HOOK_ADDR = int(os.environ.get("BT_HOOK", "0x1E036A0"), 16)
HOOK_ORIG = bytes.fromhex(os.environ.get("BT_HOOK_ORIG", "7804e29e"))
CAVE_ADDR = 0x1E72B60
BOOT_RAM_END = 0x1E67430 + 0xB6F0  # V3.52 startup copy ends at 0x1E72B20 (inclusive)


def sha256(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def build_bins(tmp: pathlib.Path, asm: pathlib.Path) -> tuple[bytes, bytes]:
    tc = FW / "jl-toolchain"
    clang = tc / "common" / "bin" / "clang"
    ld = tc / "pi32v2" / "bin" / "ld"
    objcopy = tc / "common" / "bin" / "objcopy"
    elf = tmp / "bt-send.elf"
    ld_script = tmp / "bt-send.ld"
    hook2_line = ""
    if os.environ.get("BT_HOOK2"):
        hook2_line = f"  . = {int(os.environ['BT_HOOK2'], 16):#x}; .bthook2 : {{ *(.bthook2) }}\n"
    ld_script.write_text(
        f"SECTIONS {{\n"
        f"  . = {HOOK_ADDR:#x}; .bthook : {{ *(.bthook) }}\n"
        f"{hook2_line}"
        f"  . = {CAVE_ADDR:#x}; .btcave : {{ *(.btcave) }}\n"
        f"}}\n"
    )
    subprocess.run([str(clang), "--target=pi32v2", "-mcpu=r3", "-Oz", "-c",
                    str(asm), "-o", str(tmp / "bt-send.o")],
                   check=True)
    subprocess.run([str(ld), "-T", str(ld_script), str(tmp / "bt-send.o"), "-o", str(elf)],
                   check=True)
    out = []
    secs = [".bthook", ".bthook2", ".btcave"] if os.environ.get("BT_HOOK2") else [".bthook", ".btcave"]
    for sec in secs:
        subprocess.run([str(objcopy), "-O", "binary", "-j", sec, str(elf), str(tmp / f"{sec}.bin")],
                       check=True)
        out.append((tmp / f"{sec}.bin").read_bytes())
    if os.environ.get("BT_HOOK2"):
        return out[0], out[1], out[2]
    return out[0], out[1]


def main() -> None:
    args = [a for a in sys.argv[1:]]
    asm = pathlib.Path(os.environ["BT_ASM"]) if os.environ.get("BT_ASM") else REPO / "tools" / "sinput" / "bt-send.s"
    base = pathlib.Path(args[0]) if args else BASE_DEFAULT
    out = pathlib.Path(args[1]) if len(args) > 1 else (
        pathlib.Path(os.environ["BT_OUT"]) if os.environ.get("BT_OUT") else OUT_DEFAULT)

    want = os.environ.get("BT_BASE_SHA", BASE_SHA)
    if sha256(base) != want:
        sys.exit(f"base sha256 is {sha256(base)}, expected {want}")
    if CAVE_ADDR <= BOOT_RAM_END:
        sys.exit("cave is inside the boot-RAM copy: the pad would not boot")

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = pathlib.Path(tmpdir)
        built = build_bins(tmp, asm)
        hook, second, cave = (built[0], built[1], built[2]) if len(built) == 3 else (built[0], None, built[1])

        subprocess.run([sys.executable, str(FW / "flash.py"), str(base), str(tmp)],
                       check=True, stdout=subprocess.DEVNULL)
        app = bytearray((tmp / "app.bin").read_bytes())

        def off(addr: int) -> int:
            return addr - APP_BASE

        for item in filter(None, (os.environ.get("BT_PATCH") or "").split(",")):
            addr_s, orig_s, new_s = item.split(":")
            pa, orig, new = int(addr_s, 16), bytes.fromhex(orig_s), bytes.fromhex(new_s)
            if bytes(app[off(pa):off(pa) + len(orig)]) != orig:
                sys.exit(f"{pa:#x}: unexpected bytes before patch")
            if len(orig) != len(new):
                sys.exit(f"{pa:#x}: patch must keep the instruction length")
            app[off(pa):off(pa) + len(new)] = new
            print(f"  patch {pa:#010x} {orig.hex()} -> {new.hex()}")

        if bytes(app[off(HOOK_ADDR):off(HOOK_ADDR) + len(HOOK_ORIG)]) != HOOK_ORIG:
            sys.exit(f"{HOOK_ADDR:#x}: unexpected bytes")
        app[off(HOOK_ADDR):off(HOOK_ADDR) + len(hook)] = hook
        if second is not None:
            a2 = int(os.environ["BT_HOOK2"], 16)
            orig2 = bytes.fromhex(os.environ["BT_HOOK2_ORIG"])
            if bytes(app[off(a2):off(a2) + len(orig2)]) != orig2:
                sys.exit(f"{a2:#x}: unexpected bytes")
            app[off(a2):off(a2) + len(second)] = second

        need = off(CAVE_ADDR) + len(cave)
        if len(app) < need:
            app.extend(bytes(need - len(app)))
        app[off(CAVE_ADDR):off(CAVE_ADDR) + len(cave)] = cave

        (tmp / "app-bt3.bin").write_bytes(app)
        print(f"  hook  {HOOK_ADDR:#010x} {hook.hex()}")
        print(f"  cave  {CAVE_ADDR:#010x} {len(cave)} B (app {len(app)} B, resized)")
        print(f"  app.bin patched: {hashlib.sha256(app).hexdigest()}")

        py = str(FW / ".jlpy" / "bin" / "python")
        subprocess.run([py, str(FW / "mkufw.py"), "build", str(base),
                        str(tmp / "app-bt3.bin"), str(out), "--resize"], check=True)
        subprocess.run([py, str(FW / "mkufw.py"), "verify", str(out),
                        str(tmp / "app-bt3.bin")], check=True)
        app_out = pathlib.Path(os.environ["BT_APP_OUT"]) if os.environ.get("BT_APP_OUT") else APP_OUT_DEFAULT
        app_out.write_bytes(app)

    print()
    print(f"image: {out}")
    print(f"app:   {app_out}")
    subprocess.run(["sha256sum", str(out), str(app_out)], check=True)
    print()
    print("NOT FLASHED: stage 1 exists to verify the transport on hardware.")


if __name__ == "__main__":
    main()
