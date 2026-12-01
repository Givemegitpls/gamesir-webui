#!/usr/bin/env bash
# Rebuild the exact stock V3.52 + "BT NS positional" (v2) image that is flashed
# on the Cyclone 2. Reproduces, byte for byte:
#   app-bt-ns-v2.bin   9fcb6ebd8c9efddacb33494497c4daecac8cb6b81ff7f52ceffa1e949b2e6577
#   stock-bt-ns-v2.flash.bin
#                      2a168f52f261b6f9f28359e7e6c6727a60727f7e748a7b42af78e5e357f66da9
#
# Requires the vendored c2fw/ (run c2fw/setup.sh once): stock image in
# c2fw/backups/, python + JieLi toolchain under c2fw/fw-re/.
#
# Usage:
#   tools/build-bt-ns-v2.sh [STOCK.flash.bin] [OUT.flash.bin]
#
# The patch is described in docs/stock-bt-abxy-patch.md: entry 0x1E4B094 jumps
# to a 58-byte cave at 0x1E72020; 0x1E4B0BE (the stock +0x2D tail) stays intact.
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
FW=${C2FW:-$REPO/c2fw/fw-re}
STOCK=${1:-$REPO/c2fw/backups/stock-flash-20261130.bin}
OUT=${2:-$PWD/stock-bt-ns-v2.flash.bin}
TOOLCHAIN=$FW/jl-toolchain
PY=$FW/.jlpy/bin/python

STOCK_SHA=9d0ca7a113dab1eb8ba50503aab7129721994560f8ce7677c5ba102af86f623d
APP_SHA=9fcb6ebd8c9efddacb33494497c4daecac8cb6b81ff7f52ceffa1e949b2e6577
FLASH_SHA=2a168f52f261b6f9f28359e7e6c6727a60727f7e748a7b42af78e5e357f66da9

[ -d "$FW" ] || { echo "no $FW: run c2fw/setup.sh first (or set C2FW)" >&2; exit 1; }

for f in "$STOCK" "$FW/flash.py" "$FW/mkufw.py" "$TOOLCHAIN/common/bin/clang" \
         "$TOOLCHAIN/pi32v2/bin/ld" "$TOOLCHAIN/common/bin/objcopy" "$PY"; do
  [ -e "$f" ] || { echo "missing: $f (run c2fw/setup.sh)" >&2; exit 1; }
done

got=$(sha256sum "$STOCK" | cut -d' ' -f1)
if [ "$got" != "$STOCK_SHA" ]; then
  echo "stock image sha256 is $got" >&2
  echo "expected $STOCK_SHA (V3.52 from 2026-11-30). Set ALLOW_OTHER_STOCK=1 to try anyway." >&2
  [ "${ALLOW_OTHER_STOCK:-0}" = 1 ] || exit 1
fi

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

cat > "$work/piece.s" <<'EOF'
.section .entry,"ax"
  goto cave
.section .cave,"ax"
cave:
  r1 = 60320
  r1 = b[r1+73] (u)
  if (r1 > 13) goto old
  r2 = 10924
  r2 = r2 & (1 << r1)
  if (r2 != 0) goto wl
  r2 = 12
  if (r1 != r2) goto old
  goto pos
wl:
  r1 = 42016
  r1 = b[r1+0] (u)
  if (r1 != 4) goto old
pos:
  r0 = 1
  rts
old:
  r1 = 60320
  goto back
.set back, 0x1E4B09A
EOF

cat > "$work/link.ld" <<'EOF'
SECTIONS {
  . = 0x1E4B094;  .entry : { *(.entry) }
  . = 0x1E72020;  .cave  : { *(.cave)  }
}
EOF

python3 "$FW/flash.py" "$STOCK" "$work" >/dev/null

"$TOOLCHAIN/common/bin/clang" --target=pi32v2 -c "$work/piece.s" -o "$work/piece.o"
"$TOOLCHAIN/pi32v2/bin/ld" -T "$work/link.ld" "$work/piece.o" -o "$work/piece.elf"
"$TOOLCHAIN/common/bin/objcopy" -O binary -j .entry "$work/piece.elf" "$work/entry.bin"
"$TOOLCHAIN/common/bin/objcopy" -O binary -j .cave "$work/piece.elf" "$work/cave.bin"

python3 - "$work" <<'EOF'
import pathlib
import sys
work = pathlib.Path(sys.argv[1])
app = bytearray((work / "app.bin").read_bytes())
entry = (work / "entry.bin").read_bytes()
cave = (work / "cave.bin").read_bytes()
if len(entry) != 4 or len(cave) != 58:
    raise SystemExit(f"unexpected cave sizes: entry={len(entry)} cave={len(cave)}")
if app[0x4AF74:0x4AF7A] != b"\xc1\xff\xa0\xeb\x00\x00":
    if app[0x4AF74:0x4AF7A] == entry + b"\x00\x00" and app[0x71F00:0x71F00 + 58] == cave:
        raise SystemExit("this image already has the v2 patch - nothing to do")
    if app[0x4AF9E:0x4AF9E + 4] == b"\x40\x21\x80\x00":
        raise SystemExit("this is the old v1 patch (unconditional tail): restore a clean stock image first")
    raise SystemExit("0x4AF74 is not the expected stock entry: not a clean V3.52 stock image")
if app[0x4AF9E:0x4AF9E + 4] != b"\xc8\x2d\xf7\x99":
    raise SystemExit("0x4AF9E is not the stock +0x2D tail")
if set(app[0x71F00:0x71F00 + 58]) != {0}:
    raise SystemExit("cave area is not empty in this stock image")
app[0x4AF74:0x4AF7A] = entry + b"\x00\x00"
app[0x71F00:0x71F00 + 58] = cave
(work / "app-v2.bin").write_bytes(app)
EOF

"$PY" "$FW/mkufw.py" build "$STOCK" "$work/app-v2.bin" "$OUT"
"$PY" "$FW/mkufw.py" verify "$OUT" "$work/app-v2.bin" >/dev/null

check() {
  local file=$1 want=$2 got
  got=$(sha256sum "$file" | cut -d' ' -f1)
  if [ "$got" != "$want" ]; then
    echo "sha256 mismatch for $file" >&2
    echo "  got  $got" >&2
    echo "  want $want" >&2
    exit 1
  fi
}

check "$work/app-v2.bin" "$APP_SHA"
check "$OUT" "$FLASH_SHA"
echo "OK: $OUT"
echo "OK: app $work/app-v2.bin (both match the flashed v2 hashes)"
