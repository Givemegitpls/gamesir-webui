#!/usr/bin/env python3
"""One-byte BT bonding fix on the SInput-identity image.

The stock handler for the HCI IO Capability Request (0x1E3F828, event 0x31)
answers auth_req = 0 (No Bonding) for every Bluetooth mode except mode 4 (NS);
only mode 5/6 go through the path with General Bonding. SInput over BT uses
mode 5, so the host never stores the link key and BlueZ rejects HIDP with
"Rejected connection from !bonded device".

Patch: 0x1E416DE  [sp] = r13  (d4 e9 01 d0)  ->  [sp] = r12  (d4 e9 01 c0),
where r12 = 4 (General Bonding). The host must also have Pairable/Bondable on
(bluetoothctl pairable on).

Base: the image produced by tools/sinput/patch-bt-identity.py --ds4
(SInput BT identity on top of the USB SInput skeleton). The check is
structural: the 4 bytes at 0x1E416DE must still be the stock reply.

Usage:
  python3 tools/sinput/patch-bt-bonding.py [BASE.flash.bin] [OUT.flash.bin]

Defaults: c2fw/backups/stock-bt-ns-v2-sinput-btid-ds4.flash.bin ->
          c2fw/backups/stock-btid-ds4-bond3.flash.bin
"""

from __future__ import annotations

import hashlib
import pathlib
import subprocess
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parents[2]
FW = REPO / "c2fw" / "fw-re"
APP_BASE = 0x1E00120
BOND_ADDR = 0x1E416DE
BOND_ORIG = bytes.fromhex("d4e901d0")
BOND_FIXED = bytes.fromhex("d4e901c0")
BASE_DEFAULT = REPO / "c2fw" / "backups" / "stock-bt-ns-v2-sinput-btid-ds4.flash.bin"
OUT_DEFAULT = REPO / "c2fw" / "backups" / "stock-btid-ds4-bond3.flash.bin"


def sha256(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    base = pathlib.Path(args[0]) if args else BASE_DEFAULT
    out = pathlib.Path(args[1]) if len(args) > 1 else OUT_DEFAULT
    app_out = out.with_name(out.name.replace(".flash.bin", ".bin"))

    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        subprocess.run([sys.executable, str(FW / "flash.py"), str(base), str(tmp)],
                       check=True, stdout=subprocess.DEVNULL)
        app = bytearray((tmp / "app.bin").read_bytes())
        off = BOND_ADDR - APP_BASE
        got = bytes(app[off : off + len(BOND_ORIG)])
        if got == BOND_FIXED:
            sys.exit("this image already has the BT bonding fix - nothing to do")
        if got != BOND_ORIG:
            sys.exit(f"{BOND_ADDR:#x}: expected {BOND_ORIG.hex()}, got {got.hex()} "
                     "(not a stock V3.52 SInput-identity image)")
        app[off : off + len(BOND_FIXED)] = BOND_FIXED
        (tmp / "app-bond.bin").write_bytes(app)
        print(f"  {BOND_ADDR:#010x} {BOND_ORIG.hex()} -> {BOND_FIXED.hex()}")

        py = str(FW / ".jlpy" / "bin" / "python")
        subprocess.run([py, str(FW / "mkufw.py"), "build", str(base),
                        str(tmp / "app-bond.bin"), str(out)], check=True)
        subprocess.run([py, str(FW / "mkufw.py"), "verify", str(out),
                        str(tmp / "app-bond.bin")], check=True)
        app_out.write_bytes(app)

    print(f"image: {out}")
    print(f"app:   {app_out}")
    subprocess.run(["sha256sum", str(out), str(app_out)], check=True)


if __name__ == "__main__":
    main()
