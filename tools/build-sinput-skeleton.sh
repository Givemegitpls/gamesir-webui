#!/usr/bin/env bash
# Build the SInput USB skeleton for the stock Cyclone 2 (V3.52).
#
# Patches, all in app.bin (base 0x1E00120):
#   - device descriptor 054C:09CC -> 2E8A:10C6;
#   - USB report descriptor / length for mode 0 (DS4) -> SInput's 158 bytes;
#   - DS4 report-builder case: SInput state converter;
#   - DS4 host-OUT case: features reply + haptics.
#
# The image is assembled with the vendored JieLi toolchain and checked with
# mkufw.py verify. Flashing is a separate, explicit step.
#
# Usage:
#   tools/build-sinput-skeleton.sh [STOCK.flash.bin] [OUT.flash.bin]
#
# Defaults: c2fw/backups/stock-flash-20261130.bin ->
#           c2fw/backups/stock-sinput-skel.flash.bin
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
DIR=$REPO/tools/sinput
FW=${C2FW:-$REPO/c2fw/fw-re}
# BASE_FLASH: build on top of an already-patched image (e.g. the ABXY v2 image).
# Without it the base is the clean V3.52 stock.
BASE_FLASH=${BASE_FLASH:-}
STOCK=${1:-${BASE_FLASH:-$REPO/c2fw/backups/stock-flash-20261130.bin}}
if [ -n "$BASE_FLASH" ]; then
  OUT=${2:-$REPO/c2fw/backups/stock-bt-ns-v2-sinput.flash.bin}
  APP_OUT=${APP_OUT:-$REPO/c2fw/backups/app-bt-ns-v2-sinput.bin}
else
  OUT=${2:-$REPO/c2fw/backups/stock-sinput-skel.flash.bin}
  APP_OUT=${APP_OUT:-$REPO/c2fw/backups/app-sinput-skel.bin}
fi
NO_CODE=${NO_CODE:-0}
NO_OUT=${NO_OUT:-0}
if [ "$NO_CODE" = 1 ]; then
  OUT=${2:-${OUT%.flash.bin}-desc.flash.bin}
  APP_OUT=${APP_OUT:-$REPO/c2fw/backups/${APP_OUT##*/}}
  APP_OUT=${APP_OUT%.bin}-desc.bin
elif [ "$NO_OUT" = 1 ]; then
  OUT=${2:-${OUT%.flash.bin}-conv.flash.bin}
  APP_OUT=${APP_OUT:-$REPO/c2fw/backups/${APP_OUT##*/}}
  APP_OUT=${APP_OUT%.bin}-conv.bin
fi
TC=$FW/jl-toolchain
PY=$FW/.jlpy/bin/python

STOCK_SHA=9d0ca7a113dab1eb8ba50503aab7129721994560f8ce7677c5ba102af86f623d
APP_SHA=4d1a2380362110d6e2c5802c2b1d56c11c742db5e53cbada4aa142249f3f5df3
V2_SHA=2a168f52f261b6f9f28359e7e6c6727a60727f7e748a7b42af78e5e357f66da9
V2_APP_SHA=9fcb6ebd8c9efddacb33494497c4daecac8cb6b81ff7f52ceffa1e949b2e6577

[ -d "$FW" ] || { echo "no $FW: run c2fw/setup.sh first (or set C2FW)" >&2; exit 1; }
for f in "$STOCK" "$FW/flash.py" "$FW/mkufw.py" "$TC/common/bin/clang" \
         "$TC/pi32v2/bin/ld" "$TC/common/bin/objcopy" "$PY"; do
  [ -e "$f" ] || { echo "missing: $f (run c2fw/setup.sh)" >&2; exit 1; }
done

got=$(sha256sum "$STOCK" | cut -d' ' -f1)
want=$STOCK_SHA; app_want=$APP_SHA; what="V3.52 stock"
if [ -n "$BASE_FLASH" ]; then want=$V2_SHA; app_want=$V2_APP_SHA; what="BT-NS v2 image"; fi
if [ "$got" != "$want" ]; then
  echo "base image sha256 is $got" >&2
  echo "expected $want ($what)" >&2
  exit 1
fi

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

python3 "$FW/flash.py" "$STOCK" "$work/stock" >/dev/null
got=$(sha256sum "$work/stock/app.bin" | cut -d' ' -f1)
if [ "$got" != "$app_want" ]; then
  echo "app.bin sha256 is $got, expected $app_want" >&2
  exit 1
fi

"$TC/common/bin/clang" --target=pi32v2 -mcpu=r3 -Oz -ffreestanding \
  -fno-builtin -fno-stack-protector -ffunction-sections \
  -c "$DIR/sinput.c" -o "$work/sinput.o"
"$TC/common/bin/clang" --target=pi32v2 -c "$DIR/hooks.s" -o "$work/hooks.o"
"$TC/pi32v2/bin/ld" -T "$DIR/link.ld" "$work/sinput.o" "$work/hooks.o" -o "$work/sinput.elf"

"$TC/pi32v2/bin/objdump" -d --triple=pi32v2 "$work/sinput.elf" > "$work/sinput.dis"

for s in desc stub conv out h1 h2 h2b; do
  "$TC/common/bin/objcopy" -O binary -j ".$s" "$work/sinput.elf" "$work/$s.bin"
done

python3 - "$work" <<'EOF'
import hashlib, os, pathlib, sys
base = 0x1E00120
work = pathlib.Path(sys.argv[1])
app = bytearray((work / 'stock/app.bin').read_bytes())
orig = bytes(app)

def check(addr, expect):
    off = addr - base
    got = bytes(app[off:off + len(expect)])
    if got != expect:
        sys.exit(f"{addr:#x}: expected {expect.hex()}, got {got.hex()}")

def put(name, addr, data):
    off = addr - base
    app[off:off + len(data)] = data
    print(f"  {name:8s} {addr:#010x} {len(data):4d} B")

# Original bytes, so a different stock image cannot be patched silently.
check(0x1E4EC7C, bytes.fromhex('11e10c51'))
check(0x1E3368A, bytes.fromhex('d2ec640b'))
check(0x1E3368E, bytes.fromhex('bfeafef8'))
check(0x1E5AC8C, bytes.fromhex('12010002000000404c05cc09520301020001'))
check(0x1E59CE0, (0x1E583F1).to_bytes(4, 'little'))
check(0x1E59D20, (0x1D3).to_bytes(4, 'little'))
check(0x1E71A38, bytes(158))
if os.environ.get('NO_CODE') != '1':
    for addr, size in [(0x1E71AD8, 8), (0x1E71AE8, 332), (0x1E7205C, 54)]:
        check(addr, bytes(size))

# 1. SInput report descriptor and its length for mode 0.
put('report', 0x1E59CE0, (0x1E71A38).to_bytes(4, 'little'))
put('length', 0x1E59D20, (158).to_bytes(4, 'little'))
put('desc', 0x1E71A38, (work / 'desc.bin').read_bytes())

# 2. Device descriptor: 2E8A:10C6, bcdDevice 0x0100.
put('device', 0x1E5AC8C, bytes.fromhex('12010002000000408a2ec610000101020001'))

# 3. Code (skipped with NO_CODE=1: descriptors only).
if os.environ.get('NO_CODE') != '1':
    put('stub', 0x1E71AD8, (work / 'stub.bin').read_bytes())
    put('conv', 0x1E71AE8, (work / 'conv.bin').read_bytes())
    put('out', 0x1E7205C, (work / 'out.bin').read_bytes())
    put('hook1', 0x1E4EC7C, (work / 'h1.bin').read_bytes())
    if os.environ.get('NO_OUT') != '1':
        put('hook2', 0x1E3368A, (work / 'h2.bin').read_bytes())
        put('hook3', 0x1E3368E, (work / 'h2b.bin').read_bytes())

if len(app) != len(orig):
    sys.exit('app.bin size changed')
(work / 'app-sinput.bin').write_bytes(app)
print('  app.bin patched: ' + hashlib.sha256(app).hexdigest())
EOF

"$PY" "$FW/mkufw.py" build "$STOCK" "$work/app-sinput.bin" "$OUT"
"$PY" "$FW/mkufw.py" verify "$OUT" "$work/app-sinput.bin"
cp "$work/app-sinput.bin" "$APP_OUT"

echo
echo "image: $OUT"
echo "app:   $APP_OUT"
sha256sum "$OUT" "$APP_OUT"
echo
echo "flash (pad on cable in XInput):"
echo "  pkexec c2fw/fw-re/jlflash.sh write $OUT"
