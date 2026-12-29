#!/usr/bin/env python3
"""Shrink the BT SDP responses of the Cyclone 2 SI firmware to fit the default MTU.

Base: c2fw/backups/stock-btid-ds4-bond3-state-imu.flash.bin (sha eda4a4ec...).

Why: BlueZ only raises the SDP L2CAP MTU (SDP_LARGE_MTU, 1013) for devices it
knows as a DS4 (vid 0x054c, pid 0x05c4, src/device.c:get_sdp_flags). With the
SInput identity 2e8a:10c6 the host negotiates the kernel default (672) and
drops the 797-byte SDP response, so HIDP never comes up.

The 797 bytes come from the padded 442-byte HID descriptor slot (158-byte
SInput descriptor + 284 bytes of a4 b4 Push/Pop padding). Mode 5 (DS4/SInput
over BT) serves two copies of that record:

  * 0x1E63F38  805-byte prebuilt frame template (ACL+L2CAP+SDP headers and
               two records: 0x10001 HID + 0x10002 PnP) - answer to the L2CAP
               (0x0100) search, the one BlueZ sends first;
  * 0x1E6399A  704-byte record blob (0x10001 HID only) - answer to the HID
               (0x1124) search and to ServiceAttributeRequest by handle. Its
               length is hardcoded at two call sites in sdp_rec_cb:
               0x1E3E5A2 (r3 = 704, blob start) and 0x1E3E500 (r3 = 701,
               content pointer).

Both are rebuilt with the descriptor exactly 158 bytes, all TLV lengths
recomputed, the two code constants updated, and the unused tail zeroed. The
template's PnP record (0x10002) also gets the SInput VID/PID 2e8a:10c6 so the
host sees one identity instead of 054c:05c4 mid-browse.

The DS4-mode EIR Device ID (0x1E61B2E) still carried the stock 054c:05c4:
a host that scans the pad again reads it as a DualShock 4 (hid-playstation
binds to the SInput reports, and BlueZ would enable SDP_LARGE_MTU for it
instead of exercising the default MTU). It is rewritten to 2e8a:10c6 too.

With the 24-byte frame the radio keeps up and the stock gate is fine: the
sender path itself caps at ~116 Hz (one report in flight, ~8.6 ms per send),
so no extra rate cap is applied by default (--rate-cap adds an 80 Hz cap that
was needed with the old 69-byte frames, where the pad's TX queue filled and
added ~300 ms of latency).

Usage:
  # first: patch-bt-state.py -> stock-btid-ds4-bond3-state-imu.flash.bin
  python3 tools/sinput/patch-bt-sdp.py [BASE.flash.bin] [OUT.flash.bin]
"""

from __future__ import annotations

import hashlib
import pathlib
import struct
import subprocess
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parents[2]
FW = REPO / "c2fw" / "fw-re"
APP_BASE = 0x1E00120
BASE_DEFAULT = REPO / "c2fw/backups/stock-btid-ds4-bond3-state-imu.flash.bin"
OUT_DEFAULT = REPO / "c2fw/backups/stock-btid-ds4-bond3-state-sdp-imu.flash.bin"
APP_OUT_DEFAULT = REPO / "c2fw/backups/app-btid-ds4-bond3-state-sdp-imu.bin"
BASE_SHA = "eda4a4ecfd0c98bf774e12a9b0d08b393daa5c580a014d25123f71d9241b147c"

TEMPLATE = 0x1E63F38          # 805-byte ACL+L2CAP+SDP frame template
TEMPLATE_LEN = 805
BLOB_B = 0x1E6399A            # 704-byte record blob (0x10001 only)
BLOB_B_LEN = 704
DESC_ADDR = 0x1E6401B         # descriptor slot in the template (442 bytes)
DESC_LEN = 158
DESC_HEAD = bytes.fromhex("05010905a10185010600ff0920")

# Shrunk BT report descriptor. The stock 158-byte SInput descriptor declares
# report id 1 with 61 data bytes (6 spare axes + 29 bytes of padding), so
# every state frame is a 69-byte ACL packet that the radio drains at only
# ~102-105 Hz. SDL's SInput driver reads only: report id 1, plug status (1 B),
# charge (1 B), 4 button bytes, 6 int16 axes, the IMU timestamp (u32, 4 B)
# and 6 int16 IMU axes = 34 data bytes (offsets 19..34). Declaring exactly
# that keeps the frame a 40-byte ACL packet.
# Report id 2 (features reply, 63 B input) and id 3 (command, 47 B output)
# keep their sizes: SDL checks the features reply length.
BT_DESC = bytes.fromhex(
    "05010905a101"                              # Gamepad, application
    "8501"                                      # report id 1
    "0600ff092015002564750895018102"            # 1 B: plug status (vendor)
    "0506092075089501" "8103"                   # 1 B: constant (charge)
    "050919012920150025017501" "95208102"       # 4 B: buttons 1..32
    "0501093009310933093409320935"              # 6 x int16 axes (X Y Rx Ry Z Rz)
    "16008026ff7f751095068102"                  # = 12 B
    "95028103"                                  # 4 B: IMU timestamp placeholder
    "094009410942094309440945"                  # 6 x int16 IMU axes (accel, gyro)
    "95068102"                                  # = 12 B (offsets 23..34, SDL)
    "8502953f8103"                              # report id 2: 63 B input (features reply)
    "8503952f9103"                              # report id 3: 47 B output (command)
    "8504050609201500256475089501" "8102"       # report id 4: battery 1 B
    "05850944250175019501" "8102"               # 1 bit
    "95078103"                                  # 7 bits
    "7508953d8103"                              # 61 B
    "c0"                                        # end collection
)

# DS4-mode EIR payload (0x1E61B10): ... 09 10 | 02 00 | vid | pid | ver.
# Stock advertises 054c:05c4 here; a host that re-scans the pad reads it back
# as a DualShock 4 (hid-playstation binds to the SInput reports).
EIR_DEV_ID = 0x1E61B2E
EIR_DEV_ID_ORIG = bytes.fromhex("4c05c4050001")
EIR_DEV_ID_NEW = bytes.fromhex("8a2ec6100001")

# sdp_rec_cb call sites: `43 e0 <imm16 LE>` = r3 = imm
LEN_06_SITE, LEN_06_ORIG = 0x1E3E5A2, 704
LEN_04_SITE, LEN_04_ORIG = 0x1E3E500, 701

# TX rate cap. The stock state sender runs at ~108 Hz (gate: at most two
# frames per 251-unit window), slightly faster than the radio drains the
# 69-byte ACL frames (~102-105 Hz). The pad's ACL TX queue fills up and every
# frame, plus every host->pad command reply, waits ~300 ms in it (input lag
# over Bluetooth; USB is unaffected). Cap the sender below the radio rate:
#   gate 0x1E48186  if (b[r7+28] > 1) -> > 0   (one frame per window)
#   window 0x1E47B2E if (h[r7+500] < 251) -> < 480  (~80 Hz)
GATE_SITE, GATE_ORIG = 0x1E48186, bytes.fromhex("08ff01003903")
GATE_NEW = bytes.fromhex("08ff00003903")
WIN_SITE, WIN_ORIG = 0x1E47B2E, bytes.fromhex("90f913f6")
WIN_NEW = bytes.fromhex("b0f913c0")   # if (r0 < 480) goto 38 (same target)

SINPUT_VID, SINPUT_PID = 0x2E8A, 0x10C6
MAX_SDP_PDU = 672


def sha(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


class Leaf:
    __slots__ = ("raw",)

    def __init__(self, raw: bytes) -> None:
        self.raw = raw


class Seq:
    __slots__ = ("typ", "children")

    def __init__(self, typ: int, children: list) -> None:
        self.typ = typ
        self.children = children


def _read_len(b: bytes, i: int, si: int) -> tuple[int, int]:
    if si <= 4:
        n = (1, 2, 4, 8, 16)[si]
        return int.from_bytes(b[i : i + n], "big"), i + n
    if si == 5:
        return b[i], i + 1
    if si == 6:
        return int.from_bytes(b[i : i + 2], "big"), i + 2
    return int.from_bytes(b[i : i + 4], "big"), i + 4


def parse(b: bytes, i: int = 0, end: int | None = None) -> list:
    """Parse a run of SDP data elements into a node list."""
    end = len(b) if end is None else end
    out: list = []
    while i < end:
        start = i
        t = b[i]
        i += 1
        typ, si = t >> 3, t & 7
        if typ in (0, 1, 2):
            ln = 1 << si
            out.append(Leaf(b[start : i + ln]))
            i += ln
            continue
        if typ == 5:
            out.append(Leaf(b[start : i + 1]))
            i += 1
            continue
        if typ == 3:
            ln = si + 1
            out.append(Leaf(b[start : i + ln]))
            i += ln
            continue
        if typ in (4, 8):
            ln, i = _read_len(b, i, si)
            out.append(Leaf(b[start : i + ln]))
            i += ln
            continue
        if typ in (6, 7):
            ln, i = _read_len(b, i, si)
            out.append(Seq(typ, parse(b, i, i + ln)))
            i += ln
            continue
        sys.exit(f"unknown SDP element type {typ} at {start:#x}")
    return out


def _enc_len(typ: int, n: int) -> bytes:
    """Shortest length form for sequence/alt/string elements."""
    if n < 256:
        return bytes([(typ << 3) | 5, n])
    if n < 65536:
        return bytes([(typ << 3) | 6]) + struct.pack(">H", n)
    return bytes([(typ << 3) | 7]) + struct.pack(">I", n)


def enc(nodes: list) -> bytes:
    out = bytearray()
    for n in nodes:
        if isinstance(n, Leaf):
            out += n.raw
        else:
            body = enc(n.children)
            out += _enc_len(n.typ, len(body)) + body
    return bytes(out)


def leaf_uint16(v: int) -> Leaf:
    return Leaf(bytes([0x09]) + struct.pack(">H", v))


def leaf_uint8(v: int) -> Leaf:
    return Leaf(bytes([0x08, v]))


def leaf_str(data: bytes) -> Leaf:
    return Leaf(_enc_len(4, len(data)) + data)


def leaf_u16(node: Leaf) -> int:
    raw = node.raw
    if raw[0] != 0x09:
        sys.exit(f"expected uint16 element, got {raw[:3].hex()}")
    return struct.unpack(">H", raw[1:3])[0]


def attr_id(node: Leaf) -> int | None:
    if node.raw[0] != 0x09:
        return None
    return struct.unpack(">H", node.raw[1:3])[0]


def fix_hid_record(seq: Seq, desc: bytes) -> None:
    """Replace the HID descriptor (attr 0x0206) with the unpadded SInput one."""
    for k in range(0, len(seq.children) - 1, 2):
        aid, val = seq.children[k], seq.children[k + 1]
        if not isinstance(aid, Leaf) or attr_id(aid) != 0x0206:
            continue
        if not isinstance(val, Seq) or len(val.children) != 1 or not isinstance(val.children[0], Seq):
            sys.exit("unexpected HIDDescriptorList layout")
        item = val.children[0]
        if len(item.children) != 2 or not isinstance(item.children[1], Leaf):
            sys.exit("unexpected HIDDescriptor item layout")
        item.children[1] = leaf_str(desc)
        return
    sys.exit("attribute 0x0206 not found")


def fix_pnp_record(seq: Seq) -> None:
    """Set the PnP VID/PID to the SInput identity."""
    want = {0x0201: SINPUT_VID, 0x0202: SINPUT_PID}
    seen = 0
    for k in range(0, len(seq.children) - 1, 2):
        aid, val = seq.children[k], seq.children[k + 1]
        if not isinstance(aid, Leaf) or not isinstance(val, Leaf):
            continue
        a = attr_id(aid)
        if a in want:
            leaf_u16(val)
            val.raw = leaf_uint16(want[a]).raw
            seen += 1
    if seen != 2:
        sys.exit("PnP VID/PID attributes not found")


def parse_record(blob: bytes) -> list[Seq]:
    outer = parse(blob)
    if len(outer) != 1 or not isinstance(outer[0], Seq) or outer[0].typ != 6:
        sys.exit("record blob is not a single sequence")
    recs = outer[0].children
    if not all(isinstance(r, Seq) for r in recs):
        sys.exit("record blob contains non-sequence children")
    return recs


def check_record(rec: Seq, desc: bytes, pnp: bool) -> None:
    """Self-check a rebuilt record: TLV is self-delimiting, descriptor unpadded."""
    want = {0x0201: SINPUT_VID, 0x0202: SINPUT_PID} if pnp else None
    desc_len = None
    for k in range(0, len(rec.children) - 1, 2):
        aid, val = rec.children[k], rec.children[k + 1]
        if not isinstance(aid, Leaf):
            sys.exit("attr id is not a leaf")
        a = attr_id(aid)
        if a == 0x0206:
            item = val.children[0]
            d = item.children[1].raw
            if d[0] not in (0x25, 0x26):
                sys.exit("descriptor is not a string element")
            hdr = 2 if d[0] == 0x25 else 3
            body = d[hdr:]
            if body != desc:
                sys.exit(f"descriptor is {len(body)} B, expected {len(desc)} B")
            desc_len = len(body)
        if want and a in want and leaf_u16(val) != want[a]:
            sys.exit(f"PnP attr {a:#06x} is not {want[a]:#06x}")
    if not pnp and desc_len != len(desc):
        sys.exit("HID record has no descriptor")


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    base = pathlib.Path(args[0]) if args else BASE_DEFAULT
    out = pathlib.Path(args[1]) if len(args) > 1 else OUT_DEFAULT
    app_out = APP_OUT_DEFAULT if out == OUT_DEFAULT else out.with_name(out.name.replace(".flash.bin", ".bin"))
    if sha(base) != BASE_SHA:
        sys.exit(f"base sha256 is {sha(base)}, expected {BASE_SHA}")

    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        subprocess.run([sys.executable, str(FW / "flash.py"), str(base), str(tmp)],
                       check=True, stdout=subprocess.DEVNULL)
        app = bytearray((tmp / "app.bin").read_bytes())

        def off(a: int) -> int:
            return a - APP_BASE

        def get(a: int, n: int) -> bytes:
            return bytes(app[off(a) : off(a) + n])

        def put(a: int, data: bytes) -> None:
            app[off(a) : off(a) + len(data)] = data

        old_desc = get(DESC_ADDR, DESC_LEN)
        if old_desc[: len(DESC_HEAD)] != DESC_HEAD:
            sys.exit(f"no SInput descriptor at {DESC_ADDR:#x}: {old_desc[:12].hex()}")
        slot = get(DESC_ADDR, 442)
        if slot[len(old_desc) :] != b"\xa4\xb4" * ((442 - len(old_desc)) // 2):
            sys.exit("descriptor slot is not padded with a4 b4")
        desc = BT_DESC

        # --- template frame at 0x1E63F38 -------------------------------
        tpl = get(TEMPLATE, TEMPLATE_LEN)
        if tpl[:8] != bytes.fromhex("322021031d03c900") or tpl[8:11] != bytes.fromhex("070001"):
            sys.exit(f"unexpected template header {tpl[:16].hex()}")
        if struct.unpack(">H", tpl[11:13])[0] != 792 or struct.unpack(">H", tpl[13:15])[0] != 789:
            sys.exit(f"unexpected template lengths {tpl[11:15].hex()}")
        old_recs = parse_record(tpl[15 : 15 + 789])
        handles = []
        for r in old_recs:
            handle = struct.unpack(">I", r.children[1].raw[1:5])[0]
            handles.append(handle)
        if handles != [0x00010001, 0x00010002]:
            sys.exit(f"unexpected template record handles {handles}")
        fix_hid_record(old_recs[0], desc)
        fix_pnp_record(old_recs[1])

        attr_list = enc([Seq(6, [old_recs[0], old_recs[1]])])
        byte_count = len(attr_list)
        param_len = 2 + byte_count + 1
        pdu_len = 5 + param_len
        l2cap_len = pdu_len
        acl_dlen = 4 + l2cap_len
        frame = bytearray(tpl[:8])
        frame[2:4] = struct.pack("<H", acl_dlen)
        frame[4:6] = struct.pack("<H", l2cap_len)
        frame += bytes([0x07, 0x00, 0x01])
        frame += struct.pack(">H", param_len)
        frame += struct.pack(">H", byte_count)
        frame += attr_list
        frame += b"\x00"  # continuation state
        if len(frame) > TEMPLATE_LEN:
            sys.exit(f"template frame {len(frame)} exceeds {TEMPLATE_LEN}")
        if pdu_len > MAX_SDP_PDU:
            sys.exit(f"SDP PDU {pdu_len} exceeds {MAX_SDP_PDU}")
        new_tpl = bytes(frame) + bytes(TEMPLATE_LEN - len(frame))
        # self-check: the attribute list round-trips and holds the rebuilt records
        if enc(parse(attr_list)) != attr_list:
            sys.exit("attribute list does not round-trip")
        tpl_recs = parse_record(attr_list)
        if len(tpl_recs) != 2:
            sys.exit("template frame does not hold two records")
        check_record(tpl_recs[0], desc, pnp=False)
        check_record(tpl_recs[1], desc, pnp=True)
        put(TEMPLATE, new_tpl)
        print(f"  template {TEMPLATE:#010x}: frame {len(frame)} B, PDU {pdu_len} B "
              f"(was {TEMPLATE_LEN} / 797), ByteCount {byte_count}")

        # --- blob B at 0x1E6399A ---------------------------------------
        blob = get(BLOB_B, BLOB_B_LEN)
        old_b = parse_record(blob)
        if len(old_b) != 1:
            sys.exit(f"blob B has {len(old_b)} records, expected 1")
        handle = struct.unpack(">I", old_b[0].children[1].raw[1:5])[0]
        if handle != 0x00010001:
            sys.exit(f"blob B handle {handle:#x}")
        fix_hid_record(old_b[0], desc)
        outer_b = enc([Seq(6, [old_b[0]])])
        if enc(parse(outer_b)) != outer_b:
            sys.exit("blob B does not round-trip")
        check_record(parse_record(outer_b)[0], desc, pnp=False)
        new_b = outer_b + bytes(BLOB_B_LEN - len(outer_b))
        put(BLOB_B, new_b)
        new_total = len(outer_b)      # r2 = blob start (0x06 search path)
        new_outer = new_total - 3     # r2 = content    (0x04 attr-request path)
        print(f"  blob B   {BLOB_B:#010x}: total {new_total} B (was {BLOB_B_LEN}), "
              f"outer len {new_outer} (was {LEN_04_ORIG})")

        # --- sdp_rec_cb length constants -------------------------------
        for addr, old_v, new_v in (
            (LEN_06_SITE, LEN_06_ORIG, new_total),
            (LEN_04_SITE, LEN_04_ORIG, new_outer),
        ):
            got = get(addr, 4)
            if got != bytes([0x43, 0xE0]) + struct.pack("<H", old_v):
                sys.exit(f"{addr:#x}: expected r3 = {old_v}, got {got.hex()}")
            put(addr, bytes([0x43, 0xE0]) + struct.pack("<H", new_v))
            print(f"  {addr:#010x}: r3 = {old_v} -> {new_v}")

        # --- DS4-mode EIR Device ID ------------------------------------
        if get(EIR_DEV_ID, 6) != EIR_DEV_ID_ORIG:
            sys.exit(f"{EIR_DEV_ID:#x}: unexpected EIR Device ID {get(EIR_DEV_ID, 6).hex()}")
        put(EIR_DEV_ID, EIR_DEV_ID_NEW)
        print(f"  EIR Device ID {EIR_DEV_ID:#010x}: {EIR_DEV_ID_ORIG.hex()} -> {EIR_DEV_ID_NEW.hex()}")

        # --- TX rate cap -------------------------------------------------
        rate = "--no-rate-cap" not in sys.argv
        if "--rate-cap" in sys.argv:
            for addr, orig, new, what in (
                (GATE_SITE, GATE_ORIG, GATE_NEW, "gate"),
                (WIN_SITE, WIN_ORIG, WIN_NEW, "window"),
            ):
                if get(addr, len(orig)) != orig:
                    sys.exit(f"{addr:#x}: unexpected {what} {get(addr, len(orig)).hex()}")
                put(addr, new)
                print(f"  {what:6s} {addr:#010x}: {orig.hex()} -> {new.hex()}")

        app_bin = tmp / "app-sdp.bin"
        app_bin.write_bytes(app)
        py = str(FW / ".jlpy" / "bin" / "python")
        subprocess.run([py, str(FW / "mkufw.py"), "build", str(base), str(app_bin), str(out)], check=True)
        subprocess.run([py, str(FW / "mkufw.py"), "verify", str(out), str(app_bin)], check=True)
        app_out.write_bytes(app)

    print()
    print(f"image: {out}")
    print(f"app:   {app_out}")
    subprocess.run(["sha256sum", str(out), str(app_out)], check=True)
    print()
    print("flash (pad on cable in XInput, LED green):")
    print(f"  pkexec c2fw/fw-re/jlflash.sh write {out}")


if __name__ == "__main__":
    main()
