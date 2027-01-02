#!/usr/bin/env bash
# Build the SInput (2E8A:10C6) Cyclone 2 firmware from a clean V3.52 stock
# image, in one go:
#
#   stock V3.52 -> NS ABXY v2 -> USB SInput skeleton -> BT SInput identity
#               -> BT bonding fix -> BT state/features/IMU -> SDP + EIR fix
#
# Reproduces, byte for byte, the image that was flashed and verified on the
# pad (SInput over USB and Bluetooth, gyro/paddles in Steam):
#   stock-btid-ds4-bond3-state-sdp-imu.flash.bin
#   sha256 cc187400e4979dfa6065734a4bc48d47f2906e3a811fd21aaa28a786680bb11e
#
# The NS ABXY fix (tools/build-bt-ns-v2.sh) is kept: this image is built on
# top of it. See docs/steam-input.md and docs/build-firmware.md.
#
# The stock image is NOT shipped here: dump your own pad once
# (c2fw/fw-re/jlflash.sh read) or use any verified V3.52 dump.
#
# Usage:
#   tools/build-sinput-bt.sh [STOCK.flash.bin] [OUT.flash.bin]
#
# Defaults: c2fw/backups/stock-flash-20261130.bin -> ./stock-sinput-bt.flash.bin
# Requires the vendored c2fw/ (run c2fw/setup.sh once).
# KEEP=1 keeps the intermediate images and prints the work directory.
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
FW=${C2FW:-$REPO/c2fw/fw-re}
STOCK=${1:-$REPO/c2fw/backups/stock-flash-20261130.bin}
OUT=${2:-$PWD/stock-sinput-bt.flash.bin}
PY=$FW/.jlpy/bin/python

STOCK_SHA=9d0ca7a113dab1eb8ba50503aab7129721994560f8ce7677c5ba102af86f623d
FINAL_SHA=cc187400e4979dfa6065734a4bc48d47f2906e3a811fd21aaa28a786680bb11e

[ -d "$FW" ] || { echo "no $FW: run c2fw/setup.sh first (or set C2FW)" >&2; exit 1; }
for f in "$STOCK" "$FW/flash.py" "$FW/mkufw.py" "$PY" "$REPO/tools/build-bt-ns-v2.sh" \
         "$REPO/tools/build-sinput-skeleton.sh"; do
  [ -e "$f" ] || { echo "missing: $f (run c2fw/setup.sh)" >&2; exit 1; }
done

got=$(sha256sum "$STOCK" | cut -d' ' -f1)
if [ "$got" != "$STOCK_SHA" ]; then
  echo "stock image sha256 is $got" >&2
  echo "expected $STOCK_SHA (V3.52). The patches are keyed to that stock only." >&2
  exit 1
fi

work=$(mktemp -d)
cleanup() {
  if [ "${KEEP:-0}" = 1 ]; then
    echo "work dir kept: $work"
  else
    rm -rf "$work"
  fi
}
trap cleanup EXIT

echo "== 1/6 NS ABXY v2"
"$REPO/tools/build-bt-ns-v2.sh" "$STOCK" "$work/1-abxy.flash.bin" >/dev/null

echo "== 2/6 USB SInput skeleton"
BASE_FLASH="$work/1-abxy.flash.bin" OUT="$work/2-usb.flash.bin" APP_OUT="$work/2-usb.bin" \
  "$REPO/tools/build-sinput-skeleton.sh" "$work/1-abxy.flash.bin" "$work/2-usb.flash.bin" >/dev/null

echo "== 3/6 BT SInput identity (DS4 mode)"
"$PY" "$REPO/tools/sinput/patch-bt-identity.py" --ds4 \
  "$work/2-usb.flash.bin" "$work/3-identity.flash.bin" >/dev/null

echo "== 4/6 BT bonding fix"
"$PY" "$REPO/tools/sinput/patch-bt-bonding.py" \
  "$work/3-identity.flash.bin" "$work/4-bonding.flash.bin" >/dev/null

echo "== 5/6 BT state + features + IMU"
"$PY" "$REPO/tools/sinput/patch-bt-state.py" \
  "$work/4-bonding.flash.bin" "$work/5-state.flash.bin" >/dev/null

echo "== 6/6 BT SDP/EIR (fits the default MTU)"
"$PY" "$REPO/tools/sinput/patch-bt-sdp.py" \
  "$work/5-state.flash.bin" "$work/6-sdp.flash.bin" >/dev/null

got=$(sha256sum "$work/6-sdp.flash.bin" | cut -d' ' -f1)
if [ "$got" != "$FINAL_SHA" ]; then
  echo "final image sha256 is $got" >&2
  echo "expected $FINAL_SHA (sources or toolchain changed)" >&2
  KEEP=1
  exit 1
fi

cp "$work/6-sdp.flash.bin" "$OUT"
echo "OK: $OUT"
echo "    sha256 $FINAL_SHA (matches the flashed image)"
echo
echo "flash (pad on cable in XInput, LED green):"
echo "  pkexec c2fw/fw-re/jlflash.sh write $OUT"
